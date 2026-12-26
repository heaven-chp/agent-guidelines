"""Exercise real plans and recovery in isolated, disposable Git roots."""

import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .test_cases import AGENTS, CONFIG, LOCK, ROOT, TEMP, fixture, tree, variant_source, write
from guidelines import apply, plan, recovery, validate
from guidelines.models import Error


class TransactionTest(unittest.TestCase):
    def setUp(self):
        TEMP.mkdir(parents=True, exist_ok=True)
        work = TemporaryDirectory(dir=TEMP)
        self.addCleanup(work.cleanup)
        self.temp = Path(work.name)
        self.root = self.temp / "target"
        self.root.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=self.root, env=env, check=True)
        self.extra = {".gitignore": b"/.working/\n", "unrelated": b"keep"}
        self.before = fixture("go-library/input") | self.extra
        write(self.root, self.before)
        self.manual = self.root / AGENTS
        self.manual.chmod(0o640)
        self.work = self.root / ".working/agent-guidelines"
        self.source = ROOT
        self.preview = self.build()
        self.git = tree(self.root / ".git")

    def build(self):
        return plan.build(self.root, self.source, True)

    def execute(self):
        return apply.execute(self.root, self.preview.plan_id, self.build,
                             lambda: validate.validate(self.root))

    def assert_files(self, expected):
        actual = {p: data for p, data in tree(self.root).items()
                  if not p.startswith((".git/", ".working/"))}
        self.assertEqual(actual, expected)
        self.assertEqual(tree(self.root / ".git"), self.git)
        self.assertEqual(stat.S_IMODE(self.manual.stat().st_mode), 0o640)

    def test_apply_and_reapply(self):
        with patch.object(apply, "install", wraps=apply.install) as install:
            self.execute()
        paths = [call.args[1] for call in install.call_args_list]
        self.assertEqual(paths[-2:], [AGENTS, LOCK])
        self.assertEqual(len(paths), len(self.preview.changes))
        self.assert_files(fixture("go-library/expected") | self.extra)
        self.preview = self.build()
        self.assertEqual(self.preview.changes, [])
        times = {path: path.stat().st_mtime_ns for path in self.root.rglob("*")}
        self.execute()
        self.assertEqual(times, {path: path.stat().st_mtime_ns for path in self.root.rglob("*")})

    def test_rollback_reverse_order(self):
        real_install = apply.install
        installed = []

        def fail(candidate, rel, dirs):
            if rel == LOCK:
                raise OSError("record write")
            real_install(candidate, rel, dirs)
            installed.append(rel)

        with patch.object(apply, "install", fail), \
                patch.object(recovery, "replace", wraps=recovery.replace) as replace, \
                self.assertRaises(Error) as raised:
            self.execute()
        self.assertEqual(raised.exception.code, "E_IO")
        self.assertEqual(installed[-1], AGENTS)
        self.assertEqual([call.args[2] for call in replace.call_args_list],
                         installed + installed[::-1])
        self.assert_files(self.before)
        self.assertFalse((self.root / ".agent-guidelines").exists())
        apply.check_state(self.root)

    def test_external_write_blocks_recovery(self):
        real_install = apply.install

        def fail(candidate, rel, dirs):
            if rel == LOCK:
                self.manual.write_bytes(b"external change")
                raise OSError("record write")
            real_install(candidate, rel, dirs)

        with patch.object(apply, "install", fail), self.assertRaises(Error) as raised:
            self.execute()
        self.assertEqual(raised.exception.code, "E_RECOVERY")
        self.assertEqual(raised.exception.details["path"], AGENTS)
        self.assert_files(self.before | {AGENTS: b"external change"})
        status, = self.work.glob("*/status.json")
        self.assertIn(AGENTS, json.loads(status.read_bytes())["pending"])
        with self.assertRaises(Error) as blocked:
            self.execute()
        self.assertEqual(blocked.exception.code, "E_RECOVERY")

    def test_stale_inputs(self):
        self.source = variant_source(self.temp / "snapshot", {"FLW-001": {"when": "new"}})
        self.preview = self.build()
        for path in (self.manual, self.root / CONFIG, self.source / "catalog.toml"):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                with self.assertRaises(Error) as raised:
                    self.execute()
                self.assertEqual(raised.exception.code, "E_CHANGED")
                self.assertEqual(path.read_bytes(), original + b"\n")
                path.write_bytes(original)
                self.assert_files(self.before)
                self.assertFalse(self.work.exists())

    def test_changed_record_after_preview(self):
        write(self.root, fixture("go-library/expected"))
        self.preview = self.build()
        record = self.root / LOCK
        changed = record.read_bytes() + b"\n"
        record.write_bytes(changed)
        with self.assertRaises(Error) as raised:
            self.execute()
        self.assertEqual(raised.exception.code, "E_CHANGED")
        self.assertEqual(record.read_bytes(), changed)
        self.assertFalse(self.work.exists())

    def test_identical_unowned_collision(self):
        path = ".agent-guidelines/rules/APR-001.md"
        write(self.root, {path: self.preview.after[path]})
        with self.assertRaises(Error) as raised:
            self.build()
        self.assertEqual((raised.exception.code, raised.exception.reason),
                         ("E_OWNERSHIP", "collision"))

    def test_unowned_detail_cannot_mask_missing_reference(self):
        desired = fixture("go-library/expected")
        record = json.loads(desired[LOCK])
        path = ".agent-guidelines/rules/AGT-001.md"
        record["outputs"] = [item for item in record["outputs"] if item["path"] != path]
        write(self.root, desired | {LOCK: json.dumps(record).encode()})
        with self.assertRaises(Error) as raised:
            validate.validate(self.root)
        self.assertEqual(raised.exception.code, "E_OWNERSHIP")

    def test_independent_worktree_lock(self):
        other = self.temp / "other"
        other.mkdir()
        with apply._workspace(other, True):
            self.execute()
        self.assert_files(fixture("go-library/expected") | self.extra)

    def test_pending_only_keeps_generated_import_and_skips_writes(self):
        expected = fixture("empty-project/expected")
        expected[CONFIG] = expected[CONFIG].replace(b'["codex", "claude"]', b'["codex"]')
        write(self.root, expected)
        self.preview = self.build()
        self.execute()
        self.preview = self.build()
        self.assertEqual([(c["path"], c["action"]) for c in self.preview.changes],
                         [("CLAUDE.md", "remove-pending")])
        before = tree(self.root)
        self.execute()
        self.assertEqual(before, tree(self.root))
        self.assertEqual((self.root / "CLAUDE.md").read_bytes(), expected["CLAUDE.md"])
