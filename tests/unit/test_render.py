import json
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests/fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
from guidelines import links, render
from guidelines.models import Error, Source


class RenderTests(unittest.TestCase):
    def test_frozen_outputs(self):
        catalog = tomllib.loads((ROOT / "catalog.toml").read_text())
        paths = [r["source"] for r in catalog["rules"]] + catalog["templates"]
        src = Source(catalog, {p: (ROOT / p).read_bytes() for p in paths}, "snapshot", None)
        for case in ("self", "go-library"):
            with self.subTest(case=case):
                folder = FIX / case
                rules = [r for r in catalog["rules"]
                         if r["selector"] == "common" or case == "go-library"]
                output = render.documents(src, rules, (folder / "input/AGENTS.md").read_bytes())
                expected = folder / "expected"
                lock = json.loads((expected / ".agent-guidelines/lock.json").read_text())
                self.assertEqual(output, {r["path"]: (expected / r["path"]).read_bytes()
                                          for r in lock["outputs"]})

    def test_insert(self):
        examples = json.loads((FIX / "existing-project/case.json").read_text())
        section = (FIX / "empty-project/expected/AGENTS.md").read_text().rstrip()
        for v in examples["variants"]:
            with self.subTest(variant=v["id"]):
                if "AGENTS.md" in v["expected"]:
                    before = v["input"]["AGENTS.md"].encode()
                    result = render.insert(before, section)
                    self.assertEqual(result, v["expected"]["AGENTS.md"].encode())
                    self.assertEqual(render.insert(result, section), result)
                elif v["id"] == "mixed":
                    with self.assertRaises(Error):
                        render.insert(v["input"]["AGENTS.md"].encode(), section)

    def test_code_links(self):
        text = "`[x](a)`\n~~~\n[x](b)\n~~~\n[x](c#foo)"
        found = []
        self.assertEqual(links.rewrite(text, "d/file.md", found.append), text)
        self.assertEqual(found, ["d/c"])

    def test_network_links_preserved_without_visiting(self):
        text = "[web](//example.com/path) [query](//example.com/p?q=a%20b#c) [file](a)"
        for strict in (True, False):
            with self.subTest(strict=strict):
                found = []
                self.assertEqual(links.rewrite(text, "d/file.md", found.append, strict=strict), text)
                self.assertEqual(found, ["d/a"])

    def test_multiline_code_preserved_between_rewritten_links(self):
        for span in ("`start\n[fake](missing.md)\nend`",
                     "``start\nshort ` [fake](one) long ``` [fake](two)\nend``"):
            with self.subTest(span=span):
                text = f"[before](a) {span} [after](../b#part)\n"
                expected = f"[before](new/d/a) {span} [after](new/b#part)\n"
                self.assertEqual(links.rewrite(text, "d/file.md", lambda p: "new/" + p), expected)

    def test_unclosed_ticks_do_not_hide_real_links_across_fence(self):
        text = "unclosed ` [first](a)\n~~~\n[fake](b)\n~~~\n[last](c) `"
        found = []
        self.assertEqual(links.rewrite(text, "d/file.md", found.append), text)
        self.assertEqual(found, ["d/a", "d/c"])

    def test_ticks_cannot_hide_links_in_other_blocks(self):
        for text in ("- one `\n- [real](a) `", "# Title `\n[real](a) `",
                     "one `\n\n[real](a) `", "one `\n***\n[real](a) `",
                     "one `\n> [real](a) `", r"\` [real](a) `"):
            with self.subTest(text=text):
                found = []
                self.assertEqual(links.rewrite(text, "d/file.md", found.append), text)
                self.assertEqual(found, ["d/a"])

    def test_code_in_continuations_and_literal_backslashes(self):
        for text in ("- one `\n  [fake](a) `", "> one `\n> [fake](a) `",
                     r"\\` [fake](a) `", r"` [fake](a) \`"):
            with self.subTest(text=text):
                self.assertEqual(links.rewrite(text, "d/file.md", self.fail), text)

    def test_fence_indented_under_ordered_list(self):
        text = ("100. example\n     ~~~md\n     [fake](a)\n     ~~~\n"
                "     [real](b)\n")
        found = []
        self.assertEqual(links.rewrite(text, "d/file.md", found.append), text)
        self.assertEqual(found, ["d/b"])

    def test_indented_literal_does_not_open_a_fence(self):
        text = "    ~~~\n\n[real](missing.md)\n"
        found = []
        self.assertEqual(links.rewrite(text, "d/file.md", found.append), text)
        self.assertEqual(found, ["d/missing.md"])

    def test_local_paths_still_confined(self):
        for path in ("/absolute.md", "///absolute.md", "../../outside.md"):
            with self.subTest(path=path):
                with self.assertRaises(Error) as error:
                    links.rewrite(f"[bad]({path})", "d/file.md", self.fail)
                self.assertEqual(error.exception.reason, "missing_reference")

    def test_markers(self):
        for value in (render.END, render.BEGIN, render.BEGIN + "\n" + render.END + "\n" + render.END,
                      "~~~\n" + render.BEGIN + "\n" + render.END + "\n~~~"):
            with self.assertRaises(Error):
                render.block(value.encode())


class PlanTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        directory = ROOT / ".working/phase6"
        directory.mkdir(exist_ok=True, parents=True)
        tmp = tempfile.TemporaryDirectory(dir=directory)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_preserved_and_owned_imports(self):
        import shutil
        from guidelines import plan, validate
        for case, owned in (("self", False), ("empty-project", True), ("go-library", False)):
            with self.subTest(case=case):
                folder = shutil.copytree(FIX / case / "input", self.root / case)
                candidate = plan.build(folder, ROOT, True)
                self.assertEqual("CLAUDE.md" in candidate.after, owned)
                self.assertEqual(candidate, plan.build(folder, ROOT, True))
                for key, data in candidate.after.items():
                    file = folder / key
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(data)
                validate.validate(folder)
                self.assertEqual(plan.build(folder, ROOT, True).changes, [])
                agents = folder / "AGENTS.md"
                agents.write_bytes(agents.read_bytes() + b"manual\n")
                self.assertEqual(plan.build(folder, ROOT, True).changes, [])
                agents.write_bytes(agents.read_bytes().replace(b"AGT-001", b"AGT-002"))
                with self.assertRaises(Error) as error:
                    validate.validate(folder)
                self.assertEqual(error.exception.reason, "modified")

    def test_lock_ownership_boundaries(self):
        from guidelines import lockfile
        path = FIX / "self/expected" / lockfile.LOCK
        record = json.loads(path.read_text())
        for bad in ("../README.md", ".agent-guidelines/rules/../APR-001.md",
                    ".agent-guidelines.toml", "CLAUDE.md"):
            with self.subTest(path=bad):
                record["outputs"][-1]["path"] = bad
                with self.assertRaises(Error) as error:
                    lockfile.parse(json.dumps(record).encode())
                self.assertEqual(error.exception.reason, "lock")

    def test_init_and_replan(self):
        from guidelines import plan
        first = plan.build(self.root, ROOT, True, "self")
        self.assertEqual(first.preview.encode(), (FIX / "self/input/.agent-guidelines.toml").read_bytes())
        cfg = self.root / ".agent-guidelines.toml"
        cfg.write_text("# manual\n" + first.preview)
        again = plan.build(self.root, ROOT, True, "self")
        self.assertEqual(again.changes, [])
        self.assertNotEqual(first.plan_id, again.plan_id)
        before = plan.build(self.root, ROOT, True)
        (self.root / "AGENTS.md").write_text("manual")
        after = plan.build(self.root, ROOT, True)
        self.assertNotEqual(before.plan_id, after.plan_id)

    def test_read_only_commands(self):
        import shutil
        from guidelines import plan, validate

        def state():
            return [(p, p.stat().st_mtime_ns, p.stat().st_mode)
                    for p in sorted(self.root.rglob("*"))]

        shutil.copytree(FIX / "go-library/input", self.root, dirs_exist_ok=True)
        old = state()
        candidate = plan.build(self.root, ROOT, True)
        self.assertEqual(old, state())
        for path, content in candidate.after.items():
            target = self.root / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(content)
        old = state()
        validate.validate(self.root)
        self.assertEqual(plan.build(self.root, ROOT, True).changes, [])
        self.assertEqual(old, state())
        cfg = self.root / validate.CONFIG
        cfg.write_bytes(cfg.read_bytes().replace(b"= 80", b"= true"))
        old = state()
        for call in (lambda: validate.validate(self.root), lambda: plan.build(self.root, ROOT, True)):
            with self.assertRaises(Error) as failure:
                call()
            self.assertEqual(failure.exception.reason, "invalid_type")
            self.assertEqual(old, state())
