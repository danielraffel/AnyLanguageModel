#!/usr/bin/env python3
"""
OpenAI Wrapper - Foundation Layer

Line-delimited JSON stdin/stdout communication wrapper for OpenAI SDK.
Provides a universal interface for any language to interact with GPT models via process I/O.

Commands (stdin):
- create_client: Initialize OpenAI client with auth and optional tools
- query: Send message to GPT
- tool_result: Send tool execution results back (handled automatically in streaming)
- disconnect: Clean shutdown

Responses (stdout):
- response: Command acknowledgment
- message: Streaming message chunks from GPT
- tool_invocation: GPT requesting tool execution
- error: Error information
"""

import sys
import json
import os
import asyncio
from typing import Optional, Dict, Any, List

try:
    from openai import AsyncOpenAI
except ImportError:
    print(json.dumps({
        "type": "error",
        "code": "SDK_NOT_INSTALLED",
        "message": "openai SDK not installed. Run: uv pip install openai"
    }), flush=True)
    sys.exit(1)


class OpenAIWrapper:
    """Wrapper providing JSON stdin/stdout interface for OpenAI SDK."""

    def __init__(self):
        self.client: Optional[AsyncOpenAI] = None
        self.tools: Optional[List[Dict[str, Any]]] = None
        self.tool_result_queue: asyncio.Queue = asyncio.Queue()
        self.conversation_history: List[Dict[str, Any]] = []

    def write_output(self, data: Dict[str, Any]):
        """Write JSON output to stdout."""
        print(json.dumps(data), flush=True)

    def convert_tool_to_openai_format(self, tool: Dict[str, Any]) -> Dict[str, Any]:
        """Convert generic tool definition to OpenAI function format."""
        return {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["input_schema"]
            }
        }

    async def handle_create_client(self, params: Dict[str, Any] = None):
        """Create the OpenAI client."""
        if params is None:
            params = {}

        try:
            # Get API key from params or environment
            api_key = params.get("api_key") or os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OpenAI API key not provided. Set OPENAI_API_KEY or pass api_key parameter.")

            # Create client
            self.client = AsyncOpenAI(api_key=api_key)

            # Convert and store tools
            tools = params.get("tools")
            if tools:
                self.tools = [self.convert_tool_to_openai_format(tool) for tool in tools]

            default_model = params.get("model", "gpt-4o")  # gpt-4o for testing, gpt-5 for production

            self.write_output({
                "type": "response",
                "command": "create_client",
                "success": True,
                "tools_registered": len(tools) if tools else 0,
                "model": default_model
            })

        except Exception as e:
            self.write_output({"type": "error", "command": "create_client", "error": str(e)})

    async def handle_query(self, params: Dict[str, Any] = None):
        """Send a query to GPT and stream responses."""
        if params is None:
            params = {}

        if not self.client:
            self.write_output({"type": "error", "command": "query", "error": "Client not created"})
            return

        prompt = params.get("prompt") or params.get("message")
        if not prompt:
            self.write_output({"type": "error", "command": "query", "error": "prompt or message required"})
            return

        model = params.get("model", "gpt-4o")  # Default: gpt-4o (streaming), or gpt-5 (when org verified)

        # Allow forcing non-streaming mode for unverified orgs using gpt-5
        force_non_streaming = params.get("force_non_streaming", False)
        use_streaming = not force_non_streaming

        try:
            # Add user message to conversation history
            self.conversation_history.append({
                "role": "user",
                "content": prompt
            })

            # Prepare API call parameters
            api_params = {
                "model": model,
                "messages": self.conversation_history,
                "stream": use_streaming
            }

            # Add tools if registered
            if self.tools:
                api_params["tools"] = self.tools
                api_params["tool_choice"] = "auto"

            self.write_output({"type": "response", "command": "query", "success": True})

            response = await self.client.chat.completions.create(**api_params)

            if use_streaming:
                # Stream response
                assistant_message_content = []
                tool_calls = []

                async for chunk in response:
                    delta = chunk.choices[0].delta if chunk.choices else None
                    if not delta:
                        continue

                    # Handle text content
                    if delta.content:
                        assistant_message_content.append(delta.content)
                        self.write_output({
                            "type": "message",
                            "message_type": "AssistantMessage",
                            "content": [{"type": "text", "text": delta.content}]
                        })

                    # Handle tool calls
                    if delta.tool_calls:
                        for tool_call_delta in delta.tool_calls:
                            index = tool_call_delta.index

                            # Initialize new tool call if needed
                            if index >= len(tool_calls):
                                tool_calls.append({
                                    "id": "",
                                    "type": "function",
                                    "function": {
                                        "name": "",
                                        "arguments": ""
                                    }
                                })

                            # Update tool call ID
                            if tool_call_delta.id:
                                tool_calls[index]["id"] = tool_call_delta.id

                            # Update function name and arguments
                            if tool_call_delta.function:
                                if tool_call_delta.function.name:
                                    tool_calls[index]["function"]["name"] = tool_call_delta.function.name
                                if tool_call_delta.function.arguments:
                                    tool_calls[index]["function"]["arguments"] += tool_call_delta.function.arguments

                    # Check if streaming is done
                    if chunk.choices[0].finish_reason == "tool_calls":
                        # Tool calls complete - emit them
                        for tool_call in tool_calls:
                            try:
                                arguments = json.loads(tool_call["function"]["arguments"])
                            except json.JSONDecodeError:
                                arguments = {}

                            self.write_output({
                                "type": "tool_invocation",
                                "tool_use_id": tool_call["id"],
                                "name": tool_call["function"]["name"],
                                "input": arguments
                            })

                        # Store assistant message with tool calls in history
                        self.conversation_history.append({
                            "role": "assistant",
                            "content": None,
                            "tool_calls": tool_calls
                        })

                        # Wait for tool results from client
                        await self.wait_for_tool_results(tool_calls)

                    elif chunk.choices[0].finish_reason == "stop":
                        # Regular completion - store message and finish
                        if assistant_message_content:
                            self.conversation_history.append({
                                "role": "assistant",
                                "content": "".join(assistant_message_content)
                            })

                        self.write_output({
                            "type": "message",
                            "message_type": "ResultMessage"
                        })

            else:
                # Non-streaming response (for unverified orgs using gpt-5)
                choice = response.choices[0]
                message = choice.message

                # Handle tool calls
                if message.tool_calls:
                    for tool_call in message.tool_calls:
                        try:
                            arguments = json.loads(tool_call.function.arguments)
                        except json.JSONDecodeError:
                            arguments = {}

                        self.write_output({
                            "type": "tool_invocation",
                            "tool_use_id": tool_call.id,
                            "name": tool_call.function.name,
                            "input": arguments
                        })

                    # Store assistant message with tool calls
                    self.conversation_history.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments
                                }
                            } for tc in message.tool_calls
                        ]
                    })

                # Handle text content
                elif message.content:
                    self.write_output({
                        "type": "message",
                        "message_type": "AssistantMessage",
                        "content": [{"type": "text", "text": message.content}]
                    })

                    self.conversation_history.append({
                        "role": "assistant",
                        "content": message.content
                    })

                    self.write_output({
                        "type": "message",
                        "message_type": "ResultMessage"
                    })

        except Exception as e:
            self.write_output({"type": "error", "command": "query", "error": str(e)})

    async def wait_for_tool_results(self, tool_calls: List[Dict[str, Any]]):
        """Wait for tool results from client and continue conversation."""
        # We expect client to send tool_result commands for each tool call
        # For now, we'll process them as they come in via handle_tool_result
        # which adds them to conversation_history

        # After all tool results received, continue the conversation
        # This is handled by the client sending another query or by
        # automatically continuing with the tool results

        pass  # Results are added to conversation_history via handle_tool_result

    async def handle_tool_result(self, params: Dict[str, Any] = None):
        """Receive a tool result from the external caller."""
        if params is None:
            params = {}

        try:
            tool_use_id = params.get("tool_use_id") or params.get("tool_call_id")
            content = params.get("content") or params.get("result", "")
            is_error = params.get("is_error", False)

            if not tool_use_id:
                self.write_output({"type": "error", "command": "tool_result", "error": "tool_use_id required"})
                return

            # Add tool result to conversation history
            self.conversation_history.append({
                "role": "tool",
                "tool_call_id": tool_use_id,
                "content": str(content)
            })

            self.write_output({"type": "response", "command": "tool_result", "success": True})

            # Automatically continue conversation with tool results
            # Re-query GPT with the updated conversation including tool results
            await self.continue_after_tool_result()

        except Exception as e:
            self.write_output({"type": "error", "command": "tool_result", "error": str(e)})

    async def continue_after_tool_result(self):
        """Continue conversation after receiving tool result."""
        if not self.client:
            return

        try:
            # Prepare API call with conversation history including tool results
            api_params = {
                "model": "gpt-4o",  # gpt-4o for testing, gpt-5 when org is verified
                "messages": self.conversation_history,
                "stream": True
            }

            # Add tools if registered
            if self.tools:
                api_params["tools"] = self.tools
                api_params["tool_choice"] = "auto"

            # Stream continuation response
            assistant_message_content = []
            tool_calls = []

            async for chunk in await self.client.chat.completions.create(**api_params):
                delta = chunk.choices[0].delta if chunk.choices else None
                if not delta:
                    continue

                # Handle text content
                if delta.content:
                    assistant_message_content.append(delta.content)
                    self.write_output({
                        "type": "message",
                        "message_type": "AssistantMessage",
                        "content": [{"type": "text", "text": delta.content}]
                    })

                # Handle additional tool calls (if any)
                if delta.tool_calls:
                    for tool_call_delta in delta.tool_calls:
                        index = tool_call_delta.index

                        if index >= len(tool_calls):
                            tool_calls.append({
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""}
                            })

                        if tool_call_delta.id:
                            tool_calls[index]["id"] = tool_call_delta.id
                        if tool_call_delta.function:
                            if tool_call_delta.function.name:
                                tool_calls[index]["function"]["name"] = tool_call_delta.function.name
                            if tool_call_delta.function.arguments:
                                tool_calls[index]["function"]["arguments"] += tool_call_delta.function.arguments

                # Check finish reason
                if chunk.choices[0].finish_reason == "tool_calls":
                    for tool_call in tool_calls:
                        try:
                            arguments = json.loads(tool_call["function"]["arguments"])
                        except json.JSONDecodeError:
                            arguments = {}

                        self.write_output({
                            "type": "tool_invocation",
                            "tool_use_id": tool_call["id"],
                            "name": tool_call["function"]["name"],
                            "input": arguments
                        })

                    self.conversation_history.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": tool_calls
                    })

                elif chunk.choices[0].finish_reason == "stop":
                    if assistant_message_content:
                        self.conversation_history.append({
                            "role": "assistant",
                            "content": "".join(assistant_message_content)
                        })

                    self.write_output({
                        "type": "message",
                        "message_type": "ResultMessage"
                    })

        except Exception as e:
            self.write_output({"type": "error", "error": str(e)})

    async def handle_disconnect(self):
        """Disconnect the client."""
        try:
            # OpenAI AsyncClient doesn't need explicit disconnect
            # Just clear state
            self.client = None
            self.conversation_history = []
            self.tools = None

            self.write_output({"type": "response", "command": "disconnect", "success": True})
        except Exception as e:
            self.write_output({"type": "error", "command": "disconnect", "error": str(e)})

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
        if self.client:
            await self.handle_disconnect()


async def main():
    wrapper = OpenAIWrapper()
    await wrapper.run()


if __name__ == "__main__":
    asyncio.run(main())
