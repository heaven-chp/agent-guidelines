"""Validate either a virtual candidate or the local deployment, without sources."""
from pathlib import Path

from . import config, links, lockfile, paths, render
from .models import Error

CONFIG = ".agent-guidelines.toml"


def verify_owned(read, record, desired=None):
    """A missing file may be retired only when a new plan no longer needs it."""
    for item in record["outputs"]:
        path = item["path"]
        current = read(path)
        if current is None and desired is not None and path not in desired:
            continue
        if item["digest"] != lockfile.owned_digest(path, current):
            raise Error("E_OWNERSHIP", "modified", path=path)


def inspect(read, cfg):
    data = read(lockfile.LOCK)
    lockfile.require(data is not None)
    record = lockfile.parse(data)
    verify_owned(read, record)
    lockfile.require(record["config_digest"] == lockfile.digest(cfg))
    lockfile.require(record["source"]["version"] == cfg["guidelines_version"])
    if "claude" in cfg["agents"]:
        render.check_import(read(render.CLAUDE))
    agents = read(render.AGENTS)
    limit = cfg.get("validation", {}).get("agents_max_lines")
    if limit and agents.count(b"\n") + int(not agents.endswith(b"\n")) > limit:
        raise Error("E_LIMIT", "line_count", path=render.AGENTS)

    owned = {entry["path"] for entry in record["outputs"]}
    documents = owned.union(cfg["project_instructions"])
    for path in sorted(documents):
        data = read(path)
        if data is None:
            raise Error("E_SOURCE", "missing_reference", path=path)

        def visit(target):
            if target.startswith(".agent-guidelines/") and target not in owned:
                raise Error("E_OWNERSHIP", "lock", path=lockfile.LOCK)
            if read(target) is None:
                raise Error("E_SOURCE", "missing_reference", path=path)

        links.rewrite(render.decode(data, path), path, visit, strict=False)


def validate(root: Path) -> None:
    def read(path):
        return paths.read(root, path)

    data = read(CONFIG)
    if data is None:
        raise Error("E_CONFIG", "missing_field", path=CONFIG)
    inspect(read, config.parse(data, root))
