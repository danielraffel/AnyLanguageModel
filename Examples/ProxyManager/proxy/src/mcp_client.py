"""
MCP (Model Context Protocol) Client Integration.

Enables agent workflows to fetch context from external MCP servers.
"""

import os
import yaml
import httpx
import logging
from typing import Dict, List, Optional, Any
from pathlib import Path
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class MCPServer:
    """Configuration for an MCP server."""
    name: str
    url: str
    auth: Optional[str] = None
    timeout: int = 30
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}

        # Expand environment variables in auth token
        if self.auth and self.auth.startswith('${') and self.auth.endswith('}'):
            env_var = self.auth[2:-1]
            self.auth = os.getenv(env_var)


class MCPClient:
    """HTTP client for MCP server communication."""

    def __init__(self, server: MCPServer):
        """
        Initialize MCP client.

        Args:
            server: MCP server configuration
        """
        self.server = server
        self.client = httpx.AsyncClient(
            timeout=server.timeout,
            headers=self._get_headers()
        )

    def _get_headers(self) -> Dict[str, str]:
        """Get HTTP headers including auth."""
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'Claude-Proxy-Agent/0.1.0'
        }

        if self.server.auth:
            headers['Authorization'] = f'Bearer {self.server.auth}'

        return headers

    async def get_context(self, query: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Fetch context from MCP server.

        Args:
            query: Query string to get context for
            context: Optional additional context

        Returns:
            Context data from server

        Raises:
            httpx.HTTPError: If request fails
        """
        try:
            logger.info(f"Fetching context from MCP server: {self.server.name}")

            response = await self.client.post(
                f"{self.server.url}/context",
                json={
                    'query': query,
                    'context': context or {}
                }
            )
            response.raise_for_status()

            data = response.json()
            logger.debug(f"MCP context received: {len(str(data))} bytes")
            return data

        except httpx.HTTPError as e:
            logger.error(f"MCP request failed: {e}")
            raise

    async def list_tools(self) -> List[Dict[str, Any]]:
        """
        List available tools from MCP server.

        Returns:
            List of tool definitions
        """
        try:
            logger.info(f"Fetching tools from MCP server: {self.server.name}")

            response = await self.client.get(f"{self.server.url}/tools")
            response.raise_for_status()

            tools = response.json()
            logger.debug(f"MCP tools received: {len(tools)}")
            return tools

        except httpx.HTTPError as e:
            logger.error(f"MCP tools request failed: {e}")
            raise

    async def call_tool(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """
        Call a tool on the MCP server.

        Args:
            tool_name: Name of tool to call
            args: Tool arguments

        Returns:
            Tool execution result
        """
        try:
            logger.info(f"Calling MCP tool: {tool_name}")

            response = await self.client.post(
                f"{self.server.url}/tools/{tool_name}",
                json={'args': args}
            )
            response.raise_for_status()

            result = response.json()
            logger.debug(f"MCP tool result: {len(str(result))} bytes")
            return result

        except httpx.HTTPError as e:
            logger.error(f"MCP tool call failed: {e}")
            raise

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

    async def __aenter__(self):
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()


class MCPRegistry:
    """Registry of MCP servers loaded from configuration."""

    def __init__(self, config_path: Optional[str] = None):
        """
        Initialize MCP registry.

        Args:
            config_path: Path to MCP config YAML (default: from env)
        """
        self.config_path = Path(config_path or os.getenv('MCP_CONFIG', 'mcp_servers.yaml'))
        self.servers: Dict[str, MCPServer] = {}
        self._loaded = False

    def load_servers(self) -> None:
        """Load MCP server configurations from YAML."""
        if not self.config_path.exists():
            logger.warning(f"MCP config file not found: {self.config_path}")
            return

        try:
            with open(self.config_path, 'r') as f:
                config = yaml.safe_load(f)

            servers_config = config.get('servers', [])
            loaded_count = 0

            for server_config in servers_config:
                server = MCPServer(
                    name=server_config['name'],
                    url=server_config['url'],
                    auth=server_config.get('auth'),
                    timeout=server_config.get('timeout', 30),
                    metadata=server_config.get('metadata', {})
                )

                self.servers[server.name] = server
                loaded_count += 1
                logger.info(f"Loaded MCP server: {server.name} ({server.url})")

            self._loaded = True
            logger.info(f"MCP registry loaded: {loaded_count} servers")

        except Exception as e:
            logger.error(f"Failed to load MCP config: {e}", exc_info=True)

    def get_server(self, name: str) -> Optional[MCPServer]:
        """Get MCP server by name."""
        if not self._loaded:
            self.load_servers()

        return self.servers.get(name)

    def get_client(self, name: str) -> Optional[MCPClient]:
        """
        Get MCP client for a server.

        Args:
            name: Server name

        Returns:
            MCPClient instance or None if server not found
        """
        server = self.get_server(name)
        if not server:
            return None

        return MCPClient(server)

    def list_servers(self) -> List[Dict[str, Any]]:
        """List all configured MCP servers."""
        if not self._loaded:
            self.load_servers()

        return [
            {
                'name': server.name,
                'url': server.url,
                'authenticated': bool(server.auth),
                'timeout': server.timeout,
                'metadata': server.metadata
            }
            for server in self.servers.values()
        ]

    def has_server(self, name: str) -> bool:
        """Check if server exists."""
        if not self._loaded:
            self.load_servers()

        return name in self.servers

    def reload(self) -> None:
        """Reload MCP server configurations."""
        self.servers.clear()
        self._loaded = False
        self.load_servers()


# Global registry instance
_registry: Optional[MCPRegistry] = None


def get_registry() -> MCPRegistry:
    """Get global MCP registry instance."""
    global _registry
    if _registry is None:
        _registry = MCPRegistry()
    return _registry
