#!/usr/bin/env python3
"""
Unified Multi-Provider Wrapper - Foundation Layer

Single entry point that routes to provider-specific wrappers (Anthropic, OpenAI, Gemini).
Provides a universal interface for any language to interact with multiple AI providers via process I/O.

Commands (stdin):
- create_client: Initialize client with provider selection and optional tools
- query: Send message to selected provider
- tool_result: Send tool execution results back
- disconnect: Clean shutdown

Responses (stdout):
- response: Command acknowledgment
- message: Streaming message chunks from provider
- tool_invocation: Provider requesting tool execution
- error: Error information

Provider Selection:
- Specify provider via params: {"provider": "anthropic"} | "openai" | "gemini"
- Default: anthropic

Architecture:
- Anthropic: claude-agent-sdk → Anthropic API (direct)
- OpenAI: claude-agent-sdk → Local Proxy → OpenAI API (proxy translation)
- Gemini: claude-agent-sdk → Local Proxy → Gemini API (proxy translation)

The proxy pattern allows using claude-agent-sdk for all providers by:
1. Registering a route with the local proxy (http://localhost:3000)
2. Setting ANTHROPIC_BASE_URL to point to the proxy
3. The proxy translates Anthropic format ↔ OpenAI/Gemini formats
4. OAuth tokens are passed during route registration
"""

import sys
import os
import json
import asyncio
import aiohttp
import socket
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Import ClaudeWrapper (required for all providers via proxy pattern)
# Note: OpenAIWrapper and GeminiWrapper are NOT imported because they're not needed
# When using proxy pattern, all providers use ClaudeWrapper which talks to the proxy
try:
    from claude_sdk_wrapper import ClaudeSDKWrapper as ClaudeWrapper
except ImportError as e:
    print(json.dumps({
        "type": "error",
        "code": "IMPORT_ERROR",
        "message": f"Failed to import claude_sdk_wrapper: {e}"
    }), flush=True)
    sys.exit(1)


class UnifiedWrapper:
    """Wrapper providing unified JSON stdin/stdout interface for multiple AI providers."""

    def __init__(self):
        self.provider_name: Optional[str] = None
        self.wrapper: Optional[Any] = None  # Will be ClaudeWrapper, OpenAIWrapper, or GeminiWrapper
        self.proxy_token: Optional[str] = None  # Token for proxy route registration
        self.proxy_url: str = os.getenv("PROXY_URL", "http://localhost:3000")

    def write_output(self, data: Dict[str, Any]):
        """Write JSON output to stdout."""
        print(json.dumps(data), flush=True)

    async def register_with_proxy(self, provider: str, model: Optional[str] = None, oauth_token: Optional[str] = None, use_cli_auth: bool = False) -> str:
        """
        Register a route with the proxy and return the proxy token.

        Args:
            provider: Provider name (openai, gemini, anthropic)
            model: Model ID being requested (e.g., "gpt-5", "gemini-2.5-pro")
            oauth_token: OAuth access token for the provider
            use_cli_auth: If True, use CLI auth (gcloud, codex) instead of passed token

        Returns:
            Proxy token for subsequent requests
        """
        # Default model maps for each provider (matches route_registry.py)
        model_maps = {
            'anthropic': {
                'haiku': 'claude-3-5-haiku-20241022',
                'sonnet': 'claude-sonnet-4-5-20250929',
                'opus': 'claude-opus-4-1-20250805'
            },
            'openai': {
                'small': 'gpt-4o-mini',
                'medium': 'gpt-4o',
                'large': 'gpt-5'
            },
            'gemini': {
                'small': 'gemini-2.0-flash',
                'medium': 'gemini-2.5-flash',
                'large': 'gemini-2.5-pro'
            }
        }

        model_map = model_maps.get(provider, {})

        # Use CLI auth mode - proxy will extract credentials from gcloud/codex
        if use_cli_auth:
            metadata = {
                "app_name": "ClaudeTheArtist",
                "bundle_id": "com.aigateway.claudetheartist",
                "device_name": socket.gethostname(),
                "source": "unified_wrapper"
            }
            if model:
                metadata["requested_model"] = model

            registration_data = {
                "provider": provider,
                "api_key": "cli",  # Placeholder for CLI mode
                "auth_method": "cli",
                "model_map": model_map,
                "max_tokens": 4096,
                "metadata": metadata
            }
        # OAuth mode - use provided token
        elif oauth_token:
            metadata = {
                "app_name": "ClaudeTheArtist",
                "bundle_id": "com.aigateway.claudetheartist",
                "device_name": socket.gethostname(),
                "source": "unified_wrapper"
            }
            if model:
                metadata["requested_model"] = model

            registration_data = {
                "provider": provider,
                "api_key": oauth_token,
                "auth_method": "oauth",
                "oauth_token": oauth_token,
                "model_map": model_map,
                "max_tokens": 4096,
                "metadata": metadata
            }
        # API key mode
        else:
            metadata = {
                "app_name": "ClaudeTheArtist",
                "bundle_id": "com.aigateway.claudetheartist",
                "device_name": socket.gethostname(),
                "source": "unified_wrapper"
            }
            if model:
                metadata["requested_model"] = model

            registration_data = {
                "provider": provider,
                "api_key": "placeholder",
                "auth_method": "api_key",
                "model_map": model_map,
                "max_tokens": 4096,
                "metadata": metadata
            }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{self.proxy_url}/register_route",
                json=registration_data
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise Exception(f"Failed to register route with proxy: {response.status} - {error_text}")

                result = await response.json()
                return result.get("token")

    async def handle_create_client(self, params: Dict[str, Any] = None):
        """Create the client for the selected provider."""
        if params is None:
            params = {}

        try:
            # Unregister previous connection if switching providers
            if self.proxy_token:
                await self.unregister_from_proxy()

            # Get provider from params (default: anthropic)
            provider = params.get("provider", "anthropic").lower()

            # Validate provider
            valid_providers = ["anthropic", "openai", "gemini", "google"]
            if provider not in valid_providers:
                raise ValueError(f"Invalid provider: {provider}. Must be one of: anthropic, openai, gemini")

            # Normalize google → gemini
            if provider == "google":
                provider = "gemini"

            self.provider_name = provider

            # Get OAuth token if provided
            oauth_token = params.get("access_token")

            # Remove provider from params before passing to wrapper
            wrapper_params = {k: v for k, v in params.items() if k != "provider"}

            # For OpenAI and Gemini: Use proxy pattern with claude-agent-sdk
            # Register with proxy and configure claude-agent-sdk to talk to proxy
            if provider in ["openai", "gemini"]:
                # Check if explicitly requested CLI auth, or if no OAuth token provided
                use_cli_auth = params.get("use_cli_auth", False) or not oauth_token

                # Get the requested model
                model = params.get("model")

                # Register route with proxy
                self.proxy_token = await self.register_with_proxy(provider, model, oauth_token, use_cli_auth=use_cli_auth)

                # Set environment variables to redirect claude-agent-sdk to proxy
                # Note: Don't include /v1/messages - the SDK will append it
                os.environ["ANTHROPIC_BASE_URL"] = self.proxy_url
                os.environ["ANTHROPIC_API_KEY"] = self.proxy_token

                # Use ClaudeWrapper (which uses claude-agent-sdk)
                # It will talk to the proxy instead of Anthropic
                self.wrapper = ClaudeWrapper()

            # For Anthropic: Use ClaudeWrapper directly (no proxy for API calls)
            # But still register with proxy for connection tracking
            else:
                # Register with proxy for connection tracking only
                use_cli_auth = params.get("use_cli_auth", False) or not oauth_token
                model = params.get("model")
                self.proxy_token = await self.register_with_proxy(provider, model, oauth_token, use_cli_auth=use_cli_auth)

                # Clear proxy env vars if they were set (Anthropic doesn't need proxy)
                if "ANTHROPIC_BASE_URL" in os.environ:
                    del os.environ["ANTHROPIC_BASE_URL"]

                self.wrapper = ClaudeWrapper()

            # Call the wrapper's create_client
            await self.wrapper.handle_create_client(wrapper_params)

            # Note: We don't write our own response here, the wrapper already did

        except Exception as e:
            self.write_output({"type": "error", "command": "create_client", "error": str(e)})

    async def handle_query(self, params: Dict[str, Any] = None):
        """Send a query to the selected provider."""
        if not self.wrapper:
            self.write_output({"type": "error", "command": "query", "error": "Client not created. Call create_client first."})
            return

        # Forward to wrapper
        await self.wrapper.handle_query(params)

    async def handle_tool_result(self, params: Dict[str, Any] = None):
        """Receive a tool result and continue conversation."""
        if not self.wrapper:
            self.write_output({"type": "error", "command": "tool_result", "error": "Client not created"})
            return

        # Forward to wrapper
        await self.wrapper.handle_tool_result(params)

    async def unregister_from_proxy(self):
        """Unregister route from proxy to clean up connection tracking."""
        if not self.proxy_token:
            return

        try:
            async with aiohttp.ClientSession() as session:
                async with session.delete(
                    f"{self.proxy_url}/register_route",
                    headers={"Authorization": f"Bearer {self.proxy_token}"}
                ) as response:
                    if response.status == 200:
                        logger.debug(f"Unregistered route from proxy: {self.proxy_token[:8]}...")
                    else:
                        error_text = await response.text()
                        logger.warning(f"Failed to unregister route: {response.status} - {error_text}")
        except Exception as e:
            logger.warning(f"Error unregistering from proxy: {e}")
        finally:
            self.proxy_token = None

    async def handle_disconnect(self):
        """Disconnect the client."""
        # Unregister from proxy first (for connection tracking cleanup)
        await self.unregister_from_proxy()

        # Then disconnect the wrapper
        if self.wrapper:
            await self.wrapper.handle_disconnect()
            self.wrapper = None
            self.provider_name = None
        else:
            self.write_output({"type": "response", "command": "disconnect", "success": True})

    async def process_command(self, command_data: Dict[str, Any]):
        """Process a single command from stdin."""
        command = command_data.get("command")
        params = command_data.get("params", {})

        if command == "create_client":
            await self.handle_create_client(params)
        elif command == "query":
            await self.handle_query(params)
        elif command == "tool_result":
            await self.handle_tool_result(params)
        elif command == "disconnect":
            await self.handle_disconnect()
        else:
            self.write_output({"type": "error", "error": f"Unknown command: {command}"})

    async def run(self):
        """Main loop: read commands from stdin and process them."""
        loop = asyncio.get_event_loop()

        # Read from stdin in a non-blocking way
        while True:
            try:
                # Read line from stdin
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    # EOF reached
                    break

                line = line.strip()
                if not line:
                    continue

                # Parse JSON command
                try:
                    command_data = json.loads(line)
                    await self.process_command(command_data)
                except json.JSONDecodeError as e:
                    self.write_output({"type": "error", "error": f"Invalid JSON: {str(e)}"})

            except Exception as e:
                self.write_output({"type": "error", "error": str(e)})
                break

        # Clean up on exit
        if self.wrapper:
            await self.handle_disconnect()


async def main():
    wrapper = UnifiedWrapper()
    await wrapper.run()


if __name__ == "__main__":
    asyncio.run(main())
