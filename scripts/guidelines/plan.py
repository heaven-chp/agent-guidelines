"""One read-only computation for preview, drift checks and revalidated application."""
import os
from pathlib import Path
import stat
import subprocess

from . import config, lockfile, paths, render, resolve, source, validate
from .lockfile import LOCK, digest, sha
from .models import Error, Plan
from .render import AGENTS, CLAUDE
from .validate import CONFIG


def _identity(root):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")

    def git(*args):
        proc = subprocess.run(["git", "--no-optional-locks", *args], cwd=root, env=env,
                              capture_output=True, stdin=subprocess.DEVNULL)
        return sha(proc.stdout) if not proc.returncode else None

    info = root.stat()
    branch = revision = None
    if (root / ".git").exists():
        branch = git("symbolic-ref", "-q", "HEAD")
        revision = git("rev-parse", "--verify", "HEAD")
    return os.fsencode(root.resolve()).hex(), info.st_dev, info.st_ino, branch, revision


def _sync(src, cfg, read):
    old_data = read(LOCK)
    record = lockfile.parse(old_data) if old_data is not None else None
    old = {}
    if record:
        old = {item["path"]: item for item in record["outputs"]}
        prior = record["source"]
        if (prior["version"] == src.catalog["version"] and prior["kind"] == "git"
                and src.kind == "git" and prior["revision"] != src.revision):
            raise Error("E_SOURCE", "revision_mismatch")
    previous = read(AGENTS)
    region = render.block(previous or b"")
    if not record and region is not None:
        raise Error("E_OWNERSHIP", "lock", path=LOCK)
    if record and region is None:
        raise Error("E_OWNERSHIP", "marker", path=AGENTS)

    rules = resolve.select(src.catalog, cfg)
    files = render.documents(src, rules, previous)
    if "claude" in cfg["agents"]:
        manual = read(CLAUDE)
        if CLAUDE in old or manual is None:
            files[CLAUDE] = render.IMPORT
        else:
            render.check_import(manual)

    if record:
        validate.verify_owned(read, record, files)
    for path in sorted(files.keys() - old.keys() - {AGENTS}):
        if read(path) is not None:
            raise Error("E_OWNERSHIP", "collision", path=path)

    retained = [old[p] for p in sorted(old.keys() - files.keys()) if read(p) is not None]
    files[LOCK] = lockfile.encode(src, cfg, rules, files, retained)
    pending = {item["path"] for item in retained}
    files.update({p: read(p) for p in pending})
    validate.inspect(lambda p: files[p] if p in files else read(p), cfg)
    return files, pending, record is None


def build(root: Path, source_root: Path, snapshot: bool, profile: str | None = None,
          name: str | None = None) -> Plan:
    before, modes = {}, {}

    def read(path):
        if path not in before:
            data = paths.read(root, path)
            before[path] = data
            modes[path] = None if data is None else stat.S_IMODE((root / path).lstat().st_mode)
        return before[path]

    current = read(CONFIG)
    if profile is None and current is None:
        raise Error("E_CONFIG", "missing_field", path=CONFIG)
    existing = config.parse(current, root) if current is not None else None
    src = source.load(source_root, snapshot, profile)
    preview = None
    if profile is not None:
        candidate = config.initialize(src.files[f"profiles/{profile}.toml"], profile, name, root)
        cfg = config.parse(candidate, root)
        if existing is not None and cfg != existing:
            raise Error("E_OWNERSHIP", "collision", path=CONFIG)
        after, pending, initial = {CONFIG: current or candidate}, set(), False
        preview = candidate.decode()
    else:
        cfg = existing
    if cfg["guidelines_version"] != src.catalog["version"]:
        raise Error("E_SOURCE", "version_mismatch")
    for doc in cfg["project_instructions"]:
        if read(doc) is None:
            raise Error("E_CONFIG", "missing_instruction", field="project_instructions")
    if profile is None:
        after, pending, initial = _sync(src, cfg, read)

    changes = []
    for path in sorted(after, key=lambda p: (p == LOCK, p)):
        old, new = read(path), after[path]
        if path in pending:
            action, reason = "remove-pending", "retired"
        elif old == new:
            continue
        elif old is None:
            action, reason = "create", "missing"
        elif path == AGENTS and initial:
            action, reason = "insert", "initial_insertion"
        else:
            action, reason = "update", "content_changed"
        changes.append(dict(path=path, scope="block" if path == AGENTS else "file",
                            action=action, reason=reason, before=sha(old), after=sha(new)))
    plan_id = digest(dict(
        target=_identity(root), profile=profile, name=name, tool=lockfile.TOOL_VERSION,
        kind=src.kind, revision=src.revision, source={p: sha(d) for p, d in src.files.items()},
        config=cfg, modes=modes, before={p: sha(d) for p, d in before.items()},
        after={p: sha(d) for p, d in after.items()}, changes=changes))
    return Plan(root, plan_id, changes, before, after, modes, preview)
