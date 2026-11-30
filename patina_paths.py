"""Descriptor-relative access for Patina library tools."""
import errno
import os
import stat
import unicodedata
import uuid
from contextlib import contextmanager
from pathlib import Path


def parts_of(path):
    """A literal relative path within the selected vault."""
    if not isinstance(path, (str, os.PathLike)) or not isinstance(value := os.fspath(path), str):
        raise ValueError("vault path must be text")
    components = value.split("/")
    if not value or "\0" in value or any(part in ("", ".", "..") for part in components):
        raise ValueError(f"invalid vault path: {value!r}")
    return tuple(components)


@contextmanager
def directory(root, parts=(), *, create=False):
    """Open the vault and walk its child directories without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(root, flags)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=current)
                except FileExistsError:
                    pass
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


class VaultFiles:
    """All operations use the selected vault and resolve descendants without symlinks."""

    def __init__(self, root):
        self.root = root

    @contextmanager
    def parent(self, path, *, create=False):
        parts = parts_of(path)
        with directory(self.root, parts[:-1], create=create) as fd:
            yield fd, parts[-1]

    @staticmethod
    def entry(fd, name):
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError(f"unsupported vault entry: {name!r}")
        return info

    def stat(self, path):
        try:
            with self.parent(path) as (fd, name):
                return self.entry(fd, name)
        except FileNotFoundError:
            return None

    def is_file(self, path):
        info = self.stat(path)
        return info is not None and stat.S_ISREG(info.st_mode)

    def is_dir(self, path):
        info = self.stat(path)
        return info is not None and stat.S_ISDIR(info.st_mode)

    def exact(self, path):
        def nfc(name):
            return unicodedata.normalize("NFC", name)

        parts = parts_of(path)
        for index, part in enumerate(parts):
            with directory(self.root, parts[:index]) as fd:
                if nfc(part) not in {nfc(name) for name in os.listdir(fd)}:
                    return False
        return True

    def read_bytes(self, path):
        with open_regular(self.root, path) as source:
            return source.read()

    def write_bytes(self, path, data):
        with self.parent(path, create=True) as (fd, name):
            self.entry(fd, name)
            temporary = ".patina-" + uuid.uuid4().hex + ".tmp"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            opened = os.open(temporary, flags, 0o644, dir_fd=fd)
            try:
                with os.fdopen(opened, "wb") as output:
                    output.write(data)
                os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(temporary, dir_fd=fd)
                except FileNotFoundError:
                    pass

    def unlink(self, path):
        with self.parent(path) as (fd, name):
            self.entry(fd, name)
            os.unlink(name, dir_fd=fd)

    def rename(self, old, new, *, overwrite=False):
        with self.parent(old) as (src, source), self.parent(new, create=True) as (dst, target):
            original = self.entry(src, source)
            existing = self.entry(dst, target)
            if existing and not overwrite and (original is None or not os.path.samestat(original, existing)):
                raise FileExistsError(f"already exists: {new}")
            os.rename(source, target, src_dir_fd=src, dst_dir_fd=dst)

    def same(self, first, second):
        a, b = self.stat(first), self.stat(second)
        return a is not None and b is not None and os.path.samestat(a, b)

    def entries(self, path=None):
        parts = parts_of(path) if path is not None else ()
        with directory(self.root, parts) as fd, os.scandir(fd) as iterator:
            return [(entry.name, entry.is_dir(follow_symlinks=False), entry.is_symlink()) for entry in iterator]

    def descendants(self, path=None, *, skip_dir=None):
        stack = [Path(path) if path is not None else None]
        while stack:
            folder = stack.pop()
            for name, is_dir, is_link in self.entries(folder):
                child = folder / name if folder is not None else Path(name)
                yield child, is_dir, is_link
                if is_dir and (skip_dir is None or not skip_dir(name)):
                    stack.append(child)

    def remove_empty(self, path):
        try:
            with self.parent(path) as (fd, name):
                os.rmdir(name, dir_fd=fd)
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                raise
            return False
        return True
