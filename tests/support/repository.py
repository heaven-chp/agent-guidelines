"""Private Git repositories for integration tests."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[2]


class Sandbox(unittest.TestCase):
    def setUp(self):
        super().setUp()
        base = PROJECT / ".working" / "phase7"
        self.assertEqual(base.resolve(), base)
        base.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(dir=base))
        home = self.temp / "home"
        home.mkdir()
        self.enterContext(patch.dict(os.environ, {
            "PATH": os.defpath, "HOME": str(home), "TMPDIR": str(self.temp),
            "XDG_CONFIG_HOME": str(home / ".config"), "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "",
            "GIT_CEILING_DIRECTORIES": str(self.temp),
        }, clear=True))
        self.root = self.temp / "target"
        self.init_repo(self.root)

    def run(self, result=None):
        # Preserve failures, including subtest and cleanup errors.
        result = self.defaultTestResult() if result is None else result
        counts = len(result.failures), len(result.errors)
        super().run(result)
        if hasattr(self, "temp"):
            if counts == (len(result.failures), len(result.errors)):
                shutil.rmtree(self.temp)
            else:
                print(f"Preserved test repository: {self.temp}", file=sys.stderr)
        return result

    def git(self, root, *args):
        self.assertIn(self.temp, root.resolve().parents)
        return subprocess.check_output(["git", *args], cwd=root, timeout=30)

    def init_repo(self, root):
        root.mkdir()
        self.git(root, "init", "-q", "-b", "main", "--template=")
        self.git(root, "config", "user.name", "Test")
        self.git(root, "config", "user.email", "test@example.invalid")
        self.git(root, "config", "core.hooksPath", os.devnull)
        (root / ".gitignore").write_text("/.working/\n")

    def commit(self, root, message):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-qm", message)
        return self.git(root, "rev-parse", "HEAD").decode().strip()


class GitDeployment(Sandbox):
    """Two live repositories with a minimal, independently specified catalog."""

    rule = ".agent-guidelines/rules/TST-001.md"
    template = ".agent-guidelines/templates/workflows/example.md"
    lock = ".agent-guidelines/lock.json"

    def setUp(self):
        super().setUp()
        self.src = self.temp / "source"
        self.init_repo(self.src)
        self.config = self.root / ".agent-guidelines.toml"
        self.prepare_config()
        version = tomllib.loads(self.config.read_text())["guidelines_version"]
        self.catalog = self.src / "catalog.toml"
        self.catalog.write_text(f"""schema_version = 1
version = "{version}"
templates = ["templates/workflows/example.md"]

[[rules]]
id = "TST-001"
source = "rules/example.md"
selector = "common"
level = "MUST"
mode = "link"
when = "Test"
order = 1
""")
        self.document = self.src / "rules/example.md"
        self.document.parent.mkdir()
        self.document.write_text("# TST-001 First\n\n[A](../templates/workflows/example.md)\n")
        self.form = self.src / "templates/workflows/example.md"
        self.form.parent.mkdir(parents=True)
        self.form.write_text("# Example\n")

    def prepare_config(self):
        shutil.copytree(PROJECT / "tests/fixtures/go-library/input", self.root,
                        dirs_exist_ok=True)

    def cli(self, *args, expected=0, error=None, root=None, script=PROJECT / "scripts/guide.py"):
        target = root or self.root
        proc = subprocess.run([sys.executable, "-B", "-S", script, *args,
                               "--target", target, "--json"], cwd=target,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, expected, (proc.stdout, proc.stderr))
        result = json.loads(proc.stdout)
        self.assertEqual(result["exit_code"], expected)
        self.assertEqual([(d["code"], d["reason"]) for d in result["diagnostics"]],
                         [error] if error else [])
        return result

    def sync(self, *args, **kwargs):
        return self.cli("sync", "--source", self.src, *args, **kwargs)

    def deploy(self):
        preview = self.sync("--dry-run")
        applied = self.sync("--apply", "--expect-plan", preview["plan_id"])
        self.assertEqual(preview["changes"], applied["changes"])
        self.cli("validate")
        return applied

    def contents(self, root=None):
        root = root or self.root
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                if ".git" not in p.relative_to(root).parts and p.is_file()}
