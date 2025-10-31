"""
Agent Memory System using ChromaDB for vector storage.

Enables agents to remember past interactions and recall relevant context.
"""

import os
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from pathlib import Path

try:
    import chromadb
    from chromadb.config import Settings
    CHROMADB_AVAILABLE = True
except ImportError:
    CHROMADB_AVAILABLE = False
    chromadb = None

logger = logging.getLogger(__name__)


class AgentMemory:
    """Vector memory store for agent interactions."""

    def __init__(
        self,
        agent_name: str,
        persist_dir: Optional[str] = None
    ):
        """
        Initialize agent memory.

        Args:
            agent_name: Name of the agent (used as collection name)
            persist_dir: Directory to persist memory (default: from env)
        """
        if not CHROMADB_AVAILABLE:
            logger.warning("ChromaDB not available. Agent memory is disabled.")
            self.enabled = False
            return

        self.agent_name = agent_name
        self.persist_dir = Path(persist_dir or os.getenv('MEMORY_PERSIST_DIR', 'data/memory'))
        self.persist_dir.mkdir(parents=True, exist_ok=True)

        # Initialize ChromaDB client
        try:
            self.client = chromadb.Client(Settings(
                chroma_db_impl="duckdb+parquet",
                persist_directory=str(self.persist_dir),
                anonymized_telemetry=False
            ))

            # Get or create collection for this agent
            self.collection = self.client.get_or_create_collection(
                name=f"agent_{agent_name}",
                metadata={"agent": agent_name}
            )

            self.enabled = True
            logger.info(f"Agent memory initialized for: {agent_name}")

        except Exception as e:
            logger.error(f"Failed to initialize ChromaDB: {e}", exc_info=True)
            self.enabled = False

    def remember(
        self,
        interaction_id: str,
        message: str,
        response: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Store an interaction in memory.

        Args:
            interaction_id: Unique ID for this interaction
            message: User message
            response: Agent response
            metadata: Optional metadata about the interaction

        Returns:
            True if stored successfully, False otherwise
        """
        if not self.enabled:
            return False

        try:
            timestamp = datetime.now(timezone.utc).isoformat()

            # Combine message and response for embedding
            combined_text = f"User: {message}\n\nAgent: {response}"

            # Prepare metadata
            memory_metadata = {
                "timestamp": timestamp,
                "agent": self.agent_name,
                "message_length": len(message),
                "response_length": len(response)
            }

            if metadata:
                memory_metadata.update(metadata)

            # Add to collection
            self.collection.add(
                ids=[interaction_id],
                documents=[combined_text],
                metadatas=[memory_metadata]
            )

            logger.debug(f"Stored memory: {interaction_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to store memory: {e}", exc_info=True)
            return False

    def recall(
        self,
        query: str,
        n_results: int = 5,
        where: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Recall relevant memories using vector search.

        Args:
            query: Query text to search for
            n_results: Number of results to return
            where: Optional metadata filter

        Returns:
            List of relevant memories with metadata
        """
        if not self.enabled:
            return []

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
                where=where
            )

            memories = []
            if results['ids'] and results['ids'][0]:
                for i, interaction_id in enumerate(results['ids'][0]):
                    memory = {
                        'id': interaction_id,
                        'text': results['documents'][0][i],
                        'metadata': results['metadatas'][0][i],
                        'distance': results['distances'][0][i] if 'distances' in results else None
                    }
                    memories.append(memory)

            logger.debug(f"Recalled {len(memories)} memories for query")
            return memories

        except Exception as e:
            logger.error(f"Failed to recall memories: {e}", exc_info=True)
            return []

    def get_recent(
        self,
        n_results: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Get most recent memories.

        Args:
            n_results: Number of results to return

        Returns:
            List of recent memories
        """
        if not self.enabled:
            return []

        try:
            # Get all memories (limited by collection size)
            result = self.collection.get(
                limit=n_results,
                include=["documents", "metadatas"]
            )

            memories = []
            if result['ids']:
                for i, interaction_id in enumerate(result['ids']):
                    memory = {
                        'id': interaction_id,
                        'text': result['documents'][i],
                        'metadata': result['metadatas'][i]
                    }
                    memories.append(memory)

                # Sort by timestamp descending
                memories.sort(
                    key=lambda x: x['metadata'].get('timestamp', ''),
                    reverse=True
                )

            return memories[:n_results]

        except Exception as e:
            logger.error(f"Failed to get recent memories: {e}", exc_info=True)
            return []

    def clear(self) -> bool:
        """
        Clear all memories for this agent.

        Returns:
            True if cleared successfully, False otherwise
        """
        if not self.enabled:
            return False

        try:
            # Delete and recreate collection
            self.client.delete_collection(f"agent_{self.agent_name}")
            self.collection = self.client.get_or_create_collection(
                name=f"agent_{self.agent_name}",
                metadata={"agent": self.agent_name}
            )

            logger.info(f"Cleared memory for agent: {self.agent_name}")
            return True

        except Exception as e:
            logger.error(f"Failed to clear memory: {e}", exc_info=True)
            return False

    def count(self) -> int:
        """Get count of stored memories."""
        if not self.enabled:
            return 0

        try:
            return self.collection.count()
        except Exception as e:
            logger.error(f"Failed to count memories: {e}", exc_info=True)
            return 0

    def search_by_metadata(
        self,
        where: Dict[str, Any],
        n_results: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Search memories by metadata filter.

        Args:
            where: Metadata filter (e.g., {"command": "codereview"})
            n_results: Number of results to return

        Returns:
            List of matching memories
        """
        if not self.enabled:
            return []

        try:
            result = self.collection.get(
                where=where,
                limit=n_results,
                include=["documents", "metadatas"]
            )

            memories = []
            if result['ids']:
                for i, interaction_id in enumerate(result['ids']):
                    memory = {
                        'id': interaction_id,
                        'text': result['documents'][i],
                        'metadata': result['metadatas'][i]
                    }
                    memories.append(memory)

            return memories

        except Exception as e:
            logger.error(f"Failed to search by metadata: {e}", exc_info=True)
            return []


class MemoryManager:
    """Manager for multiple agent memories."""

    def __init__(self, persist_dir: Optional[str] = None):
        """
        Initialize memory manager.

        Args:
            persist_dir: Directory to persist memories
        """
        self.persist_dir = persist_dir
        self.memories: Dict[str, AgentMemory] = {}

    def get_memory(self, agent_name: str) -> AgentMemory:
        """
        Get or create memory for an agent.

        Args:
            agent_name: Name of the agent

        Returns:
            AgentMemory instance
        """
        if agent_name not in self.memories:
            self.memories[agent_name] = AgentMemory(agent_name, self.persist_dir)

        return self.memories[agent_name]

    def clear_all(self) -> bool:
        """Clear all agent memories."""
        success = True
        for memory in self.memories.values():
            if not memory.clear():
                success = False

        return success

    def list_agents(self) -> List[str]:
        """List all agents with stored memories."""
        return list(self.memories.keys())


# Global memory manager instance
_manager: Optional[MemoryManager] = None


def get_memory_manager() -> MemoryManager:
    """Get global memory manager instance."""
    global _manager
    if _manager is None:
        _manager = MemoryManager()
    return _manager


def get_agent_memory(agent_name: str) -> AgentMemory:
    """
    Get memory for a specific agent.

    Args:
        agent_name: Name of the agent

    Returns:
        AgentMemory instance
    """
    return get_memory_manager().get_memory(agent_name)
