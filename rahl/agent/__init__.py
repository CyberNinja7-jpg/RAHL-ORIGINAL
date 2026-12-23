"""RAHL Autonomous Agent package."""

from .intelligence import RAHLIntelligence, IntelligenceError
from .memory import RAHLMemory
from .planner import RAHLPlanner, PlanningError
from .registry import ToolRegistry
from .security import RAHLPermissions, PermissionDenied
from .executor import RAHLToolExecutor, ToolExecutionError
from .builtin_tools import RAHLBuiltinTools, register_builtin_tools
from .controller import RAHLController, ControllerError

__all__ = [
    "RAHLIntelligence",
    "IntelligenceError",
    "RAHLMemory",
    "RAHLPlanner",
    "PlanningError",
    "ToolRegistry",
    "RAHLPermissions",
    "PermissionDenied",
    "RAHLToolExecutor",
    "ToolExecutionError",
    "RAHLBuiltinTools",
    "register_builtin_tools",
    "RAHLController",
    "ControllerError",
]

from .runtime import RAHLRuntime

__all__.append("RAHLRuntime")


from .reporting import RAHLReporter, ReportingError

__all__.extend([
    "RAHLReporter",
    "ReportingError",
])
