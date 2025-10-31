"""Session storage with SQLite persistence."""
import aiosqlite
import json
import uuid
import os
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field, asdict
from pathlib import Path

@dataclass
class Message:
    role: str  # 'user' | 'assistant' | 'system'
    content: str
    timestamp: str

@dataclass
class Session:
    id: str
    name: str
    route_token: str
    created_at: str
    last_active: str
    messages: List[Message] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    # Connection metadata
    app_name: Optional[str] = None
    bundle_id: Optional[str] = None
    device_name: Optional[str] = None
    # Provider and model tracking
    provider: Optional[str] = None
    model: Optional[str] = None

class SessionStore:
    """Async SQLite-based session storage."""

    def __init__(self, db_path: str = "data/sessions.db"):
        self.db_path = db_path
        self._db = None
        self._ensure_data_dir()

    def _ensure_data_dir(self):
        """Create data directory if it doesn't exist."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    async def initialize(self):
        """Create tables if they don't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    route_token TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_active TEXT NOT NULL,
                    context TEXT,
                    metadata TEXT,
                    app_name TEXT,
                    bundle_id TEXT,
                    device_name TEXT,
                    provider TEXT,
                    model TEXT
                )
            """)

            # Migrate existing tables to add columns if they don't exist
            try:
                # Check if columns exist
                async with db.execute("PRAGMA table_info(sessions)") as cursor:
                    columns = await cursor.fetchall()
                    column_names = [col[1] for col in columns]

                    # Add missing connection metadata columns
                    if 'app_name' not in column_names:
                        await db.execute("ALTER TABLE sessions ADD COLUMN app_name TEXT")
                    if 'bundle_id' not in column_names:
                        await db.execute("ALTER TABLE sessions ADD COLUMN bundle_id TEXT")
                    if 'device_name' not in column_names:
                        await db.execute("ALTER TABLE sessions ADD COLUMN device_name TEXT")

                    # Add missing provider/model tracking columns
                    if 'provider' not in column_names:
                        await db.execute("ALTER TABLE sessions ADD COLUMN provider TEXT")
                    if 'model' not in column_names:
                        await db.execute("ALTER TABLE sessions ADD COLUMN model TEXT")
            except Exception:
                # Table doesn't exist yet, will be created above
                pass
            await db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_token
                ON sessions(route_token)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id)
            """)
            await db.commit()

    async def create_session(
        self,
        name: str,
        route_token: str,
        app_name: Optional[str] = None,
        bundle_id: Optional[str] = None,
        device_name: Optional[str] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None
    ) -> Session:
        """Create a new session with optional connection and provider metadata."""
        session = Session(
            id=str(uuid.uuid4()),
            name=name,
            route_token=route_token,
            created_at=datetime.now(timezone.utc).isoformat(),
            last_active=datetime.now(timezone.utc).isoformat(),
            app_name=app_name,
            bundle_id=bundle_id,
            device_name=device_name,
            provider=provider,
            model=model
        )

        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO sessions (id, name, route_token, created_at, last_active, context, metadata, app_name, bundle_id, device_name, provider, model)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                session.id,
                session.name,
                session.route_token,
                session.created_at,
                session.last_active,
                json.dumps(session.context),
                json.dumps(session.metadata),
                session.app_name,
                session.bundle_id,
                session.device_name,
                session.provider,
                session.model
            ))
            await db.commit()

        return session

    async def get_session(self, session_id: str) -> Optional[Session]:
        """Get session by ID with messages."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            # Get session
            async with db.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return None

                # Handle optional columns (may not exist in old DBs)
                try:
                    app_name = row['app_name']
                except (KeyError, IndexError):
                    app_name = None
                try:
                    bundle_id = row['bundle_id']
                except (KeyError, IndexError):
                    bundle_id = None
                try:
                    device_name = row['device_name']
                except (KeyError, IndexError):
                    device_name = None
                try:
                    provider = row['provider']
                except (KeyError, IndexError):
                    provider = None
                try:
                    model = row['model']
                except (KeyError, IndexError):
                    model = None

                session = Session(
                    id=row['id'],
                    name=row['name'],
                    route_token=row['route_token'],
                    created_at=row['created_at'],
                    last_active=row['last_active'],
                    context=json.loads(row['context'] or '{}'),
                    metadata=json.loads(row['metadata'] or '{}'),
                    app_name=app_name,
                    bundle_id=bundle_id,
                    device_name=device_name,
                    provider=provider,
                    model=model
                )

            # Get messages
            async with db.execute(
                "SELECT role, content, timestamp FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,)
            ) as cursor:
                rows = await cursor.fetchall()
                session.messages = [
                    Message(role=r['role'], content=r['content'], timestamp=r['timestamp'])
                    for r in rows
                ]

        return session

    async def list_sessions(self, route_token: str) -> List[Session]:
        """List all sessions for a token (without messages)."""
        sessions = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM sessions WHERE route_token = ? ORDER BY last_active DESC",
                (route_token,)
            ) as cursor:
                rows = await cursor.fetchall()
                sessions = []
                for r in rows:
                    # Handle optional columns
                    try:
                        app_name = r['app_name']
                    except (KeyError, IndexError):
                        app_name = None
                    try:
                        bundle_id = r['bundle_id']
                    except (KeyError, IndexError):
                        bundle_id = None
                    try:
                        device_name = r['device_name']
                    except (KeyError, IndexError):
                        device_name = None
                    try:
                        provider = r['provider']
                    except (KeyError, IndexError):
                        provider = None
                    try:
                        model = r['model']
                    except (KeyError, IndexError):
                        model = None

                    sessions.append(Session(
                        id=r['id'],
                        name=r['name'],
                        route_token=r['route_token'],
                        created_at=r['created_at'],
                        last_active=r['last_active'],
                        context=json.loads(r['context'] or '{}'),
                        metadata=json.loads(r['metadata'] or '{}'),
                        app_name=app_name,
                        bundle_id=bundle_id,
                        device_name=device_name,
                        provider=provider,
                        model=model
                    ))
        return sessions

    async def update_last_active(self, session_id: str):
        """Update session last_active timestamp."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE sessions SET last_active = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(), session_id)
            )
            await db.commit()

    async def delete_session(self, session_id: str):
        """Delete a session and its messages."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            await db.commit()

    async def add_message(self, session_id: str, message: Message):
        """Add message to session."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO messages (session_id, role, content, timestamp)
                VALUES (?, ?, ?, ?)
            """, (session_id, message.role, message.content, message.timestamp))
            await db.commit()

        # Update last_active
        await self.update_last_active(session_id)

    async def count_sessions(self) -> int:
        """Count total sessions."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM sessions") as cursor:
                row = await cursor.fetchone()
                return row[0]
