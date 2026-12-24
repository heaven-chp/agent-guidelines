"""Read regular files under a fixed root without following links."""

import errno
import os
from pathlib import Path
import re
import stat

from .models import Error


def check(rel: str) -> None:
    if (not isinstance(rel, str) or re.search(r"^[A-Za-z]:|[\\\x00-\x1f\x7f\s?#]", rel)
            or any(p in ("", ".", "..", ".git") for p in rel.split("/"))):
        raise Error("E_CONFIG", "invalid_path")


def read(root: Path, rel: str) -> bytes | None:
    check(rel)
    folder = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    *parents, leaf = rel.split("/")
    try:
        fd = os.open(root, folder)
        try:
            for part in parents:
                child = os.open(part, folder, dir_fd=fd)
                os.close(fd)
                fd = child
            handle = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(handle, "rb") as f:
                info = os.fstat(handle)
                if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                    raise Error("E_CONFIG", "invalid_path")
                return f.read()
        finally:
            os.close(fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.EISDIR, errno.ENAMETOOLONG):
            raise Error("E_CONFIG", "invalid_path") from None
        raise Error("E_IO", "read") from None
