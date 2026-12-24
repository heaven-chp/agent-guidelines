import json

from tests.support.snapshot import tree
from tests.support.repository import GitDeployment


class MigrationTests(GitDeployment):
    extra = ".agent-guidelines/rules/TST-002.md"

    def setUp(self):
        super().setUp()
        self.first = self.commit(self.src, "A")
        self.deploy()
        self.initial = self.contents()
        self.catalog.write_text(self.catalog.read_text().replace("0.1.0", "0.2.0") + """
[[rules]]
id = "TST-002"
source = "rules/addition.md"
selector = "common"
level = "MUST"
mode = "link"
when = "Added"
order = 2
""")
        (self.src / "rules/addition.md").write_text("# TST-002 Addition\n\nNew\n")
        self.document.write_text(self.document.read_text().replace("First", "Second"))
        self.second = self.commit(self.src, "B")
        self.config.write_text(self.config.read_text().replace("0.1.0", "0.2.0"))
        changes = self.deploy()["changes"]
        self.assertEqual({c["path"]: c["action"] for c in changes},
                         {self.extra: "create", self.rule: "update", self.lock: "update",
                          "AGENTS.md": "update"})
        files = self.contents()
        lock = json.loads(files[self.lock])
        self.assertEqual(lock["source"]["revision"], self.second)
        self.assertEqual([r["id"] for r in lock["rules"]], ["TST-001", "TST-002"])
        self.assertEqual({o["path"]: o["scope"] for o in lock["outputs"]},
                         {"AGENTS.md": "block", self.extra: "file", self.rule: "file",
                          self.template: "file"})
        self.assertEqual(files[self.extra], b"# TST-002 Addition\n\nNew\n")
        self.assertEqual(files[self.rule], self.initial[self.rule].replace(b"First", b"Second"))

    def test_same_version_revision_change(self):
        self.document.write_text("# TST-001 Third\n\nC\n")
        third = self.commit(self.src, "C")
        self.assertNotEqual(self.second, third)
        before = tree(self.root)
        self.sync("--check", expected=2, error=("E_SOURCE", "revision_mismatch"))
        self.assertEqual(tree(self.root), before)

    def test_revert_preserves_manual_changes_and_requires_retirement(self):
        agents = self.root / "AGENTS.md"
        addition = b"\nManual edit\n"
        agents.write_bytes(agents.read_bytes() + addition)
        self.git(self.src, "checkout", "-q", "--detach", self.first)
        self.config.write_bytes(self.initial[".agent-guidelines.toml"])
        retired = self.root / self.extra
        original = retired.read_bytes()
        retired.write_bytes(original + addition)
        before = tree(self.root)
        result = self.sync("--dry-run", expected=2, error=("E_OWNERSHIP", "modified"))
        self.assertEqual(result["diagnostics"][0]["path"], self.extra)
        self.assertEqual(tree(self.root), before)
        retired.write_bytes(original)
        self.deploy()
        self.assertEqual(agents.read_bytes(), self.initial["AGENTS.md"] + addition)
        self.assertEqual((self.root / self.rule).read_bytes(), self.initial[self.rule])
        self.assertEqual(retired.read_bytes(), original)
        pending = self.sync("--check", expected=1)["changes"]
        self.assertEqual([(c["action"], c["path"]) for c in pending],
                         [("remove-pending", self.extra)])
        self.assertEqual(self.deploy()["status"], "changes")
        self.assertEqual(retired.read_bytes(), original)
        retired.unlink()
        self.deploy()
        self.assertEqual((self.root / self.lock).read_bytes(), self.initial[self.lock])
        self.sync("--check")
