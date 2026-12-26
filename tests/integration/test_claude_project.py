"""Check the launcher boundary without starting a Claude session."""

import os
import subprocess

from tests.support.repository import PROJECT, Sandbox


class ClaudeProjectTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.root = self.root.rename(self.temp / "project with spaces")
        self.child = self.root / "nested folder" / "src"
        self.child.mkdir(parents=True)
        self.instructions = self.root / "AGENTS.md"
        self.instructions.write_text("# Project rules\n")
        self.entry = self.root / "CLAUDE.md"
        self.entry.write_bytes(b"@AGENTS.md\n")

        self.calls = self.temp / "calls"
        fake = self.temp / "claude"
        fake.write_text(r"""#!/bin/sh
printf '%s\0' "$PWD" "$@" >> "$CALLS"
exit 17
""")
        fake.chmod(0o700)
        os.environ["PATH"] = f"{self.temp}{os.pathsep}{os.defpath}"
        os.environ["CALLS"] = str(self.calls)

    def launch(self, cwd, *args):
        return subprocess.run([PROJECT / "scripts/claude-project", *args],
                              cwd=cwd, capture_output=True, timeout=10)

    def assert_refused(self, cwd, *args):
        proc = self.launch(cwd, *args)
        self.assertFalse(self.calls.exists())
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr)

    def test_root_and_subdirectory_forward_arguments_and_exit_status(self):
        args = ["-p", "two words", "", "*.md", "$HOME", "--", "--system-prompt"]
        for cwd, prefix in ((self.root, []), (self.child, [
                "--append-system-prompt-file", self.instructions])):
            with self.subTest(cwd=cwd):
                proc = self.launch(cwd, *args)
                self.assertEqual(proc.returncode, 17, proc.stderr)
                expected = [os.fsencode(item) for item in [cwd, *prefix, *args]]
                self.assertEqual(self.calls.read_bytes(), b"\0".join(expected) + b"\0")
                self.calls.unlink()

    def test_simple_import_encodings(self):
        for content in (b"@AGENTS.md", b"\xef\xbb\xbf@AGENTS.md\r\n"):
            with self.subTest(content=content):
                self.entry.write_bytes(content)
                proc = self.launch(self.child)
                self.assertEqual(proc.returncode, 17, proc.stderr)
                self.assertEqual(self.entry.read_bytes(), content)

    def test_missing_or_symlinked_root_files(self):
        for path in (self.entry, self.instructions):
            with self.subTest(path=path):
                saved = path.rename(self.temp / path.name)
                self.assert_refused(self.child)
                path.symlink_to(saved)
                self.assert_refused(self.child)
                path.unlink()
                saved.rename(path)

    def test_custom_imports(self):
        for content in (b"@OTHER.md\n", b"@AGENTS.md\n@OTHER.md\n", b"@AGENTS.md\n\n"):
            with self.subTest(content=content):
                self.entry.write_bytes(content)
                self.assert_refused(self.child)

    def test_nested_entry_at_current_or_intermediate_directory(self):
        for cwd in (self.child, self.child.parent):
            with self.subTest(cwd=cwd):
                entry = cwd / "CLAUDE.md"
                entry.write_bytes(b"@AGENTS.md\n")
                self.assert_refused(self.child)
                entry.unlink()

    def test_conflicting_options_before_separator(self):
        for cwd in (self.root, self.child):
            self.assert_refused(cwd, "--bare")
            for option in ("--system-prompt", "--system-prompt-file",
                           "--append-system-prompt", "--append-system-prompt-file"):
                with self.subTest(cwd=cwd, option=option):
                    self.assert_refused(cwd, "-p", option, "value")
                    self.assert_refused(cwd, option + "=value")
