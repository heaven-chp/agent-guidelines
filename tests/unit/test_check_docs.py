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

    def test_no_relative_links(self):
        self.assertIn("Checked 0 relative links", self.check("# Empty\n", 1))

    def test_symlink_document_cannot_read_outside_repository(self):
        outside = self.temp / "outside.md"
        outside.write_text("[secret](private.md)\n")
        (self.root / "linked.md").symlink_to(outside)
        output = self.check("[guide](../guide%20file.md)\n", 1)
        self.assertIn("linked.md", output)
        self.assertNotIn("private.md", output)
