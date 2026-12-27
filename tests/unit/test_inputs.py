import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.guidelines import config, paths, render, resolve, source
from scripts.guidelines.models import Error

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests/fixtures"


def cases(group):
    return json.loads((FIX / group / "case.json").read_bytes())["variants"]


class Inputs(unittest.TestCase):
    def test_profiles(self):
        for profile, n in [("self", 24), ("go-library", 26)]:
            root = FIX / profile / "input"
            src = source.load(ROOT, True, profile)
            data = src.files[f"profiles/{profile}.toml"]
            original = (root / ".agent-guidelines.toml").read_bytes()
            self.assertEqual(config.initialize(data, profile, None, root), original)
            custom = 'quoted " name'
            actual = config.initialize(data, profile, custom, root)
            cfg = config.parse(actual, root)
            self.assertEqual(cfg["project"]["name"], custom)
            selected = resolve.select(src.catalog, cfg)
            self.assertEqual(len(selected), n)
            self.assertIn("FLW-001", selected[2]["required_by"])
            docs = render.documents(src, selected, None)
            self.assertIn(".agent-guidelines/rules/GOV-002.md", docs)
            self.assertIn(b"](GOV-002.md)", docs[".agent-guidelines/rules/FLW-009.md"])
            src.catalog["rules"].reverse()
            self.assertEqual(selected, resolve.select(src.catalog, cfg))

    def test_invalid(self):
        root = FIX / "go-library/input"
        raw = (root / ".agent-guidelines.toml").read_bytes()
        for case in cases("invalid-config"):
            with self.subTest(case=case["id"]):
                c = config.decode(raw)
                inp = case["input"]
                exp = case["expected"]
                if "symlink" in inp:
                    self.assert_links(raw)
                    continue
                for field, value in inp.get("set", {inp.get("unset"): None}).items():
                    *parts, key = field.split(".")
                    obj = c
                    for part in parts:
                        obj = obj[part]
                    if value is None:
                        del obj[key]
                    else:
                        obj[key] = value
                if not exp["exit_code"]:
                    self.assertEqual(config.normalize(c, root), config.parse(raw, root))
                    continue
                with self.assertRaises(Error) as caught:
                    config.normalize(c, root)
                e = caught.exception
                self.assertEqual((e.code, e.reason, e.details["field"]),
                                 (exp["code"], exp["reason"], exp["field"]))

    def assert_links(self, raw):
        parent = ROOT / ".working/phase6/inputs"
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            d = Path(temp)
            (d / "docs").symlink_to("..")
            with self.assertRaises(Error) as caught:
                config.parse(raw, d)
            self.assertEqual(caught.exception.reason, "invalid_path")
            (d / "original").touch()
            (d / "alias").hardlink_to(d / "original")
            for path in ["alias", "original", ".git/index", "../outside"]:
                with self.assertRaises(Error):
                    paths.read(d, path)

    def test_conflicts(self):
        catalog = source.load(ROOT, True).catalog
        root = FIX / "self/input"
        cfg = config.parse((root / ".agent-guidelines.toml").read_bytes(), root)
        for case in cases("conflicts"):
            with self.subTest(case=case["id"]):
                c = copy.deepcopy(catalog)
                inp, exp = case["input"], case["expected"]
                for key in inp.get("add_rules", []):
                    c["rules"].append(dict(id=key, level="SHOULD", mode="inline", order=900,
                                           selector="common" if key.startswith("OLD") else "type:guidelines",
                                           source="rules/" + key.lower() + ".md"))
                for rule in c["rules"]:
                    rule.update(inp.get(rule["id"], {}))
                if exp["exit_code"]:
                    with self.assertRaises(Error) as caught:
                        resolve.select(c, cfg, inp.get("review"))
                    self.assertEqual(caught.exception.reason, exp["reason"])
                else:
                    ids = {r["id"] for r in resolve.select(c, cfg, inp["review"])}
                    self.assertTrue(ids.issuperset(exp["selected"]))
                    self.assertTrue(ids.isdisjoint(exp["excluded"]))
                    with self.assertRaises(Error):
                        resolve.select(c, cfg)

    def test_git_uses_one_revision_and_no_snapshot_fallback(self):
        revision = "a" * 40
        tracked = source.load(ROOT, True, "self").files.copy()
        tracked["rules/general.md"] += b"\nTracked revision only.\n"

        def git(root, *args):
            self.assertEqual(root, ROOT)
            if args == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args == ("rev-parse", "--verify", "HEAD^{commit}"):
                return revision.encode() + b"\n"
            if args[0] == "ls-tree":
                self.assertEqual(args[1:-1], ("-z", revision, "--"))
                rel = args[-1]
                if rel not in tracked:
                    return b""
                return b"100644 blob " + b"b" * 40 + b"\t" + rel.encode() + b"\0"
            self.assertEqual(args[:2], ("cat-file", "blob"))
            commit, rel = args[2].split(":", 1)
            self.assertEqual(commit, revision)
            return tracked[rel]

        with patch.object(source, "_git", side_effect=git) as calls, \
                patch.object(paths, "read", side_effect=AssertionError("snapshot read")):
            src = source.load(ROOT, False, "self")
            self.assertEqual(src.kind, "git")
            self.assertEqual(src.revision, revision)
            self.assertEqual(src.files, tracked)
            self.assertEqual(calls.call_count, 2 + 2 * len(tracked))
            del tracked["catalog.toml"]
            with self.assertRaises(Error) as caught:
                source.load(ROOT, False)
            self.assertEqual(caught.exception.reason, "missing_source")
            self.assertEqual(caught.exception.details["path"], "catalog.toml")
