"""Negative controls for the evidence used by isolated experiments."""

from contextlib import redirect_stderr
import io
import json
import os
import unittest

from tests.support.assertions import check_records
from tests.support.repository import PROJECT, Sandbox
from tests.support.snapshot import git_state, tree


class ControlTest(Sandbox):
    def test_private_environment(self):
        self.assertEqual(os.environ["HOME"], str(self.temp / "home"))
        self.assertEqual(os.environ["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(os.environ["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(os.environ["GIT_ALLOW_PROTOCOL"], "")
        self.assertEqual(self.git(self.root, "config", "core.hooksPath").strip(),
                         os.fsencode(os.devnull))
        self.assertEqual(self.git(self.root, "remote"), b"")
        self.assertNotIn(b"credential.", self.git(self.root, "config", "--list"))

    def test_cleanup_is_scoped(self):
        class Trial(Sandbox):
            def runTest(inner):
                self.assertTrue(inner.temp.is_relative_to(self.temp.parent))
                self.assertNotEqual(inner.temp, self.temp)
                (inner.root / "proof").write_bytes(b"test")
                if inner.fail_trial:
                    inner.fail("injected failure")

        trial = Trial()
        trial.fail_trial = True
        result = unittest.TestResult()
        with redirect_stderr(io.StringIO()):
            trial.run(result)
        self.assertEqual(len(result.failures), 1)
        proof = trial.root / "proof"
        self.assertEqual(proof.read_bytes(), b"test")
        # Keep this synthetic failure in the outer test's own cleanup scope.
        kept = self.temp / "synthetic"
        trial.temp.rename(kept)
        other = Trial()
        other.fail_trial = False
        self.assertTrue(other.run().wasSuccessful())
        self.assertFalse(other.temp.exists())
        self.assertEqual((kept / "target/proof").read_bytes(), b"test")

    def test_observe_changes(self):
        path = self.root / "example"
        path.write_bytes(b"one")
        path.chmod(0o644)
        self.commit(self.root, "initial")
        original = tree(self.root)["example"]
        git = git_state(self.git, self.root)
        path.write_bytes(b"two")
        current = tree(self.root)["example"]
        self.assertNotEqual(current.digest, original.digest)
        self.assertEqual(current.data, b"two")
        self.assertEqual(current.size, 3)
        self.assertEqual(git_state(self.git, self.root), git)
        self.git(self.root, "add", "example")
        self.assertNotEqual(git_state(self.git, self.root)["index"], git["index"])
        path.chmod(0o600)
        self.assertEqual(tree(self.root)["example"].mode, 0o600)
        path.unlink()
        path.symlink_to("absent")
        self.assertNotEqual(tree(self.root)["example"].kind, original.kind)
        (self.root / "folder").mkdir()
        self.assertIn("folder", tree(self.root))
        (self.root / "new").touch()
        self.assertEqual(git_state(self.git, self.root)["untracked"], b"new\0")

    def test_record_controls(self):
        record = dict(path="file", before=None,
                      after="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        expected = {"file": b"abc"}
        check_records(self, [record], {}, expected)
        for records, after in (([], {}), ([record], {"file": b"abd"}),
                               ([dict(record, after="0"*64)], expected)):
            with self.subTest(records=records), self.assertRaises(AssertionError):
                check_records(self, records, {}, after)

    def test_fixture_inventory(self):
        normal, variants = set(), set()
        for path in sorted((PROJECT / "tests/fixtures").glob("*/case.json")):
            case = json.loads(path.read_bytes())
            if "variants" not in case:
                normal.add(path.parent.name)
                self.assertTrue((path.parent / "input").is_dir())
                self.assertTrue((path.parent / "expected").is_dir())
            else:
                for variant in case["variants"]:
                    key = path.parent.name, variant["id"]
                    self.assertNotIn(key, variants)
                    variants.add(key)
                    self.assertIn("input", variant)
                    self.assertTrue(variant["expected"])
        self.assertEqual(normal, {"go-library", "self", "empty-project"})
        self.assertEqual(len(variants), 77)
