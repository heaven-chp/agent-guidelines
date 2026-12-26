import shutil

from tests.support.snapshot import tree
from tests.support.repository import GitDeployment, PROJECT


class StandaloneTests(GitDeployment):
    def setUp(self):
        super().setUp()
        self.commit(self.src, "A")
        self.deploy()
        self.sync("--check")
        self.src.rename(self.temp / "archived-input")
        self.checkout = self.temp / "isolated" / "checkout"
        self.checkout.parent.mkdir()
        self.checker = self.temp / "tool" / "guide.py"

    def checkout_commit(self, revision):
        # Transfer only Git objects. No worktree links, alternates, or remote.
        self.init_repo(self.checkout)
        (self.checkout / ".gitignore").unlink()
        shutil.copytree(self.root / ".git/objects", self.checkout / ".git/objects",
                        dirs_exist_ok=True)
        self.git(self.checkout, "checkout", "-q", "--detach", revision)
        self.assertEqual(self.git(self.checkout, "remote"), b"")
        self.assertEqual(self.git(self.checkout, "status", "--porcelain"), b"")

    def test_standalone_without_and_with_separate_checker(self):
        self.checkout_commit(self.commit(self.root, "complete deployment"))
        files = self.contents(self.checkout)
        self.assertFalse(self.src.exists())
        self.assertFalse(self.checker.exists())
        self.assertNotIn("scripts/guide.py", files)
        self.assertEqual(files["CLAUDE.md"], b"@AGENTS.md\n")
        self.assertIn(f"({self.rule})".encode(), files["AGENTS.md"])
        self.assertIn(b"(../templates/workflows/example.md)", files[self.rule])
        self.assertEqual(files[self.template], b"# Example\n")
        self.assertIn(b"(docs/README.md)", files["AGENTS.md"])
        self.assertIn(b"(engineering/testing.md)", files["docs/README.md"])
        self.assertIn("docs/engineering/testing.md", files)
        shutil.copytree(PROJECT / "scripts", self.checker.parent)
        self.cli("validate", root=self.checkout, script=self.checker)
        self.sync("--check", root=self.checkout, script=self.checker,
                  expected=2, error=("E_CONFIG", "invalid_path"))
        self.assertEqual(self.contents(self.checkout), files)

    def test_untracked_dependencies_are_missing_from_checkout(self):
        shutil.copytree(PROJECT / "scripts", self.checker.parent)
        good = self.commit(self.root, "complete deployment")
        for path, code, reason in (
            (".agent-guidelines.toml", "E_CONFIG", "missing_field"),
            (self.lock, "E_OWNERSHIP", "lock"),
            (self.rule, "E_OWNERSHIP", "modified"),
            (self.template, "E_OWNERSHIP", "modified"),
            ("AGENTS.md", "E_OWNERSHIP", "marker"),
            ("CLAUDE.md", "E_OWNERSHIP", "custom_import"),
            ("docs/README.md", "E_CONFIG", "missing_instruction"),
            ("docs/engineering/testing.md", "E_SOURCE", "missing_reference"),
        ):
            with self.subTest(omitted=path):
                self.git(self.root, "rm", "-q", "--cached", path)
                self.git(self.root, "commit", "-qm", "omit " + path)
                self.cli("validate", script=self.checker)
                revision = self.git(self.root, "rev-parse", "HEAD").decode().strip()
                self.commit(self.root, "restore " + path)
                self.checkout = self.checkout.parent / revision
                self.checkout_commit(revision)
                before = tree(self.checkout)
                self.assertNotIn(path, before)
                self.cli("validate", root=self.checkout, script=self.checker,
                         expected=2, error=(code, reason))
                self.assertEqual(before, tree(self.checkout))
                self.git(self.checkout, "checkout", "-q", "--detach", good)
                self.cli("validate", root=self.checkout, script=self.checker)
