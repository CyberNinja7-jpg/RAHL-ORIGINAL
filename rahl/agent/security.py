"""Permission and approval controls for RAHL tools."""

import secrets
import time


class PermissionDenied(PermissionError):
    """Raised when a tool operation is not authorized."""


class RAHLPermissions:
    """Manages tool permissions and short-lived approval tokens."""

    def __init__(self, approval_ttl=300):
        self.approval_ttl = approval_ttl
        self._approvals = {}
        self._denied_tools = set()

    def approve(self, tool_name):
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("A tool name is required.")

        token = secrets.token_urlsafe(32)

        self._approvals[token] = {
            "tool": tool_name,
            "expires": time.monotonic() + self.approval_ttl,
        }

        return token

    def revoke(self, token):
        return self._approvals.pop(token, None) is not None

    def deny_tool(self, tool_name):
        self._denied_tools.add(tool_name)

    def allow_tool(self, tool_name):
        self._denied_tools.discard(tool_name)

    def check(self, definition, approval_token=None):
        if definition.name in self._denied_tools:
            raise PermissionDenied(
                f"Tool is disabled: {definition.name}"
            )

        if not definition.requires_approval:
            return True

        approval = self._approvals.get(approval_token)

        if approval is None:
            raise PermissionDenied(
                f"Explicit approval required for {definition.name}."
            )

        if approval["expires"] < time.monotonic():
            self._approvals.pop(approval_token, None)
            raise PermissionDenied("Approval token has expired.")

        if approval["tool"] != definition.name:
            raise PermissionDenied(
                "Approval token does not authorize this tool."
            )

        self._approvals.pop(approval_token, None)
        return True
