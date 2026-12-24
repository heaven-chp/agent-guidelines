"""Independent filesystem and Git observations for isolated repositories."""

from dataclasses import dataclass
from hashlib import sha256
import os
import stat


@dataclass(frozen=True)
class Entry:
    kind: int
    mode: int
    size: int
    modified_ns: int
    data: bytes
    digest: str


def tree(root):
    entries = {}
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if rel.parts[0] == ".git":
            continue
        info = path.lstat()
        data = b""
        if stat.S_ISREG(info.st_mode):
            data = path.read_bytes()
        elif stat.S_ISLNK(info.st_mode):
            data = os.readlink(os.fsencode(path))
        entries[rel.as_posix()] = Entry(
            stat.S_IFMT(info.st_mode), stat.S_IMODE(info.st_mode), info.st_size,
            info.st_mtime_ns, data, sha256(data).hexdigest())
    return entries


def git_state(git, root):
    return {
        "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        "head": git(root, "rev-parse", "HEAD"),
        "index": git(root, "ls-files", "--stage", "-z"),
        "untracked": git(root, "ls-files", "--others", "--exclude-standard", "-z"),
    }
