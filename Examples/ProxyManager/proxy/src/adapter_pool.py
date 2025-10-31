"""Adapter pool for caching and prewarming provider adapters."""
import logging
from typing import Dict, Optional
from src.route_registry import RouteConfig
from src.provider_adapters import AnthropicAdapter, OpenAIAdapter, GeminiAdapter

logger = logging.getLogger(__name__)


class AdapterPool:
    """
    Pool of provider adapters for connection reuse and prewarming.

    Maintains a cache of adapter instances to:
    - Reuse HTTP sessions across requests (connection pooling)
    - Reduce first-request latency (prewarming)
    - Avoid repeated adapter instantiation overhead
    """

    def __init__(self):
        # Cache: route_token -> adapter instance
        self._adapters: Dict[str, object] = {}
        logger.info("AdapterPool initialized")

    def get_adapter(self, token: str, config: RouteConfig):
        """
        Get or create an adapter for the given route.

        Args:
            token: Route token
            config: Route configuration

        Returns:
            Provider adapter instance (reused if cached)
        """
        # Check if we have a cached adapter
        if token in self._adapters:
            adapter = self._adapters[token]
            logger.debug(f"Reusing cached adapter for token {token[:8]}...")
            return adapter

        # Create new adapter based on provider
        if config.provider == 'anthropic':
            adapter = AnthropicAdapter(config)
        elif config.provider in ('openai', 'openai-chatgpt'):
            adapter = OpenAIAdapter(config)
        elif config.provider == 'gemini':
            adapter = GeminiAdapter(config)
        else:
            raise ValueError(f"Unknown provider: {config.provider}")

        # Cache the adapter
        self._adapters[token] = adapter
        logger.info(
            f"Created and cached {config.provider} adapter for token {token[:8]}..."
        )

        return adapter

    async def prewarm_adapter(self, token: str, config: RouteConfig):
        """
        Prewarm an adapter by initializing its HTTP session.

        Args:
            token: Route token
            config: Route configuration
        """
        try:
            adapter = self.get_adapter(token, config)

            # Initialize the HTTP session (triggers DNS resolution, connection setup)
            if hasattr(adapter, '_get_session'):
                await adapter._get_session()
                logger.info(
                    f"Prewarmed {config.provider} adapter session for token {token[:8]}..."
                )
        except Exception as e:
            logger.warning(
                f"Failed to prewarm adapter for token {token[:8]}: {e}"
            )

    def remove_adapter(self, token: str):
        """
        Remove an adapter from the pool and close its session.

        Args:
            token: Route token
        """
        if token in self._adapters:
            adapter = self._adapters.pop(token)

            # Close the adapter's HTTP session if it has one
            if hasattr(adapter, 'close'):
                # Note: This is async, but we're calling it sync
                # In production, you'd want to handle this properly
                try:
                    import asyncio
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        # If event loop is running, schedule the close
                        asyncio.create_task(adapter.close())
                    else:
                        # Otherwise run it synchronously
                        loop.run_until_complete(adapter.close())
                except Exception as e:
                    logger.warning(f"Error closing adapter session: {e}")

            logger.info(f"Removed adapter for token {token[:8]}...")

    def get_pool_size(self) -> int:
        """Get the number of cached adapters."""
        return len(self._adapters)

    async def close_all(self):
        """Close all adapter sessions."""
        tokens = list(self._adapters.keys())
        for token in tokens:
            self.remove_adapter(token)
        logger.info("Closed all adapter sessions")


# Global instance
_adapter_pool: Optional[AdapterPool] = None


def get_adapter_pool() -> AdapterPool:
    """Get the global adapter pool instance."""
    global _adapter_pool
    if _adapter_pool is None:
        _adapter_pool = AdapterPool()
    return _adapter_pool
