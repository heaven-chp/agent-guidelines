"""Local write-ahead journal and conditional rollback. No automatic stale replay."""

import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
from contextlib import contextmanager

from .models import Error, Plan


def changed(rel):
    raise Error("E_CHANGED", "plan_mismatch", path=rel)


class CleanupFailure(OSError):
    """A temporary entry survived, possibly as a link to published content."""

    def __init__(self, rel, temp, published):
        self.published = rel if published else None
        self.temporary = str(Path(rel).with_name(temp))


class Conflict(CleanupFailure):
    """Both paths require inspection. Neither should be rolled back blindly."""

    def __init__(self, rel, temp):
        super().__init__(rel, temp, False)
        self.unresolved = rel


@contextmanager
def parent(root, rel, created=None):
    """Pin path components. Never traverse a symlink, even during rollback."""
    parts = rel.split("/")
    if any(part in ("", ".", "..", ".git", ".working") for part in parts):
        raise Error("E_CONFIG", "invalid_path")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(root, flags)
    try:
        for index, part in enumerate(parts[:-1]):
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if created is None:
                    raise
                os.mkdir(part, 0o755, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
                created.append(("/".join(parts[:index+1]), os.fstat(child)))
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


def compare(fd, name, rel, data, mode):
    """Compare the current directory entry against the expected bytes and mode."""
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        if data is None:
            return
        changed(rel)
    if (data is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) != mode):
        changed(rel)
    raw = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(raw, "rb") as file:
        if not os.path.samestat(info, os.fstat(raw)) or file.read() != data:
            changed(rel)


_NOREPLACE = 1
_EXCHANGE = 2


def _rename(fd, src, dst, flags):
    """Linux renameat2 keeps both entries recoverable across publication."""
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise OSError(errno.ENOSYS, "renameat2 unavailable") from None
    if rename(fd, os.fsencode(src), fd, os.fsencode(dst), flags) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _cleanup(fd, temp, rel, published):
    try:
        os.unlink(temp, dir_fd=fd)
    except OSError as exc:
        raise CleanupFailure(rel, temp, published) from exc


def replace(fd, name, rel, old, old_mode, new, mode):
    temp = ".guide-" + os.urandom(16).hex()
    staged = False
    published = False
    try:
        if new is not None:
            raw = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
            staged = True
            with os.fdopen(raw, "wb") as file:
                file.write(new)
                file.flush()
                os.fchmod(raw, mode)
                os.fsync(raw)
        compare(fd, name, rel, old, old_mode)
        if old is None:
            os.link(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
            published = True
            return
        flags = _NOREPLACE if new is None else _EXCHANGE
        # Never clean up unconditionally across the syscall. An interrupt
        # after a successful exchange leaves the displaced entry at temp.
        staged = False
        try:
            _rename(fd, name, temp, flags)
        except OSError as exc:
            staged = new is not None
            if isinstance(exc, FileNotFoundError):
                changed(rel)
            raise
    finally:
        if staged:
            _cleanup(fd, temp, rel, published)

    try:
        compare(fd, temp, rel, old, old_mode)
    except (Error, OSError):
        # Undo a concurrent edit without discarding a second writer's data.
        try:
            compare(fd, name, rel, new, mode)
            _rename(fd, temp, name, flags)
            if new is not None:
                compare(fd, temp, rel, new, mode)
        except (Error, OSError) as exc:
            raise Conflict(rel, temp) from exc
        if new is not None:
            _cleanup(fd, temp, rel, False)
        raise
    _cleanup(fd, temp, rel, True)


def output_mode(plan, rel):
    mode = plan.modes[rel]
    return 0o644 if mode is None else mode


def install(plan, rel, created_dirs):
    with parent(plan.root, rel, created_dirs) as (fd, name):
        replace(fd, name, rel, plan.before[rel], plan.modes[rel],
                plan.after[rel], output_mode(plan, rel))


def restore(plan, installed, created_dirs):
    """Undo only our own published entries. Keep externally modified files."""
    pending = []
    for rel in reversed(installed):
        try:
            with parent(plan.root, rel) as (fd, name):
                replace(fd, name, rel, plan.after[rel], output_mode(plan, rel),
                        plan.before[rel], plan.modes[rel])
                os.fsync(fd)
                compare(fd, name, rel, plan.before[rel], plan.modes[rel])
        except CleanupFailure as exc:
            pending.extend([rel, exc.temporary])
        except (OSError, Error):
            pending.append(rel)
    for rel, info in reversed(created_dirs):
        try:
            with parent(plan.root, rel) as (fd, name):
                if os.path.samestat(info, os.stat(name, dir_fd=fd, follow_symlinks=False)):
                    os.rmdir(name, dir_fd=fd)
                else:
                    pending.append(rel)
        except (OSError, Error):
            pending.append(rel)
    return pending


def _write(path, data):
    with path.open("xb") as file:
        os.fchmod(file.fileno(), 0o600)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _json(data):
    return (json.dumps(data, sort_keys=True) + "\n").encode()


class Journal:
    def __init__(self, base: Path):
        self.path = Path(tempfile.mkdtemp(dir=base, prefix="run-"))
        self.installed = []

    def status(self, state, pending=()):
        temp = self.path / ("status-" + os.urandom(8).hex())
        _write(temp, _json(dict(state=state, installed=self.installed, pending=pending)))
        os.replace(temp, self.path / "status.json")

    def prepare(self, plan: Plan, order):
        backup = self.path / "before"
        backup.mkdir(mode=0o700)
        records = []
        for i, rel in enumerate(order):
            old = plan.before[rel]
            if old is not None:
                _write(backup / str(i), old)
            records.append(dict(path=rel, mode=plan.modes[rel],
                                before=None if old is None else hashlib.sha256(old).hexdigest(),
                                after=hashlib.sha256(plan.after[rel]).hexdigest(),
                                backup=None if old is None else str(i)))
        root = plan.root.stat()
        temp = self.path / "journal.tmp"
        _write(temp, _json(dict(
            execution=self.path.name, plan_id=plan.plan_id, files=records,
            target=[root.st_dev, root.st_ino])))
        os.replace(temp, self.path / "journal.json")
        self.status("prepared")
