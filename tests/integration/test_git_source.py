import hashlib
import json
import os
from unittest.mock import patch

from scripts.guidelines import apply, plan, recovery, source, validate
from tests.support.snapshot import tree
from tests.support.repository import GitDeployment


class GitSourceTests(GitDeployment):
    def test_initial_commit_and_repeat(self):
        revision = self.commit(self.src, "A")
        self.deploy()
        files = self.contents()
        lock = json.loads(files[self.lock])
        self.assertEqual(lock["source"]["revision"], revision)
        self.assertEqual(lock["source"]["kind"], "git")
        self.assertEqual(lock["rules"], [dict(id="TST-001", source="rules/example.md",
                                             digest=hashlib.sha256(self.document.read_bytes()).hexdigest())])
        self.assertEqual(files[self.rule], b"# TST-001 First\n\n[A](../templates/workflows/example.md)\n")
        self.assertEqual(self.deploy()["changes"], [])
        self.assertEqual(self.contents(), files)

    def test_no_op_apply_skips_writes_and_replacements(self):
        self.commit(self.src, "A")
        self.deploy()
        before = tree(self.root)

        def build():
            return plan.build(self.root, self.src, False)

        for _ in range(3):
            fresh = build()
            self.assertEqual(fresh.changes, [])
            with (patch.object(recovery, "_write", wraps=recovery._write) as write,
                  patch.object(apply, "install", wraps=apply.install) as install,
                  patch.object(os, "replace", wraps=os.replace) as replace,
                  patch.object(os, "link", wraps=os.link) as link):
                apply.execute(self.root, fresh.plan_id, build, lambda: validate.validate(self.root))
                for operation in (write, install, replace, link):
                    operation.assert_not_called()
            self.assertEqual(tree(self.root), before)

    def test_no_head_never_falls_back_to_snapshot(self):
        before = tree(self.root)
        self.sync("--dry-run", expected=2, error=("E_SOURCE", "missing_source"))
        self.assertEqual(tree(self.root), before)
        self.sync("--dry-run", "--snapshot")

    def test_dirty_registered_and_unregistered_inputs(self):
        self.commit(self.src, "A")
        committed = source.load(self.src, False)
        self.document.write_text("# TST-001 Edited\n\nDirty\n")
        (self.src / "rules/unregistered.md").write_text("# Unknown\n")
        self.assertEqual(source.load(self.src, False), committed)
        local = source.load(self.src, True)
        self.assertEqual(local.kind, "snapshot")
        self.assertIsNone(local.revision)
        self.assertEqual(local.files, {**committed.files, "rules/example.md": self.document.read_bytes()})

    def test_committed_catalog_cannot_use_untracked_files(self):
        self.commit(self.src, "A")
        for path in (self.document, self.form):
            with self.subTest(path=path.name):
                rel = path.relative_to(self.src).as_posix()
                self.git(self.src, "rm", "-q", "--cached", rel)
                self.git(self.src, "commit", "-qm", "omit registered file")
                before = tree(self.root)
                result = self.sync("--dry-run", expected=2, error=("E_SOURCE", "missing_source"))
                self.assertEqual(result["diagnostics"][0]["path"], rel)
                self.assertEqual(tree(self.root), before)
                self.sync("--dry-run", "--snapshot")
                self.commit(self.src, "restore registered file")

    def test_detached_head_and_movement_during_lookup(self):
        first = self.commit(self.src, "A")
        original = source.load(self.src, False)
        self.document.write_text("# TST-001 Second\n\nB\n")
        self.form.write_text("# B\n")
        second = self.commit(self.src, "B")
        self.git(self.src, "checkout", "-q", "--detach", first)
        self.assertEqual(self.git(self.src, "branch", "--show-current"), b"")
        preview = self.sync("--dry-run")
        read_git = source._git

        def move_after_resolution(root, *args):
            data = read_git(root, *args)
            if args[-1] == "HEAD^{commit}":
                self.git(root, "checkout", "-q", "--detach", second)
            return data

        with patch.object(source, "_git", side_effect=move_after_resolution):
            self.assertEqual(source.load(self.src, False), original)
        self.assertEqual(source.load(self.src, False).revision, second)
        before = tree(self.root)
        self.sync("--apply", "--expect-plan", preview["plan_id"], expected=2,
                  error=("E_CHANGED", "plan_mismatch"))
        self.assertEqual(tree(self.root), before)
