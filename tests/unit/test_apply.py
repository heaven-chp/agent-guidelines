"""Exercise publication and rollback in a throwaway ignored worktree."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from guidelines import apply
from guidelines.models import Error, Plan


class TransactionTest(unittest.TestCase):
    def setUp(self):
        temp = ROOT / ".working/phase6"
        temp.mkdir(parents=True, exist_ok=True)
        work = TemporaryDirectory(dir=temp)
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env=env)
        (self.root / ".gitignore").write_text("/.working/\n")
        self.manual = self.root / "AGENTS.md"
        self.manual.write_bytes(b"original")
        self.manual.chmod(0o640)
        self.detail = ".agent-guidelines/rules/ABC-001.md"
        self.lock = ".agent-guidelines/lock.json"
        self.work = self.root / ".working/agent-guidelines"
        before = {self.lock: None, "AGENTS.md": b"original", self.detail: None}
        self.plan = Plan(self.root, "p",
                         [{"path": k, "action": "update" if v else "create"}
                          for k, v in before.items()], before,
                         {k: b"published" for k in before},
                         {self.lock: None, "AGENTS.md": 0o640, self.detail: None})

    def execute(self, verify=lambda: None):
        return apply.execute(self.root, "p", lambda: self.plan, verify)

    def assert_code(self, code, call):
        with self.assertRaises(Error) as raised:
            call()
        self.assertEqual(code, raised.exception.code)

    def test_apply_order_and_permissions(self):
        with patch.object(apply, "install", wraps=apply.install) as mock:
            self.execute()
        self.assertEqual([c.args[1] for c in mock.call_args_list],
                         [self.detail, "AGENTS.md", self.lock])
        self.assertEqual(stat.S_IMODE(self.manual.stat().st_mode), 0o640)
        self.assertEqual(self.manual.read_bytes(), b"published")
        apply.check_state(self.root)

    def test_reject_nonignored_recovery(self):
        (self.root / ".gitignore").write_bytes(b"")
        self.assert_code("E_CONFIG", self.execute)
        self.assertFalse(self.work.exists())

    def test_noop_and_mismatch(self):
        self.plan.changes.clear()
        self.execute()
        self.assert_code("E_CHANGED", lambda: apply.execute(
            self.root, "stale", lambda: self.plan, lambda: None))
        self.assertFalse(self.work.exists())

    def test_lock_and_incomplete_state(self):
        with apply._workspace(self.root, True):
            self.assert_code("E_BUSY", self.execute)
        (self.work / "orphan").mkdir()
        self.assert_code("E_RECOVERY", self.execute)

    def test_prepare_failure(self):
        with patch.object(apply.Journal, "prepare", side_effect=OSError()):
            self.assert_code("E_IO", self.execute)
        self.assertEqual(self.manual.read_bytes(), b"original")
        self.assertFalse((self.root / self.detail).exists())
        apply.check_state(self.root)

    def test_lockfile_failure(self):
        original = apply.install

        def fail(plan, rel, dirs):
            if rel == self.lock:
                raise OSError()
            original(plan, rel, dirs)

        with patch.object(apply, "install", fail):
            self.assert_code("E_IO", self.execute)
        self.assertEqual(self.manual.read_bytes(), b"original")
        self.assertEqual(stat.S_IMODE(self.manual.stat().st_mode), 0o640)
        self.assertFalse((self.root / ".agent-guidelines").exists())
        apply.check_state(self.root)

    def test_preserve_external_edit(self):
        def external():
            self.manual.write_bytes(b"external")

        self.assert_code("E_RECOVERY", lambda: self.execute(external))
        self.assertEqual(self.manual.read_bytes(), b"external")
        self.assertFalse((self.root / self.detail).exists())
        self.assert_code("E_RECOVERY", self.execute)

    def test_cleanup_failure_after_publication(self):
        detail = self.root / self.detail
        detail.parent.mkdir(parents=True)
        with patch("guidelines.recovery.os.unlink", side_effect=OSError()):
            self.assert_code("E_RECOVERY", self.execute)
        run = next(self.work.glob("run-*"))
        status = json.loads((run / "status.json").read_bytes())
        self.assertEqual(status["state"], "incomplete")
        self.assertIn(self.detail, status["installed"])
        self.assertIn(self.detail, status["pending"])
        temp = next(detail.parent.glob(".guide-*"))
        self.assertTrue(temp.samefile(detail))
        self.assertIn(str(temp.relative_to(self.root)), status["pending"])
        self.assertEqual((run / "before/1").read_bytes(), b"original")
        self.assertEqual(stat.S_IMODE((run / "before/1").stat().st_mode), 0o600)
        self.assert_code("E_RECOVERY", self.execute)

    def test_block_symlink(self):
        (self.root / ".working").symlink_to(self.root)
        self.assert_code("E_CONFIG", self.execute)
        self.assertFalse((self.root / "agent-guidelines").exists())

    def test_bad_status_and_journal_write_failure(self):
        with patch.object(apply.Journal, "status", side_effect=OSError()):
            self.assert_code("E_RECOVERY", self.execute)
        self.assertEqual(self.manual.read_bytes(), b"original")
        self.assertFalse((self.root / self.detail).exists())
        run = next(self.work.glob("run-*"))
        (run / "status.json").write_bytes(b"\xff")
        self.assert_code("E_RECOVERY", self.execute)

    def test_new_directories_with_unresolved_entries_remain_pending(self):
        with patch("guidelines.recovery.os.unlink", side_effect=OSError()):
            self.assert_code("E_RECOVERY", self.execute)
        run = next(self.work.glob("run-*"))
        pending = json.loads((run / "status.json").read_bytes())["pending"]
        self.assertIn(".agent-guidelines/rules", pending)
        self.assertIn(".agent-guidelines", pending)
        self.assertEqual(self.manual.read_bytes(), b"original")
