"""Controlled registry for RAHL tools."""

from dataclasses import dataclass
from typing import Callable, Any


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    handler: Callable[..., Any]
    permission: str = "read"
    requires_approval: bool = False


class ToolRegistry:
    """Stores explicitly registered tools."""

    def __init__(self):
        self._tools = {}

    def register(
        self,
        name,
        description,
        handler,
        permission="read",
        requires_approval=False,
    ):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tool name is required.")

        if not name.replace("_", "").isalnum():
            raise ValueError("Tool name must be alphanumeric.")

        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")

        if not callable(handler):
            raise TypeError("Tool handler must be callable.")

        if permission not in {"read", "write", "delete", "system"}:
            raise ValueError("Unsupported tool permission.")

        if permission in {"write", "delete", "system"}:
            requires_approval = True

        definition = ToolDefinition(
            name=name,
            description=str(description),
            handler=handler,
            permission=permission,
            requires_approval=requires_approval,
        )

        self._tools[name] = definition
        return definition

    def get(self, name):
        return self._tools.get(name)

    def list_tools(self):
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "permission": tool.permission,
                "requires_approval": tool.requires_approval,
            }
            for tool in self._tools.values()
        ]

    def names(self):
        return list(self._tools)
