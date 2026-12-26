"""Exercise the documentation checker in a private Git index."""

import shutil
import subprocess
import sys

from tests.support.repository import PROJECT, Sandbox


class CheckDocsTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.script = self.root / "scripts/check-docs.py"
        self.script.parent.mkdir()
        shutil.copyfile(PROJECT / "scripts/check-docs.py", self.script)
        shutil.copytree(PROJECT / "scripts/guidelines", self.script.parent / "guidelines",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "docs").mkdir()
        (self.root / "guide file.md").write_text("# Guide\n")

    def check(self, body, expected):
        (self.root / "docs/index.md").write_text(body)
        self.git(self.root, "add", "-A")
        result = subprocess.run([sys.executable, "-B", "-S", self.script],
                                cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_relative_link_and_exclusions(self):
        fixture = self.root / "tests/fixtures/example/input/AGENTS.md"
        fixture.parent.mkdir(parents=True)
        fixture.write_text("[fixture](missing.md)\n")
        output = self.check(
            "```md\n[example](missing.md)\n```\n"
            "~~~\n[example](missing.md)\n~~~\n"
            "`[code](missing.md)` [guide](../guide%20file.md#intro)\n"
            "[web](https://example.invalid/) [local](#title)\n", 0)
        self.assertIn("Checked 1 relative links, 0 invalid", output)

    def test_missing_and_outside_repository(self):
        (self.temp / "outside.md").write_text("# Outside\n")
        output = self.check("[broken](missing.md)\n[escape](../../outside.md)\n", 1)
        self.assertIn("docs/index.md:1: invalid relative link missing.md", output)
        self.assertIn("docs/index.md:2: invalid relative link ../../outside.md", output)
        self.assertIn("Checked 2 relative links, 2 invalid", output)

    def test_multiline_code_and_external_links(self):
        output = self.check(
            "[before](../guide%20file.md) [web](//example.com/path) `start\n"
            "[fake](missing.md) end` and ``start\n"
            "short ` [fake](short.md) long ``` [fake](long.md)\n"
            "end`` [after](broken.md)\n", 1)
        self.assertIn("docs/index.md:4: invalid relative link broken.md", output)
        self.assertIn("Checked 2 relative links, 1 invalid", output)

    def test_unclosed_ticks_do_not_hide_real_links_across_fence(self):
        output = self.check(
            "unclosed ` [first](first.md)\n"
            "````md\n```\n[fake](hidden.md)\n````\n"
            "[last](last.md) `\n", 1)
        self.assertIn("docs/index.md:1: invalid relative link first.md", output)
        self.assertIn("docs/index.md:6: invalid relative link last.md", output)
        self.assertIn("Checked 2 relative links, 2 invalid", output)

    def test_real_links_after_block_boundaries_and_escaped_ticks(self):
        output = self.check(
            "- one `\n- [item](item.md) `\n\n"
            "# Title `\n[body](body.md) `\n\n"
            "\\` [literal](literal.md) `\n", 1)
        for line, target in ((2, "item.md"), (5, "body.md"), (7, "literal.md")):
            self.assertIn(f"docs/index.md:{line}: invalid relative link {target}", output)
        self.assertIn("Checked 3 relative links, 3 invalid", output)

    def test_fence_indented_under_ordered_list(self):
        output = self.check(
            "100. example\n     ~~~md\n     [fake](missing.md)\n     ~~~\n"
            "     [guide](../guide%20file.md)\n", 0)
        self.assertIn("Checked 1 relative links, 0 invalid", output)

    def test_indented_literal_does_not_open_a_fence(self):
        output = self.check("    ~~~\n\n[real](missing.md)\n", 1)
        self.assertIn("docs/index.md:3: invalid relative link missing.md", output)
        self.assertIn("Checked 1 relative links, 1 invalid", output)

    def test_no_relative_links(self):
        self.assertIn("Checked 0 relative links", self.check("# Empty\n", 1))

    def test_symlink_document_cannot_read_outside_repository(self):
        outside = self.temp / "outside.md"
        outside.write_text("[secret](private.md)\n")
        (self.root / "linked.md").symlink_to(outside)
        output = self.check("[guide](../guide%20file.md)\n", 1)
        self.assertIn("linked.md", output)
        self.assertNotIn("private.md", output)
