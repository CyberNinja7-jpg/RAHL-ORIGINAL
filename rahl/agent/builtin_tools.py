"""Restricted filesystem and system-inspection tools for RAHL."""

import os
import subprocess

from pathlib import Path


class RAHLBuiltinTools:

    def __init__(self, project_root):
        self.root = Path(project_root).resolve()

        if not self.root.is_dir():
            raise ValueError("Project root must be an existing directory.")

    def _safe_path(self, relative_path):
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError("A relative path is required.")

        candidate = Path(relative_path)

        if candidate.is_absolute():
            raise PermissionError("Absolute paths are not permitted.")

        resolved = (self.root / candidate).resolve()

        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise PermissionError(
                "Path escapes the approved project directory."
            ) from exc

        return resolved

    def list_directory(self, path="."):
        directory = self._safe_path(path)

        if not directory.is_dir():
            raise NotADirectoryError(str(directory))

        return [
            {
                "name": item.name,
                "type": "directory" if item.is_dir() else "file",
            }
            for item in sorted(directory.iterdir(), key=lambda p: p.name.lower())
        ]

    def read_file(self, path, max_bytes=100000):
        file_path = self._safe_path(path)

        if not isinstance(max_bytes, int) or not 1 <= max_bytes <= 1000000:
            raise ValueError("max_bytes must be between 1 and 1000000.")

        if not file_path.is_file():
            raise FileNotFoundError(str(file_path))

        if file_path.stat().st_size > max_bytes:
            raise ValueError("File exceeds the permitted read size.")

        return file_path.read_text(encoding="utf-8")

    def write_file(self, path, content):
        file_path = self._safe_path(path)

        if not isinstance(content, str):
            raise TypeError("File content must be text.")

        if len(content.encode("utf-8")) > 1000000:
            raise ValueError("File exceeds the permitted write size.")

        if file_path.exists():
            raise FileExistsError(
                "Existing files cannot be overwritten by this tool."
            )

        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

        return {
            "path": str(file_path.relative_to(self.root)),
            "bytes_written": file_path.stat().st_size,
        }

    def delete_file(self, path):
        file_path = self._safe_path(path)

        if not file_path.is_file():
            raise FileNotFoundError(str(file_path))

        file_path.unlink()

        return {"deleted": True, "path": str(file_path.relative_to(self.root))}

    def system_information(self):
        import platform
        import ctypes

        system = platform.system()
        total_bytes = None
        available_bytes = None
        usage_percent = None

        if system == "Windows":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            memory = MEMORYSTATUSEX()
            memory.dwLength = ctypes.sizeof(memory)

            if ctypes.windll.kernel32.GlobalMemoryStatusEx(
                ctypes.byref(memory)
            ):
                total_bytes = memory.ullTotalPhys
                available_bytes = memory.ullAvailPhys
                usage_percent = memory.dwMemoryLoad

        elif hasattr(os, "sysconf"):
            try:
                page_size = os.sysconf("SC_PAGE_SIZE")
                total_pages = os.sysconf("SC_PHYS_PAGES")
                available_pages = os.sysconf("SC_AVPHYS_PAGES")

                total_bytes = page_size * total_pages
                available_bytes = page_size * available_pages

                if total_bytes > 0:
                    usage_percent = round(
                        (1 - available_bytes / total_bytes) * 100
                    )
            except (ValueError, OSError, AttributeError):
                pass

        return {
            "operating_system": system,
            "os_release": platform.release(),
            "os_version": platform.version(),
            "architecture": platform.machine(),
            "python": os.sys.version,
            "total_memory_gb": (
                round(total_bytes / 1024**3, 2)
                if total_bytes is not None else None
            ),
            "available_memory_gb": (
                round(available_bytes / 1024**3, 2)
                if available_bytes is not None else None
            ),
            "memory_usage_percent": usage_percent,
            "project_root": str(self.root),
        }


def register_builtin_tools(registry, project_root):
    tools = RAHLBuiltinTools(project_root)

    registry.register(
        "list_directory",
        "List files and directories inside the approved project.",
        tools.list_directory,
        permission="read",
    )

    registry.register(
        "read_file",
        "Read a text file inside the approved project.",
        tools.read_file,
        permission="read",
    )

    registry.register(
        "write_file",
        "Create a new file without overwriting an existing file.",
        tools.write_file,
        permission="write",
        requires_approval=True,
    )

    registry.register(
        "delete_file",
        "Delete a file inside the approved project.",
        tools.delete_file,
        permission="delete",
        requires_approval=True,
    )

    registry.register(
        "system_information",
        "Inspect basic Python and operating-system information.",
        tools.system_information,
        permission="read",
    )

    return tools
