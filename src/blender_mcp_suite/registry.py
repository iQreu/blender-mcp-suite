"""Lazy tool-category registry.

Core tools are always registered. Every other category is registered on
demand via the enable_tools tool, after which the server emits a
tools/list_changed notification so clients refresh their tool list.
"""

import logging
from dataclasses import dataclass, field
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class Category:
    name: str
    description: str
    tool_names: list[str]
    register: Callable  # register(mcp, conn) -> None
    enabled: bool = False


@dataclass
class CategoryRegistry:
    categories: dict[str, Category] = field(default_factory=dict)

    def add(self, category: Category) -> None:
        self.categories[category.name] = category

    def enable(self, names: list[str], mcp, conn) -> tuple[list[str], list[str]]:
        """Register the given categories. Returns (newly_enabled, unknown)."""
        newly_enabled: list[str] = []
        unknown: list[str] = []
        for name in names:
            category = self.categories.get(name)
            if category is None:
                unknown.append(name)
                continue
            if category.enabled:
                continue
            category.register(mcp, conn)
            category.enabled = True
            newly_enabled.append(name)
            logger.info("enabled tool category: %s", name)
        return newly_enabled, unknown

    def enable_all(self, mcp, conn) -> list[str]:
        enabled, _ = self.enable(list(self.categories), mcp, conn)
        return enabled

    def describe(self) -> list[dict]:
        return [
            {
                "name": c.name,
                "description": c.description,
                "tools": c.tool_names,
                "enabled": c.enabled,
            }
            for c in self.categories.values()
        ]
