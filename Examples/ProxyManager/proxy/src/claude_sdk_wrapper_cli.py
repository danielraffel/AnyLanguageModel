#!/usr/bin/env python3
"""
Claude SDK Wrapper - CLI-Based Implementation

Line-delimited JSON stdin/stdout communication wrapper for claude-agent-sdk.
Uses Claude CLI session for authentication (~/.claude/).

This implementation uses the actual claude-agent-sdk API which works with
the Claude CLI rather than direct API/OAuth authentication.

Requirements:
- Claude CLI must be installed (`npm install -g @anthropic-ai/claude`)
- User must be authenticated (`claude auth login`)
"""

import sys
import json
import asyncio
from dataclasses import dataclass
from typing import Optional, Dict, Any

try:
    from claude_agent_sdk import query, ClaudeSDKClient, ClaudeAgentOptions
except ImportError:
    print(json.dumps({
        "type": "error",
        "code": "SDK_NOT_INSTALLED",
        "message": "claude-agent-sdk not installed. Run: uv pip install claude-agent-sdk"
    }), flush=True)
    sys.exit(1)


@dataclass
class ClientState:
    """Maintains client state"""
    client: Optional[ClaudeSDKClient] = None
    conversation_active: bool = False


class ClaudeSDKWrapperCLI:
    """CLI-based wrapper for Claude SDK stdin/stdout interface"""

    def __init__(self):
        self.state = ClientState()

    async def create_client(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create Claude client using CLI session.

        Args:
            params: {
                "cwd": str (optional) - working directory,
                "model": str (optional) - model to use
            }

        Returns:
            {"type": "response", "status": "client_created", "auth_method": "cli_session"}
        """
        try:
            options = ClaudeAgentOptions(
                cwd=params.get("cwd"),
                model=params.get("model"),
                permission_mode="bypassPermissions"  # Auto-accept for wrapper
            )

            self.state.client = ClaudeSDKClient(options=options)

            return {
                "type": "response",
                "status": "client_created",
                "auth_method": "cli_session"
            }
        except Exception as e:
            return {
                "type": "error",
                "code": "AUTH_FAILED",
                "message": f"Failed to create client: {str(e)}"
            }

    async def query_simple(self, params: Dict[str, Any]) -> None:
        """
        Send simple query using query() function (stateless).

        Args:
            params: {
                "message": str,
                "cwd": str (optional),
                "model": str (optional),
                "stream": bool (default: True)
            }

        Yields (via stdout):
            - {"type": "message", "content": str} for streaming
            - {"type": "response", "content": str} for final
        """
        message = params.get("message")
        if not message:
            self._write_output({
                "type": "error",
                "code": "MISSING_MESSAGE",
                "message": "Message parameter required"
            })
            return

        try:
            options = ClaudeAgentOptions(
                cwd=params.get("cwd"),
                model=params.get("model"),
                permission_mode="bypassPermissions"
            )

            full_content = []

            async for event in query(prompt=message, options=options):
                # Extract content from different message types
                content = self._extract_content(event)
                if content:
                    full_content.append(content)
                    self._write_output({
                        "type": "message",
                        "content": content
                    })

            # Send final response
            self._write_output({
                "type": "response",
                "content": "".join(full_content)
            })

        except Exception as e:
            self._write_output({
                "type": "error",
                "code": "QUERY_FAILED",
                "message": str(e)
            })

    def _extract_content(self, event: Any) -> str:
        """Extract text content from SDK event"""
        try:
            if hasattr(event, 'message') and hasattr(event.message, 'content'):
                content_blocks = event.message.content
                if isinstance(content_blocks, list):
                    texts = []
                    for block in content_blocks:
                        if hasattr(block, 'text'):
                            texts.append(block.text)
                    return "".join(texts)
                elif hasattr(content_blocks, 'text'):
                    return content_blocks.text
            return ""
        except:
            return ""

    async def disconnect(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Clean shutdown"""
        self.state.client = None
        self.state.conversation_active = False

        return {
            "type": "response",
            "status": "disconnected"
        }

    def _write_output(self, data: Dict[str, Any]) -> None:
        """Write JSON line to stdout"""
        print(json.dumps(data), flush=True)

    async def process_command(self, command: Dict[str, Any]) -> None:
        """Process a single command from stdin"""
        cmd_type = command.get("command")
        params = command.get("params", {})

        if cmd_type == "create_client":
            result = await self.create_client(params)
            self._write_output(result)
        elif cmd_type == "query":
            await self.query_simple(params)
        elif cmd_type == "disconnect":
            result = await self.disconnect(params)
            self._write_output(result)
        else:
            self._write_output({
                "type": "error",
                "code": "UNKNOWN_COMMAND",
                "message": f"Unknown command: {cmd_type}"
            })

    async def run(self) -> None:
        """Main event loop - read from stdin, process commands"""
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue

                try:
                    command = json.loads(line)
                    await self.process_command(command)
                except json.JSONDecodeError as e:
                    self._write_output({
                        "type": "error",
                        "code": "INVALID_JSON",
                        "message": f"Invalid JSON: {str(e)}"
                    })
                except Exception as e:
                    self._write_output({
                        "type": "error",
                        "code": "PROCESSING_ERROR",
                        "message": str(e)
                    })
        except KeyboardInterrupt:
            pass
        finally:
            if self.state.client:
                await self.disconnect({})


async def main():
    """Entry point"""
    wrapper = ClaudeSDKWrapperCLI()
    await wrapper.run()


if __name__ == "__main__":
    asyncio.run(main())
