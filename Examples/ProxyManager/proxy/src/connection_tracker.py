"""Connection tracking for active app connections."""
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional
from dataclasses import dataclass, field, asdict

logger = logging.getLogger(__name__)


@dataclass
class ConnectionInfo:
    """Information about an active app connection."""
    app_name: str
    bundle_id: str
    device_name: str
    connected_at: str
    route_token: str
    provider: str  # Provider being used (anthropic/openai/gemini)
    current_model: str  # Current model in use
    session_count: int = 0
    last_activity: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        # Remove route_token from public API response
        data.pop('route_token', None)
        # Rename current_model to model for API consistency
        if 'current_model' in data:
            data['model'] = data.pop('current_model')
        return data


class ConnectionTracker:
    """Manages active app connections."""

    def __init__(self):
        # Key: route_token -> ConnectionInfo
        self._connections: Dict[str, ConnectionInfo] = {}
        logger.info("ConnectionTracker initialized")

    def add_connection(
        self,
        route_token: str,
        app_name: str,
        bundle_id: str,
        device_name: str,
        provider: str,
        current_model: str
    ) -> ConnectionInfo:
        """
        Add or update a connection.

        Args:
            route_token: Unique token for this connection
            app_name: Name of the connecting app
            bundle_id: Bundle ID of the app
            device_name: Name of the device running the app
            provider: AI provider being used (anthropic/openai/gemini)
            current_model: Model currently in use

        Returns:
            ConnectionInfo object
        """
        now = datetime.now(timezone.utc).isoformat()

        if route_token in self._connections:
            # Update existing connection
            conn = self._connections[route_token]
            conn.last_activity = now
            conn.provider = provider
            conn.current_model = current_model
            logger.info(
                f"Updated connection: {app_name} ({bundle_id}) from {device_name}, provider={provider}, model={current_model}"
            )
        else:
            # Create new connection
            conn = ConnectionInfo(
                app_name=app_name,
                bundle_id=bundle_id,
                device_name=device_name,
                connected_at=now,
                route_token=route_token,
                provider=provider,
                current_model=current_model,
                session_count=0,
                last_activity=now
            )
            self._connections[route_token] = conn
            logger.info(
                f"New connection: {app_name} ({bundle_id}) from {device_name}, provider={provider}, model={current_model} at {now}"
            )

        return conn

    def remove_connection(self, route_token: str) -> bool:
        """
        Remove a connection.

        Args:
            route_token: Token of the connection to remove

        Returns:
            True if connection was found and removed, False otherwise
        """
        if route_token in self._connections:
            conn = self._connections.pop(route_token)
            logger.info(
                f"Disconnected: {conn.app_name} ({conn.bundle_id}) from {conn.device_name}"
            )
            return True
        return False

    def update_activity(self, route_token: str):
        """Update last activity timestamp for a connection."""
        if route_token in self._connections:
            self._connections[route_token].last_activity = (
                datetime.now(timezone.utc).isoformat()
            )

    def increment_session_count(self, route_token: str):
        """Increment session count for a connection."""
        if route_token in self._connections:
            self._connections[route_token].session_count += 1
            self.update_activity(route_token)

    def get_connection(self, route_token: str) -> Optional[ConnectionInfo]:
        """Get connection info by token."""
        return self._connections.get(route_token)

    def get_all_connections(self) -> List[Dict]:
        """
        Get all active connections.

        Returns:
            List of connection info dictionaries
        """
        return [conn.to_dict() for conn in self._connections.values()]

    def get_connection_count(self) -> int:
        """Get total number of active connections."""
        return len(self._connections)

    def cleanup_stale_connections(self, max_age_hours: int = 24):
        """
        Remove connections that haven't been active for a long time.

        Args:
            max_age_hours: Maximum age in hours before considering connection stale
        """
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        stale_tokens = []

        for token, conn in self._connections.items():
            if conn.last_activity:
                last_active = datetime.fromisoformat(conn.last_activity)
                age = now - last_active

                if age > timedelta(hours=max_age_hours):
                    stale_tokens.append(token)

        for token in stale_tokens:
            self.remove_connection(token)
            logger.info(f"Removed stale connection: {token[:8]}...")


# Global instance
_connection_tracker: Optional[ConnectionTracker] = None


def get_connection_tracker() -> ConnectionTracker:
    """Get the global connection tracker instance."""
    global _connection_tracker
    if _connection_tracker is None:
        _connection_tracker = ConnectionTracker()
    return _connection_tracker
