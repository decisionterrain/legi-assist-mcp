"""Descriptor-relative, read-only access to a single pinned data directory."""

import json
import os
import stat
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

T = TypeVar("T")
MAX_JSON = 32 * 1024 * 1024
MAX_TEXT = 8 * 1024 * 1024
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class Files:
    def __init__(self, root: Path):
        self._root = os.open(root, DIRECTORY)
        self._cache: OrderedDict[tuple[str, ...], tuple[tuple[int, ...], Any]] = OrderedDict()
        self._lock = Lock()

    def close(self) -> None:
        os.close(self._root)

    @contextmanager
    def _open(self, *parts: str, directory: bool = False) -> Iterator[int]:
        # Open each component relative to its already-open parent. A rename
        # between validation and open cannot redirect a read through a symlink.
        if any(p in ("", ".", "..") or "/" in p or "\x00" in p for p in parts):
            raise ToolError("Invalid data path.")
        fd = os.open(".", DIRECTORY, dir_fd=self._root)
        try:
            for index, part in enumerate(parts):
                flags = DIRECTORY
                if not directory and index == len(parts) - 1:
                    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            if not directory and not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ToolError("Expected a regular data file.")
            yield fd
        except OSError:
            raise ToolError("Local data missing, unreadable or unsafe.") from None
        finally:
            os.close(fd)

    def names(self, *parts: str) -> list[str]:
        with self._open(*parts, directory=True) as fd:
            return os.listdir(fd)

    def regular_files(self, *parts: str) -> list[str]:
        with self._open(*parts, directory=True) as fd, os.scandir(fd) as entries:
            return [entry.name for entry in entries if entry.is_file(follow_symlinks=False)]

    def exists(self, *parts: str) -> bool:
        try:
            with self._open(*parts):
                return True
        except ToolError:
            return False

    @staticmethod
    def _version(fd: int) -> tuple[int, ...]:
        s = os.fstat(fd)
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns

    def _read(self, fd: int, limit: int) -> str:
        before = self._version(fd)
        if os.fstat(fd).st_size > limit:
            raise ToolError("Local file exceeds the size limit.")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit or before != self._version(fd):
            raise ToolError("Local data changed during this read. Retry the request.")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ToolError("Invalid UTF-8 in local data.") from None

    def text(self, *parts: str) -> str:
        with self._open(*parts) as fd:
            return self._read(fd, MAX_TEXT)

    def export(self, *parts: str, parse: Callable[[Any], T]) -> T:
        with self._lock, self._open(*parts) as fd:
            version = self._version(fd)
            cached = self._cache.get(parts)
            if cached and version == cached[0]:
                self._cache.move_to_end(parts)
                return cached[1]
            try:
                value = parse(json.loads(self._read(fd, MAX_JSON)))
            except (ValueError, RecursionError, OverflowError):
                raise ToolError("Invalid local JSON export. Check the data or retry after refresh.") from None
            self._cache[parts] = version, value
            self._cache.move_to_end(parts)
            if len(self._cache) > 8:
                self._cache.popitem(last=False)
            return value
