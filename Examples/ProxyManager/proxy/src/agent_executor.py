"""
Agent Executor - Orchestrates agent workflows.

Coordinates command parsing, hooks, MCP, memory, and provider calls.
"""

import os
import uuid
import logging
from typing import Dict, Any, Optional
from datetime import datetime, timezone

from src.commands import CommandParser, CommandCall, get_registry as get_agent_registry
from src.hooks import HookContext, get_executor as get_hook_executor
from src.mcp_client import get_registry as get_mcp_registry
from src.agent_memory import get_agent_memory
from src.provider_adapters import get_adapter
from src.route_registry import RouteConfig

logger = logging.getLogger(__name__)


class AgentExecutionResult:
    """Result of agent execution."""

    def __init__(
        self,
        success: bool,
        response: str,
        agent_name: Optional[str] = None,
        command: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None
    ):
        self.success = success
        self.response = response
        self.agent_name = agent_name
        self.command = command
        self.metadata = metadata or {}
        self.error = error
        self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'success': self.success,
            'response': self.response,
            'agent_name': self.agent_name,
            'command': self.command,
            'metadata': self.metadata,
            'error': self.error,
            'timestamp': self.timestamp
        }


class AgentExecutor:
    """Orchestrates agent workflow execution."""

    def __init__(self):
        """Initialize agent executor."""
        self.agent_registry = get_agent_registry()
        self.hook_executor = get_hook_executor()
        self.mcp_registry = get_mcp_registry()

        # Check feature flags
        self.agents_enabled = os.getenv('ENABLE_AGENTS', 'false').lower() == 'true'
        self.commands_enabled = os.getenv('ENABLE_COMMANDS', 'false').lower() == 'true'
        self.hooks_enabled = os.getenv('ENABLE_HOOKS', 'false').lower() == 'true'
        self.mcp_enabled = os.getenv('ENABLE_MCP', 'false').lower() == 'true'
        self.memory_enabled = os.getenv('ENABLE_VECTOR_MEMORY', 'false').lower() == 'true'

        logger.info(
            f"Agent executor initialized - "
            f"agents={self.agents_enabled}, "
            f"commands={self.commands_enabled}, "
            f"hooks={self.hooks_enabled}, "
            f"mcp={self.mcp_enabled}, "
            f"memory={self.memory_enabled}"
        )

    async def execute(
        self,
        message: str,
        route_config: RouteConfig,
        session_id: Optional[str] = None
    ) -> AgentExecutionResult:
        """
        Execute an agent command.

        Workflow:
        1. Parse command
        2. Load agent definition
        3. Run pre-message hook
        4. Fetch MCP context
        5. Recall relevant memories
        6. Build enhanced prompt
        7. Call provider adapter
        8. Store in memory
        9. Run post-message hook
        10. Return result

        Args:
            message: User message (potentially with @command)
            route_config: Route configuration for API calls
            session_id: Optional session ID

        Returns:
            AgentExecutionResult
        """
        # Check if agents are enabled
        if not self.agents_enabled:
            return AgentExecutionResult(
                success=False,
                response="",
                error="Agent features are disabled. Set ENABLE_AGENTS=true to enable."
            )

        # Parse command
        command_call = None
        if self.commands_enabled:
            command_call = CommandParser.parse(message)

        if not command_call:
            return AgentExecutionResult(
                success=False,
                response="",
                error="Invalid command format. Use @command arg1=value1 syntax."
            )

        logger.info(f"Executing agent command: @{command_call.command}")

        try:
            # Load agent definition
            agent = self.agent_registry.get_agent(command_call.command)
            if not agent:
                return AgentExecutionResult(
                    success=False,
                    response="",
                    command=command_call.command,
                    error=f"Agent not found: {command_call.command}"
                )

            # Initialize context
            context = HookContext(
                agent_name=agent.name,
                command=command_call.command,
                args=command_call.args,
                message=message,
                session_id=session_id,
                metadata={
                    'execution_id': str(uuid.uuid4()),
                    'started_at': datetime.now(timezone.utc).isoformat()
                }
            )

            # Step 1: Run pre-message hook
            if self.hooks_enabled and agent.hooks.get('pre_message'):
                logger.debug(f"Running pre-message hook: {agent.hooks['pre_message']}")
                try:
                    context = await self.hook_executor.execute_pre_message(
                        agent.name,
                        command_call.command,
                        command_call.args,
                        message,
                        agent.hooks['pre_message'],
                        session_id
                    )
                except Exception as e:
                    logger.error(f"Pre-message hook failed: {e}", exc_info=True)
                    context.metadata['pre_hook_error'] = str(e)

            # Step 2: Fetch MCP context
            mcp_context = {}
            if self.mcp_enabled and agent.mcp_servers:
                logger.debug(f"Fetching MCP context from {len(agent.mcp_servers)} servers")
                mcp_context = await self._fetch_mcp_context(agent.mcp_servers, context.message)
                context.metadata['mcp_context_fetched'] = len(mcp_context) > 0

            # Step 3: Recall relevant memories
            memories = []
            if self.memory_enabled and agent.memory_enabled:
                logger.debug("Recalling relevant memories")
                memory = get_agent_memory(agent.name)
                memories = memory.recall(context.message, n_results=5)
                context.metadata['memories_recalled'] = len(memories)

            # Step 4: Build enhanced prompt
            enhanced_messages = self._build_messages(agent, context, mcp_context, memories)

            # Step 5: Call provider adapter
            logger.debug(f"Calling provider: {agent.provider} with model: {agent.model}")
            adapter = get_adapter(agent.provider, route_config)

            request_data = {
                'model': agent.model,
                'messages': enhanced_messages,
                'max_tokens': agent.max_tokens,
                'temperature': agent.temperature,
                'stream': False
            }

            if agent.system_prompt:
                request_data['system'] = agent.system_prompt

            response = await adapter.send_message(request_data)

            # Extract response text
            response_text = self._extract_response_text(response)

            # Step 6: Store in memory
            if self.memory_enabled and agent.memory_enabled:
                logger.debug("Storing interaction in memory")
                memory = get_agent_memory(agent.name)
                interaction_id = context.metadata['execution_id']
                memory.remember(
                    interaction_id,
                    context.message,
                    response_text,
                    metadata={
                        'command': command_call.command,
                        'args': command_call.args,
                        'session_id': session_id
                    }
                )

            # Step 7: Run post-message hook
            if self.hooks_enabled and agent.hooks.get('post_message'):
                logger.debug(f"Running post-message hook: {agent.hooks['post_message']}")
                try:
                    context = await self.hook_executor.execute_post_message(
                        context,
                        response_text,
                        agent.hooks['post_message']
                    )
                except Exception as e:
                    logger.error(f"Post-message hook failed: {e}", exc_info=True)
                    context.metadata['post_hook_error'] = str(e)

            # Build result
            context.metadata['completed_at'] = datetime.now(timezone.utc).isoformat()

            return AgentExecutionResult(
                success=True,
                response=response_text,
                agent_name=agent.name,
                command=command_call.command,
                metadata=context.metadata
            )

        except Exception as e:
            logger.error(f"Agent execution failed: {e}", exc_info=True)
            return AgentExecutionResult(
                success=False,
                response="",
                agent_name=command_call.command if command_call else None,
                command=command_call.command if command_call else None,
                error=str(e)
            )

    async def _fetch_mcp_context(
        self,
        server_names: list[str],
        query: str
    ) -> Dict[str, Any]:
        """
        Fetch context from MCP servers.

        Args:
            server_names: List of MCP server names
            query: Query string

        Returns:
            Combined context from all servers
        """
        combined_context = {}

        for server_name in server_names:
            try:
                client = self.mcp_registry.get_client(server_name)
                if not client:
                    logger.warning(f"MCP server not found: {server_name}")
                    continue

                async with client:
                    context = await client.get_context(query)
                    combined_context[server_name] = context
                    logger.debug(f"Fetched context from {server_name}")

            except Exception as e:
                logger.error(f"Failed to fetch MCP context from {server_name}: {e}")
                combined_context[server_name] = {'error': str(e)}

        return combined_context

    def _build_messages(
        self,
        agent,
        context: HookContext,
        mcp_context: Dict[str, Any],
        memories: list[Dict[str, Any]]
    ) -> list[Dict[str, str]]:
        """
        Build message array for provider call.

        Args:
            agent: Agent definition
            context: Hook context
            mcp_context: MCP server context
            memories: Recalled memories

        Returns:
            List of messages
        """
        messages = []

        # Add context as system-like user message if available
        if mcp_context or memories:
            context_parts = []

            if memories:
                context_parts.append("### Relevant Past Interactions:")
                for i, memory in enumerate(memories[:3], 1):
                    context_parts.append(f"\n{i}. {memory['text'][:200]}...")

            if mcp_context:
                context_parts.append("\n### External Context:")
                for server, data in mcp_context.items():
                    if 'error' not in data:
                        context_parts.append(f"\n{server}: {str(data)[:200]}...")

            if context_parts:
                messages.append({
                    'role': 'user',
                    'content': '\n'.join(context_parts)
                })

        # Add the actual user message
        messages.append({
            'role': 'user',
            'content': context.message
        })

        return messages

    def _extract_response_text(self, response: Dict[str, Any]) -> str:
        """
        Extract text from provider response.

        Args:
            response: Provider response

        Returns:
            Response text
        """
        if 'content' in response:
            text_parts = []
            for block in response['content']:
                if block.get('type') == 'text':
                    text_parts.append(block.get('text', ''))
            return '\n'.join(text_parts)

        return response.get('text', '')

    def is_command(self, message: str) -> bool:
        """
        Check if message is an agent command.

        Args:
            message: User message

        Returns:
            True if message is a command
        """
        if not self.agents_enabled or not self.commands_enabled:
            return False

        return CommandParser.is_command(message)

    def list_available_agents(self) -> list[Dict[str, Any]]:
        """
        List all available agents.

        Returns:
            List of agent info
        """
        if not self.agents_enabled:
            return []

        return self.agent_registry.list_agents()


# Global executor instance
_executor: Optional[AgentExecutor] = None


def get_executor() -> AgentExecutor:
    """Get global agent executor instance."""
    global _executor
    if _executor is None:
        _executor = AgentExecutor()
    return _executor
