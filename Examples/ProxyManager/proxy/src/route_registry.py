"""
Route Registry for managing token-to-configuration mappings.

This module provides a central registry for mapping proxy tokens to
provider configurations (API keys, model mappings, etc.).
"""

from dataclasses import dataclass, field
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class RouteConfig:
    """Configuration for a single route."""

    provider: str  # 'anthropic' or 'openai'
    api_key: str
    oauth_token: Optional[str] = None
    auth_method: Optional[str] = None  # 'api_key' | 'oauth' | 'cli' (defaults to api_key for backwards compatibility)
    model_map: Dict[str, str] = field(default_factory=dict)
    max_tokens: int = 4096
    metadata: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        """Set default model mappings if not provided."""
        if not self.model_map:
            if self.provider == 'anthropic':
                self.model_map = {
                    'haiku': 'claude-3-5-haiku-20241022',
                    'sonnet': 'claude-sonnet-4-5-20250929',
                    'opus': 'claude-opus-4-1-20250805',
                }
            elif self.provider == 'openai':
                self.model_map = {
                    'small': 'gpt-4o-mini',
                    'medium': 'gpt-4o',
                    'large': 'gpt-5',
                }
            elif self.provider == 'gemini':
                self.model_map = {
                    'small': 'gemini-2.0-flash',
                    'medium': 'gemini-2.5-flash',
                    'large': 'gemini-2.5-pro',
                }


class RouteRegistry:
    """Registry for managing token-to-configuration mappings."""

    def __init__(self):
        """Initialize an empty registry."""
        self._routes: Dict[str, RouteConfig] = {}
        logger.info("RouteRegistry initialized")

    def register_route(self, token: str, config: RouteConfig) -> None:
        """
        Register a new route.

        Args:
            token: Unique token for this route
            config: Configuration for the route

        Raises:
            ValueError: If token is empty or already registered
        """
        if not token or not token.strip():
            raise ValueError("Token cannot be empty")

        if token in self._routes:
            logger.warning(f"Overwriting existing route for token: {token[:8]}...")

        self._routes[token] = config
        logger.info(
            f"Registered route - token: {token[:8]}..., "
            f"provider: {config.provider}, "
            f"models: {list(config.model_map.keys())}"
        )

    def get_route(self, token: str) -> Optional[RouteConfig]:
        """
        Get route configuration by token.

        Args:
            token: Token to lookup

        Returns:
            RouteConfig if found, None otherwise
        """
        config = self._routes.get(token)
        if config:
            logger.debug(f"Route found for token: {token[:8]}...")
        else:
            logger.warning(f"No route found for token: {token[:8]}...")
        return config

    def unregister_route(self, token: str) -> bool:
        """
        Unregister a route.

        Args:
            token: Token to remove

        Returns:
            True if route was removed, False if not found
        """
        if token in self._routes:
            del self._routes[token]
            logger.info(f"Unregistered route for token: {token[:8]}...")
            return True
        else:
            logger.warning(f"Cannot unregister - no route found for token: {token[:8]}...")
            return False

    def list_routes(self) -> Dict[str, Dict[str, str]]:
        """
        List all registered routes (metadata only, no secrets).

        Returns:
            Dictionary mapping tokens to metadata
        """
        return {
            token: {
                'provider': config.provider,
                'models': list(config.model_map.keys()),
                'max_tokens': config.max_tokens,
                'metadata': config.metadata,
            }
            for token, config in self._routes.items()
        }

    def clear(self) -> None:
        """Clear all routes (useful for testing)."""
        count = len(self._routes)
        self._routes.clear()
        logger.info(f"Cleared {count} routes from registry")

    def __len__(self) -> int:
        """Return the number of registered routes."""
        return len(self._routes)
