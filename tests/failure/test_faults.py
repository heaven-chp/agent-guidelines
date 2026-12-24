"""Handled failures before, during and after publication."""

from dataclasses import replace as changed_plan
import os
from unittest.mock import patch

from scripts.guidelines import apply, plan, recovery, render, validate
from tests.support.repository import PROJECT
from tests.support.faults import AGENTS, CLAUDE, CONFIG, Transaction, observed, read_json


class FaultTest(Transaction):
    def assert_restored(self):
        self.assertEqual(observed(self.root), self.before)
        apply.check_state(self.root)

    def test_f01_f02_read(self):
        original = os.open
        for leaf, error in ((CONFIG, PermissionError), ("catalog.toml", FileNotFoundError)):
            with self.subTest(path=leaf):
                hits = []

                def missing(name, *args, **kwargs):
                    if name == leaf:
                        hits.append(name)
                        raise error()
                    return original(name, *args, **kwargs)

                with patch.object(os, "open", missing):
                    result = self.invoke("E_IO" if leaf == CONFIG else "E_SOURCE")
                self.assertEqual(result["diagnostics"][0]["reason"],
                                 "read" if leaf == CONFIG else "missing_source")
                self.assertEqual(hits, [leaf])
                self.assertFalse(self.base.exists())
                self.assert_restored()

    def test_f03_f04_candidates(self):
        for owner, method in ((render, "documents"), (plan, "digest")):
            with self.subTest(step=method), patch.object(owner, method, side_effect=OSError()) as fault:
                self.invoke("E_IO")
                fault.assert_called_once()
                self.assertFalse(self.base.exists())
                self.assert_restored()

    def test_f05_f06_busy_and_stale(self):
        with apply._workspace(self.root, True):
            self.invoke("E_BUSY")
        changed = changed_plan(self.plan, plan_id="0" * 64)
        with patch.object(plan, "build", side_effect=[self.plan, changed]) as rebuild:
            self.invoke("E_CHANGED")
            self.assertEqual(rebuild.call_count, 2)
        self.assertEqual(list(self.base.glob("run-*")), [])
        self.assert_restored()

    def test_f07_no_status(self):
        with patch.object(recovery.Journal, "status", side_effect=OSError()) as fault:
            self.invoke("E_RECOVERY")
        self.assertEqual([call.args[0] for call in fault.call_args_list], ["prepared", "restored"])
        self.assertFalse((self.run_path() / "status.json").exists())
        self.assertEqual(observed(self.root), self.before)
        self.blocked()

    def test_f08_backup(self):
        original = recovery._write
        hits = []

        def fail(path, data):
            if path.parent.name == "before":
                hits.append(data)
                raise OSError()
            original(path, data)

        with patch.object(recovery, "_write", fail):
            self.invoke("E_IO")
        self.assertEqual(hits, [self.plan.before[AGENTS]])
        self.assert_restored()

    def test_f09_temporary(self):
        real_open = os.fdopen
        for operation in ("open", "write", "fsync"):
            with self.subTest(operation=operation):
                hits = []

                def fail(*args, **kwargs):
                    hits.append(operation)
                    raise OSError()

                def broken_file(*args, **kwargs):
                    file = real_open(*args, **kwargs)
                    file.write = fail
                    return file

                def inject(candidate, rel, dirs):
                    with recovery.parent(candidate.root, rel, dirs) as (fd, name):
                        fault = (patch.object(os, "fdopen", broken_file) if operation == "write"
                                 else patch.object(os, operation, fail))
                        with fault:
                            recovery.replace(fd, name, rel, None, None, candidate.after[rel], 0o644)

                with patch.object(apply, "install", inject):
                    self.invoke("E_IO")
                self.assertEqual(hits, [operation])
                self.assert_restored()

    def exercise_positions(self, only=None):
        status = recovery.Journal.status
        install = apply.install
        for index, path in enumerate(self.order):
            if only and path != only:
                continue
            for after in (False, True):
                with self.subTest(path=path, after=after):
                    hits = []

                    def before(candidate, rel, dirs):
                        if not after and rel == path:
                            hits.append(rel)
                            raise OSError()
                        install(candidate, rel, dirs)

                    def progress(journal, state, *args):
                        if after and state == "applying" and journal.installed[-1] == path:
                            hits.append(path)
                            raise OSError()
                        status(journal, state, *args)

                    with patch.object(apply, "install", before), \
                            patch.object(recovery.Journal, "status", progress), \
                            patch.object(recovery, "replace", wraps=recovery.replace) as replace:
                        self.invoke("E_IO")
                    self.assertEqual(hits, [path])
                    done = self.order[:index + int(after)]
                    self.assertEqual([c.args[2] for c in replace.call_args_list], done + done[::-1])
                    self.assert_restored()
                    run = self.run_path()
                    self.assertEqual(read_json(run / "status.json"),
                                     dict(state="restored", installed=done, pending=[]))
                    run.rename(self.temp / f"restored-{index}-{after}")

    def test_f10_f14_create(self):
        (self.root / AGENTS).unlink()
        self.preview()
        self.exercise_positions()

    def test_f12_insert(self):
        self.exercise_positions(only=AGENTS)

    def test_f10_f14_update(self):
        self.seed_previous()
        self.exercise_positions()

    def test_f13_manual(self):
        manual = self.root / CLAUDE
        manual.write_bytes(b"@AGENTS.md\r\n")
        self.plan = plan.build(self.root, PROJECT, True)
        self.assertNotIn(CLAUDE, self.plan.after)
        self.before = observed(self.root)
        with patch.object(validate, "validate", side_effect=OSError()) as fault:
            self.invoke("E_IO")
        fault.assert_called_once()
        self.assert_restored()

    def test_f15_verify(self):
        with patch.object(validate, "validate", side_effect=OSError()) as fault:
            self.invoke("E_IO")
        fault.assert_called_once()
        self.assert_restored()

    def test_f16_completion(self):
        status = recovery.Journal.status
        hits = []

        def fail(journal, state, *args):
            if state == "completed":
                hits.append(state)
                raise OSError()
            status(journal, state, *args)

        with patch.object(recovery.Journal, "status", fail):
            self.invoke("E_IO")
        self.assertEqual(hits, ["completed"])
        self.assertEqual(read_json(self.run_path() / "status.json")["state"], "restored")
        self.assert_restored()
