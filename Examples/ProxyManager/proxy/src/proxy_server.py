"""
Claude Agent Connection Framework - Python Proxy Server

A lightweight proxy server that provides token-based routing to multiple
AI providers (Anthropic, OpenAI) with support for streaming and WebSocket.
"""

import os
import json
import uuid
import logging
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any
from aiohttp import web, WSMsgType
from dotenv import load_dotenv

from src.route_registry import RouteRegistry, RouteConfig
from src.provider_adapters import get_adapter
from src.middleware import cors_middleware, logging_middleware, error_handling_middleware
from src.utils import extract_bearer_token, mask_secrets_in_dict, SafeLogFormatter
from src.session_store import SessionStore, Session, Message
from src.discovery import create_discovery_info, print_startup_banner
from src.provider_router import ProviderRouter
from src.agent_executor import get_executor as get_agent_executor
from src.agent_memory import get_agent_memory
from src.oauth_bridge import oauth_routes, get_oauth_token_for_provider
from src.connection_tracker import get_connection_tracker
from src.adapter_pool import get_adapter_pool

# Load environment variables
load_dotenv()

# Configure logging
log_level = os.getenv('LOG_LEVEL', 'INFO')
logger = logging.getLogger(__name__)
logging.basicConfig(level=log_level)

# Apply safe formatter to root logger
for handler in logging.root.handlers:
    handler.setFormatter(SafeLogFormatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    ))

# Initialize registry
registry = RouteRegistry()

# Initialize session store
session_store = SessionStore(os.getenv('SESSION_DB_PATH', 'data/sessions.db'))

# Initialize provider router
provider_router = ProviderRouter()

# Initialize agent executor
agent_executor = get_agent_executor()

# Tool cache: Store tool definitions per token to persist across requests
# Key: token, Value: list of tool definitions
tool_cache: Dict[str, list] = {}

# Routes
routes = web.RouteTableDef()


@routes.get('/')
async def health_check(request: web.Request) -> web.Response:
    """Health check endpoint."""
    return web.json_response({
        'status': 'healthy',
        'service': 'ai-gateway-proxy-server',
        'version': '0.2.0',
        'routes': len(registry)
    })


@routes.post('/register_route')
async def register_route(request: web.Request) -> web.Response:
    """
    Register a new route.

    Request body:
        {
            "provider": "anthropic" | "openai",
            "api_key": "sk-...",
            "oauth_token": "optional-oauth-token",
            "model_map": {"short": "full-model-name"},
            "max_tokens": 4096,
            "metadata": {"key": "value"}
        }

    Response:
        {
            "token": "uuid-token",
            "provider": "anthropic",
            "models": ["haiku", "sonnet", "opus"]
        }
    """
    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(reason="Invalid JSON")

    # Validate required fields
    provider = data.get('provider')
    if not provider:
        raise web.HTTPBadRequest(reason="Missing 'provider' field")

    if provider not in {'anthropic', 'openai', 'gemini'}:
        raise web.HTTPBadRequest(reason=f"Invalid provider: {provider}")

    # Support multiple auth methods
    auth_method = data.get('auth_method', 'api_key')  # api_key | cli | oauth
    api_key = data.get('api_key')

    # Initialize credential fields
    oauth_token = data.get('oauth_token')
    final_auth_method = auth_method
    cli_metadata = {}

    if auth_method == 'cli':
        # Use CLI OAuth credentials (extract from CLI credential stores)
        # Note: We don't need the CLI itself - just the OAuth tokens it saved
        from cli_auth_manager import CLIAuthManager
        cli_manager = CLIAuthManager()

        # Extract credential from CLI credential stores
        # Temporarily clear env vars so we use actual CLI credentials, not env var API keys
        env_backup = {}
        env_vars_to_clear = ['OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'GEMINI_API_KEY',
                             'GOOGLE_API_KEY', 'GOOGLE_GENERATIVE_AI_API_KEY']
        for var in env_vars_to_clear:
            if var in os.environ:
                env_backup[var] = os.environ[var]
                del os.environ[var]

        try:
            credential = cli_manager.get_cli_credential(provider)
        finally:
            # Restore env vars
            for var, value in env_backup.items():
                os.environ[var] = value

        if not credential:
            raise web.HTTPBadRequest(
                reason=f"Could not extract credentials from {provider} CLI. Try using API key instead."
            )

        # Extract metadata (e.g., account IDs, plan info)
        cli_metadata = cli_manager.get_cli_metadata(provider)
        logger.info(f"Extracted CLI metadata for {provider}: {list(cli_metadata.keys())}")

        # Google/Gemini uses OAuth tokens from gcloud/gemini CLI
        if provider == 'gemini':
            oauth_token = credential
            api_key = None  # Don't set api_key for OAuth
            final_auth_method = 'cli'  # Keep as 'cli' so adapter knows to use CLI interface
            logger.info(f"Using CLI OAuth credentials for {provider}")
        elif provider == 'openai':
            # Codex CLI - keep auth_method as 'cli' so adapter knows to use CLI interface
            oauth_token = credential  # Store credential (might be JWT or API key)
            api_key = None
            final_auth_method = 'cli'  # Keep as 'cli' so adapter uses CLI interface
            logger.info(f"Using Codex CLI for {provider}")
        else:
            # Other providers use API keys
            api_key = credential
            final_auth_method = 'api_key'
            logger.info(f"Using CLI credentials for {provider}")

    elif auth_method == 'oauth':
        # OAuth mode: Use provided oauth_token (no api_key needed)
        if not oauth_token:
            raise web.HTTPBadRequest(reason="Missing 'oauth_token' field for OAuth auth")
        final_auth_method = 'oauth'
        api_key = None
        logger.info(f"Using OAuth token for {provider}")
    elif not api_key:
        raise web.HTTPBadRequest(reason="Missing 'api_key' field")

    # Create config
    # Merge CLI metadata with any provided metadata
    route_metadata = data.get('metadata', {})
    if auth_method == 'cli' and cli_metadata:
        route_metadata.update(cli_metadata)

    config = RouteConfig(
        provider=provider,
        api_key=api_key or "",  # Empty string if using OAuth
        oauth_token=oauth_token,
        auth_method=final_auth_method,
        model_map=data.get('model_map', {}),
        max_tokens=data.get('max_tokens', 4096),
        metadata=route_metadata
    )

    # Generate token and register
    token = str(uuid.uuid4())
    registry.register_route(token, config)

    # Track connection if app metadata is provided
    app_name = route_metadata.get('app_name')
    bundle_id = route_metadata.get('bundle_id')
    device_name = route_metadata.get('device_name')

    # DEBUG: Log what we received
    logger.info(f"DEBUG - Registration metadata: app_name={app_name}, bundle_id={bundle_id}, device_name={device_name}")
    logger.info(f"DEBUG - Full metadata: {route_metadata}")

    if app_name and bundle_id:
        tracker = get_connection_tracker()
        # Get model from metadata if provided, otherwise use first model_map entry
        requested_model = route_metadata.get('requested_model')
        if requested_model:
            # Use the actual requested model
            current_model = requested_model
        else:
            # Fallback to first model_map entry
            model_map = data.get('model_map', {})
            current_model = next(iter(model_map.keys())) if model_map else "pending"

        tracker.add_connection(
            route_token=token,
            app_name=app_name,
            bundle_id=bundle_id,
            device_name=device_name or 'Unknown Device',
            provider=provider,
            current_model=current_model
        )

    # Prewarm adapter (initialize HTTP session for faster first request)
    adapter_pool = get_adapter_pool()
    asyncio.create_task(adapter_pool.prewarm_adapter(token, config))

    logger.info(f"Route registered: {provider} with models {list(config.model_map.keys())}")

    return web.json_response({
        'token': token,
        'provider': provider,
        'models': list(config.model_map.keys())
    })


@routes.delete('/register_route')
async def unregister_route(request: web.Request) -> web.Response:
    """
    Unregister a route.

    Request headers:
        Authorization: Bearer <token>

    Response:
        {"success": true}
    """
    auth_header = request.headers.get('Authorization', '')
    token = extract_bearer_token(auth_header)

    if not token:
        raise web.HTTPUnauthorized(reason="Missing authorization token")

    success = registry.unregister_route(token)

    if not success:
        raise web.HTTPNotFound(reason="Route not found")

    # Remove connection tracking
    tracker = get_connection_tracker()
    tracker.remove_connection(token)

    # Clean up cached tools
    if token in tool_cache:
        del tool_cache[token]
        logger.debug(f"Removed cached tools for token {token[:10]}...")

    # Remove adapter from pool (cleanup HTTP sessions)
    adapter_pool = get_adapter_pool()
    adapter_pool.remove_adapter(token)

    return web.json_response({'success': True})


@routes.get('/routes')
async def list_routes(request: web.Request) -> web.Response:
    """
    List all registered routes (metadata only, no secrets).

    Response:
        {
            "routes": {
                "token": {
                    "provider": "anthropic",
                    "models": ["haiku", "sonnet"],
                    "max_tokens": 4096,
                    "metadata": {...}
                }
            }
        }
    """
    routes_info = registry.list_routes()
    return web.json_response({'routes': routes_info})


@routes.get('/connections/list')
async def list_connections(request: web.Request) -> web.Response:
    """
    List all active connections.

    Response:
        {
            "connections": [
                {
                    "app_name": "Terminal App",
                    "bundle_id": "com.aigateway.terminal",
                    "device_name": "iPhone 15 Pro",
                    "connected_at": "2025-10-04T10:30:00Z",
                    "session_count": 3,
                    "last_activity": "2025-10-04T10:35:22Z"
                }
            ],
            "total_connections": 1
        }
    """
    tracker = get_connection_tracker()
    connections = tracker.get_all_connections()

    return web.json_response({
        'connections': connections,
        'total_connections': tracker.get_connection_count()
    })


@routes.post('/v1/messages')
async def create_message(request: web.Request) -> web.Response:
    """
    Anthropic-compatible messages endpoint with streaming support.

    Request headers:
        Authorization: Bearer <token>
        Content-Type: application/json

    Request body:
        {
            "model": "haiku" | "sonnet" | "opus" | "full-model-name",
            "messages": [{"role": "user", "content": "Hello"}],
            "max_tokens": 1024,
            "stream": true | false,
            "system": "optional system prompt",
            "temperature": 0.7
        }

    Response (non-streaming):
        Standard Anthropic message response

    Response (streaming):
        Server-Sent Events (SSE) stream of message chunks
    """
    # Authenticate - check both Authorization: Bearer and x-api-key (for Anthropic CLI)
    auth_header = request.headers.get('Authorization', '')
    x_api_key = request.headers.get('x-api-key', '')

    token = extract_bearer_token(auth_header) if auth_header else x_api_key

    if not token:
        raise web.HTTPUnauthorized(reason="Missing authorization token")

    config = registry.get_route(token)
    if not config:
        raise web.HTTPUnauthorized(reason="Invalid token")

    # Parse request
    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(reason="Invalid JSON")

    # Cache/inject tools to persist across requests
    if 'tools' in data and data['tools']:
        # Cache tools for this token
        tool_cache[token] = data['tools']
        logger.debug(f"Cached {len(data['tools'])} tools for token {token[:10]}...")
    elif token in tool_cache:
        # Inject cached tools
        data['tools'] = tool_cache[token]
        logger.debug(f"Injected {len(data['tools'])} cached tools for token {token[:10]}...")

    stream = data.get('stream', False)

    # Get adapter from pool (cached and reused)
    adapter_pool = get_adapter_pool()
    adapter = adapter_pool.get_adapter(token, config)

    # Log request (with secrets masked)
    masked_data = mask_secrets_in_dict(data)
    logger.debug(f"Message request: {masked_data}")

    # Handle streaming
    if stream:
        response = web.StreamResponse()
        response.headers['Content-Type'] = 'text/event-stream'
        response.headers['Cache-Control'] = 'no-cache'
        response.headers['Connection'] = 'keep-alive'
        await response.prepare(request)

        try:
            async for chunk in adapter.stream_message(data):
                event_data = f"data: {json.dumps(chunk)}\n\n"
                await response.write(event_data.encode('utf-8'))

            # Send final event
            await response.write(b"data: [DONE]\n\n")

        except Exception as e:
            logger.error(f"Streaming error: {e}", exc_info=True)
            error_event = f"data: {json.dumps({'error': str(e)})}\n\n"
            await response.write(error_event.encode('utf-8'))

        await response.write_eof()
        return response

    # Handle non-streaming
    else:
        try:
            result = await adapter.send_message(data)
            return web.json_response(result)
        except Exception as e:
            logger.error(f"Message error: {e}", exc_info=True)
            # Sanitize error message - aiohttp reason field cannot contain newlines
            error_msg = str(e).replace('\n', ' ').replace('\r', ' ')
            raise web.HTTPInternalServerError(reason=error_msg)


@routes.post('/sessions')
async def create_session_endpoint(request: web.Request) -> web.Response:
    """Create a new session."""
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized(reason="Missing authorization token")

    config = registry.get_route(token)
    if not config:
        raise web.HTTPUnauthorized(reason="Invalid token")

    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(reason="Invalid JSON")

    name = data.get('name', 'Untitled Session')

    # Get connection metadata from tracker
    tracker = get_connection_tracker()
    connection = tracker.get_connection(token)

    app_name = None
    bundle_id = None
    device_name = None
    provider = None
    model = None

    if connection:
        app_name = connection.app_name
        bundle_id = connection.bundle_id
        device_name = connection.device_name
        provider = connection.provider
        model = connection.current_model
        tracker.increment_session_count(token)

    session = await session_store.create_session(
        name, token, app_name, bundle_id, device_name, provider, model
    )

    logger.info(
        f"Session created: {session.id} for {app_name or 'unknown app'} "
        f"from {device_name or 'unknown device'}"
    )

    return web.json_response({
        'id': session.id,
        'name': session.name,
        'created_at': session.created_at
    })


@routes.get('/sessions')
async def list_sessions_endpoint(request: web.Request) -> web.Response:
    """List all sessions for this token."""
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    sessions = await session_store.list_sessions(token)

    return web.json_response([
        {
            'id': s.id,
            'name': s.name,
            'created_at': s.created_at,
            'last_active': s.last_active,
            'message_count': len(s.messages),
            'metadata': s.metadata,
            'provider': s.provider,
            'model': s.model
        }
        for s in sessions
    ])


@routes.get('/sessions/{session_id}')
async def get_session_endpoint(request: web.Request) -> web.Response:
    """Get session details with message history."""
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    session_id = request.match_info['session_id']
    session = await session_store.get_session(session_id)

    if not session:
        raise web.HTTPNotFound(reason="Session not found")

    if session.route_token != token:
        raise web.HTTPForbidden(reason="Not your session")

    return web.json_response({
        'id': session.id,
        'name': session.name,
        'created_at': session.created_at,
        'last_active': session.last_active,
        'messages': [
            {
                'role': m.role,
                'content': m.content,
                'timestamp': m.timestamp
            }
            for m in session.messages
        ],
        'metadata': session.metadata,
        'provider': session.provider,
        'model': session.model
    })


@routes.delete('/sessions/{session_id}')
async def delete_session_endpoint(request: web.Request) -> web.Response:
    """Delete a session."""
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    session_id = request.match_info['session_id']
    session = await session_store.get_session(session_id)

    if not session:
        raise web.HTTPNotFound()

    if session.route_token != token:
        raise web.HTTPForbidden()

    await session_store.delete_session(session_id)

    return web.json_response({'success': True})


@routes.post('/sessions/{session_id}/messages')
async def send_message_in_session(request: web.Request) -> web.Response:
    """Send a message in a session context."""
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    session_id = request.match_info['session_id']
    session = await session_store.get_session(session_id)

    if not session or session.route_token != token:
        raise web.HTTPForbidden()

    config = registry.get_route(token)
    if not config:
        raise web.HTTPUnauthorized()

    # Update connection activity
    tracker = get_connection_tracker()
    tracker.update_activity(token)

    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest()

    content = data.get('content', '')
    stream = data.get('stream', False)

    # Add user message to session
    user_message = Message(
        role='user',
        content=content,
        timestamp=datetime.now(timezone.utc).isoformat()
    )
    await session_store.add_message(session_id, user_message)

    # Get adapter from pool (cached and reused)
    adapter_pool = get_adapter_pool()
    adapter = adapter_pool.get_adapter(token, config)

    # Prepare message data
    messages = [
        {'role': m.role, 'content': m.content}
        for m in session.messages + [user_message]
    ]

    request_data = {
        'model': data.get('model', 'sonnet'),
        'messages': messages,
        'max_tokens': data.get('max_tokens', config.max_tokens),
        'stream': stream
    }

    # Handle streaming
    if stream:
        response = web.StreamResponse()
        response.headers['Content-Type'] = 'text/event-stream'
        response.headers['Cache-Control'] = 'no-cache'
        await response.prepare(request)

        full_response = ""
        try:
            async for chunk in adapter.stream_message(request_data):
                # Accumulate response
                if 'delta' in chunk and 'text' in chunk['delta']:
                    full_response += chunk['delta']['text']

                event_data = f"data: {json.dumps(chunk)}\n\n"
                await response.write(event_data.encode('utf-8'))

            await response.write(b"data: [DONE]\n\n")

            # Store assistant message
            assistant_message = Message(
                role='assistant',
                content=full_response,
                timestamp=datetime.now(timezone.utc).isoformat()
            )
            await session_store.add_message(session_id, assistant_message)

        except Exception as e:
            logger.error(f"Streaming error: {e}", exc_info=True)
            error_event = f"data: {json.dumps({'error': str(e)})}\n\n"
            await response.write(error_event.encode('utf-8'))

        await response.write_eof()
        return response

    # Non-streaming
    else:
        try:
            result = await adapter.send_message(request_data)

            # Extract assistant response
            assistant_content = ""
            if 'content' in result:
                for block in result['content']:
                    if block['type'] == 'text':
                        assistant_content += block['text']

            # Store assistant message
            assistant_message = Message(
                role='assistant',
                content=assistant_content,
                timestamp=datetime.now(timezone.utc).isoformat()
            )
            await session_store.add_message(session_id, assistant_message)

            return web.json_response(result)

        except Exception as e:
            logger.error(f"Message error: {e}", exc_info=True)
            # Sanitize error message - aiohttp reason field cannot contain newlines
            error_msg = str(e).replace('\n', ' ').replace('\r', ' ')
            raise web.HTTPInternalServerError(reason=error_msg)


@routes.get('/providers')
async def list_providers_endpoint(request: web.Request) -> web.Response:
    """
    List enabled providers with their capabilities.

    Response:
        {
            "providers": [
                {
                    "name": "anthropic",
                    "enabled": true,
                    "models": ["claude-3-5-sonnet-20241022", ...],
                    "default_model": "claude-3-5-sonnet-20241022",
                    "supports_streaming": true,
                    "supports_vision": true
                }
            ],
            "default_provider": "anthropic",
            "auto_routing_enabled": false
        }
    """
    providers = provider_router.get_enabled_providers()
    return web.json_response({
        'providers': providers,
        'default_provider': provider_router.default_provider,
        'auto_routing_enabled': provider_router.auto_routing_enabled
    })


@routes.post('/route')
async def route_message_endpoint(request: web.Request) -> web.Response:
    """
    Get routing recommendation for a message.

    Request body:
        {
            "message": "Your message here",
            "context": {
                "model": "optional-preferred-model",
                "max_cost": 5.0
            }
        }

    Response:
        {
            "provider": "anthropic",
            "model": "claude-3-5-sonnet-20241022",
            "reason": "Optimal for code tasks",
            "estimated_cost": 3.5
        }
    """
    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(reason="Invalid JSON")

    message = data.get('message')
    if not message:
        raise web.HTTPBadRequest(reason="Missing 'message' field")

    context = data.get('context', {})

    try:
        decision = provider_router.route_message(message, context)
        return web.json_response({
            'provider': decision.provider,
            'model': decision.model,
            'reason': decision.reason,
            'estimated_cost': decision.estimated_cost
        })
    except ValueError as e:
        raise web.HTTPBadRequest(reason=str(e))


@routes.get('/discovery/info')
async def discovery_info_endpoint(request: web.Request) -> web.Response:
    """Service discovery endpoint."""
    active_count = 0  # TODO: track active WebSocket sessions
    total_count = await session_store.count_sessions()

    # Get connection info
    tracker = get_connection_tracker()
    connection_count = tracker.get_connection_count()
    connected_apps = tracker.get_all_connections()

    info = create_discovery_info(active_count, total_count, connection_count, connected_apps)
    return web.json_response(info)


@routes.get('/agents')
async def list_agents_endpoint(request: web.Request) -> web.Response:
    """
    List all available agents.

    Response:
        {
            "agents": [
                {
                    "name": "codereview",
                    "description": "Code review assistant",
                    "provider": "anthropic",
                    "model": "claude-sonnet-4-5-20250929",
                    "tools": ["git_diff", "run_linter"],
                    "memory_enabled": true,
                    "mcp_servers": ["github"]
                }
            ],
            "enabled": true
        }
    """
    # Check if agents are enabled
    if not agent_executor.agents_enabled:
        raise web.HTTPForbidden(reason="Agent features are disabled. Set ENABLE_AGENTS=true to enable.")

    agents = agent_executor.list_available_agents()

    return web.json_response({
        'agents': agents,
        'enabled': True
    })


@routes.post('/agents/execute')
async def execute_agent_endpoint(request: web.Request) -> web.Response:
    """
    Execute an agent command.

    Request headers:
        Authorization: Bearer <token>

    Request body:
        {
            "message": "@codereview pr=123",
            "session_id": "optional-session-id"
        }

    Response:
        {
            "success": true,
            "response": "Agent response text",
            "agent_name": "codereview",
            "command": "codereview",
            "metadata": {...},
            "timestamp": "2025-10-02T12:00:00Z"
        }
    """
    # Authenticate
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized(reason="Missing authorization token")

    config = registry.get_route(token)
    if not config:
        raise web.HTTPUnauthorized(reason="Invalid token")

    # Check if agents are enabled
    if not agent_executor.agents_enabled:
        raise web.HTTPForbidden(reason="Agent features are disabled")

    # Parse request
    try:
        data = await request.json()
    except json.JSONDecodeError:
        raise web.HTTPBadRequest(reason="Invalid JSON")

    message = data.get('message')
    if not message:
        raise web.HTTPBadRequest(reason="Missing 'message' field")

    session_id = data.get('session_id')

    # Execute agent
    result = await agent_executor.execute(message, config, session_id)

    return web.json_response(result.to_dict())


@routes.get('/agents/{agent_name}/memory')
async def query_agent_memory_endpoint(request: web.Request) -> web.Response:
    """
    Query an agent's memory.

    Request headers:
        Authorization: Bearer <token>

    Query params:
        q: Query string for semantic search
        limit: Number of results (default: 10)

    Response:
        {
            "memories": [
                {
                    "id": "interaction-id",
                    "text": "User: ... Agent: ...",
                    "metadata": {...},
                    "distance": 0.123
                }
            ],
            "count": 5
        }
    """
    # Authenticate
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    if not registry.get_route(token):
        raise web.HTTPUnauthorized()

    # Check if memory is enabled
    if not agent_executor.memory_enabled:
        raise web.HTTPForbidden(reason="Vector memory is disabled")

    agent_name = request.match_info['agent_name']
    query = request.query.get('q', '')
    limit = int(request.query.get('limit', 10))

    # Get agent memory
    memory = get_agent_memory(agent_name)

    if not memory.enabled:
        raise web.HTTPServiceUnavailable(reason="Memory not available for this agent")

    # Query or get recent
    if query:
        memories = memory.recall(query, n_results=limit)
    else:
        memories = memory.get_recent(n_results=limit)

    return web.json_response({
        'memories': memories,
        'count': len(memories)
    })


@routes.delete('/agents/{agent_name}/memory')
async def clear_agent_memory_endpoint(request: web.Request) -> web.Response:
    """
    Clear an agent's memory.

    Request headers:
        Authorization: Bearer <token>

    Response:
        {"success": true}
    """
    # Authenticate
    token = extract_bearer_token(request.headers.get('Authorization', ''))
    if not token:
        raise web.HTTPUnauthorized()

    if not registry.get_route(token):
        raise web.HTTPUnauthorized()

    # Check if memory is enabled
    if not agent_executor.memory_enabled:
        raise web.HTTPForbidden(reason="Vector memory is disabled")

    agent_name = request.match_info['agent_name']

    # Clear memory
    memory = get_agent_memory(agent_name)

    if not memory.enabled:
        raise web.HTTPServiceUnavailable(reason="Memory not available for this agent")

    success = memory.clear()

    return web.json_response({'success': success})


@routes.get('/ws')
async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    """
    WebSocket endpoint for bidirectional streaming.

    Query params:
        token: Authorization token

    WebSocket message format (client -> server):
        {
            "type": "message",
            "data": {
                "model": "haiku",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": true
            }
        }

    WebSocket message format (server -> client):
        {
            "type": "chunk" | "error" | "done",
            "data": {...}
        }
    """
    # Get token from query params
    token = request.query.get('token')

    if not token:
        raise web.HTTPUnauthorized(reason="Missing token parameter")

    config = registry.get_route(token)
    if not config:
        raise web.HTTPUnauthorized(reason="Invalid token")

    # Establish WebSocket
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    logger.info(f"WebSocket connection established for token: {token[:8]}...")

    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    request_data = json.loads(msg.data)

                    if request_data.get('type') == 'message':
                        data = request_data.get('data', {})
                        # Get adapter from pool (cached and reused)
                        adapter_pool = get_adapter_pool()
                        adapter = adapter_pool.get_adapter(token, config)

                        # Stream response
                        if data.get('stream', True):
                            async for chunk in adapter.stream_message(data):
                                await ws.send_json({
                                    'type': 'chunk',
                                    'data': chunk
                                })

                            await ws.send_json({'type': 'done'})
                        else:
                            result = await adapter.send_message(data)
                            await ws.send_json({
                                'type': 'message',
                                'data': result
                            })

                except json.JSONDecodeError:
                    await ws.send_json({
                        'type': 'error',
                        'data': {'message': 'Invalid JSON'}
                    })
                except Exception as e:
                    logger.error(f"WebSocket error: {e}", exc_info=True)
                    await ws.send_json({
                        'type': 'error',
                        'data': {'message': str(e)}
                    })

            elif msg.type == WSMsgType.ERROR:
                logger.error(f'WebSocket error: {ws.exception()}')

    finally:
        logger.info(f"WebSocket connection closed for token: {token[:8]}...")

    return ws


async def init_app() -> web.Application:
    """Initialize the application with middleware and routes."""
    app = web.Application(
        middlewares=[
            error_handling_middleware,
            logging_middleware,
            cors_middleware,
        ]
    )

    app.add_routes(routes)

    # Add OAuth routes
    app.add_routes(oauth_routes)
    logger.info("OAuth routes registered")

    # Initialize session store
    await session_store.initialize()

    logger.info("Proxy server initialized")
    return app


def main():
    """Main entry point."""
    port = int(os.getenv('PROXY_PORT', os.getenv('PORT', 3000)))
    host = os.getenv('HOST', '0.0.0.0')

    # Print startup banner
    print_startup_banner()

    logger.info(f"Starting proxy server on {host}:{port}")

    web.run_app(
        init_app(),
        host=host,
        port=port,
        access_log=logger
    )


if __name__ == '__main__':
    main()
