"""External changes at specific boundaries of an apply operation."""

import json
import os
from unittest.mock import patch

from scripts.guidelines import apply, recovery, plan, validate
from scripts.guidelines.models import Error, Plan
from tests.support.repository import Sandbox, GitDeployment


class ExternalEditTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.rel = ".agent-guidelines/rules/APR-001.md"
        self.path = self.root / self.rel
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"old")
        self.path.chmod(0o640)
        self.plan = Plan(self.root, "original", [{"path": self.rel, "action": "update"}],
                         {self.rel: b"old"}, {self.rel: b"new"}, {self.rel: 0o640})

    def execute(self):
        def build():
            if self.path.read_bytes() != b"old":
                raise Error("E_CHANGED", "plan_mismatch")
            return self.plan

        apply.execute(self.root, "original", build, lambda: None)

    def test_after_final_compare(self):
        compare = recovery.compare
        edited = []

        def inject(fd, name, rel, data, mode):
            compare(fd, name, rel, data, mode)
            if rel == self.rel and not edited:
                self.path.write_bytes(b"external")
                edited.append(rel)

        result = "success"
        with patch.object(recovery, "compare", inject):
            try:
                self.execute()
            except Error as exc:
                result = exc.code
        self.assertEqual(edited, [self.rel])
        self.assertEqual(self.path.read_bytes(), b"external", result)
        self.assertIn(result, ("E_CHANGED", "E_RECOVERY"))

    def test_rollback_delete_after_compare(self):
        self.path.unlink()
        candidate = Plan(self.root, "original", [{"path": self.rel, "action": "create"}],
                         {self.rel: None}, {self.rel: b"new"}, {self.rel: None})
        self.assert_rollback_protects_edit(candidate)

    def test_rollback_replace_after_compare(self):
        self.assert_rollback_protects_edit(self.plan)

    def assert_rollback_protects_edit(self, candidate):
        compare = recovery.compare
        events = []

        def fail_verification():
            self.assertEqual(self.path.read_bytes(), b"new")
            events.append("verify")
            raise OSError("verification failed")

        def edit(fd, name, rel, data, mode):
            compare(fd, name, rel, data, mode)
            if rel == self.rel and data == b"new" and events == ["verify"]:
                self.path.write_bytes(b"external")
                events.append("edit")

        with patch.object(recovery, "compare", edit), self.assertRaises(Error) as error:
            apply.execute(self.root, "original", lambda: candidate, fail_verification)
        self.assertEqual(events, ["verify", "edit"])
        observed = self.path.read_bytes() if self.path.exists() else None
        self.assertEqual((observed, error.exception.code), (b"external", "E_RECOVERY"))
        status, = self.root.glob(".working/agent-guidelines/run-*/status.json")
        self.assertIn(self.rel, json.loads(status.read_bytes())["pending"])

    def test_missing_renameat2(self):
        before = self.path.stat()
        with patch.object(recovery.ctypes, "CDLL", return_value=object()) as libc, \
                self.assertRaises(Error) as caught:
            self.execute()
        libc.assert_called_once()
        self.assertEqual((caught.exception.code, caught.exception.reason), ("E_IO", "write"))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertEqual(self.path.stat().st_ino, before.st_ino)
        self.assertEqual(self.path.stat().st_mode, before.st_mode)
        apply.check_state(self.root)

    def test_exchange_conflict_keeps_both_edits(self):
        rename = recovery._rename
        displaced = []

        def two_writers(fd, src, dst, flags):
            self.assertEqual(src, self.path.name)
            self.assertEqual(flags, recovery._EXCHANGE)
            self.path.write_bytes(b"first")
            rename(fd, src, dst, flags)
            displaced.append(self.path.with_name(dst))
            self.path.write_bytes(b"second")

        with patch.object(recovery, "_rename", two_writers), self.assertRaises(Error) as caught:
            self.execute()
        self.assertEqual(caught.exception.code, "E_RECOVERY")
        other, = displaced
        self.assertEqual(other.read_bytes(), b"first")
        self.assertEqual(self.path.read_bytes(), b"second")
        status, = self.root.glob(".working/agent-guidelines/run-*/status.json")
        data = json.loads(status.read_bytes())
        self.assertEqual(data["state"], "incomplete")
        self.assertCountEqual(data["pending"], [self.rel, other.relative_to(self.root).as_posix()])
        with self.assertRaises(Error) as blocked:
            apply.check_state(self.root)
        self.assertEqual(blocked.exception.code, "E_RECOVERY")

    def test_parent_redirect_after_compare(self):
        outsider = self.temp / "outside"
        outsider.mkdir()
        victim = outsider / self.path.name
        victim.write_bytes(b"unrelated")
        compare = recovery.compare
        moved = self.temp / "moved"

        def redirect(fd, name, rel, data, mode):
            compare(fd, name, rel, data, mode)
            if rel == self.rel and not moved.exists():
                self.path.parent.rename(moved)
                self.path.parent.symlink_to(outsider)

        with patch.object(recovery, "compare", redirect), self.assertRaises(Error) as error:
            self.execute()
        self.assertTrue(self.path.parent.is_symlink())
        self.assertEqual(victim.read_bytes(), b"unrelated")
        self.assertIn(error.exception.code, ("E_RECOVERY", "E_CHANGED"))
        if (moved / self.path.name).read_bytes() != b"old":
            self.assertEqual(error.exception.code, "E_RECOVERY")


class InputChangeTest(GitDeployment):
    def setUp(self):
        super().setUp()
        self.commit(self.src, "source A")
        self.manual = self.root / "AGENTS.md"
        self.original = self.manual.read_bytes()
        self.preview = self.build()

    def build(self):
        return plan.build(self.root, self.src, False)

    def execute_preview(self):
        return apply.execute(self.root, self.preview.plan_id, self.build,
                             lambda: validate.validate(self.root))

    def test_change_before_publication(self):
        for stage in ("preview", "lock", "backup", "compare"):
            with self.subTest(stage=stage):
                self.manual.write_bytes(self.original)
                edited = []

                def edit():
                    self.manual.write_bytes(b"external")
                    edited.append(stage)

                def build():
                    if stage == "lock" and (self.root / ".working").exists():
                        # Only the rebuild is inside the exclusive lock.
                        try:
                            apply.check_state(self.root)
                        except Error as exc:
                            self.assertEqual(exc.code, "E_BUSY")
                            edit()
                    return self.build()

                prepare = recovery.Journal.prepare
                compare = recovery.compare

                def backup(journal, candidate, order):
                    prepare(journal, candidate, order)
                    if stage == "backup":
                        edit()

                def check(fd, name, rel, data, mode):
                    if stage == "compare" and rel == self.manual.name and not edited:
                        edit()
                    compare(fd, name, rel, data, mode)

                if stage == "preview":
                    edit()
                with patch.object(recovery.Journal, "prepare", backup), \
                        patch.object(recovery, "compare", check), self.assertRaises(Error) as caught:
                    apply.execute(self.root, self.preview.plan_id, build,
                                  lambda: validate.validate(self.root))
                self.assertEqual(edited, [stage])
                self.assertEqual((caught.exception.code, caught.exception.reason),
                                 ("E_CHANGED", "plan_mismatch"))
                self.assertEqual(self.manual.read_bytes(), b"external")
                self.assertFalse((self.root / ".agent-guidelines").exists())
                apply.check_state(self.root)

    def test_aliases(self):
        victim = self.temp / "outside"
        victim.write_bytes(self.original)
        for link in (self.manual.symlink_to, self.manual.hardlink_to):
            with self.subTest(link=link.__name__):
                self.manual.unlink()
                link(victim)
                with self.assertRaises(Error) as caught:
                    self.execute_preview()
                self.assertEqual((caught.exception.code, caught.exception.reason),
                                 ("E_CONFIG", "invalid_path"))
                self.assertEqual(victim.read_bytes(), self.original)
                self.assertTrue(self.manual.samefile(victim))
                self.assertFalse((self.root / ".working").exists())

    def test_permissions(self):
        if os.geteuid() == 0:
            self.skipTest("requires a user subject to Unix permissions")
        for path, mode, reason in ((self.manual, 0, "read"), (self.root, 0o555, "write")):
            with self.subTest(reason=reason):
                original_mode = path.stat().st_mode & 0o777
                try:
                    path.chmod(mode)
                    with self.assertRaises(Error) as caught:
                        self.execute_preview()
                    self.assertEqual((caught.exception.code, caught.exception.reason), ("E_IO", reason))
                finally:
                    path.chmod(original_mode)
                self.assertEqual(self.manual.read_bytes(), self.original)
                self.assertFalse((self.root / ".working").exists())
