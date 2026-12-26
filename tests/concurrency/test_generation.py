"""Reject a read spanning a writer that restored the original bytes."""

from contextlib import redirect_stdout
import io
import json
from unittest.mock import patch

from scripts.guidelines import apply, cli, paths
from scripts.guidelines.models import Error, Plan
from tests.support.repository import PROJECT, GitDeployment


class GenerationTest(GitDeployment):
    def test_rollback_during_read(self):
        self.commit(self.src, "initial")
        self.deploy()
        preview = self.sync("--dry-run")
        self.assertEqual(preview["changes"], [])
        sync = ["sync", "--source", str(self.src)]
        for command in (
            ["validate"],
            [*sync, "--check"],
            [*sync, "--dry-run"],
            [*sync, "--apply", "--expect-plan", preview["plan_id"]],
            ["init", "--profile", "go-library", "--source", str(PROJECT), "--snapshot"],
        ):
            with self.subTest(command=command):
                self.check_reader(command)

    def check_reader(self, command):
        rel = ".agent-guidelines.toml"
        original = self.config.read_bytes()
        writer = Plan(self.root, "writer", [{"path": rel, "action": "update"}],
                      {rel: original}, {rel: b"temporary"}, {rel: self.config.stat().st_mode & 0o777})
        read = paths.read
        injected = False

        def rollback():
            self.assertEqual(self.config.read_bytes(), b"temporary")
            raise OSError("force rollback")

        def observe(root, name):
            nonlocal injected
            data = read(root, name)
            if not injected and root == self.root and name == rel:
                injected = True
                with self.assertRaises(Error) as caught:
                    apply.execute(root, "writer", lambda: writer, rollback)
                self.assertEqual(caught.exception.code, "E_IO")
                self.assertEqual(self.config.read_bytes(), original)
            return data

        output = io.StringIO()
        with redirect_stdout(output), patch.object(paths, "read", observe):
            status = cli.main([*command, "--target", str(self.root), "--json"])
        self.assertTrue(injected)
        result = json.loads(output.getvalue())
        self.assertEqual(status, 2, result)
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(result["diagnostics"], [{"code": "E_CHANGED", "reason": "plan_mismatch"}])
        self.assertIsNone(result["plan_id"])
        self.assertEqual(result["changes"], [])
