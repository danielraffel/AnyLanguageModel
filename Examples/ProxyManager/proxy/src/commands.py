"""
Command Parser and Agent Registry for Agent Orchestration.

Handles @command syntax parsing and YAML-based agent definition loading.
"""

import os
import re
import yaml
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class AgentDefinition:
    """Definition of an agent workflow."""
    name: str
    description: str
    system_prompt: str
    provider: str = "anthropic"
    model: str = "claude-sonnet-4-5-20250929"
    tools: List[str] = field(default_factory=list)
    hooks: Dict[str, str] = field(default_factory=dict)
    memory_enabled: bool = False
    mcp_servers: List[str] = field(default_factory=list)
    max_tokens: int = 4096
    temperature: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_yaml(cls, yaml_path: Path) -> 'AgentDefinition':
        """Load agent definition from YAML file."""
        with open(yaml_path, 'r') as f:
            data = yaml.safe_load(f)

        return cls(
            name=data['name'],
            description=data.get('description', ''),
            system_prompt=data.get('system_prompt', ''),
            provider=data.get('provider', 'anthropic'),
            model=data.get('model', 'claude-sonnet-4-5-20250929'),
            tools=data.get('tools', []),
            hooks=data.get('hooks', {}),
            memory_enabled=data.get('memory', False),
            mcp_servers=data.get('mcp_servers', []),
            max_tokens=data.get('max_tokens', 4096),
            temperature=data.get('temperature', 1.0),
            metadata=data.get('metadata', {})
        )


@dataclass
class CommandCall:
    """Parsed command invocation."""
    command: str
    args: Dict[str, str] = field(default_factory=dict)
    raw_message: str = ""

    def get_arg(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """Get argument value with optional default."""
        return self.args.get(key, default)


class CommandParser:
    """Parse @command syntax from user messages."""

    # Pattern: @command arg1=value1 arg2="value with spaces"
    COMMAND_PATTERN = re.compile(r'^@(\w+)(?:\s+(.+))?$', re.MULTILINE)
    ARG_PATTERN = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')

    @classmethod
    def parse(cls, message: str) -> Optional[CommandCall]:
        """
        Parse a message for @command syntax.

        Examples:
            @codereview pr=123
            @research topic="quantum computing" depth=3
            @deploy env=staging

        Returns:
            CommandCall if valid command found, None otherwise
        """
        message = message.strip()

        # Check if message starts with @
        if not message.startswith('@'):
            return None

        match = cls.COMMAND_PATTERN.match(message)
        if not match:
            return None

        command = match.group(1)
        args_str = match.group(2) or ""

        # Parse arguments
        args = {}
        for arg_match in cls.ARG_PATTERN.finditer(args_str):
            key = arg_match.group(1)
            # Group 2 is quoted value, group 3 is unquoted value
            value = arg_match.group(2) if arg_match.group(2) is not None else arg_match.group(3)
            args[key] = value

        return CommandCall(
            command=command,
            args=args,
            raw_message=message
        )

    @classmethod
    def is_command(cls, message: str) -> bool:
        """Check if message is a command."""
        return cls.parse(message) is not None


class AgentRegistry:
    """Registry of available agents loaded from YAML definitions."""

    def __init__(self, config_dir: Optional[str] = None):
        """
        Initialize agent registry.

        Args:
            config_dir: Directory containing agent YAML files (default: from env)
        """
        self.config_dir = Path(config_dir or os.getenv('AGENT_CONFIG_DIR', 'agents/'))
        self.agents: Dict[str, AgentDefinition] = {}
        self._loaded = False

    def load_agents(self) -> None:
        """Load all agent definitions from config directory."""
        if not self.config_dir.exists():
            logger.warning(f"Agent config directory not found: {self.config_dir}")
            return

        loaded_count = 0
        for yaml_file in self.config_dir.glob('*.yaml'):
            try:
                agent = AgentDefinition.from_yaml(yaml_file)
                self.agents[agent.name] = agent
                loaded_count += 1
                logger.info(f"Loaded agent: {agent.name} from {yaml_file.name}")
            except Exception as e:
                logger.error(f"Failed to load agent from {yaml_file}: {e}", exc_info=True)

        self._loaded = True
        logger.info(f"Agent registry loaded: {loaded_count} agents")

    def get_agent(self, name: str) -> Optional[AgentDefinition]:
        """Get agent definition by name."""
        if not self._loaded:
            self.load_agents()

        return self.agents.get(name)

    def list_agents(self) -> List[Dict[str, Any]]:
        """List all available agents with metadata."""
        if not self._loaded:
            self.load_agents()

        return [
            {
                'name': agent.name,
                'description': agent.description,
                'provider': agent.provider,
                'model': agent.model,
                'tools': agent.tools,
                'memory_enabled': agent.memory_enabled,
                'mcp_servers': agent.mcp_servers
            }
            for agent in self.agents.values()
        ]

    def has_agent(self, name: str) -> bool:
        """Check if agent exists."""
        if not self._loaded:
            self.load_agents()

        return name in self.agents

    def reload(self) -> None:
        """Reload all agent definitions."""
        self.agents.clear()
        self._loaded = False
        self.load_agents()


# Global registry instance
_registry: Optional[AgentRegistry] = None


def get_registry() -> AgentRegistry:
    """Get global agent registry instance."""
    global _registry
    if _registry is None:
        _registry = AgentRegistry()
    return _registry
