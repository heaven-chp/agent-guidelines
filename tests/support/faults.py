"""CLI and target observations for transaction failure tests."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from unittest.mock import patch

from scripts.guidelines import cli, plan
from tests.support.repository import PROJECT, Sandbox

AGENTS = "AGENTS.md"
CLAUDE = "CLAUDE.md"
LOCK = ".agent-guidelines/lock.json"
CONFIG = ".agent-guidelines.toml"
MANUAL = b"# Project\n\nLocal instructions.\n"


def observed(root, *, include_work=False):
    # Include Git metadata (HEAD, index and refs) and empty directories.
    return {p.relative_to(root): (p.lstat().st_mode, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")
            if include_work or p.relative_to(root).parts[0] != ".working"}


def digest(data):
    return None if data is None else sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


class Transaction(Sandbox):
    def setUp(self):
        super().setUp()
        self.prepare(self.root)

    def prepare(self, root):
        self.root = root
        self.base = root / ".working/agent-guidelines"
        (root / CONFIG).write_bytes((PROJECT / "tests/fixtures/empty-project/input" / CONFIG).read_bytes())
        (root / AGENTS).write_bytes(MANUAL)
        (root / AGENTS).chmod(0o640)
        self.commit(root, "Initial files")
        (root / "untracked").write_text("keep")
        self.preview()

    def preview(self):
        self.plan = plan.build(self.root, PROJECT, True)
        self.order = [item["path"] for item in self.plan.changes]
        self.assertEqual(self.order[-3:], [AGENTS, CLAUDE, LOCK])
        self.assertTrue(any("/templates/" in p for p in self.order))
        self.assertTrue(any("/rules/" in p for p in self.order))
        self.before = observed(self.root)

    def seed_previous(self):
        # Model a previous release with distinct bytes at every owned path.
        record = json.loads(self.plan.after[LOCK])
        for item in record["outputs"]:
            path = self.root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            data = self.plan.after[item["path"]]
            if item["path"] == AGENTS:
                data = data.replace(b"## ", b"## Previous ", 1)
                block = data[data.index(b"<!--"):data.index(b":end v1 -->") + len(b":end v1 -->")]
                item["digest"] = digest(block)
            else:
                data = b"@AGENTS.md\r\n" if item["path"] == CLAUDE else data + b"\n"
                item["digest"] = digest(data)
            path.write_bytes(data)
            path.chmod(0o640)
        (self.root / LOCK).write_text(json.dumps(record))
        initial = self.order
        self.preview()
        self.assertEqual(initial, self.order)

    def invoke(self, expected=None, *, plan_id=None):
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli.main(["sync", "--snapshot", "--source", str(PROJECT),
                             "--target", str(self.root), "--apply", "--json",
                             "--expect-plan", plan_id or self.plan.plan_id])
        result = json.loads(output.getvalue())
        self.assertEqual(code, result["exit_code"])
        self.assertEqual(code, 3 if expected == "E_RECOVERY" else 2 if expected else 0, result)
        self.assertEqual([d["code"] for d in result["diagnostics"]], [expected] if expected else [])
        return result

    def blocked(self):
        before = observed(self.root, include_work=True)
        with patch.object(plan, "build", side_effect=AssertionError("planned while blocked")):
            self.invoke("E_RECOVERY")
        self.assertEqual(before, observed(self.root, include_work=True))

    def run_path(self):
        run, = self.base.glob("run-*")
        return run
