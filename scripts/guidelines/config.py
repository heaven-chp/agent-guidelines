"""Parse normalized v1 projects and render supported TOML fields only."""

import json
from pathlib import Path
import re
import tomllib

from . import paths
from .models import Error

VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
PROFILES = {"self": ("guidelines", "agent-guidelines"),
            "go-library": ("library", "example/go-library")}
KEYS = ("schema_version", "guidelines_version", "languages", "frameworks",
        "agents", "working_directory", "project_instructions")


def fail(field, reason="invalid_type"):
    raise Error("E_CONFIG", reason, field=field)


def fields(table, required, optional=(), prefix=""):
    if not isinstance(table, dict):
        fail(prefix.rstrip("."))
    for key in required:
        if key not in table:
            fail(prefix + key, "missing_field")
    for key in sorted(table.keys() - set(required) - set(optional)):
        safe_key = key if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9-]{0,63}", key) else "?"
        fail(prefix + safe_key, "unknown_field")


def decode(data):
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Error("E_CONFIG", "invalid_type") from None


def normalize(cfg: dict, root: Path) -> dict:
    fields(cfg, (*KEYS, "project"), ("validation",))
    fields(cfg["project"], ("name", "type"), prefix="project.")
    if type(cfg["schema_version"]) is not int:
        fail("schema_version")
    if cfg["schema_version"] != 1:
        fail("schema_version", "unsupported_schema")
    for field in ("guidelines_version", "working_directory"):
        if not isinstance(cfg[field], str):
            fail(field)
    if not VERSION.fullmatch(cfg["guidelines_version"]):
        fail("guidelines_version", "invalid_version")
    if cfg["working_directory"] != ".working":
        fail("working_directory", "invalid_path")
    for key, value in cfg["project"].items():
        if not isinstance(value, str):
            fail("project." + key)
        if not value.strip():
            fail("project." + key, "unknown_value")
    kind = cfg["project"]["type"]
    if kind not in ("library", "guidelines"):
        fail("project.type", "unknown_value")
    for key in ("agents", "languages", "frameworks", "project_instructions"):
        values = cfg[key]
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            fail(key)
        cfg[key] = sorted(set(values))
    if not cfg["agents"] or set(cfg["agents"]) - {"codex", "claude"}:
        fail("agents", "unknown_value")
    if cfg["languages"] != (["go"] if kind == "library" else []):
        fail("languages", "unknown_value")
    if cfg["frameworks"]:
        fail("frameworks", "unknown_value")
    limits = cfg.pop("validation", {})
    fields(limits, (), ("agents_max_lines",), "validation.")
    if kind == "library":
        limits.setdefault("agents_max_lines", 80)
    if limits:
        n = limits["agents_max_lines"]
        if type(n) is not int:
            fail("validation.agents_max_lines")
        if n <= 0 or (kind == "library" and n > 80):
            fail("validation.agents_max_lines", "invalid_limit")
        cfg["validation"] = limits
    for rel in cfg["project_instructions"]:
        if (not rel.endswith(".md") or rel in ("AGENTS.md", "CLAUDE.md")
                or {".working", ".agent-guidelines"}.intersection(rel.split("/"))):
            fail("project_instructions", "invalid_path")
        try:
            content = paths.read(root, rel)
        except Error as exc:
            if exc.code == "E_CONFIG":
                fail("project_instructions", "invalid_path")
            raise
        if content is None:
            fail("project_instructions", "missing_instruction")
    return cfg


def parse(data: bytes, root: Path) -> dict:
    return normalize(decode(data), root)


def initialize(profile_data: bytes, profile: str, name: str | None, root: Path) -> bytes:
    raw = decode(profile_data)
    if profile not in PROFILES or raw.pop("profile", None) != profile:
        fail("profile", "unknown_value")
    fields(raw, (*KEYS, "project"), ("validation",))
    fields(raw["project"], ("type",), prefix="project.")
    kind, default = PROFILES[profile]
    if raw["project"]["type"] != kind:
        fail("project.type", "unknown_value")
    raw["project"]["name"] = default if name is None else name
    cfg = normalize(raw, root)
    # Match the profile's canonical presentation order, independent of set order.
    display = dict(cfg, agents=sorted(cfg["agents"], reverse=True))

    def value(v):
        return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")

    lines = [f"{key} = {value(display[key])}" for key in KEYS]
    lines += ["", "[project]", "name = " + value(cfg["project"]["name"]), "type = " + value(kind)]
    if "validation" in cfg:
        lines += ["", "[validation]", "agents_max_lines = " + str(cfg["validation"]["agents_max_lines"])]
    result = ("\n".join(lines) + "\n").encode()
    if parse(result, root) != cfg:
        fail("profile", "unknown_value")
    return result
