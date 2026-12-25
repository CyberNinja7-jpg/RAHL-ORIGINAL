import tempfile
import unittest

from pathlib import Path

from rahl.agent.registry import ToolRegistry
from rahl.agent.security import RAHLPermissions, PermissionDenied
from rahl.agent.executor import RAHLToolExecutor, ToolExecutionError
from rahl.agent.builtin_tools import register_builtin_tools


class TestRAHLToolSystem(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "audit.sqlite3"

        (self.root / "sample.txt").write_text(
            "RAHL test file",
            encoding="utf-8",
        )

        self.registry = ToolRegistry()
        self.permissions = RAHLPermissions()
        register_builtin_tools(self.registry, self.root)

        self.executor = RAHLToolExecutor(
            self.registry,
            self.permissions,
            self.database,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_builtin_tools_registered(self):
        self.assertIn("read_file", self.registry.names())
        self.assertIn("list_directory", self.registry.names())

    def test_read_file(self):
        result = self.executor.execute(
            "read_file",
            {"path": "sample.txt"},
        )

        self.assertEqual(result["result"], "RAHL test file")

    def test_list_directory(self):
        result = self.executor.execute(
            "list_directory",
            {"path": "."},
        )

        self.assertTrue(
            any(item["name"] == "sample.txt" for item in result["result"])
        )

    def test_path_traversal_rejected(self):
        with self.assertRaises(ToolExecutionError):
            self.executor.execute(
                "read_file",
                {"path": "../outside.txt"},
            )

    def test_absolute_path_rejected(self):
        with self.assertRaises(ToolExecutionError):
            self.executor.execute(
                "read_file",
                {"path": str(self.root / "sample.txt")},
            )

    def test_write_requires_approval(self):
        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "new.txt", "content": "Hello"},
            )

        self.assertFalse((self.root / "new.txt").exists())

    def test_write_with_approval(self):
        token = self.permissions.approve("write_file", {"path": "new.txt", "content": "Approved"})

        result = self.executor.execute(
            "write_file",
            {"path": "new.txt", "content": "Approved"},
            approval_token=token,
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            (self.root / "new.txt").read_text(encoding="utf-8"),
            "Approved",
        )

    def test_existing_file_cannot_be_overwritten(self):
        token = self.permissions.approve("write_file", {"path": "sample.txt", "content": "Overwrite"})

        with self.assertRaises(ToolExecutionError):
            self.executor.execute(
                "write_file",
                {"path": "sample.txt", "content": "Overwrite"},
                approval_token=token,
            )

        self.assertEqual(
            (self.root / "sample.txt").read_text(encoding="utf-8"),
            "RAHL test file",
        )

    def test_delete_requires_approval(self):
        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "delete_file",
                {"path": "sample.txt"},
            )

        self.assertTrue((self.root / "sample.txt").exists())

    def test_delete_with_approval(self):
        token = self.permissions.approve("delete_file", {"path": "sample.txt"})

        result = self.executor.execute(
            "delete_file",
            {"path": "sample.txt"},
            approval_token=token,
        )

        self.assertTrue(result["result"]["deleted"])
        self.assertFalse((self.root / "sample.txt").exists())

    def test_approval_cannot_be_reused(self):
        token = self.permissions.approve("write_file", {"path": "one.txt", "content": "One"})

        self.executor.execute(
            "write_file",
            {"path": "one.txt", "content": "One"},
            approval_token=token,
        )

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "two.txt", "content": "Two"},
                approval_token=token,
            )

    def test_approval_rejects_modified_arguments(self):
        approved = {"path": "one.txt", "content": "Approved"}
        token = self.permissions.approve("write_file", approved)

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "two.txt", "content": "Approved"},
                approval_token=token,
            )

        self.assertFalse((self.root / "two.txt").exists())

    def test_approval_rejects_modified_content(self):
        approved = {"path": "one.txt", "content": "Approved"}
        token = self.permissions.approve("write_file", approved)

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "one.txt", "content": "Changed"},
                approval_token=token,
            )

        self.assertFalse((self.root / "one.txt").exists())

    def test_modified_payload_invalidates_approval_token(self):
        approved = {"path": "one.txt", "content": "Approved"}
        token = self.permissions.approve("write_file", approved)

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "other.txt", "content": "Tampered"},
                approval_token=token,
            )

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                approved,
                approval_token=token,
            )

    def test_identical_payload_approval_executes_once(self):
        arguments = {"path": "exact.txt", "content": "Exact"}
        token = self.permissions.approve("write_file", arguments)

        result = self.executor.execute(
            "write_file",
            arguments,
            approval_token=token,
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            (self.root / "exact.txt").read_text(encoding="utf-8"),
            "Exact",
        )

    def test_approval_cannot_authorize_another_tool(self):
        token = self.permissions.approve("delete_file", {"path": "sample.txt"})

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "new.txt", "content": "Hello"},
                approval_token=token,
            )

    def test_unregistered_tool_rejected(self):
        with self.assertRaises(ToolExecutionError):
            self.executor.execute("arbitrary_shell", {})

    def test_denied_tool_rejected(self):
        self.permissions.deny_tool("read_file")

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "read_file",
                {"path": "sample.txt"},
            )

    def test_audit_log_records_success_and_rejection(self):
        self.executor.execute(
            "read_file",
            {"path": "sample.txt"},
        )

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "write_file",
                {"path": "new.txt", "content": "Denied"},
            )

        logs = self.executor.get_audit_log()

        self.assertGreaterEqual(len(logs), 2)
        self.assertIn(
            "rejected",
            [item["status"] for item in logs],
        )
        self.assertIn(
            "completed",
            [item["status"] for item in logs],
        )

    def test_duplicate_registration_rejected(self):
        with self.assertRaises(ValueError):
            self.registry.register(
                "read_file",
                "Duplicate",
                lambda: None,
            )

    def test_explicit_approval_is_single_use(self):
        token = self.permissions.approve("delete_file", {"path": "sample.txt"})

        self.permissions.revoke(token)

        with self.assertRaises(PermissionDenied):
            self.executor.execute(
                "delete_file",
                {"path": "sample.txt"},
                approval_token=token,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
