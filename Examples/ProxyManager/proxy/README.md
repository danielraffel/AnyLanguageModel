# AI Gateway Proxy Server

An unofficial lightweight Python proxy server that provides token-based routing to multiple AI providers (Anthropic Claude, OpenAI GPT-4, Google Gemini) with support for HTTP streaming, WebSocket connections, smart routing, and agent orchestration.

Part of the **AI Gateway Framework**.

> **Note**: This is an unofficial proxy server created by the community. It is not developed, maintained, or endorsed by Anthropic.

## Features

### Core Features
- **Token-Based Routing**: Register routes with provider credentials, get a token for access
- **Multi-Provider Support**: Anthropic Claude, OpenAI GPT-4, Google Gemini with unified interface
- **Smart Routing**: Auto-route to best provider based on task type, cost, and availability
- **OAuth Authentication**: Support for OAuth in addition to API keys (Anthropic, OpenAI ChatGPT, Google)
- **Tool/Function Calling**: Unified Anthropic-style tools with bidirectional conversion for all providers
- **Streaming Support**: Server-Sent Events (SSE) for real-time responses
- **WebSocket Support**: Bidirectional streaming communication
- **Model Mapping**: Use short names (haiku, sonnet, opus, gpt4, gemini) or full model IDs
- **Session Persistence**: SQLite-backed cross-device session management with provider/model tracking
- **Service Discovery**: Auto-detect via Tailscale for zero-config networking
- **Performance Optimizations**: Connection pooling, adapter caching, and session prewarming for low latency

### Agent Orchestration
- **Command Parser**: Invoke agents with `@command` syntax
- **Hooks System**: Pre/post message processing hooks for custom workflows
- **MCP Integration**: Model Context Protocol server support
- **Vector Memory**: ChromaDB-backed agent memory with semantic search
- **Agent Library**: Pre-configured agents for code review, research, writing

### Developer Experience
- **CORS Enabled**: Ready for web applications
- **Secret Masking**: Automatic secret masking in logs
- **Type Safe**: Built with dataclasses and type hints
- **Feature Flags**: Enable/disable providers and agent features via environment variables

## Quick Start

### 1. Install Dependencies

```bash
uv sync
```

### 2. Set Environment Variables

```bash
# Enable desired providers (see .env.example for all options)
export ANTHROPIC_API_KEY="sk-ant-..."
# Optional providers (disabled by default):
# export OPENAI_API_KEY="sk-..."
# export GOOGLE_API_KEY="..."
# export ENABLE_OPENAI=true
# export ENABLE_GEMINI=true
```

### 3. Start the Server

```bash
uv run python src/proxy_server.py
```

Server runs on `http://localhost:3000` by default.

### 4. Register a Route

**With API Key:**
```bash
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "anthropic",
    "api_key": "sk-ant-..."
  }'
```

**With OAuth:**
```bash
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "openai",
    "auth_method": "oauth",
    "oauth_token": "your-oauth-token"
  }'
```

Returns:
```json
{
  "token": "uuid-token",
  "provider": "anthropic",
  "models": ["haiku", "sonnet", "opus"]
}
```

### 5. Send a Message

**Simple Message:**
```bash
curl -X POST http://localhost:3000/v1/messages \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "sonnet",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ],
    "stream": true
  }'
```

**With Tools:**
```bash
curl -X POST http://localhost:3000/v1/messages \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "sonnet",
    "messages": [
      {"role": "user", "content": "What is the weather in San Francisco?"}
    ],
    "tools": [
      {
        "name": "get_weather",
        "description": "Get current weather for a location",
        "input_schema": {
          "type": "object",
          "properties": {
            "location": {"type": "string", "description": "City name"}
          },
          "required": ["location"]
        }
      }
    ]
  }'
```

## API Endpoints

### Health Check

```
GET /
```

Returns server status and route count.

### Register Route

```
POST /register_route
```

Register a new route with provider credentials.

**Request:**
```json
{
  "provider": "anthropic" | "openai" | "google",
  "api_key": "sk-...",
  "auth_method": "api_key" | "oauth" | "cli_session",
  "oauth_token": "optional-oauth-token",
  "model_map": {"short": "full-model-name"},
  "max_tokens": 4096,
  "metadata": {"key": "value"}
}
```

**Authentication Methods:**

| Provider | API Key | OAuth | CLI Session |
|----------|---------|-------|-------------|
| Anthropic | ✅ | ✅ | ✅ |
| OpenAI | ✅ | ✅ (ChatGPT backend) | ❌ |
| Gemini | ✅ | ✅ (Google account) | ❌ |

- **API Key**: Standard provider API key (default method)
- **OAuth**:
  - **Anthropic**: OAuth via Claude.ai
  - **OpenAI**: OAuth via ChatGPT backend (requires ChatGPT Plus/Pro/Team/Enterprise)
  - **Gemini**: OAuth via Google account (free tier available)
    - ✨ **Auto-refresh**: Expired tokens automatically refresh using `refresh_token` from `~/.gemini/oauth_creds.json`
- **CLI Session**: Use active Claude CLI session (Anthropic only)

**Response:**
```json
{
  "token": "uuid-token",
  "provider": "anthropic",
  "models": ["haiku", "sonnet", "opus"]
}
```

### Unregister Route

```
DELETE /register_route
Authorization: Bearer <token>
```

Remove a registered route.

### List Routes

```
GET /routes
```

List all registered routes (metadata only, no secrets).

### Create Message

```
POST /v1/messages
Authorization: Bearer <token>
```

Send a message with optional streaming.

**Request:**
```json
{
  "model": "haiku" | "sonnet" | "opus" | "full-model-name",
  "messages": [
    {"role": "user", "content": "Hello"}
  ],
  "max_tokens": 1024,
  "stream": true | false,
  "system": "optional system prompt",
  "temperature": 0.7,
  "tools": [
    {
      "name": "tool_name",
      "description": "Tool description",
      "input_schema": {
        "type": "object",
        "properties": {...},
        "required": [...]
      }
    }
  ]
}
```

**Response (non-streaming):**
Standard Anthropic message format
```json
{
  "id": "msg_123",
  "type": "message",
  "role": "assistant",
  "content": [
    {"type": "text", "text": "Hello!"}
  ],
  "stop_reason": "end_turn"
}
```

**Response with tool_use:**
```json
{
  "id": "msg_123",
  "type": "message",
  "role": "assistant",
  "content": [
    {
      "type": "tool_use",
      "id": "tool_123",
      "name": "get_weather",
      "input": {"location": "San Francisco"}
    }
  ],
  "stop_reason": "tool_use"
}
```

**Follow-up with tool_result:**
```json
{
  "model": "sonnet",
  "messages": [
    {"role": "user", "content": "What is the weather?"},
    {
      "role": "assistant",
      "content": [
        {
          "type": "tool_use",
          "id": "tool_123",
          "name": "get_weather",
          "input": {"location": "San Francisco"}
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "tool_result",
          "tool_use_id": "tool_123",
          "content": "Sunny, 72°F"
        }
      ]
    }
  ],
  "tools": [...]
}
```

**Response (streaming):**
Server-Sent Events (SSE) stream:
```
data: {"type": "message_start", ...}

data: {"type": "content_block_delta", "delta": {"text": "Hello"}}

data: [DONE]
```

### WebSocket

```
WS /ws?token=<token>
```

Bidirectional streaming endpoint.

**Client Message:**
```json
{
  "type": "message",
  "data": {
    "model": "sonnet",
    "messages": [...],
    "stream": true
  }
}
```

**Server Messages:**
```json
{"type": "chunk", "data": {...}}
{"type": "done"}
{"type": "error", "data": {"message": "..."}}
```

## Model Mapping

### Anthropic (Default)

| Short Name | Full Model ID |
|------------|---------------|
| `haiku` | `claude-3-5-haiku-20241022` |
| `sonnet` | `claude-3-5-sonnet-20241022` |
| `opus` | `claude-3-opus-20240229` |

### OpenAI (Default)

| Short Name | Full Model ID |
|------------|---------------|
| `small` | `gpt-4o-mini` |
| `medium` | `gpt-4o` |
| `large` | `gpt-4-turbo` |

### Gemini (Default)

| Short Name | Full Model ID |
|------------|---------------|
| `small` | `gemini-pro` |
| `medium` | `gemini-2.0-flash` |
| `large` | `gemini-2.5-pro` |

### Custom Mapping

```json
{
  "provider": "anthropic",
  "api_key": "sk-ant-...",
  "model_map": {
    "fast": "claude-3-5-haiku-20241022",
    "smart": "claude-3-opus-20240229"
  }
}
```

## Tool/Function Calling

All providers support Anthropic-style tool definitions with automatic conversion:

### Tool Definition Format

```json
{
  "name": "get_weather",
  "description": "Get current weather for a location",
  "input_schema": {
    "type": "object",
    "properties": {
      "location": {
        "type": "string",
        "description": "City name"
      },
      "units": {
        "type": "string",
        "enum": ["celsius", "fahrenheit"],
        "description": "Temperature units"
      }
    },
    "required": ["location"]
  }
}
```

### Provider Conversions

- **Anthropic**: Native format (no conversion)
- **OpenAI**: Converts to `functions` format, back-converts tool_use/tool_result
- **Gemini**: Converts to `function_declarations`, back-converts function calls

### Tool Usage Flow

1. **Send request with tools**: Include tools array in request
2. **Receive tool_use**: Assistant responds with tool_use content block
3. **Execute tool**: Run the tool with provided input
4. **Send tool_result**: Include result in next message
5. **Get final response**: Assistant uses result to complete answer

All tool conversions are handled automatically by the proxy.

## Examples

See the `examples/` directory for complete examples:

- **[python-client](examples/python-client/)** - Python client using requests library
- **[curl-examples](examples/curl-examples/)** - Shell script with cURL commands
- **[simple-web](examples/simple-web/)** - Single-page web application

Each example includes a README with setup and usage instructions.

## Testing OAuth & Tool Calling

The `tests/oauth/` directory contains comprehensive tests for OAuth integration with tool calling support.

**Quick Test:**

```bash
# Start proxy
uv run python -m src.proxy_server > /tmp/proxy-test.log 2>&1 &

# Setup Codex (GPT-5) with OAuth
./tests/oauth/claude-proxy-switch.sh setup-codex

# Test tool calling
source ~/.claude-proxy/codex.env
claude "List files in the current directory"

# Verify OAuth flow
grep "eyJhbGciOi" /tmp/proxy-test.log  # OAuth JWT detected
grep "ChatGPT backend" /tmp/proxy-test.log  # Routed correctly
```

**Features Tested:**

- ✅ OAuth JWT extraction from `~/.codex/auth.json`
- ✅ ChatGPT backend routing for GPT-5
- ✅ Tool calling with bash commands
- ✅ Streaming response handling
- ✅ Backend switching (Codex ↔ Anthropic)

**Documentation:**

- **[OAuth Test Guide](tests/oauth/README.md)** - Complete testing instructions
- **[Implementation Notes](docs/learnings.md)** - Technical details and discoveries
- **[User Guide](tests/oauth/CLAUDE-PROXY-GUIDE.md)** - End-user documentation

**What This Tests:**

The OAuth test suite validates the complete integration of OpenAI Codex (GPT-5) with Claude Code CLI through the proxy:

1. **OAuth Authentication:** Verifies JWT token extraction from Codex CLI credentials
2. **Backend Routing:** Confirms requests route to ChatGPT backend (not standard OpenAI API)
3. **Tool Calling:** Tests function calling with bash commands and file operations
4. **Response Streaming:** Validates SSE streaming from ChatGPT backend
5. **Format Conversion:** Ensures ChatGPT realtime events convert to Anthropic format

See [tests/oauth/README.md](tests/oauth/README.md) for detailed test scenarios and troubleshooting.

## Architecture

```
proxy/
  src/
    proxy_server.py       # Main aiohttp server
    route_registry.py     # Token → config mapping
    provider_adapters.py  # Anthropic/OpenAI/Gemini adapters
    adapter_pool.py       # Adapter caching & prewarming
    connection_tracker.py # Active connection monitoring
    session_store.py      # SQLite session persistence
    middleware.py         # CORS, auth, logging
    utils.py             # Secret masking, helpers

  tests/
    test_endpoints.py    # Endpoint tests
    test_routing.py      # Registry tests
    test_utils.py        # Utility tests
    conftest.py          # Pytest config
    oauth/               # OAuth integration tests
      README.md          # Test guide
      claude-proxy-switch.sh  # Backend switcher
      oauth-verification.md   # Verification docs

  docs/
    learnings.md         # Implementation notes & discoveries

  examples/
    python-client/       # Python example
    curl-examples/       # cURL example
    simple-web/          # Web UI example
```

## Development

### Run Tests

```bash
uv run pytest
```

With coverage:

```bash
uv run pytest --cov=src --cov-report=html
```

### Run Linting

```bash
uv run ruff check src/
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `3000` | Server port |
| `HOST` | `0.0.0.0` | Server host |
| `LOG_LEVEL` | `INFO` | Logging level |
| `ANTHROPIC_API_KEY` | - | Anthropic API key |
| `OPENAI_API_KEY` | - | OpenAI API key |

## Docker

Build:

```bash
docker build -t ai-gateway-proxy .
```

Run:

```bash
docker run -p 3000:3000 \
  -e ANTHROPIC_API_KEY="sk-ant-..." \
  ai-gateway-proxy
```

## Security

- **Secret Masking**: API keys and tokens are automatically masked in logs
- **Token-based Auth**: Each route requires a unique token
- **No Persistence**: Routes exist only in memory (restart to clear)
- **CORS Enabled**: Configure for production use

### Production Recommendations

1. Use environment variables for API keys
2. Implement rate limiting
3. Add authentication for route registration
4. Use HTTPS/TLS
5. Restrict CORS origins
6. Monitor and log access

## Provider Adapters

The proxy translates between different provider APIs:

### Anthropic Adapter

- Direct passthrough (native format)
- SSE streaming support
- Model mapping
- Native tool support

### OpenAI Adapter

- Translates OpenAI format to Anthropic format
- Converts chat completions to messages
- Maps finish_reason to stop_reason
- Bidirectional tool conversion (function calling ↔ tools)
- Streams with SSE
- OAuth support via ChatGPT backend

### Gemini Adapter

- Translates Gemini format to Anthropic format
- Converts generateContent to messages
- Bidirectional tool conversion (function declarations ↔ tools)
- OAuth support via Google account
- Streams with SSE

## Troubleshooting

### Server won't start

Check port availability:
```bash
lsof -i :3000
```

### CORS errors

The server includes CORS middleware. Verify:
- Request has proper `Origin` header
- Response includes CORS headers

### Streaming not working

Ensure:
- `stream: true` in request
- Client handles SSE format
- No proxy/CDN buffering responses

### API errors

Check logs for masked API responses:
```bash
LOG_LEVEL=DEBUG uv run python src/proxy_server.py
```

### OAuth token expired (401 errors)

**Gemini**: Tokens automatically refresh using `refresh_token` when expired. If you see 401 errors:
- Ensure `~/.gemini/oauth_creds.json` contains a valid `refresh_token`
- Re-authenticate if refresh fails: `gemini` (CLI will prompt for login)

**OpenAI/Codex**: JWT tokens expire and cannot auto-refresh. Re-authenticate:
```bash
codex auth login
```

**Anthropic**: API keys don't expire (valid until manually revoked)

## License

Part of the AI Gateway Framework.

## Contributing

1. Write tests for new features
2. Ensure tests pass: `uv run pytest`
3. Follow existing code style
4. Update documentation

## Support

For issues and questions:
- Check examples in `examples/`
- Review test files for usage patterns
- Check server logs with DEBUG level
