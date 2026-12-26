"""Interleave real CLI calls after publication of the first rule."""

from contextlib import contextmanager
import json
from select import select
import signal
import subprocess
import sys

from tests.support.assertions import check_records
from tests.support.repository import GitDeployment, PROJECT
from tests.support.snapshot import tree, git_state


WRITER = """
import sys
sys.path.insert(0, sys.argv.pop(1))
from guidelines import apply, cli

install = apply.install
installed = []

def pause(plan, rel, created):
    install(plan, rel, created)
    installed.append(rel)
    if len(installed) == 1:
        print(rel, flush=True)
        if sys.stdin.readline().strip() != "resume":
            raise RuntimeError("lost controller")
    if installed.count(rel) != 1:
        raise AssertionError(rel)

apply.install = pause
sys.exit(cli.main())
"""


class ProcessTest(GitDeployment):
    def setUp(self):
        super().setUp()
        self.commit(self.src, "source A")
        self.commit(self.root, "target")

    @contextmanager
    def paused(self, target, plan_id):
        args = [sys.executable, "-B", "-S", "-c", WRITER, PROJECT / "scripts",
                "sync", "--target", target, "--source", self.src, "--apply",
                "--expect-plan", plan_id, "--json"]
        with subprocess.Popen(args, cwd=target, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                self.assertTrue(select([proc.stdout], [], [], 30)[0], "writer timed out")
                self.assertEqual(proc.stdout.readline().strip(), self.rule.encode())
                self.assertTrue((target / self.rule).exists())
                self.assertFalse((target / self.lock).exists())
                yield proc
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=10)

    def completed(self, target, preview, before):
        run, = (target / ".working/agent-guidelines").glob("run-*")
        journal = json.loads((run / "journal.json").read_bytes())
        self.assertEqual(journal["target"], [target.stat().st_dev, target.stat().st_ino])
        self.assertEqual(journal["plan_id"], preview["plan_id"])
        after = {c["path"]: (target / c["path"]).read_bytes() for c in preview["changes"]}
        check_records(self, journal["files"], before, after)
        backups = {row["backup"]: before[row["path"]] for row in journal["files"]
                   if row["path"] in before}
        self.assertEqual({p.name: p.read_bytes() for p in (run / "before").iterdir()}, backups)
        status = json.loads((run / "status.json").read_bytes())
        self.assertEqual(status["state"], "completed")
        self.assertCountEqual(status["installed"], after.keys())
        self.cli("validate", root=target)

    def test_competing_cli(self):
        for trial in range(10):
            with self.subTest(trial=trial):
                target = self.temp / f"writer-{trial}"
                self.git(self.root, "worktree", "add", "-q", "-b", target.name, str(target))
                preview = self.sync("--dry-run", root=target)
                before = self.contents(target)
                with self.paused(target, preview["plan_id"]) as proc:
                    partial = tree(target)
                    busy = dict(root=target, expected=2, error=("E_BUSY", "active_writer"))
                    self.sync("--apply", "--expect-plan", preview["plan_id"], **busy)
                    self.sync("--check", **busy)
                    self.cli("validate", **busy)
                    self.assertEqual(tree(target), partial)
                    out, err = proc.communicate(b"resume\n", timeout=30)
                    self.assertEqual(proc.returncode, 0, (out, err))
                    self.assertEqual(json.loads(out)["changes"], preview["changes"])
                self.completed(target, preview, before)

    def test_interrupted_worktree(self):
        for trial in range(10):
            with self.subTest(trial=trial):
                left, right = [self.temp / f"{side}-{trial}" for side in ("left", "right")]
                for target in (left, right):
                    self.git(self.root, "worktree", "add", "-q", "-b", target.name, str(target))
                    (target / "staged").write_text(target.name)
                    self.git(target, "add", "staged")
                    (target / "staged").write_text("unstaged-" + target.name)
                    (target / "AGENTS.md").write_text(target.name + "\n")
                roots = (self.root, left, right)
                initial = {root: git_state(self.git, root) for root in roots}
                main = tree(self.root)
                preview = self.sync("--dry-run", root=right)
                before = self.contents(right)
                with self.paused(left, self.sync("--dry-run", root=left)["plan_id"]) as proc:
                    partial = tree(left)
                    self.sync("--apply", "--expect-plan", preview["plan_id"], root=right)
                    proc.kill()
                    self.assertEqual(proc.wait(timeout=10), -signal.SIGKILL)
                self.sync("--check", expected=3, error=("E_RECOVERY", "incomplete"), root=left)
                self.assertEqual(tree(left), partial)
                self.completed(right, preview, before)
                self.sync("--check", root=right)
                self.assertEqual(tree(self.root), main)
                for target in roots:
                    current = git_state(self.git, target)
                    for key in ("branch", "head", "index"):
                        self.assertEqual(initial[target][key], current[key])
                    if target != self.root:
                        self.assertEqual((target / "staged").read_text(), "unstaged-" + target.name)
