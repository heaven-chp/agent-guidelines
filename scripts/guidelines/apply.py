"""Apply only a revalidated plan under a per-worktree lock."""

from collections.abc import Callable
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess

from .models import Error, Plan
from .paths import check, read
from .recovery import CleanupFailure, Conflict, Journal, changed, install, output_mode, restore


def _git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(["git", "--no-optional-locks", *args], cwd=root, env=env,
                            capture_output=True, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise Error("E_CONFIG", "invalid_path")
    return result.stdout


def _excluded(root):
    # Do not create even the lock file in a tracked or non-ignored directory.
    if (_git(root, "rev-parse", "--show-prefix").strip()
            or _git(root, "ls-files", "--", ".working")):
        raise Error("E_CONFIG", "invalid_path")
    _git(root, "check-ignore", "-q", "--", ".working/agent-guidelines/")


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate recovery field")
    return fields


def _finished(run):
    status = json.loads(read(run, "status.json"), object_pairs_hook=_unique_fields)
    state, installed = status["state"], status["installed"]
    if (state not in ("completed", "restored") or status["pending"] != []
            or not isinstance(installed, list)):
        return False
    # A failed prepare can be rolled back before the journal exists.
    raw = read(run, "journal.json")
    if raw is None:
        return state == "restored" and not installed
    journal = json.loads(raw, object_pairs_hook=_unique_fields)
    files = journal["files"]
    if not isinstance(files, list) or not files:
        return False
    order = [item["path"] for item in files]
    for rel in order:
        check(rel)
        _rank(rel)
    if len(set(order)) != len(order):
        return False
    return installed == (order if state == "completed" else order[:len(installed)])


def _check_runs(base):
    runs = set()
    for run in base.iterdir():
        if run.name == "apply.lock":
            continue
        try:
            if _finished(run):
                runs.add(run.name)
                continue
        except (Error, OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
        raise Error("E_RECOVERY", "incomplete")
    return frozenset(runs)


@contextmanager
def _workspace(root, write):
    """Anchor private recovery paths to a directory descriptor on Linux."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for name in (".working", "agent-guidelines"):
            if write:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                child = os.open(name, flags, dir_fd=fd)
            except FileNotFoundError:
                if write:
                    raise
                yield None, frozenset()
                return
            except (NotADirectoryError, PermissionError):
                raise Error("E_CONFIG", "invalid_path") from None
            os.close(fd)
            fd = child
        opt = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT | os.O_RDWR if write else os.O_RDONLY)
        try:
            lock = os.open("apply.lock", opt, 0o600, dir_fd=fd)
        except FileNotFoundError:
            if write:
                raise
            lock = None
        try:
            if lock is not None:
                info = os.fstat(lock)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise Error("E_CONFIG", "invalid_path")
                try:
                    op = fcntl.LOCK_EX if write else fcntl.LOCK_SH
                    fcntl.flock(lock, op | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Error("E_BUSY", "active_writer") from None
            base = Path(f"/proc/self/fd/{fd}")
            yield base, _check_runs(base)
        finally:
            if lock is not None:
                os.close(lock)
    finally:
        os.close(fd)


def check_state(root: Path, expected: frozenset[str] | None = None) -> frozenset[str]:
    # Even a fully rolled-back writer can expose temporary files to a reader.
    with _workspace(root, False) as (_, runs):
        if expected is not None and runs != expected:
            raise Error("E_CHANGED", "plan_mismatch")
        return runs


def _rank(rel):
    if rel.startswith(".agent-guidelines/rules/"):
        return 0, rel
    if rel.startswith(".agent-guidelines/templates/"):
        return 1, rel
    ranks = {".agent-guidelines.toml": 0, "AGENTS.md": 2,
             "CLAUDE.md": 3, ".agent-guidelines/lock.json": 4}
    if rel not in ranks:
        raise Error("E_CONFIG", "invalid_path")
    return ranks[rel], rel


def _transaction(base, plan, order, verify):
    journal = Journal(base)
    created = []
    try:
        journal.prepare(plan, order)
        for rel in order:
            install(plan, rel, created)
            journal.installed.append(rel)
            journal.status("applying")
        verify()
        for rel, old in plan.before.items():
            expected = plan.after[rel] if rel in order else old
            if read(plan.root, rel) != expected:
                changed(rel)
            if expected is not None:
                mode = output_mode(plan, rel) if rel in order else plan.modes[rel]
                if stat.S_IMODE((plan.root / rel).lstat().st_mode) != mode:
                    changed(rel)
        journal.status("completed")
    except Exception as cause:
        if isinstance(cause, CleanupFailure) and cause.published is not None:
            journal.installed.append(cause.published)
        pending = restore(plan, journal.installed, created)
        if isinstance(cause, Conflict):
            pending.append(cause.unresolved)
        if isinstance(cause, CleanupFailure):
            pending.append(cause.temporary)
        try:
            journal.status("incomplete" if pending else "restored", pending)
        except OSError:
            raise Error("E_RECOVERY", "incomplete") from cause
        if pending:
            raise Error("E_RECOVERY", "incomplete", path=pending[0]) from cause
        raise


def execute(root: Path, expected: str, build: Callable[[], Plan],
            verify: Callable[[], None]) -> Plan:
    """The first computation allows a no-op to leave no filesystem artifacts."""
    try:
        initial = check_state(root)
        plan = build()
        if plan.plan_id != expected or plan.root != root:
            raise Error("E_CHANGED", "plan_mismatch")
        order = sorted((c["path"] for c in plan.changes if c["action"] != "remove-pending"),
                       key=_rank)
        if not order:
            check_state(root, initial)
            return plan
        _excluded(root)
        with _workspace(root, True) as (base, _):
            if build() != plan:
                raise Error("E_CHANGED", "plan_mismatch")
            _excluded(root)
            _transaction(base, plan, order, verify)
        return plan
    except OSError:
        raise Error("E_IO", "write") from None
