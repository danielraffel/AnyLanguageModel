#!/usr/bin/env python3
"""
Gemini Wrapper - Foundation Layer

Line-delimited JSON stdin/stdout communication wrapper for Google Gemini SDK.
Provides a universal interface for any language to interact with Gemini models via process I/O.

Commands (stdin):
- create_client: Initialize Gemini client with auth and optional tools
- query: Send message to Gemini
- tool_result: Send tool execution results back (handled in conversation flow)
- disconnect: Clean shutdown

Responses (stdout):
- response: Command acknowledgment
- message: Streaming message chunks from Gemini
- tool_invocation: Gemini requesting tool execution
- error: Error information
"""

import sys
import json
import os
import asyncio
from typing import Optional, Dict, Any, List

try:
    import google.generativeai as genai
except ImportError:
    print(json.dumps({
        "type": "error",
        "code": "SDK_NOT_INSTALLED",
        "message": "google-generativeai SDK not installed. Run: uv pip install google-generativeai"
    }), flush=True)
    sys.exit(1)


class GeminiWrapper:
    """Wrapper providing JSON stdin/stdout interface for Gemini SDK."""

    def __init__(self):
        self.client = None
        self.model = None
        self.chat = None
        self.tools: Optional[List[Any]] = None
        self.tool_definitions: Dict[str, Dict[str, Any]] = {}

    def write_output(self, data: Dict[str, Any]):
        """Write JSON output to stdout."""
        print(json.dumps(data), flush=True)

    def convert_tool_to_gemini_format(self, tool: Dict[str, Any]) -> genai.protos.Tool:
        """Convert generic tool definition to Gemini function declaration format."""
        # Store original tool definition for reference
        tool_name = tool["name"]
        self.tool_definitions[tool_name] = tool

        # Create Gemini function declaration
        function_declaration = genai.protos.FunctionDeclaration(
            name=tool["name"],
            description=tool["description"],
            parameters=genai.protos.Schema(
                type=genai.protos.Type.OBJECT,
                properties={
                    prop_name: genai.protos.Schema(
                        type=self.json_type_to_gemini_type(prop_def.get("type", "string")),
                        description=prop_def.get("description", "")
                    )
                    for prop_name, prop_def in tool["input_schema"]["properties"].items()
                },
                required=tool["input_schema"].get("required", [])
            )
        )

        return genai.protos.Tool(function_declarations=[function_declaration])

    def json_type_to_gemini_type(self, json_type: str) -> genai.protos.Type:
        """Convert JSON schema type to Gemini Type."""
        type_mapping = {
            "string": genai.protos.Type.STRING,
            "integer": genai.protos.Type.INTEGER,
            "number": genai.protos.Type.NUMBER,
            "boolean": genai.protos.Type.BOOLEAN,
            "array": genai.protos.Type.ARRAY,
            "object": genai.protos.Type.OBJECT
        }
        return type_mapping.get(json_type.lower(), genai.protos.Type.STRING)

    async def handle_create_client(self, params: Dict[str, Any] = None):
        """Create the Gemini client."""
        if params is None:
            params = {}

        try:
            # Get API key or OAuth token from params or environment
            api_key = params.get("api_key") or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
            access_token = params.get("access_token") or os.getenv("GOOGLE_ACCESS_TOKEN")

            if access_token:
                # Use OAuth access token with credentials object
                # Create a simple credentials object from access token
                from google.auth import credentials as auth_credentials

                class AccessTokenCredentials(auth_credentials.Credentials):
                    """Simple credentials from an OAuth access token."""
                    def __init__(self, token):
                        super().__init__(token=token)

                    def refresh(self, request):
                        # Access tokens can't be refreshed without refresh_token
                        # This is handled by the app layer
                        pass

                creds = AccessTokenCredentials(access_token)
                genai.configure(credentials=creds)
            elif api_key:
                # Use API key (traditional method)
                genai.configure(api_key=api_key)
            else:
                raise ValueError("Gemini API key or access token not provided. Set GOOGLE_API_KEY, GEMINI_API_KEY, GOOGLE_ACCESS_TOKEN, or pass api_key/access_token parameter.")

            # Get model name (default to gemini-2.5-pro for agentic capabilities)
            model_name = params.get("model", "gemini-2.5-pro")

            # Convert and store tools
            tools = params.get("tools")
            if tools:
                self.tools = [self.convert_tool_to_gemini_format(tool) for tool in tools]

            # Create model with tools
            model_params = {"model_name": model_name}
            if self.tools:
                model_params["tools"] = self.tools

            self.model = genai.GenerativeModel(**model_params)

            # Initialize chat session
            self.chat = self.model.start_chat(history=[])

            self.write_output({
                "type": "response",
                "command": "create_client",
                "success": True,
                "tools_registered": len(tools) if tools else 0,
                "model": model_name
            })

        except Exception as e:
            self.write_output({"type": "error", "command": "create_client", "error": str(e)})

    async def handle_query(self, params: Dict[str, Any] = None):
        """Send a query to Gemini and stream responses."""
        if params is None:
            params = {}

        if not self.chat:
            self.write_output({"type": "error", "command": "query", "error": "Client not created"})
            return

        prompt = params.get("prompt") or params.get("message")
        if not prompt:
            self.write_output({"type": "error", "command": "query", "error": "prompt or message required"})
            return

        try:
            self.write_output({"type": "response", "command": "query", "success": True})

            # Send message to Gemini
            response = self.chat.send_message(prompt, stream=True)

            # Process streaming response
            full_text = []
            tool_calls_detected = False

            for chunk in response:
                # Handle function calls first (check before trying to access .text)
                if hasattr(chunk, 'parts'):
                    for part in chunk.parts:
                        if hasattr(part, 'function_call'):
                            tool_calls_detected = True
                            function_call = part.function_call

                            # Convert function call arguments to dict
                            args = {}
                            if hasattr(function_call, 'args') and function_call.args:
                                try:
                                    for key, value in function_call.args.items():
                                        args[key] = value
                                except AttributeError:
                                    # args might be a dict already
                                    args = dict(function_call.args) if function_call.args else {}

                            # Emit tool invocation
                            tool_use_id = f"gemini_tool_{function_call.name}_{id(function_call)}"
                            self.write_output({
                                "type": "tool_invocation",
                                "tool_use_id": tool_use_id,
                                "name": function_call.name,
                                "input": args
                            })

                            # Wait for tool result from client
                            # The client will send tool_result command
                            # We'll handle continuation in handle_tool_result

                # Handle text content (only if no function call in this part)
                if hasattr(chunk, 'text') and not (hasattr(chunk, 'parts') and any(hasattr(p, 'function_call') for p in chunk.parts if hasattr(chunk, 'parts'))):
                    try:
                        if chunk.text:
                            full_text.append(chunk.text)
                            self.write_output({
                                "type": "message",
                                "message_type": "AssistantMessage",
                                "content": [{"type": "text", "text": chunk.text}]
                            })
                    except ValueError:
                        # chunk.text will raise ValueError if chunk contains function_call
                        pass

            # If no tool calls, send completion
            if not tool_calls_detected:
                self.write_output({
                    "type": "message",
                    "message_type": "ResultMessage"
                })

        except Exception as e:
            self.write_output({"type": "error", "command": "query", "error": str(e)})

    async def handle_tool_result(self, params: Dict[str, Any] = None):
        """Receive a tool result and continue conversation with Gemini."""
        if params is None:
            params = {}

        if not self.chat:
            self.write_output({"type": "error", "command": "tool_result", "error": "Client not created"})
            return

        try:
            tool_use_id = params.get("tool_use_id")
            content = params.get("content") or params.get("result", "")
            tool_name = params.get("name")  # We need the tool name to match function call

            if not tool_use_id:
                self.write_output({"type": "error", "command": "tool_result", "error": "tool_use_id required"})
                return

            # Extract tool name from tool_use_id if not provided
            if not tool_name and tool_use_id.startswith("gemini_tool_"):
                parts = tool_use_id.split("_")
                if len(parts) >= 3:
                    tool_name = parts[2]

            if not tool_name:
                self.write_output({"type": "error", "command": "tool_result", "error": "tool name required"})
                return

            self.write_output({"type": "response", "command": "tool_result", "success": True})

            # Create function response
            function_response = genai.protos.Part(
                function_response=genai.protos.FunctionResponse(
                    name=tool_name,
                    response={"result": str(content)}
                )
            )

            # Send function response back to Gemini and get continuation
            response = self.chat.send_message(function_response, stream=True)

            # Stream the continuation response
            for chunk in response:
                if chunk.text:
                    self.write_output({
                        "type": "message",
                        "message_type": "AssistantMessage",
                        "content": [{"type": "text", "text": chunk.text}]
                    })

            # Send completion
            self.write_output({
                "type": "message",
                "message_type": "ResultMessage"
            })

        except Exception as e:
            self.write_output({"type": "error", "command": "tool_result", "error": str(e)})

    async def handle_disconnect(self):
        """Disconnect the client."""
        try:
            # Gemini SDK doesn't need explicit disconnect
            # Just clear state
            self.chat = None
            self.model = None
            self.tools = None
            self.tool_definitions = {}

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
        if self.chat:
            await self.handle_disconnect()


async def main():
    wrapper = GeminiWrapper()
    await wrapper.run()


if __name__ == "__main__":
    asyncio.run(main())
