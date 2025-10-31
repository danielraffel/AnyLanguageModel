"""
Provider routing logic for intelligent provider selection.

This module analyzes task types, cost, and availability to route
requests to the optimal AI provider.
"""

import os
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class TaskType(Enum):
    """Types of tasks for routing decisions."""
    CODE = "code"
    CREATIVE = "creative"
    REASONING = "reasoning"
    GENERAL = "general"


@dataclass
class ProviderCost:
    """Cost per 1k tokens for a provider."""
    input_cost: float
    output_cost: float


@dataclass
class RoutingDecision:
    """Routing decision with provider, model, and reasoning."""
    provider: str
    model: str
    reason: str
    estimated_cost: Optional[float] = None


class ProviderRouter:
    """Smart router for selecting optimal AI provider."""

    # Cost per 1k tokens (USD)
    PROVIDER_COSTS = {
        "anthropic": {
            "claude-3-5-sonnet-20241022": ProviderCost(3.00, 15.00),
            "claude-3-haiku-20240307": ProviderCost(0.25, 1.25),
            "claude-3-opus-20240229": ProviderCost(15.00, 75.00),
        },
        "openai": {
            "gpt-4-turbo": ProviderCost(10.00, 30.00),
            "gpt-4o": ProviderCost(5.00, 15.00),
            "gpt-3.5-turbo": ProviderCost(0.50, 1.50),
        },
        "gemini": {
            "gemini-pro": ProviderCost(0.50, 1.50),
            "gemini-1.5-pro": ProviderCost(3.50, 10.50),
        }
    }

    # Provider capabilities for different task types
    PROVIDER_STRENGTHS = {
        TaskType.CODE: ["anthropic", "openai", "gemini"],
        TaskType.CREATIVE: ["anthropic", "openai", "gemini"],
        TaskType.REASONING: ["anthropic", "openai", "gemini"],
        TaskType.GENERAL: ["anthropic", "openai", "gemini"],
    }

    # Default models for each provider
    DEFAULT_MODELS = {
        "anthropic": "claude-3-5-sonnet-20241022",
        "openai": "gpt-4o",
        "gemini": "gemini-pro",
    }

    def __init__(self):
        """Initialize router with environment configuration."""
        self.enabled_providers = self._get_enabled_providers()
        self.default_provider = os.getenv('DEFAULT_PROVIDER', 'anthropic')
        self.fallback_providers = self._parse_fallback_providers()
        self.auto_routing_enabled = os.getenv('ENABLE_AUTO_ROUTING', 'false').lower() == 'true'

    def _get_enabled_providers(self) -> List[str]:
        """Get list of enabled providers from environment."""
        providers = []
        if os.getenv('ENABLE_ANTHROPIC', 'true').lower() == 'true':
            providers.append('anthropic')
        if os.getenv('ENABLE_OPENAI', 'false').lower() == 'true':
            providers.append('openai')
        if os.getenv('ENABLE_GEMINI', 'false').lower() == 'true':
            providers.append('gemini')
        return providers

    def _parse_fallback_providers(self) -> List[str]:
        """Parse fallback providers from environment."""
        fallback_str = os.getenv('FALLBACK_PROVIDERS', 'anthropic')
        return [p.strip() for p in fallback_str.split(',') if p.strip()]

    def get_enabled_providers(self) -> List[Dict[str, Any]]:
        """
        Get list of enabled providers with their capabilities.

        Returns:
            List of provider info dictionaries
        """
        providers = []
        for provider in self.enabled_providers:
            models = list(self.PROVIDER_COSTS.get(provider, {}).keys())
            providers.append({
                'name': provider,
                'enabled': True,
                'models': models,
                'default_model': self.DEFAULT_MODELS.get(provider),
                'supports_streaming': True,
                'supports_vision': provider in ['anthropic', 'openai', 'gemini'],
            })
        return providers

    def route_message(self, message: str, context: Optional[Dict[str, Any]] = None) -> RoutingDecision:
        """
        Route a message to the optimal provider.

        Args:
            message: The message content
            context: Optional context (model preference, budget, etc.)

        Returns:
            RoutingDecision with provider and model selection
        """
        # If auto-routing is disabled, use default provider
        if not self.auto_routing_enabled:
            return self._use_default_provider()

        # Analyze task type
        task_type = self._analyze_task_type(message)

        # Get suitable providers for this task
        suitable_providers = self._get_suitable_providers(task_type)

        # Filter by enabled providers
        available_providers = [p for p in suitable_providers if p in self.enabled_providers]

        if not available_providers:
            # Fall back to default
            return self._use_default_provider()

        # Consider context preferences
        if context:
            preferred_model = context.get('model')
            if preferred_model:
                # Try to match preferred model to a provider
                for provider in available_providers:
                    models = self.PROVIDER_COSTS.get(provider, {})
                    if preferred_model in models:
                        return RoutingDecision(
                            provider=provider,
                            model=preferred_model,
                            reason=f"Using preferred model: {preferred_model}"
                        )

            # Budget constraint
            max_cost = context.get('max_cost')
            if max_cost:
                return self._route_by_cost(available_providers, task_type, max_cost)

        # Route by optimal provider for task type
        return self._route_by_task_type(available_providers, task_type)

    def _analyze_task_type(self, message: str) -> TaskType:
        """
        Analyze message to determine task type.

        Args:
            message: The message content

        Returns:
            TaskType enum value
        """
        message_lower = message.lower()

        # Code-related keywords
        code_keywords = ['code', 'function', 'debug', 'implement', 'refactor',
                         'python', 'javascript', 'java', 'programming', 'bug',
                         'algorithm', 'syntax', 'compile', 'error']
        if any(keyword in message_lower for keyword in code_keywords):
            return TaskType.CODE

        # Creative keywords
        creative_keywords = ['write', 'story', 'poem', 'creative', 'imagine',
                            'describe', 'narrative', 'character', 'dialogue']
        if any(keyword in message_lower for keyword in creative_keywords):
            return TaskType.CREATIVE

        # Reasoning keywords
        reasoning_keywords = ['analyze', 'reason', 'logic', 'proof', 'theorem',
                             'solve', 'calculate', 'derive', 'explain why']
        if any(keyword in message_lower for keyword in reasoning_keywords):
            return TaskType.REASONING

        return TaskType.GENERAL

    def _get_suitable_providers(self, task_type: TaskType) -> List[str]:
        """Get providers suitable for a task type."""
        return self.PROVIDER_STRENGTHS.get(task_type, ['anthropic', 'openai', 'gemini'])

    def _use_default_provider(self) -> RoutingDecision:
        """Use the default provider."""
        if self.default_provider not in self.enabled_providers:
            # Try fallback providers
            for provider in self.fallback_providers:
                if provider in self.enabled_providers:
                    model = self.DEFAULT_MODELS.get(provider)
                    return RoutingDecision(
                        provider=provider,
                        model=model,
                        reason=f"Default provider not available, using fallback: {provider}"
                    )

            # Use first enabled provider
            if self.enabled_providers:
                provider = self.enabled_providers[0]
                model = self.DEFAULT_MODELS.get(provider)
                return RoutingDecision(
                    provider=provider,
                    model=model,
                    reason=f"Using first available provider: {provider}"
                )

            raise ValueError("No providers enabled")

        model = self.DEFAULT_MODELS.get(self.default_provider)
        return RoutingDecision(
            provider=self.default_provider,
            model=model,
            reason=f"Using default provider: {self.default_provider}"
        )

    def _route_by_cost(self, providers: List[str], task_type: TaskType, max_cost: float) -> RoutingDecision:
        """
        Route by cost constraint.

        Args:
            providers: Available providers
            task_type: Type of task
            max_cost: Maximum cost per 1k tokens

        Returns:
            RoutingDecision
        """
        # Find cheapest provider within budget
        cheapest = None
        cheapest_cost = float('inf')

        for provider in providers:
            models = self.PROVIDER_COSTS.get(provider, {})
            for model, cost in models.items():
                # Use average of input and output cost
                avg_cost = (cost.input_cost + cost.output_cost) / 2
                if avg_cost <= max_cost and avg_cost < cheapest_cost:
                    cheapest = (provider, model)
                    cheapest_cost = avg_cost

        if cheapest:
            return RoutingDecision(
                provider=cheapest[0],
                model=cheapest[1],
                reason=f"Cost-optimized selection (${cheapest_cost:.2f}/1k tokens)",
                estimated_cost=cheapest_cost
            )

        # No provider within budget, use cheapest available
        for provider in providers:
            models = self.PROVIDER_COSTS.get(provider, {})
            for model, cost in models.items():
                avg_cost = (cost.input_cost + cost.output_cost) / 2
                if avg_cost < cheapest_cost:
                    cheapest = (provider, model)
                    cheapest_cost = avg_cost

        if cheapest:
            return RoutingDecision(
                provider=cheapest[0],
                model=cheapest[1],
                reason=f"Cheapest available option (${cheapest_cost:.2f}/1k tokens, exceeds budget)",
                estimated_cost=cheapest_cost
            )

        # Fallback to default
        return self._use_default_provider()

    def _route_by_task_type(self, providers: List[str], task_type: TaskType) -> RoutingDecision:
        """
        Route by task type optimization.

        Args:
            providers: Available providers
            task_type: Type of task

        Returns:
            RoutingDecision
        """
        # For now, prefer first suitable provider
        # In future, could use performance metrics
        if providers:
            provider = providers[0]
            model = self.DEFAULT_MODELS.get(provider)
            return RoutingDecision(
                provider=provider,
                model=model,
                reason=f"Optimal for {task_type.value} tasks"
            )

        return self._use_default_provider()
