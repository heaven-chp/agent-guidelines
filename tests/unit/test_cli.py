import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.guidelines import cli
from scripts.guidelines.diagnostics import result
from scripts.guidelines.models import Error

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts/guide.py"


class Commands(unittest.TestCase):
    def setUp(self):
        parent = ROOT / ".working/phase6/cli"
        parent.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_json(self, args, expected):
        proc = subprocess.run([sys.executable, "-B", "-S", CLI, *args, "--json"],
                              cwd=self.root, capture_output=True, text=True)
        self.assertFalse(proc.stderr)
        self.assertEqual(proc.returncode, expected, proc.stdout)
        self.assertNotIn("DONOTPRINT", proc.stdout)
        self.assertNotIn(str(self.root), proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["exit_code"], expected)
        self.assertEqual(set(data), {"command", "mode", "status", "plan_id",
                                     "changes", "diagnostics", "exit_code"})
        return data

    def test_invalid_options(self):
        base = ["sync", "--source", ROOT, "--target", self.root]
        for options in ([], ["--apply"], ["--apply", "--expect-plan", "DONOTPRINT"],
                        ["--check", "--apply"], ["--check", "--expect-plan", "a"*64],
                        ["--check", "--force"]):
            with self.subTest(options=options):
                data = self.run_json(base + options, 2)
                self.assertEqual(data["diagnostics"][0]["reason"], "invalid_arguments")

    def test_preview_and_check(self):
        options = ["--source", ROOT, "--target", self.root, "--snapshot"]
        init = ["init", *options, "--profile", "self"]
        first = self.run_json(init, 0)
        second = self.run_json(init + ["--name", "new"], 0)
        self.assertNotEqual(first["plan_id"], second["plan_id"])
        response = self.run_json(init + ["--apply", "--expect-plan", "0"*64], 2)
        self.assertEqual(response["diagnostics"][0]["code"], "E_CHANGED")
        self.assertEqual(list(self.root.iterdir()), [])
        rel = ".agent-guidelines.toml"
        (self.root / rel).write_bytes((ROOT / "tests/fixtures/self/input" / rel).read_bytes())
        dry = self.run_json(["sync", *options, "--dry-run"], 0)
        check = self.run_json(["sync", *options, "--check"], 1)
        self.assertEqual(dry["plan_id"], check["plan_id"])
        self.assertEqual(dry["changes"], check["changes"])
        self.assertEqual(list(self.root.iterdir()), [self.root / rel])

    def test_recovery_status(self):
        data = result("sync", "apply", error=Error("E_RECOVERY", "incomplete"))
        self.assertEqual((data["exit_code"], data["status"]), (3, "recovery-required"))

    def project(self):
        target = self.root / "target"
        target.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=target, env=env, check=True)
        (target / ".gitignore").write_text("/.working/\n")
        return target

    def test_end_to_end(self):
        target = self.project()
        src = self.root / "snapshot"
        src.mkdir()
        shutil.copyfile(ROOT / "catalog.toml", src / "catalog.toml")
        for component in ("governance", "agents", "rules", "workflows", "languages",
                          "project-types", "profiles", "templates"):
            shutil.copytree(ROOT / component, src / component)
        options = ["--target", target, "--source", src, "--snapshot"]
        init = ["init", *options, "--profile", "self", "--name", "sample"]
        preview = self.run_json(init, 0)
        cfg = target / ".agent-guidelines.toml"
        self.assertFalse(cfg.exists())
        init_result = self.run_json(init + ["--apply", "--expect-plan", preview["plan_id"]], 0)
        self.assertEqual(init_result["status"], "applied")
        self.assertIn('name = "sample"', cfg.read_text())
        sync = ["sync", *options]
        dry = self.run_json(sync + ["--dry-run"], 0)
        check = self.run_json(sync + ["--check"], 1)
        self.assertEqual(dry["plan_id"], check["plan_id"])
        applied = self.run_json(sync + ["--apply", "--expect-plan", dry["plan_id"]], 0)
        self.assertEqual(applied["changes"], dry["changes"])
        validate = ["validate", "--target", target]
        self.assertEqual(self.run_json(validate, 0)["status"], "ok")

        def state():
            return {p: p.stat().st_mtime_ns for p in target.rglob("*")}

        before = state()
        noop = self.run_json(sync + ["--dry-run"], 0)
        self.assertFalse(noop["changes"])
        self.assertEqual(self.run_json(sync + ["--check"], 0)["plan_id"], noop["plan_id"])
        repeat = sync + ["--apply", "--expect-plan", noop["plan_id"]]
        self.assertEqual(self.run_json(repeat, 0)["status"], "ok")
        self.assertEqual(before, state())

        agents = target / "AGENTS.md"
        agents.write_text(agents.read_text() + "manual\n")
        self.assertEqual(self.run_json(repeat, 2)["diagnostics"][0]["code"], "E_CHANGED")
        self.assertTrue(agents.read_text().endswith("manual\n"))
        doc = src / "rules/documentation.md"
        doc.write_text(doc.read_text() + "\nAdditional guidance.\n")
        self.assertEqual(self.run_json(validate, 0)["status"], "ok")
        self.assertEqual(self.run_json(sync + ["--check"], 1)["status"], "drift")

        interrupted = target / ".working/agent-guidelines/interrupted"
        interrupted.mkdir()
        (interrupted / "status.json").write_text('{"state":"applying"}')
        pending = self.run_json(validate, 3)
        self.assertEqual(pending["diagnostics"][0]["code"], "E_RECOVERY")

    def test_untracked_catalog_is_not_git_input(self):
        src = self.project()
        shutil.copyfile(ROOT / "catalog.toml", src / "catalog.toml")
        data = self.run_json(["init", "--profile", "self", "--target", self.root,
                              "--source", src], 2)
        self.assertEqual(data["diagnostics"][0]["code"], "E_SOURCE")
        self.assertEqual(data["diagnostics"][0]["reason"], "missing_source")

    def test_validate_rechecks_state(self):
        args = cli.parser().parse_args(["validate", "--target", str(self.root)])
        busy = Error("E_BUSY", "active_writer")
        with patch.object(cli.apply, "check_state", side_effect=[None, busy]) as state, \
                patch.object(cli.validate, "validate") as validate:
            with self.assertRaises(Error) as caught:
                cli.dispatch(args)
            self.assertIs(caught.exception, busy)
            validate.assert_called_once_with(self.root)
            self.assertEqual(state.call_count, 2)
