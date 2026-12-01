"""Symbian paths in OBEX FTP style.

Accepted examples::

    C:              root of volume C
    C:/             the same
    c:\\Data\\Images  backslashes are normalized too
    C:/Data/test.txt
    Data/Images     relative to the session's current directory
    /               server root (list of volumes)

A path is split into a volume and components; ``..`` is collapsed and ``.``
is discarded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import PathError

_VOLUME_RE = re.compile(r"^([A-Za-z]):(?=$|[/\\])")


@dataclass(frozen=True)
class RemotePath:
    volume: str | None      # "C", "E", or None for a relative path
    parts: tuple[str, ...]  # components without the volume

    @property
    def is_root(self) -> bool:
        return self.volume is None and not self.parts

    def __str__(self) -> str:
        if self.volume is None:
            return "/".join(self.parts) or "."
        return self.volume + ":/" + "/".join(self.parts) if self.parts else self.volume + ":"

    @property
    def name(self) -> str:
        return self.parts[-1] if self.parts else ""

    def parent(self) -> "RemotePath":
        if not self.parts:
            return self
        return RemotePath(self.volume, self.parts[:-1])

    def child(self, name: str) -> "RemotePath":
        return RemotePath(self.volume, self.parts + (name,))


def parse(text: str) -> RemotePath:
    """Parse a user-supplied path into a :class:`RemotePath`."""
    if text is None:
        raise PathError("empty path")

    raw = text.strip()
    if raw in ("", "/", "\\"):
        return RemotePath(None, ())

    normalized = raw.replace("\\", "/")
    volume: str | None = None

    match = _VOLUME_RE.match(normalized)
    if match:
        volume = match.group(1).upper()
        normalized = normalized[match.end():]
    elif normalized.startswith("/"):
        # Treat "/Data" as an absolute path on the current volume, but the
        # volume is unknown, so keep it relative to the server root.
        normalized = normalized[1:]
    elif re.match(r"^[A-Za-z]:", normalized):
        raise PathError(f"invalid volume in path: {text!r}")

    parts: list[str] = []
    for part in normalized.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        if "\x00" in part:
            raise PathError("path contains a NUL byte")
        parts.append(part)

    return RemotePath(volume, tuple(parts))


def split_parent(path: RemotePath) -> tuple[RemotePath, str]:
    """Return (parent directory, name) for file operations."""
    if not path.parts:
        raise PathError("a file or directory path is required, not a volume root")
    return path.parent(), path.name
