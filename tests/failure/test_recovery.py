"""Rollback faults, interrupted runs and manual recovery prerequisites."""

import json
import os
from unittest.mock import patch

from scripts.guidelines import diagnostics, recovery, validate
from tests.support.faults import AGENTS, LOCK, MANUAL, Transaction, digest, observed, read_json


class RecoveryTest(Transaction):
    def fail_restore(self, edit=None):
        first = OSError("verification failed")
        replace = recovery.replace
        hits = []

        def verify(root):
            if edit == "before":
                (root / AGENTS).write_bytes(b"external")
            raise first

        def restore(fd, name, rel, old, mode, new, perm):
            if rel == AGENTS and new == MANUAL:
                hits.append(rel)
                if edit == "during":
                    (self.root / AGENTS).write_bytes(b"external")
                elif edit is None:
                    raise OSError("restore failed")
            return replace(fd, name, rel, old, mode, new, perm)

        with patch.object(validate, "validate", verify), patch.object(recovery, "replace", restore), \
                patch.object(diagnostics, "result", wraps=diagnostics.result) as report:
            result = self.invoke("E_RECOVERY")
        self.assertIs(report.call_args.kwargs["error"].__cause__, first)
        self.assertEqual(hits, [AGENTS])
        self.assertEqual(result["diagnostics"][0]["path"], AGENTS)
        status = read_json(self.run_path() / "status.json")
        self.assertEqual((status["state"], status["pending"]), ("incomplete", [AGENTS]))
        expected = self.before.copy()
        path = self.root / AGENTS
        expected[path.relative_to(self.root)] = (self.before[path.relative_to(self.root)][0],
                                                  b"external" if edit else self.plan.after[AGENTS])
        self.assertEqual(observed(self.root), expected)
        self.blocked()

    def test_f17_and_manual_resume(self):
        self.fail_restore()
        run = self.run_path()
        self.assertTrue(self.backup_matches(run))
        (self.root / AGENTS).write_bytes(self.backup(run).read_bytes())
        self.assertEqual(observed(self.root), self.before)
        self.blocked()
        # The simulated operator keeps the incident files outside the live runs.
        run.rename(self.temp / "resolved")
        self.assertEqual(self.invoke()["status"], "applied")
        validate.validate(self.root)

    def test_external_after_install(self):
        self.fail_restore("before")

    def test_external_during_restore(self):
        self.fail_restore("during")

    def test_f18_cleanup(self):
        unlink = os.unlink
        hits = []

        def fail(name, **kwargs):
            if name.startswith(".guide-"):
                hits.append(name)
                raise OSError()
            unlink(name, **kwargs)

        with patch.object(os, "unlink", fail):
            self.invoke("E_RECOVERY")
        temp, = hits
        target = self.root / self.order[0]
        temporary = target.with_name(temp)
        self.assertTrue(temporary.samefile(target))
        self.assertEqual(target.read_bytes(), self.plan.after[self.order[0]])
        status = read_json(self.run_path() / "status.json")
        self.assertEqual(status["state"], "incomplete")
        for path in (target, temporary):
            self.assertIn(path.relative_to(self.root).as_posix(), status["pending"])
        self.blocked()

    def backup(self, run):
        return run / "before" / str(self.order.index(AGENTS))

    def backup_matches(self, run):
        # Independent operator check. The CLI does not replay stale journals.
        info = self.root.stat()
        journal = read_json(run / "journal.json")
        item = journal["files"][self.order.index(AGENTS)]
        backup = self.backup(run)
        return (journal["target"] == [info.st_dev, info.st_ino]
                and journal["plan_id"] == self.plan.plan_id
                and item["path"] == AGENTS and item["backup"] == backup.name
                and backup.is_file() and digest(backup.read_bytes()) == item["before"] == digest(MANUAL)
                and digest((self.root / AGENTS).read_bytes()) == item["after"])

    def test_backup_preconditions(self):
        self.fail_restore()
        run = self.run_path()
        self.assertTrue(self.backup_matches(run))
        record = run / "journal.json"
        original = read_json(record)
        backup = self.backup(run)
        for error in ("missing", "altered", "foreign"):
            with self.subTest(error=error):
                if error == "missing":
                    backup.unlink()
                elif error == "altered":
                    backup.write_bytes(b"wrong")
                else:
                    info = self.temp.stat()
                    record.write_text(json.dumps(original | {"target": [info.st_dev, info.st_ino]}))
                self.assertFalse(self.backup_matches(run))
                self.blocked()
                backup.write_bytes(MANUAL)

    def test_invalid_status(self):
        self.invoke()
        path = self.run_path() / "status.json"
        for data in (None, b"{", b"{}", b'{"state":"unknown","installed":[],"pending":[]}'):
            with self.subTest(status=data):
                if data is None:
                    path.unlink()
                else:
                    path.write_bytes(data)
                self.blocked()

    def test_contradictory_status(self):
        self.invoke()
        path = self.run_path() / "status.json"
        original = read_json(path)
        for state in ("completed", "restored"):
            for field in ("installed", "pending", "unresolved"):
                with self.subTest(state=state, error=field):
                    status = original | {"state": state}
                    if field == "unresolved":
                        status["pending"] = [LOCK]
                    else:
                        del status[field]
                    path.write_text(json.dumps(status))
                    self.blocked()

    def test_incomplete_progress(self):
        self.invoke()
        path = self.run_path() / "status.json"
        status = read_json(path)
        self.assertEqual(status["installed"].pop(), LOCK)
        path.write_text(json.dumps(status))
        self.blocked()
