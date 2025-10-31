"""
Utility functions for the proxy server.

This module provides helper functions for secret masking, logging,
and other common operations.
"""

import re
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


def mask_secret(value: str, show_chars: int = 4) -> str:
    """
    Mask a secret value, showing only the first few characters.

    Args:
        value: The secret value to mask
        show_chars: Number of characters to show at the start

    Returns:
        Masked string like "sk-a***"
    """
    if not value:
        return ""

    if len(value) <= show_chars:
        return "*" * len(value)

    return value[:show_chars] + "***"


def mask_secrets_in_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively mask secrets in a dictionary.

    Args:
        data: Dictionary potentially containing secrets

    Returns:
        New dictionary with secrets masked
    """
    SECRET_KEYS = {'api_key', 'oauth_token', 'token', 'password', 'secret', 'authorization'}

    masked = {}
    for key, value in data.items():
        key_lower = key.lower()

        if any(secret_key in key_lower for secret_key in SECRET_KEYS):
            masked[key] = mask_secret(str(value))
        elif isinstance(value, dict):
            masked[key] = mask_secrets_in_dict(value)
        elif isinstance(value, list):
            masked[key] = [
                mask_secrets_in_dict(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            masked[key] = value

    return masked


def extract_bearer_token(auth_header: str) -> str:
    """
    Extract token from Authorization header.

    Args:
        auth_header: Authorization header value

    Returns:
        Extracted token, or empty string if invalid
    """
    if not auth_header:
        return ""

    # Handle "Bearer token" format
    match = re.match(r'^Bearer\s+(.+)$', auth_header, re.IGNORECASE)
    if match:
        return match.group(1).strip()

    # Handle plain token
    return auth_header.strip()


def validate_provider(provider: str) -> bool:
    """
    Validate provider name.

    Args:
        provider: Provider name to validate

    Returns:
        True if valid, False otherwise
    """
    return provider in {'anthropic', 'openai'}


def format_sse_event(data: Dict[str, Any], event: str = None) -> str:
    """
    Format data as Server-Sent Event.

    Args:
        data: Data to send
        event: Optional event type

    Returns:
        Formatted SSE string
    """
    import json

    lines = []
    if event:
        lines.append(f"event: {event}")

    lines.append(f"data: {json.dumps(data)}")
    lines.append("")  # Empty line to end event

    return "\n".join(lines) + "\n"


def parse_model_identifier(model_id: str, model_map: Dict[str, str]) -> str:
    """
    Parse model identifier using model map.

    Args:
        model_id: Model identifier (short name or full name)
        model_map: Mapping of short names to full model names

    Returns:
        Full model name
    """
    # If it's already a full model name, return it
    if model_id.startswith(('claude-', 'gpt-')):
        return model_id

    # Try to map from short name
    return model_map.get(model_id, model_id)


class SafeLogFormatter(logging.Formatter):
    """Custom log formatter that masks secrets."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record with secret masking."""
        # Mask common secret patterns in message
        msg = str(record.msg)

        # Mask API keys
        msg = re.sub(r'sk-[a-zA-Z0-9]{32,}', lambda m: mask_secret(m.group(0)), msg)
        msg = re.sub(r'Bearer\s+[a-zA-Z0-9-]{32,}', lambda m: f"Bearer {mask_secret(m.group(0)[7:])}", msg)

        record.msg = msg
        return super().format(record)
