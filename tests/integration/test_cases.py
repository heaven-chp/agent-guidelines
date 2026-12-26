"""Compare real plans against independent fixture trees and case mutations."""

from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests/fixtures"
TEMP = ROOT / ".working/phase6"
CONFIG = ".agent-guidelines.toml"
LOCK = ".agent-guidelines/lock.json"
AGENTS = "AGENTS.md"
CLAUDE = "CLAUDE.md"

sys.path.insert(0, str(ROOT / "scripts"))
from guidelines import plan, source, validate
from guidelines.models import Error


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def fixture(base):
    files = tree(FIX / base)
    if base.endswith("/expected"):
        files[CONFIG] = (FIX / base / "../input" / CONFIG).read_bytes()
    if base == "empty-project/expected":
        for folder in ("rules", "templates"):
            sub = ".agent-guidelines/" + folder
            for name, data in tree(FIX / "self/expected" / sub).items():
                files[sub + "/" + name] = data
    return files


def write(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def sha(data):
    return sha256(data).hexdigest()


def hash_json(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def mutate_target(files, inputs):
    for key, value in inputs.items():
        if key in (AGENTS, CLAUDE, LOCK) or key.endswith(".md"):
            files[key] = value.encode()
        elif key == "omit_target":
            del files[value]
        elif key == "append":
            files[AGENTS] += value.encode()
        elif key == "append_lines":
            files[AGENTS] += b"\n" * value
        elif key == "replace":
            files[AGENTS] = files[AGENTS].replace(value[0].encode(), value[1].encode(), 1)
        elif key == "set":
            lines = files[CONFIG].decode().splitlines()
            for field, new in value.items():
                field = field.split(".")[-1]
                index = next(i for i, line in enumerate(lines) if line.startswith(field + " = "))
                lines[index] = field + " = " + json.dumps(new)
            files[CONFIG] = ("\n".join(lines) + "\n").encode()
        elif key == "unset":
            assert value == "validation"
            files[CONFIG] = files[CONFIG].split(b"[validation]")[0]
        elif key == "prior_git":
            record = json.loads(files[LOCK])
            record["source"].update(kind="git", revision=value)
            files[LOCK] = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
        elif key not in {"base", "source_git", "omit", "append_to_rule", "FLW-001"}:
            raise ValueError(key)


def variant_source(root, inputs):
    if not {"omit", "append_to_rule", "FLW-001"}.intersection(inputs):
        return ROOT
    catalog = (ROOT / "catalog.toml").read_bytes()
    data = tomllib.loads(catalog.decode())
    names = {r["id"]: r["source"] for r in data["rules"]}
    files = {p: (ROOT / p).read_bytes() for p in [*names.values(), *data["templates"]]}
    if "omit" in inputs:
        del files[inputs["omit"]]
    for key, text in inputs.get("append_to_rule", {}).items():
        files[names[key]] += ("\n" + text + "\n").encode()
    if "FLW-001" in inputs:
        previous = next(r["when"] for r in data["rules"] if r["id"] == "FLW-001")
        catalog = catalog.replace(previous.encode(), inputs["FLW-001"]["when"].encode(), 1)
    write(root, {**files, "catalog.toml": catalog})
    return root


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TEMP.mkdir(parents=True, exist_ok=True)

    def assert_tree(self, actual, expected):
        self.assertEqual(actual.keys(), expected.keys())
        for path in expected:
            self.assertEqual(actual[path], expected[path], path)

    def check_record(self, files, count):
        record = json.loads(files[LOCK])
        self.assertEqual(len(record["outputs"]), count)
        cfg = tomllib.loads(files[CONFIG].decode())
        for key, arr in cfg.items():
            if isinstance(arr, list):
                cfg[key] = sorted(set(arr))
        self.assertEqual(hash_json(cfg), record["config_digest"])
        catalog = (ROOT / "catalog.toml").read_bytes()
        inputs = {"catalog.toml": sha(catalog)}
        for rule in record["rules"]:
            path = rule["source"]
            inputs[path] = sha((ROOT / path).read_bytes())
            self.assertEqual(inputs[path], rule["digest"])
        for item in record["outputs"]:
            path = item["path"]
            raw = files[path]
            if path == AGENTS:
                end = b"<!-- agent-guidelines:end v1 -->"
                raw = raw[raw.index(b"<!-- agent-guidelines:begin v1 -->"):raw.index(end) + len(end)]
            elif path.startswith(".agent-guidelines/templates/"):
                original = path.removeprefix(".agent-guidelines/")
                inputs[original] = sha((ROOT / original).read_bytes())
            self.assertEqual(sha(raw), item["digest"], path)
        self.assertEqual(hash_json(sorted(inputs.items())), record["source"]["digest"])

    def test_go_profile_keeps_explicit_project_name(self):
        with TemporaryDirectory(dir=TEMP) as tmp:
            root = Path(tmp)
            inputs = fixture("go-library/input")
            default = inputs.pop(CONFIG)
            write(root, inputs)
            preview = plan.build(root, ROOT, True, "go-library")
            self.assertEqual(preview.after[CONFIG], default)
            self.assertEqual(tomllib.loads(default.decode())["project"]["name"], "example/go-library")

            name = "team/custom-library"
            custom = plan.build(root, ROOT, True, "go-library", name)
            data = custom.after[CONFIG]
            self.assertEqual(tomllib.loads(data.decode())["project"]["name"], name)
            write(root, {CONFIG: data})
            self.assertEqual(plan.build(root, ROOT, True, "go-library", name).changes, [])
            with self.assertRaises(Error) as conflict:
                plan.build(root, ROOT, True, "go-library")
            self.assertEqual(conflict.exception.reason, "collision")
            write(root, plan.build(root, ROOT, True).after)
            validate.validate(root)
            self.assertEqual((root / CONFIG).read_bytes(), data)

    def test_expected_trees(self):
        for name in ("empty-project", "self", "go-library"):
            with self.subTest(name=name), TemporaryDirectory(dir=TEMP) as tmp:
                case = json.loads((FIX / name / "case.json").read_bytes())
                root = Path(tmp)
                before = fixture(name + "/input")
                expected = fixture(name + "/expected")
                write(root, before)
                result = plan.build(root, ROOT, True)
                self.assertEqual(result, plan.build(root, ROOT, True))
                self.assert_tree(tree(root), before)
                self.assert_tree(before | result.after, expected)
                self.assertEqual(len(expected[AGENTS].splitlines()), case["lines"])
                self.assertEqual(int(bool(result.changes)), case["check_before"])
                self.assertEqual(result.changes[-1]["path"], LOCK)
                for change in result.changes:
                    path = change["path"]
                    self.assertEqual(change["after"], sha(expected[path]))
                    self.assertEqual(change["before"], sha(before[path]) if path in before else None)
                self.check_record(expected, case["owned"])
                write(root, expected)
                validate.validate(root)
                repeat = plan.build(root, ROOT, True)
                self.assertEqual(int(bool(repeat.changes)), case["check_after"])
                self.assertEqual(len(repeat.changes), case["repeat_writes"])
                self.assert_tree(tree(root), expected)

    def test_variants(self):
        for name in ("broken-markers", "claude-custom", "existing-project", "line-limit",
                     "missing-reference", "modified-generated", "source-mismatch"):
            case = json.loads((FIX / name / "case.json").read_bytes())
            for variant in case["variants"]:
                with self.subTest(case=name, variant=variant["id"]), TemporaryDirectory(dir=TEMP) as tmp:
                    self.variant(Path(tmp), case["base"], variant["input"], variant["expected"])

    def variant(self, temp, base, inputs, expected):
        files = fixture(inputs.get("base", base))
        mutate_target(files, inputs)
        root = temp / "target"
        write(root, files)
        src = variant_source(temp / "source", inputs)
        mock = nullcontext()
        if "source_git" in inputs:
            git = replace(source.load(src, True), kind="git", revision=inputs["source_git"])
            mock = patch.object(source, "load", return_value=git)
        with mock:
            if expected["exit_code"] == 2:
                with self.assertRaises(Error) as err:
                    plan.build(root, src, "source_git" not in inputs)
                self.assertEqual((err.exception.code, err.exception.reason),
                                 (expected["code"], expected["reason"]))
            else:
                result = plan.build(root, src, True)
                self.check_success(files, result, expected)
        self.assert_tree(tree(root), files)

    def check_success(self, files, result, expected):
        final = files | result.after
        owned = {item["path"] for item in json.loads(final[LOCK])["outputs"]}
        for key, value in expected.items():
            if key == "exit_code":
                self.assertEqual(value, 0)
            elif key == "changes":
                self.assertEqual(value, [item["path"] for item in result.changes])
            elif key == "action":
                self.assertEqual([value], [item["action"] for item in result.changes
                                           if item["path"] in (AGENTS, CLAUDE)])
            elif key == "check_exit":
                self.assertEqual(value, int(bool(result.changes)))
            elif key == "preserve":
                if value == "all":
                    self.assert_tree(final, files)
                else:
                    self.assertEqual(final[value], files[value])
                    self.assertNotIn(value, owned)
            elif key in ("retain_owner", "drop_owner"):
                self.assertEqual(value in owned, key == "retain_owner")
            elif key == "create":
                self.assertEqual(final[CLAUDE], value.encode())
                self.assertIn(CLAUDE, owned)
            elif key == "absent":
                self.assertNotIn(value, final)
            elif key == "same_as":
                self.assert_tree(final, fixture(value))
            elif key == AGENTS:
                self.assertEqual(final[key], value.encode())
            elif key == "lines":
                self.assertEqual(len(final[AGENTS].splitlines()), value)
            elif key == "replace":
                self.assertEqual(final[AGENTS], files[AGENTS].replace(value[0].encode(), value[1].encode(), 1))
            elif key == "preserved_suffix":
                self.assertTrue(final[AGENTS].endswith(value.encode()))
            else:
                self.fail(key)
