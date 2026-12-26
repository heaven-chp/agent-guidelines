"""K01–K12. SIGKILL interrupts the actual CLI transaction, including rollback."""

from contextlib import ExitStack
import fcntl
from unittest.mock import patch

from scripts.guidelines import apply, plan, recovery, validate
from tests.support.faults import AGENTS, CLAUDE, LOCK, MANUAL, Transaction, digest, observed, read_json
from tests.support.process import kill_at
from tests.support.repository import PROJECT


class InterruptTest(Transaction):
    def interrupt(self, point, stop):
        def hook(owner, name, event, *, after=False):
            original = getattr(owner, name)

            def wrapped(*args, **kwargs):
                if after:
                    result = original(*args, **kwargs)
                if event(*args, **kwargs):
                    stop(point)
                return result if after else original(*args, **kwargs)

            stack.enter_context(patch.object(owner, name, wrapped))

        with ExitStack() as stack:
            if point == "K01":
                hook(fcntl, "flock", lambda fd, op: op & fcntl.LOCK_EX, after=True)
            elif point == "K02":
                hook(recovery.Journal, "__init__", lambda *args: True, after=True)
            elif point == "K03":
                def partial(path, data):
                    if path.parent.name == "before":
                        path.write_bytes(data[:1])
                        return True
                    return False

                hook(recovery, "_write", partial)
            elif point == "K04":
                hook(apply, "install", lambda *args: True)
            elif point in self.positions:
                target = self.order[self.positions[point] - 1]
                hook(apply, "install", lambda plan, rel, dirs: rel == target, after=True)
            elif point == "K10":
                hook(validate, "inspect", lambda *args: (self.root / LOCK).exists())
            elif point == "K11":
                stack.enter_context(patch.object(validate, "validate", side_effect=OSError(point)))
                hook(recovery, "replace", lambda fd, name, rel, old, mode, new, perm:
                     rel == LOCK and new is None, after=True)
            elif point == "K12":
                hook(recovery.Journal, "status", lambda journal, state, *args: state == "completed",
                     after=True)
            self.invoke()

    def check_files(self, run, count):
        journal = read_json(run / "journal.json")
        self.assertEqual([item["path"] for item in journal["files"]], self.order)
        for index, item in enumerate(journal["files"]):
            rel = item["path"]
            self.assertEqual(item["before"], digest(self.plan.before[rel]))
            self.assertEqual(item["after"], digest(self.plan.after[rel]))
            path = self.root / rel
            current = path.read_bytes() if path.exists() else None
            self.assertEqual(digest(current), item["after" if index < count else "before"], rel)
        manual = (self.root / AGENTS).read_bytes()
        self.assertTrue(manual.startswith(b"# Project\n") and manual.endswith(b"Local instructions.\n"))
        self.assertEqual(b"<!-- agent-guidelines:begin" in manual, count > self.order.index(AGENTS))
        if count > self.order.index(CLAUDE):
            self.assertEqual((self.root / CLAUDE).read_bytes(), b"@AGENTS.md\n")

    def check_interruption(self, point):
        total = len(self.order)
        self.positions = dict(K05=1, K06=total // 2, K07=total - 2, K08=total - 1, K09=total)
        kill_at(self, point, lambda stop: self.interrupt(point, stop))
        self.assertTrue((self.base / "apply.lock").is_file())
        if point == "K01":
            self.assertEqual(list(self.base.glob("run-*")), [])
            self.assertEqual(observed(self.root), self.before)
            self.assertEqual(self.invoke()["status"], "applied")
            return
        run = self.run_path()
        if point in ("K02", "K03"):
            self.assertFalse((run / "status.json").exists())
            self.assertEqual(observed(self.root), self.before)
            if point == "K03":
                backup, = (run / "before").iterdir()
                self.assertEqual(backup.read_bytes(), MANUAL[:1])
            self.blocked()
            return
        count = self.positions.get(point, {"K04": 0, "K11": total - 1}.get(point, total))
        self.check_files(run, count)
        status = read_json(run / "status.json")
        progress = count - 1 if point in self.positions else total if point == "K11" else count
        self.assertEqual(status["installed"], self.order[:progress])
        if point == "K12":
            self.assertEqual(status["state"], "completed")
            validate.validate(self.root)
            before = observed(self.root, include_work=True)
            with patch.object(apply, "install", side_effect=AssertionError("duplicate")):
                self.assertEqual(self.invoke(plan_id=plan.build(self.root, PROJECT, True).plan_id)["status"], "ok")
            self.assertEqual(before, observed(self.root, include_work=True))
        else:
            self.assertEqual(status["state"], "prepared" if progress == 0 else "applying")
            self.blocked()

    def test_interruptions(self):
        for number in range(1, 13):
            point = f"K{number:02}"
            for trial in range(3):
                with self.subTest(point=point, trial=trial):
                    root = self.temp / f"{point}-{trial}"
                    self.init_repo(root)
                    self.prepare(root)
                    self.check_interruption(point)
