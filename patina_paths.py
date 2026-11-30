"""Descriptor-relative access for Patina library tools."""
import os
import stat
from contextlib import contextmanager


def parts_of(path):
    """A literal relative path within the selected vault."""
    if not isinstance(path, (str, os.PathLike)) or not isinstance(value := os.fspath(path), str):
        raise ValueError("vault path must be text")
    components = value.split("/")
    if not value or "\0" in value or any(part in ("", ".", "..") for part in components):
        raise ValueError(f"invalid vault path: {value!r}")
    return tuple(components)


@contextmanager
def directory(root, parts=()):
    """Open the vault and walk its child directories without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(root, flags)
    try:
        for part in parts:
            child = os.open(part, flags, dir_fd=current)
            os.close(current)
            current = child
        yield current
    finally:
        os.close(current)


@contextmanager
def open_regular(root, path):
    """Read from the exact regular file opened under root."""
    parts = parts_of(path)
    with directory(root, parts[:-1]) as parent:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(parts[-1], flags, dir_fd=parent)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError(f"not a regular vault file: {path!r}")
            with os.fdopen(fd, "rb", closefd=False) as source:
                yield source
        finally:
            os.close(fd)
