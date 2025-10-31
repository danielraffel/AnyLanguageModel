"""
Hook Execution Framework for Agent Orchestration.

Enables pre/post processing hooks for agent workflows.
Hooks receive context via stdin and return modified context via stdout.
"""

import os
import json
import asyncio
import logging
from typing import Dict, Any, Optional
from pathlib import Path
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)


@dataclass
class HookContext:
    """Context passed to hooks for processing."""
    agent_name: str
    command: str
    args: Dict[str, str]
    message: str
    session_id: Optional[str] = None
    user_data: Dict[str, Any] = None
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.user_data is None:
            self.user_data = {}
        if self.metadata is None:
            self.metadata = {}

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'HookContext':
        """Create from dictionary."""
        return cls(**data)


class HookExecutor:
    """Executor for agent workflow hooks."""

    def __init__(self, hooks_dir: Optional[str] = None):
        """
        Initialize hook executor.

        Args:
            hooks_dir: Directory containing hook scripts (default: from env)
        """
        self.hooks_dir = Path(hooks_dir or os.getenv('HOOKS_DIR', 'hooks/'))

    async def execute(
        self,
        hook_name: str,
        context: HookContext,
        timeout: int = 30
    ) -> HookContext:
        """
        Execute a hook script.

        The hook script receives context as JSON on stdin and should output
        modified context as JSON on stdout.

        Args:
            hook_name: Name of hook script (e.g., 'validate_pr.py')
            context: Context to pass to hook
            timeout: Maximum execution time in seconds

        Returns:
            Modified context returned by hook

        Raises:
            FileNotFoundError: If hook script doesn't exist
            TimeoutError: If hook exceeds timeout
            ValueError: If hook returns invalid JSON
        """
        hook_path = self.hooks_dir / hook_name

        if not hook_path.exists():
            logger.warning(f"Hook not found: {hook_path}")
            raise FileNotFoundError(f"Hook script not found: {hook_name}")

        if not os.access(hook_path, os.X_OK):
            logger.warning(f"Hook not executable: {hook_path}")
            raise PermissionError(f"Hook script not executable: {hook_name}")

        logger.info(f"Executing hook: {hook_name}")

        try:
            # Prepare input
            input_json = json.dumps(context.to_dict())

            # Execute hook with timeout
            process = await asyncio.create_subprocess_exec(
                str(hook_path),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(input=input_json.encode('utf-8')),
                    timeout=timeout
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                raise TimeoutError(f"Hook {hook_name} exceeded timeout of {timeout}s")

            # Check return code
            if process.returncode != 0:
                error_msg = stderr.decode('utf-8') if stderr else "Unknown error"
                logger.error(f"Hook {hook_name} failed: {error_msg}")
                raise RuntimeError(f"Hook {hook_name} failed with code {process.returncode}: {error_msg}")

            # Parse output
            output = stdout.decode('utf-8')
            if not output.strip():
                logger.warning(f"Hook {hook_name} returned empty output, using original context")
                return context

            try:
                output_data = json.loads(output)
                modified_context = HookContext.from_dict(output_data)
                logger.info(f"Hook {hook_name} completed successfully")
                return modified_context
            except json.JSONDecodeError as e:
                logger.error(f"Hook {hook_name} returned invalid JSON: {e}")
                raise ValueError(f"Hook {hook_name} returned invalid JSON: {e}")

        except Exception as e:
            logger.error(f"Error executing hook {hook_name}: {e}", exc_info=True)
            raise

    async def execute_if_exists(
        self,
        hook_name: str,
        context: HookContext,
        timeout: int = 30
    ) -> HookContext:
        """
        Execute hook if it exists, otherwise return original context.

        This is a safe version that won't raise FileNotFoundError.
        """
        hook_path = self.hooks_dir / hook_name

        if not hook_path.exists():
            logger.debug(f"Hook {hook_name} not found, skipping")
            return context

        try:
            return await self.execute(hook_name, context, timeout)
        except Exception as e:
            logger.error(f"Hook {hook_name} failed, using original context: {e}")
            return context

    async def execute_pre_message(
        self,
        agent_name: str,
        command: str,
        args: Dict[str, str],
        message: str,
        hook_script: str,
        session_id: Optional[str] = None
    ) -> HookContext:
        """
        Execute pre-message hook.

        Args:
            agent_name: Name of the agent
            command: Command being executed
            args: Command arguments
            message: User message
            hook_script: Hook script name
            session_id: Optional session ID

        Returns:
            Context (possibly modified by hook)
        """
        context = HookContext(
            agent_name=agent_name,
            command=command,
            args=args,
            message=message,
            session_id=session_id
        )

        return await self.execute_if_exists(hook_script, context)

    async def execute_post_message(
        self,
        context: HookContext,
        response: str,
        hook_script: str
    ) -> HookContext:
        """
        Execute post-message hook.

        Args:
            context: Context from pre-message hook
            response: Agent's response
            hook_script: Hook script name

        Returns:
            Modified context
        """
        # Add response to context
        context.metadata['response'] = response

        return await self.execute_if_exists(hook_script, context)

    def list_hooks(self) -> list[str]:
        """List all available hooks in the hooks directory."""
        if not self.hooks_dir.exists():
            return []

        hooks = []
        for hook_file in self.hooks_dir.iterdir():
            if hook_file.is_file() and os.access(hook_file, os.X_OK):
                hooks.append(hook_file.name)

        return sorted(hooks)


# Global hook executor instance
_executor: Optional[HookExecutor] = None


def get_executor() -> HookExecutor:
    """Get global hook executor instance."""
    global _executor
    if _executor is None:
        _executor = HookExecutor()
    return _executor
