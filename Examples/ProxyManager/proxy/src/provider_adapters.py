"""
Provider adapters for Anthropic and OpenAI APIs.

This module provides adapters to normalize requests/responses between
different AI providers.
"""

import json
import logging
from typing import Dict, Any, AsyncIterator
from abc import ABC, abstractmethod
import aiohttp
from src.route_registry import RouteConfig
from src.utils import parse_model_identifier

logger = logging.getLogger(__name__)

# Load official Codex instructions (required for ChatGPT backend OAuth API)
# This is the exact system prompt used by OpenAI's Codex CLI
from pathlib import Path
_codex_instructions_path = Path(__file__).parent.parent / "codex_instructions.txt"
with open(_codex_instructions_path, 'r') as f:
    CODEX_INSTRUCTIONS = f.read()


class ProviderAdapter(ABC):
    """Base class for provider adapters with connection pooling."""

    def __init__(self, config: RouteConfig):
        """
        Initialize adapter with configuration.

        Args:
            config: Route configuration
        """
        self.config = config
        self._session: aiohttp.ClientSession = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """
        Get or create a reusable ClientSession with connection pooling.

        Returns:
            Reusable aiohttp ClientSession with connection pooling
        """
        if self._session is None or self._session.closed:
            # Connection pooling configuration
            connector = aiohttp.TCPConnector(
                limit=100,              # Total connection pool size
                limit_per_host=30,      # Connections per host
                ttl_dns_cache=300,      # DNS cache TTL (5 minutes)
                enable_cleanup_closed=True
            )
            timeout = aiohttp.ClientTimeout(total=300)  # 5 minute timeout
            self._session = aiohttp.ClientSession(
                connector=connector,
                timeout=timeout
            )
            logger.debug(f"Created new session pool for {self.__class__.__name__}")
        return self._session

    async def close(self):
        """Close the session and cleanup connections."""
        if self._session and not self._session.closed:
            await self._session.close()
            logger.debug(f"Closed session pool for {self.__class__.__name__}")

    @abstractmethod
    async def send_message(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Send a non-streaming message.

        Args:
            data: Request data in Anthropic format

        Returns:
            Response data in Anthropic format
        """
        pass

    @abstractmethod
    async def stream_message(self, data: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """
        Send a streaming message.

        Args:
            data: Request data in Anthropic format

        Yields:
            Response chunks in Anthropic format
        """
        pass


class AnthropicAdapter(ProviderAdapter):
    """Adapter for Anthropic API."""

    BASE_URL = "https://api.anthropic.com/v1/messages"
    API_VERSION = "2023-06-01"

    async def send_message(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Send non-streaming message to Anthropic."""
        headers = {
            "x-api-key": self.config.api_key,
            "anthropic-version": self.API_VERSION,
            "content-type": "application/json",
        }

        # Parse model
        model = data.get("model", "claude-3-5-sonnet-20241022")
        model = parse_model_identifier(model, self.config.model_map)

        # Build request
        request_data = {
            "model": model,
            "messages": data.get("messages", []),
            "max_tokens": data.get("max_tokens", self.config.max_tokens),
        }

        # Optional fields
        if "system" in data:
            request_data["system"] = data["system"]
        if "temperature" in data:
            request_data["temperature"] = data["temperature"]

        logger.debug(f"Sending request to Anthropic: model={model}")

        session = await self._get_session()
        async with session.post(
            self.BASE_URL,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Anthropic API error: {response.status} - {error_text}")
                raise Exception(f"Anthropic API error: {response.status}")

            result = await response.json()
            logger.debug(f"Received response from Anthropic: {result.get('id')}")
            return result

    async def stream_message(self, data: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """Stream message from Anthropic."""
        headers = {
            "x-api-key": self.config.api_key,
            "anthropic-version": self.API_VERSION,
            "content-type": "application/json",
        }

        # Parse model
        model = data.get("model", "claude-3-5-sonnet-20241022")
        model = parse_model_identifier(model, self.config.model_map)

        # Build request
        request_data = {
            "model": model,
            "messages": data.get("messages", []),
            "max_tokens": data.get("max_tokens", self.config.max_tokens),
            "stream": True,
        }

        # Optional fields
        if "system" in data:
            request_data["system"] = data["system"]
        if "temperature" in data:
            request_data["temperature"] = data["temperature"]

        logger.debug(f"Streaming request to Anthropic: model={model}")

        session = await self._get_session()
        async with session.post(
            self.BASE_URL,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Anthropic API error: {response.status} - {error_text}")
                raise Exception(f"Anthropic API error: {response.status}")

            # Read SSE stream
            async for line in response.content:
                    line = line.decode('utf-8').strip()

                    if not line or line.startswith(':'):
                        continue

                    if line.startswith('data: '):
                        data_str = line[6:]

                        # Check for stream end
                        if data_str == '[DONE]':
                            break

                        try:
                            chunk = json.loads(data_str)
                            yield chunk
                        except json.JSONDecodeError as e:
                            logger.warning(f"Failed to parse SSE data: {e}")


class OpenAIAdapter(ProviderAdapter):
    """Adapter for OpenAI API (translates to Anthropic format)."""

    BASE_URL = "https://api.openai.com/v1/chat/completions"
    CHATGPT_BACKEND_URL = "https://chatgpt.com/backend-api/codex/responses"

    def __init__(self, config):
        super().__init__(config)
        logger.info(f"OpenAIAdapter init: auth_method={config.auth_method}")

    def _should_use_oauth_backend(self) -> bool:
        """
        Check if ChatGPT backend should be used (for Codex CLI OAuth only).
        Regular OAuth tokens work with the standard Platform API.
        """
        # Only use ChatGPT backend for Codex CLI tokens (JWTs starting with "eyJ")
        # Regular OAuth access tokens work with Platform API
        # Check both auth_method=="oauth" and auth_method=="cli" (CLI OAuth uses same tokens)
        import sys
        if self.config.oauth_token and self.config.auth_method in ("oauth", "cli"):
            is_jwt = self.config.oauth_token.startswith("eyJ")
            print(f"DEBUG _should_use_oauth_backend: token starts with '{self.config.oauth_token[:10]}', auth_method={self.config.auth_method}, is_jwt={is_jwt}, will_use_chatgpt={is_jwt}", file=sys.stderr, flush=True)
            return is_jwt
        print(f"DEBUG _should_use_oauth_backend: oauth_token={'present' if self.config.oauth_token else 'None'}, auth_method={self.config.auth_method}, returning False", file=sys.stderr, flush=True)
        return False


    async def send_message(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Send non-streaming message to OpenAI and convert to Anthropic format."""
        if self._should_use_oauth_backend():
            return await self._send_via_chatgpt_backend(data, stream=False)

        # Use OAuth token if available, otherwise use API key
        import sys
        print(f"DEBUG OpenAI adapter: oauth_token={self.config.oauth_token[:20] if self.config.oauth_token else 'None'}, api_key={self.config.api_key[:20] if self.config.api_key else 'None'}, auth_method={self.config.auth_method}", file=sys.stderr, flush=True)
        auth_token = self.config.oauth_token if self.config.oauth_token else self.config.api_key
        headers = {
            "Authorization": f"Bearer {auth_token}",
            "Content-Type": "application/json",
        }

        # Parse model
        model = data.get("model", "gpt-4o")
        model = parse_model_identifier(model, self.config.model_map)

        # Convert messages from Anthropic to OpenAI format
        messages = self._convert_messages_to_openai(data.get("messages", []))

        # Add system message if present
        if "system" in data:
            messages.insert(0, {"role": "system", "content": data["system"]})

        # Build request
        # GPT-5 and o1 models use max_completion_tokens instead of max_tokens
        max_tokens_param = "max_completion_tokens" if model.startswith(("gpt-5", "o1-")) else "max_tokens"
        request_data = {
            "model": model,
            "messages": messages,
            max_tokens_param: data.get("max_tokens", self.config.max_tokens),
        }

        # Optional fields
        if "temperature" in data:
            request_data["temperature"] = data["temperature"]

        # Add tools if present
        if "tools" in data:
            request_data["tools"] = self._transform_tools_for_openai(data["tools"])

        logger.debug(f"Sending request to OpenAI: model={model}")

        session = await self._get_session()
        async with session.post(
            self.BASE_URL,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"OpenAI API error: {response.status} - {error_text}")
                raise Exception(f"OpenAI API error: {response.status}")

            result = await response.json()
            logger.debug(f"Received response from OpenAI: {result.get('id')}")

            # Convert to Anthropic format
            return self._convert_response_to_anthropic(result)

    async def stream_message(self, data: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """Stream message from OpenAI and convert to Anthropic format."""
        if self._should_use_oauth_backend():
            async for chunk in self._stream_via_chatgpt_backend(data):
                yield chunk
            return

        # Use OAuth token if available, otherwise use API key
        auth_token = self.config.oauth_token if self.config.oauth_token else self.config.api_key
        headers = {
            "Authorization": f"Bearer {auth_token}",
            "Content-Type": "application/json",
        }

        # Parse model
        model = data.get("model", "gpt-4o")
        model = parse_model_identifier(model, self.config.model_map)

        # Convert messages
        messages = self._convert_messages_to_openai(data.get("messages", []))

        # Add system message if present
        if "system" in data:
            messages.insert(0, {"role": "system", "content": data["system"]})

        # Build request
        # GPT-5 and o1 models use max_completion_tokens instead of max_tokens
        max_tokens_param = "max_completion_tokens" if model.startswith(("gpt-5", "o1-")) else "max_tokens"
        request_data = {
            "model": model,
            "messages": messages,
            max_tokens_param: data.get("max_tokens", self.config.max_tokens),
            "stream": True,
        }

        # Optional fields
        if "temperature" in data:
            request_data["temperature"] = data["temperature"]

        # Add tools if present
        if "tools" in data:
            request_data["tools"] = self._transform_tools_for_openai(data["tools"])

        logger.debug(f"Streaming request to OpenAI: model={model}")

        session = await self._get_session()
        async with session.post(
            self.BASE_URL,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"OpenAI API error: {response.status} - {error_text}")
                raise Exception(f"OpenAI API error: {response.status}")

            # Read SSE stream and convert to Anthropic format
            async for line in response.content:
                    line = line.decode('utf-8').strip()

                    if not line or line.startswith(':'):
                        continue

                    if line.startswith('data: '):
                        data_str = line[6:]

                        if data_str == '[DONE]':
                            break

                        try:
                            chunk = json.loads(data_str)
                            anthropic_chunk = self._convert_stream_chunk_to_anthropic(chunk)
                            if anthropic_chunk:
                                yield anthropic_chunk
                        except json.JSONDecodeError as e:
                            logger.warning(f"Failed to parse SSE data: {e}")

    def _convert_messages_to_openai(self, messages: list) -> list:
        """Convert Anthropic messages to OpenAI format."""
        openai_messages = []
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content")

            # Handle content array (Anthropic format) vs string (OpenAI format)
            if isinstance(content, list):
                # Check for tool use and tool result blocks
                tool_calls = []
                tool_results = []
                text_parts = []

                for block in content:
                    block_type = block.get("type")

                    if block_type == "text":
                        text_parts.append(block.get("text", ""))
                    elif block_type == "tool_use":
                        # Convert Anthropic tool_use to OpenAI tool_calls
                        tool_calls.append({
                            "id": block.get("id"),
                            "type": "function",
                            "function": {
                                "name": block.get("name"),
                                "arguments": json.dumps(block.get("input", {}))
                            }
                        })
                    elif block_type == "tool_result":
                        # Convert Anthropic tool_result to OpenAI tool message
                        tool_results.append({
                            "role": "tool",
                            "tool_call_id": block.get("tool_use_id"),
                            "content": block.get("content")
                        })

                # Build the message based on what we found
                if tool_calls:
                    # Assistant message with tool calls
                    openai_messages.append({
                        "role": role,
                        "content": "\n".join(text_parts) if text_parts else None,
                        "tool_calls": tool_calls
                    })
                elif tool_results:
                    # Tool results become separate tool messages
                    openai_messages.extend(tool_results)
                    continue
                else:
                    # Regular text message
                    content = "\n".join(text_parts)
                    openai_messages.append({"role": role, "content": content})
            else:
                openai_messages.append({"role": role, "content": content})

        return openai_messages

    def _convert_response_to_anthropic(self, openai_response: Dict[str, Any]) -> Dict[str, Any]:
        """Convert OpenAI response to Anthropic format."""
        choice = openai_response["choices"][0]
        message = choice["message"]

        # Build content blocks
        content_blocks = []

        # Add text content if present
        if message.get("content"):
            content_blocks.append({
                "type": "text",
                "text": message["content"]
            })

        # Convert tool_calls to Anthropic tool_use format
        if message.get("tool_calls"):
            for tool_call in message["tool_calls"]:
                function_data = tool_call.get("function", {})
                try:
                    arguments = json.loads(function_data.get("arguments", "{}"))
                except json.JSONDecodeError:
                    arguments = {}

                content_blocks.append({
                    "type": "tool_use",
                    "id": tool_call.get("id"),
                    "name": function_data.get("name"),
                    "input": arguments
                })

        return {
            "id": openai_response["id"],
            "type": "message",
            "role": "assistant",
            "content": content_blocks,
            "model": openai_response["model"],
            "stop_reason": self._convert_finish_reason(choice.get("finish_reason")),
            "usage": {
                "input_tokens": openai_response["usage"]["prompt_tokens"],
                "output_tokens": openai_response["usage"]["completion_tokens"],
            }
        }

    def _convert_stream_chunk_to_anthropic(self, openai_chunk: Dict[str, Any]) -> Dict[str, Any]:
        """Convert OpenAI stream chunk to Anthropic format."""
        if not openai_chunk.get("choices"):
            return None

        choice = openai_chunk["choices"][0]
        delta = choice.get("delta", {})

        # Start of stream
        if delta.get("role"):
            return {
                "type": "message_start",
                "message": {
                    "id": openai_chunk["id"],
                    "type": "message",
                    "role": "assistant",
                    "content": [],
                    "model": openai_chunk["model"],
                }
            }

        # Tool calls delta
        if "tool_calls" in delta and delta["tool_calls"]:
            tool_call = delta["tool_calls"][0]
            function_data = tool_call.get("function", {})

            # Start of tool use block
            if tool_call.get("id"):
                return {
                    "type": "content_block_start",
                    "index": choice.get("index", 0),
                    "content_block": {
                        "type": "tool_use",
                        "id": tool_call["id"],
                        "name": function_data.get("name", ""),
                        "input": {}
                    }
                }
            # Tool arguments delta
            elif function_data.get("arguments"):
                return {
                    "type": "content_block_delta",
                    "index": choice.get("index", 0),
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": function_data["arguments"]
                    }
                }

        # Content delta
        if "content" in delta and delta["content"]:
            return {
                "type": "content_block_delta",
                "index": 0,
                "delta": {
                    "type": "text_delta",
                    "text": delta["content"]
                }
            }

        # End of stream
        if choice.get("finish_reason"):
            return {
                "type": "message_delta",
                "delta": {
                    "stop_reason": self._convert_finish_reason(choice["finish_reason"])
                }
            }

        return None

    def _convert_finish_reason(self, openai_reason: str) -> str:
        """Convert OpenAI finish_reason to Anthropic stop_reason."""
        mapping = {
            "stop": "end_turn",
            "length": "max_tokens",
            "content_filter": "stop_sequence",
            "function_call": "tool_use",
            "tool_calls": "tool_use",
        }
        return mapping.get(openai_reason, "end_turn")

    def _transform_tools_for_openai(self, anthropic_tools: list) -> list:
        """Transform Anthropic tools format to OpenAI functions format."""
        openai_tools = []
        for tool in anthropic_tools:
            if tool.get("type") == "function":
                # Already in OpenAI format - check if function details are nested
                if "function" in tool:
                    # Already fully in OpenAI format
                    openai_tools.append(tool)
                else:
                    # OpenAI-style but function details at top level
                    openai_tool = {
                        "type": "function",
                        "function": {
                            "name": tool.get("name"),
                            "description": tool.get("description", ""),
                            "parameters": tool.get("parameters", {})
                        }
                    }
                    openai_tools.append(openai_tool)
            elif "name" in tool:
                # Anthropic function tool format
                openai_tool = {
                    "type": "function",
                    "function": {
                        "name": tool.get("name"),
                        "description": tool.get("description", ""),
                        "parameters": tool.get("input_schema", {})
                    }
                }
                openai_tools.append(openai_tool)
        return openai_tools

    async def _send_via_chatgpt_backend(self, data: Dict[str, Any], stream: bool = False) -> Dict[str, Any]:
        """Send non-streaming message via ChatGPT backend API."""
        headers = self._build_chatgpt_headers()

        # Parse model
        model = data.get("model", "gpt-4o")
        model = parse_model_identifier(model, self.config.model_map)

        # Transform request to ChatGPT backend format
        request_payload = self._transform_to_chatgpt_format(data, model)

        logger.debug(f"Sending request to ChatGPT backend: model={model}")
        logger.debug(f"ChatGPT backend payload keys: {list(request_payload.keys())}")
        logger.debug(f"Instructions type: {type(request_payload.get('instructions'))}, length: {len(str(request_payload.get('instructions', '')))}")
        logger.debug(f"Input messages count: {len(request_payload.get('input', []))}")

        try:
            session = await self._get_session()
            async with session.post(
                self.CHATGPT_BACKEND_URL,
                headers=headers,
                json=request_payload
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"ChatGPT backend error: {response.status}")
                    logger.error(f"Full error response: {error_text}")
                    logger.error(f"Response headers: {dict(response.headers)}")
                    raise Exception(f"ChatGPT backend error: {response.status} - {error_text}")

                # ChatGPT backend always returns streaming responses (text/event-stream)
                # Consume the entire stream and aggregate into a single response
                content_parts = []
                tool_calls = {}  # Map by index to aggregate tool calls
                final_chunk = None

                async for chunk in self._parse_backend_stream(response, model):
                    # Aggregate content
                    if chunk.get("type") == "content_block_delta":
                        delta = chunk.get("delta", {})
                        if delta.get("type") == "text_delta":
                            content_parts.append(delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta":
                            # Aggregate tool call arguments
                            index = chunk.get("index", 0)
                            if index in tool_calls:
                                tool_calls[index]["input"] += delta.get("partial_json", "")

                    # Start tool calls
                    elif chunk.get("type") == "content_block_start":
                        content_block = chunk.get("content_block", {})
                        if content_block.get("type") == "tool_use":
                            index = chunk.get("index", 0)
                            tool_calls[index] = {
                                "type": "tool_use",
                                "id": content_block.get("id", ""),
                                "name": content_block.get("name", ""),
                                "input": ""  # Will accumulate JSON string
                            }

                    # Save final message_stop event
                    elif chunk.get("type") == "message_stop":
                        final_chunk = chunk

                # Build aggregated response
                content = []
                if content_parts:
                    content.append({
                        "type": "text",
                        "text": "".join(content_parts)
                    })

                # Add completed tool calls with parsed JSON input
                for index in sorted(tool_calls.keys()):
                    tool_call = tool_calls[index]
                    try:
                        tool_call["input"] = json.loads(tool_call["input"]) if tool_call["input"] else {}
                    except json.JSONDecodeError:
                        tool_call["input"] = {}
                    content.append(tool_call)

                return {
                    "id": final_chunk.get("id", "msg-unknown") if final_chunk else "msg-unknown",
                    "type": "message",
                    "role": "assistant",
                    "content": content,
                    "model": model,
                    "stop_reason": "end_turn",
                    "usage": final_chunk.get("usage", {}) if final_chunk else {}
                    }
        except Exception as e:
            logger.error(f"Error communicating with ChatGPT backend: {e}")
            raise

    async def _stream_via_chatgpt_backend(self, data: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """Stream message via ChatGPT backend API."""
        headers = self._build_chatgpt_headers()

        # Parse model
        model = data.get("model", "gpt-4o")
        model = parse_model_identifier(model, self.config.model_map)

        # Transform request to ChatGPT backend format
        request_payload = self._transform_to_chatgpt_format(data, model)

        logger.debug(f"Streaming request to ChatGPT backend: model={model}")

        try:
            session = await self._get_session()
            async with session.post(
                self.CHATGPT_BACKEND_URL,
                headers=headers,
                json=request_payload
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    logger.error(f"ChatGPT backend error: {response.status}")
                    logger.error(f"Full error response: {error_text}")
                    logger.error(f"Response headers: {dict(response.headers)}")
                    raise Exception(f"ChatGPT backend error: {response.status} - {error_text}")

                # Parse SSE stream from ChatGPT backend
                async for chunk in self._parse_backend_stream(response, model):
                    yield chunk
        except Exception as e:
            logger.error(f"Error streaming from ChatGPT backend: {e}")
            raise

    def _build_chatgpt_headers(self) -> Dict[str, str]:
        """Build headers for ChatGPT backend API."""
        import uuid

        headers = {
            "Authorization": f"Bearer {self.config.oauth_token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Version": "0.44.0",  # Match actual Codex CLI version
            "Openai-Beta": "responses=experimental",
            "Session_id": str(uuid.uuid4()),
            "Originator": "codex_exec",
        }

        # Allow overrides from metadata
        if "version" in self.config.metadata:
            headers["Version"] = self.config.metadata["version"]
        if "openai_beta" in self.config.metadata:
            headers["Openai-Beta"] = self.config.metadata["openai_beta"]
        if "session_id" in self.config.metadata:
            headers["Session_id"] = self.config.metadata["session_id"]
        if "originator" in self.config.metadata:
            headers["Originator"] = self.config.metadata["originator"]
        if "chatgpt_account_id" in self.config.metadata:
            headers["Chatgpt-Account-Id"] = self.config.metadata["chatgpt_account_id"]

        return headers

    def _transform_tools_for_codex(self, anthropic_tools: list) -> list:
        """
        Transform Anthropic tool format to Codex format.

        Anthropic: {"name": "foo", "description": "bar", "input_schema": {...}}
        Codex: {"type": "function", "name": "foo", "description": "bar", "strict": false, "parameters": {...}}
        """
        out = []
        for t in anthropic_tools or []:
            name = t.get("name")
            if not name:
                continue
            desc = t.get("description", "")
            params = t.get("input_schema", {"type": "object", "properties": {}})

            # Ensure parameters has additionalProperties set to false (Codex requirement)
            if isinstance(params, dict) and "additionalProperties" not in params:
                params["additionalProperties"] = False

            out.append({
                "type": "function",  # Required by Codex
                "name": name,
                "description": desc,
                "strict": False,  # Codex uses strict: false
                "parameters": params
            })
        return out

    def _map_model_to_openai(self, anthropic_model: str) -> str:
        """Map Anthropic model names to OpenAI equivalents for ChatGPT backend."""
        # ChatGPT backend OAuth API uses gpt-5-codex (verified from mitmproxy traffic capture)
        # All Claude models map to gpt-5-codex regardless of tier
        return "gpt-5-codex"

    def _transform_to_chatgpt_format(self, data: Dict[str, Any], model: str) -> Dict[str, Any]:
        """Transform Anthropic request to ChatGPT backend format."""
        # MUST use official CODEX_INSTRUCTIONS unchanged - ChatGPT backend validates this
        instructions = CODEX_INSTRUCTIONS

        # Extract custom system prompt if provided (will inject as first user message)
        custom_system_prompt = None
        if "system" in data:
            custom_system = data["system"]
            # Handle both string and array formats
            if isinstance(custom_system, list):
                custom_system_prompt = " ".join([block.get("text", "") for block in custom_system if block.get("type") == "text"])
            else:
                custom_system_prompt = custom_system

        # Map Anthropic model to OpenAI equivalent
        openai_model = self._map_model_to_openai(model)

        # Convert messages to ChatGPT backend format
        input_messages = []

        # Inject custom system prompt as first user message (since instructions can't be modified)
        if custom_system_prompt:
            input_messages.append({
                "type": "message",
                "role": "user",
                "content": [{
                    "type": "input_text",
                    "text": f"[System guidelines for this conversation:\n{custom_system_prompt}\n\nPlease acknowledge and follow these guidelines.]"
                }]
            })
            # Add assistant acknowledgment
            input_messages.append({
                "type": "message",
                "role": "assistant",
                "content": [{
                    "type": "output_text",
                    "text": "Understood. I will follow these guidelines throughout our conversation."
                }]
            })

        for msg in data.get("messages", []):
            role = msg.get("role")

            # Skip system messages - already handled above
            if role == "system":
                continue

            content_items = []

            # ChatGPT backend uses role-specific content types:
            # - User messages: input_text, input_image
            # - Assistant messages: output_text, output_image
            text_type = "input_text" if role == "user" else "output_text"
            image_type = "input_image" if role == "user" else "output_image"

            # Handle content (can be string or array)
            content = msg.get("content", "")
            if isinstance(content, str):
                content_items.append({"type": text_type, "text": content})
            elif isinstance(content, list):
                for item in content:
                    if item.get("type") == "text":
                        content_items.append({"type": text_type, "text": item.get("text", "")})
                    elif item.get("type") == "image" and item.get("source"):
                        # Convert Anthropic image format to ChatGPT backend format
                        src = item["source"]
                        if src.get("type") == "base64":
                            data_url = f"data:{src.get('media_type', 'image/png')};base64,{src.get('data', '')}"
                            content_items.append({"type": image_type, "image_url": data_url})
                    elif item.get("type") == "tool_use":
                        # ChatGPT backend doesn't accept function_call in conversation history
                        # Convert to text description instead
                        tool_text = f"[Tool: {item.get('name')} called with {json.dumps(item.get('input', {}))}]"
                        content_items.append({
                            "type": text_type,
                            "text": tool_text
                        })
                    elif item.get("type") == "tool_result":
                        # ChatGPT backend doesn't accept function_call_output in conversation history
                        # Convert to text description instead
                        result_content = item.get("content")
                        # Handle content that might be a list of blocks
                        if isinstance(result_content, list):
                            texts = []
                            for block in result_content:
                                if isinstance(block, dict) and block.get("type") == "text":
                                    texts.append(block.get("text", ""))
                            result_content = "\n".join(texts)
                        tool_result_text = f"[Tool result: {result_content}]"
                        content_items.append({
                            "type": text_type,
                            "text": tool_result_text
                        })

            input_messages.append({
                "type": "message",
                "role": role,
                "content": content_items
            })

        payload = {
            "model": openai_model,  # "gpt-5" (verified from HAR traffic capture)
            "instructions": instructions,  # Official CODEX_INSTRUCTIONS (required & validated)
            "input": input_messages,  # Messages in ChatGPT backend format
            "stream": True,  # ChatGPT backend requires streaming
            "store": False,  # Required for ChatGPT backend API
            "parallel_tool_calls": False,  # Codex CLI uses false
            "tool_choice": "auto",  # Standard tool choice mode
            "reasoning": {  # Reasoning configuration from Codex CLI
                "effort": "medium",
                "summary": "detailed"
            },
        }

        # Debug: Log the model being sent
        logger.info(f"🔍 Sending to ChatGPT backend with model: {openai_model} (mapped from {model})")

        # Temperature not supported by gpt-5-codex API (v0.44.0)
        # Earlier versions required temperature=1.0, but newer API rejects it entirely
        if openai_model != "gpt-5-codex" and "temperature" in data:
            payload["temperature"] = data["temperature"]

        # Add tool definitions if present
        if "tools" in data:
            payload["tools"] = self._transform_tools_for_codex(data["tools"])

        return payload

    def _parse_chatgpt_response(self, response: Dict[str, Any], model: str) -> Dict[str, Any]:
        """Parse ChatGPT backend response to Anthropic format."""
        # ChatGPT backend response format may vary, adapt as needed
        # This is a basic implementation that assumes OpenAI-like format
        if "choices" in response:
            return self._convert_response_to_anthropic(response)

        # Fallback for alternative formats
        message_content = response.get("message", {}).get("content", "")
        return {
            "id": response.get("id", f"chatgpt-{hash(str(response))}"),
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": message_content}],
            "model": model,
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": 0,
                "output_tokens": 0,
            }
        }

    def _convert_chatgpt_chunk_to_anthropic(self, chunk: Dict[str, Any]) -> Dict[str, Any]:
        """Convert ChatGPT backend chunk to Anthropic format."""
        chunk_type = chunk.get("type", "")

        # Text delta - this is where the actual response text is
        if chunk_type == "response.output_text.delta":
            delta_text = chunk.get("delta", "")
            if delta_text:
                return {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {
                        "type": "text_delta",
                        "text": delta_text
                    }
                }

        # Function call started
        elif chunk_type == "response.output_item.added":
            item = chunk.get("item", {})
            if item.get("type") == "function_call":
                return {
                    "type": "content_block_start",
                    "index": chunk.get("output_index", 0),
                    "content_block": {
                        "type": "tool_use",
                        "id": item.get("call_id", ""),
                        "name": item.get("name", ""),
                        "input": {}
                    }
                }

        # Function call arguments delta
        elif chunk_type == "response.function_call_arguments.delta":
            delta_text = chunk.get("delta", "")
            if delta_text:
                return {
                    "type": "content_block_delta",
                    "index": chunk.get("output_index", 0),
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": delta_text
                    }
                }

        # Function call arguments done
        elif chunk_type == "response.function_call_arguments.done":
            # This signals the end of tool use - we'll rely on response.output_item.done
            pass

        return None

    async def _parse_backend_stream(self, response, model: str) -> AsyncIterator[Dict[str, Any]]:
        """Parse SSE stream from ChatGPT backend."""
        message_started = False

        async for line in response.content:
            line = line.decode('utf-8').strip()

            if not line or line.startswith(':'):
                continue

            if line.startswith('data: '):
                data_str = line[6:]

                if data_str == '[DONE]':
                    break

                try:
                    chunk = json.loads(data_str)
                    logger.info(f"ChatGPT backend chunk: {json.dumps(chunk)[:300]}")

                    # Send message_start if not sent yet
                    if not message_started:
                        yield {
                            "type": "message_start",
                            "message": {
                                "id": chunk.get("id", f"chatgpt-{hash(str(chunk))}"),
                                "type": "message",
                                "role": "assistant",
                                "content": [],
                                "model": model,
                            }
                        }
                        message_started = True

                    # Convert chunk to Anthropic format using ChatGPT-specific converter
                    anthropic_chunk = self._convert_chatgpt_chunk_to_anthropic(chunk)
                    if anthropic_chunk:
                        yield anthropic_chunk

                except json.JSONDecodeError as e:
                    logger.warning(f"Failed to parse backend SSE data: {e}")

        # Send final message_delta if stream started
        if message_started:
            yield {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"}
            }


class GeminiAdapter(ProviderAdapter):
    """Adapter for Google Gemini API (translates to Anthropic format)."""

    # v1beta supports tool calling, v1 does not
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    # Code Assist API endpoint (used with OAuth)
    CODE_ASSIST_URL = "https://cloudcode-pa.googleapis.com/v1internal"

    def __init__(self, config):
        super().__init__(config)
        logger.info(f"GeminiAdapter init: auth_method={config.auth_method}")
        self.project_id = None  # Will be set for Code Assist API

    def _should_use_code_assist_api(self) -> bool:
        """Check if Code Assist API should be used (OAuth authentication)."""
        return self.config.auth_method in ("oauth", "cli") and self.config.oauth_token

    async def _get_code_assist_project_id(self) -> str:
        """Get project ID from Code Assist API loadCodeAssist endpoint."""
        if self.project_id:
            return self.project_id

        url = f"{self.CODE_ASSIST_URL}:loadCodeAssist"
        headers = {
            "Authorization": f"Bearer {self.config.oauth_token}",
            "Content-Type": "application/json"
        }

        request_data = {
            "cloudaicompanionProject": None,
            "metadata": {
                "ideType": "IDE_UNSPECIFIED",
                "platform": "PLATFORM_UNSPECIFIED",
                "pluginType": "GEMINI"
            }
        }

        session = await self._get_session()
        async with session.post(url, headers=headers, json=request_data) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"Failed to get Code Assist project ID: {response.status} - {error_text}")

            result = await response.json()
            self.project_id = result.get("cloudaicompanionProject")

            if not self.project_id:
                raise Exception("No project ID returned from Code Assist API")

            logger.info(f"Code Assist project ID: {self.project_id}")
            return self.project_id

    def _prepare_auth_headers_and_url(self, base_url: str) -> tuple:
        """
        Prepare authentication headers and URL based on auth method.

        Args:
            base_url: Base URL without auth parameters

        Returns:
            Tuple of (headers dict, final url)
        """
        headers = {"Content-Type": "application/json"}

        # Check if OAuth authentication is being used (both direct oauth and cli auth)
        if self.config.auth_method in ("oauth", "cli") and self.config.oauth_token:
            headers["Authorization"] = f"Bearer {self.config.oauth_token}"
            return headers, base_url
        else:
            # Default to API key in URL
            return headers, f"{base_url}?key={self.config.api_key}"

    def _build_function_declarations(self, anthropic_tools: list) -> list:
        """
        Convert Anthropic tools format to Gemini function declarations format.

        Args:
            anthropic_tools: List of tools in Anthropic format

        Returns:
            List in Gemini format: [{"functionDeclarations": [...]}]
        """
        if not anthropic_tools:
            return []

        function_declarations = []
        for tool in anthropic_tools:
            # Handle both Anthropic format (direct) and OpenAI format (nested)
            if tool.get("type") == "function":
                # OpenAI format: {type: "function", function: {name, description, parameters}}
                function_def = tool.get("function", {})
                declaration = {
                    "name": function_def.get("name", ""),
                    "description": function_def.get("description", ""),
                }
                if "parameters" in function_def:
                    # Strip $schema from parameters (Code Assist API doesn't accept it)
                    params = function_def["parameters"].copy()
                    params.pop("$schema", None)
                    declaration["parameters"] = params
            else:
                # Anthropic format: {name, description, input_schema}
                declaration = {
                    "name": tool.get("name", ""),
                    "description": tool.get("description", ""),
                }
                # Anthropic uses "input_schema" instead of "parameters"
                if "input_schema" in tool:
                    # Strip $schema from input_schema (Code Assist API doesn't accept it)
                    params = tool["input_schema"].copy()
                    params.pop("$schema", None)
                    declaration["parameters"] = params

            function_declarations.append(declaration)

        if function_declarations:
            return [{"functionDeclarations": function_declarations}]
        return []

    def _extract_function_call(self, parts: list) -> dict:
        """
        Extract function call from Gemini response parts.

        Args:
            parts: List of parts from Gemini response

        Returns:
            Dictionary with function call info or None
        """
        for part in parts:
            if "functionCall" in part:
                func_call = part["functionCall"]
                return {
                    "name": func_call.get("name", ""),
                    "arguments": func_call.get("args", {})
                }
        return None

    def _transform_tool_use_to_anthropic(self, function_call: dict) -> dict:
        """
        Transform Gemini function call to Anthropic tool_use format.

        Args:
            function_call: Function call info from Gemini

        Returns:
            Tool use content block in Anthropic format
        """
        import uuid
        return {
            "type": "tool_use",
            "id": f"toolu_{uuid.uuid4().hex[:24]}",
            "name": function_call.get("name", ""),
            "input": function_call.get("arguments", {})
        }


    async def _send_via_code_assist(self, data: Dict[str, Any], model: str) -> Dict[str, Any]:
        """Send request via Code Assist API (OAuth)."""
        import uuid

        # Get project ID
        project_id = await self._get_code_assist_project_id()

        # Convert messages
        gemini_contents = self._convert_messages_to_gemini(data.get("messages", []))

        # Build Code Assist request format
        request_inner = {
            "contents": gemini_contents,
            "session_id": str(uuid.uuid4())
        }

        # Add generation config
        gen_config = {}
        if "max_tokens" in data:
            gen_config["maxOutputTokens"] = data["max_tokens"]
        if "temperature" in data:
            gen_config["temperature"] = data["temperature"]
        if gen_config:
            request_inner["generationConfig"] = gen_config

        # Add system instruction
        # Re-enabled: Testing if Code Assist API now supports systemInstruction
        if "system" in data:
            system_text = data["system"]
            # Handle both string and array formats
            if isinstance(system_text, list):
                # Anthropic sends array of content blocks like [{"type": "text", "text": "..."}]
                system_text = " ".join([block.get("text", "") for block in system_text if block.get("type") == "text"])
            request_inner["systemInstruction"] = {"parts": [{"text": system_text}]}

        # Add tools
        if "tools" in data and data["tools"]:
            tool_config = self._build_function_declarations(data["tools"])
            if tool_config:
                request_inner["tools"] = tool_config

                # Configure function calling mode per Gemini API docs
                # AUTO: Model flexibly decides between text and function calls
                # This allows conversational text before/after tool usage
                request_inner["toolConfig"] = {
                    "functionCallingConfig": {
                        "mode": "AUTO"
                    }
                }

        # Wrap in Code Assist format
        request_data = {
            "model": model,
            "project": project_id,
            "user_prompt_id": str(uuid.uuid4()),
            "request": request_inner
        }

        url = f"{self.CODE_ASSIST_URL}:generateContent"
        headers = {
            "Authorization": f"Bearer {self.config.oauth_token}",
            "Content-Type": "application/json"
        }

        logger.info(f"Sending Code Assist request: model={model}, project={project_id}")
        logger.info(f"Code Assist request data: {json.dumps(request_data)[:500]}")

        session = await self._get_session()
        async with session.post(url, headers=headers, json=request_data) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Code Assist API error: {response.status} - {error_text}")
                raise Exception(f"Code Assist API error: {response.status}")

            result = await response.json()
            logger.info(f"Code Assist full response: {json.dumps(result)[:1000]}")

            # Code Assist wraps response in "response" field
            inner_response = result.get("response", {})
            logger.info(f"Code Assist inner response: {json.dumps(inner_response)[:1000]}")

            converted = self._convert_response_to_anthropic(inner_response, model)
            logger.info(f"Converted to Anthropic format: {json.dumps(converted)[:500]}")
            return converted

    async def send_message(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Send non-streaming message to Gemini and convert to Anthropic format."""
        # Use Code Assist API if OAuth is provided
        if self._should_use_code_assist_api():
            # Always use gemini-2.5-pro for Code Assist API (ignore Claude model names)
            return await self._send_via_code_assist(data, "gemini-2.5-pro")

        # Parse model for public API
        model = data.get("model", "gemini-2.0-flash")
        model = parse_model_identifier(model, self.config.model_map)

        # Convert messages from Anthropic to Gemini format
        gemini_contents = self._convert_messages_to_gemini(data.get("messages", []))

        # Add system instruction if present
        system_instruction = None
        if "system" in data:
            system_instruction = {"parts": [{"text": data["system"]}]}

        # Build request
        request_data = {
            "contents": gemini_contents,
            "generationConfig": {
                "maxOutputTokens": data.get("max_tokens", self.config.max_tokens),
            }
        }

        # Optional fields
        if "temperature" in data:
            request_data["generationConfig"]["temperature"] = data["temperature"]

        if system_instruction:
            request_data["systemInstruction"] = system_instruction

        # Add tool declarations if tools are provided
        if "tools" in data and data["tools"]:
            tool_config = self._build_function_declarations(data["tools"])
            if tool_config:
                request_data["tools"] = tool_config

        logger.debug(f"Sending request to Gemini: model={model}")

        base_url = f"{self.BASE_URL}/{model}:generateContent"
        headers, url = self._prepare_auth_headers_and_url(base_url)

        session = await self._get_session()
        async with session.post(
            url,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Gemini API error: {response.status} - {error_text}")
                raise Exception(f"Gemini API error: {response.status}")

            result = await response.json()
            logger.debug(f"Received response from Gemini")

            # Convert to Anthropic format
            return self._convert_response_to_anthropic(result, model)

    async def _stream_via_code_assist(self, data: Dict[str, Any], model: str) -> AsyncIterator[Dict[str, Any]]:
        """Stream message via Code Assist API (OAuth)."""
        import uuid

        # Get project ID
        project_id = await self._get_code_assist_project_id()

        # Convert messages
        gemini_contents = self._convert_messages_to_gemini(data.get("messages", []))

        # Build Code Assist request format (same as non-streaming)
        request_inner = {
            "contents": gemini_contents,
            "session_id": str(uuid.uuid4())
        }

        # Add generation config
        gen_config = {}
        if "max_tokens" in data:
            gen_config["maxOutputTokens"] = data["max_tokens"]
        if "temperature" in data:
            gen_config["temperature"] = data["temperature"]
        if gen_config:
            request_inner["generationConfig"] = gen_config

        # Add system instruction
        # Re-enabled: Testing if Code Assist API now supports systemInstruction
        if "system" in data:
            system_text = data["system"]
            # Handle both string and array formats
            if isinstance(system_text, list):
                # Anthropic sends array of content blocks like [{"type": "text", "text": "..."}]
                system_text = " ".join([block.get("text", "") for block in system_text if block.get("type") == "text"])
            request_inner["systemInstruction"] = {"parts": [{"text": system_text}]}

        # Add tools
        if "tools" in data and data["tools"]:
            tool_config = self._build_function_declarations(data["tools"])
            if tool_config:
                request_inner["tools"] = tool_config

                # Configure function calling mode per Gemini API docs
                # AUTO: Model flexibly decides between text and function calls
                # This allows conversational text before/after tool usage
                request_inner["toolConfig"] = {
                    "functionCallingConfig": {
                        "mode": "AUTO"
                    }
                }

        # Wrap in Code Assist format
        request_data = {
            "model": model,
            "project": project_id,
            "user_prompt_id": str(uuid.uuid4()),
            "request": request_inner
        }

        url = f"{self.CODE_ASSIST_URL}:streamGenerateContent?alt=sse"
        headers = {
            "Authorization": f"Bearer {self.config.oauth_token}",
            "Content-Type": "application/json"
        }

        logger.debug(f"Streaming Code Assist request: model={model}, project={project_id}")

        session = await self._get_session()
        async with session.post(url, headers=headers, json=request_data) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Code Assist API error: {response.status} - {error_text}")
                raise Exception(f"Code Assist API error: {response.status}")

            # Send message_start event
            message_started = False
            async for line in response.content:
                line = line.decode('utf-8').strip()

                if not line or line.startswith(':'):
                    continue

                if line.startswith('data: '):
                    data_str = line[6:]

                    try:
                        chunk = json.loads(data_str)

                        # Code Assist wraps in "response" field
                        if "response" in chunk:
                            inner_chunk = chunk["response"]

                            # Send message_start if not sent yet
                            if not message_started:
                                yield {
                                    "type": "message_start",
                                    "message": {
                                        "id": f"gemini-{hash(str(chunk))}",
                                        "type": "message",
                                        "role": "assistant",
                                        "content": [],
                                        "model": model,
                                    }
                                }
                                message_started = True

                            # Convert and yield chunk
                            anthropic_chunk = self._convert_stream_chunk_to_anthropic(inner_chunk)
                            if anthropic_chunk:
                                yield anthropic_chunk

                    except json.JSONDecodeError as e:
                        logger.warning(f"Failed to parse SSE data: {e}")

            # Send message_delta with stop_reason
            if message_started:
                yield {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn"}
                }

    async def stream_message(self, data: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """Stream message from Gemini and convert to Anthropic format."""
        # Use Code Assist API if OAuth is provided
        if self._should_use_code_assist_api():
            # Always use gemini-2.5-pro for Code Assist API (ignore Claude model names)
            async for chunk in self._stream_via_code_assist(data, "gemini-2.5-pro"):
                yield chunk
            return

        # Parse model for public API
        model = data.get("model", "gemini-2.0-flash")
        model = parse_model_identifier(model, self.config.model_map)

        # Convert messages
        gemini_contents = self._convert_messages_to_gemini(data.get("messages", []))

        # Add system instruction if present
        system_instruction = None
        if "system" in data:
            system_instruction = {"parts": [{"text": data["system"]}]}

        # Build request
        request_data = {
            "contents": gemini_contents,
            "generationConfig": {
                "maxOutputTokens": data.get("max_tokens", self.config.max_tokens),
            }
        }

        # Optional fields
        if "temperature" in data:
            request_data["generationConfig"]["temperature"] = data["temperature"]

        if system_instruction:
            request_data["systemInstruction"] = system_instruction

        # Add tool declarations if tools are provided
        if "tools" in data and data["tools"]:
            tool_config = self._build_function_declarations(data["tools"])
            if tool_config:
                request_data["tools"] = tool_config

        logger.debug(f"Streaming request to Gemini: model={model}")

        base_url = f"{self.BASE_URL}/{model}:streamGenerateContent"
        headers, url = self._prepare_auth_headers_and_url(base_url)
        # Add SSE parameter for streaming
        if "?" in url:
            url += "&alt=sse"
        else:
            url += "?alt=sse"

        session = await self._get_session()
        async with session.post(
            url,
            headers=headers,
            json=request_data
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                logger.error(f"Gemini API error: {response.status} - {error_text}")
                raise Exception(f"Gemini API error: {response.status}")

            # Read SSE stream and convert to Anthropic format
            message_started = False
            async for line in response.content:
                line = line.decode('utf-8').strip()

                if not line or line.startswith(':'):
                    continue

                if line.startswith('data: '):
                    data_str = line[6:]

                    try:
                        chunk = json.loads(data_str)

                        # Send message_start event first
                        if not message_started:
                            yield {
                                "type": "message_start",
                                "message": {
                                    "id": f"gemini-{hash(str(chunk))}",
                                    "type": "message",
                                    "role": "assistant",
                                    "content": [],
                                    "model": model,
                                }
                            }
                            message_started = True

                        # Convert and yield chunk
                        anthropic_chunk = self._convert_stream_chunk_to_anthropic(chunk)
                        if anthropic_chunk:
                            yield anthropic_chunk

                    except json.JSONDecodeError as e:
                        logger.warning(f"Failed to parse SSE data: {e}")

            # Send message_delta with stop_reason
            if message_started:
                yield {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn"}
                }

    def _convert_messages_to_gemini(self, messages: list) -> list:
        """Convert Anthropic messages to Gemini format."""
        gemini_contents = []
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "model"
            content = msg.get("content")

            # Handle content array (Anthropic format) vs string
            if isinstance(content, list):
                parts = []
                for block in content:
                    block_type = block.get("type")

                    if block_type == "text":
                        parts.append({"text": block.get("text", "")})
                    elif block_type == "tool_result":
                        # Convert Anthropic tool_result to Gemini functionResponse
                        tool_result_content = block.get("content", "")
                        if isinstance(tool_result_content, list):
                            # Extract text from content blocks
                            result_text = "\n".join([
                                item.get("text", "") for item in tool_result_content
                                if item.get("type") == "text"
                            ])
                        else:
                            result_text = str(tool_result_content)

                        parts.append({
                            "functionResponse": {
                                "name": block.get("tool_use_id", ""),
                                "response": {"result": result_text}
                            }
                        })

                # Only add if we have parts
                if parts:
                    gemini_contents.append({
                        "role": role,
                        "parts": parts
                    })
            else:
                # Simple string content
                gemini_contents.append({
                    "role": role,
                    "parts": [{"text": str(content)}]
                })

        return gemini_contents

    def _convert_response_to_anthropic(self, gemini_response: Dict[str, Any], model: str) -> Dict[str, Any]:
        """Convert Gemini response to Anthropic format."""
        candidates = gemini_response.get("candidates", [])
        if not candidates:
            raise Exception("No candidates in Gemini response")

        candidate = candidates[0]
        content = candidate.get("content", {})
        parts = content.get("parts", [])

        # Build content blocks - handle both text and function calls
        content_blocks = []

        for part in parts:
            if "text" in part:
                content_blocks.append({
                    "type": "text",
                    "text": part["text"]
                })
            elif "functionCall" in part:
                # Extract and convert function call to tool_use
                function_call = self._extract_function_call([part])
                if function_call:
                    tool_use_block = self._transform_tool_use_to_anthropic(function_call)
                    content_blocks.append(tool_use_block)

        # Ensure we have at least some content
        if not content_blocks:
            content_blocks.append({
                "type": "text",
                "text": ""
            })

        # Get usage metadata
        usage_metadata = gemini_response.get("usageMetadata", {})

        # Determine stop reason (tool_use if we have function calls)
        finish_reason = candidate.get("finishReason", "STOP")
        stop_reason = self._convert_finish_reason(finish_reason)
        # Override stop_reason if we have tool_use blocks
        if any(block.get("type") == "tool_use" for block in content_blocks):
            stop_reason = "tool_use"

        return {
            "id": f"gemini-{hash(str(gemini_response))}",
            "type": "message",
            "role": "assistant",
            "content": content_blocks,
            "model": model,
            "stop_reason": stop_reason,
            "usage": {
                "input_tokens": usage_metadata.get("promptTokenCount", 0),
                "output_tokens": usage_metadata.get("candidatesTokenCount", 0),
            }
        }

    def _convert_stream_chunk_to_anthropic(self, gemini_chunk: Dict[str, Any]) -> Dict[str, Any]:
        """Convert Gemini stream chunk to Anthropic format."""
        candidates = gemini_chunk.get("candidates", [])
        if not candidates:
            return None

        candidate = candidates[0]
        content = candidate.get("content", {})
        parts = content.get("parts", [])

        # Check for function calls first
        for part in parts:
            if "functionCall" in part:
                # Start of tool use block
                function_call = self._extract_function_call([part])
                if function_call:
                    tool_use_block = self._transform_tool_use_to_anthropic(function_call)
                    return {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": tool_use_block
                    }

        # Extract text from parts
        text = ""
        for part in parts:
            if "text" in part:
                text += part["text"]

        if text:
            return {
                "type": "content_block_delta",
                "index": 0,
                "delta": {
                    "type": "text_delta",
                    "text": text
                }
            }

        return None

    def _convert_finish_reason(self, gemini_reason: str) -> str:
        """Convert Gemini finish_reason to Anthropic stop_reason."""
        mapping = {
            "STOP": "end_turn",
            "MAX_TOKENS": "max_tokens",
            "SAFETY": "stop_sequence",
            "RECITATION": "stop_sequence",
            "OTHER": "end_turn",
        }
        return mapping.get(gemini_reason, "end_turn")


def get_adapter(provider: str, config: RouteConfig) -> ProviderAdapter:
    """
    Get the appropriate adapter for a provider.

    Args:
        provider: Provider name ('anthropic', 'openai', or 'gemini')
        config: Route configuration

    Returns:
        Provider adapter instance

    Raises:
        ValueError: If provider is not supported
    """
    if provider == 'anthropic':
        return AnthropicAdapter(config)
    elif provider == 'openai':
        return OpenAIAdapter(config)
    elif provider == 'gemini':
        return GeminiAdapter(config)
    else:
        raise ValueError(f"Unsupported provider: {provider}")
