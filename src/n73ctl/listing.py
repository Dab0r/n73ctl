"""Parser for ``x-obex/folder-listing`` (OBEX FTP).

The format is XML with a DOCTYPE and an internal subset (the N73 sends exactly
that), so the standard ElementTree is used: it does not fetch the external DTD.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .errors import ListingError

#: Approximate limit so a malformed response cannot consume all memory.
MAX_LISTING_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class Entry:
    name: str
    is_dir: bool
    size: int | None = None
    modified: datetime | None = None
    user_perm: str | None = None
    mem_type: str | None = None
    label: str | None = None
    attrs: dict[str, str] = field(default_factory=dict, compare=False)

    def sort_key(self) -> tuple[int, str]:
        return (0 if self.is_dir else 1, self.name.casefold())


def _parse_time(value: str | None) -> datetime | None:
    """Symbian: ``20070122T000018Z``; sometimes with ``+hhmm``/``-hhmm``."""
    if not value:
        return None
    text = value.strip()
    try:
        if text.endswith("Z"):
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    except ValueError:
        pass
    return None


def parse(data: bytes) -> list[Entry]:
    """Return directory entries without the service ``parent-folder`` element."""
    if not data:
        raise ListingError("empty response instead of folder-listing")
    if len(data) > MAX_LISTING_BYTES:
        raise ListingError(f"folder-listing is too large: {len(data)} bytes")

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        snippet = data[:200].decode("utf-8", "replace")
        raise ListingError(f"failed to parse folder-listing: {exc}",
                           hint=f"response starts with: {snippet!r}") from exc

    if root.tag != "folder-listing":
        raise ListingError(f"expected <folder-listing>, got <{root.tag}>")

    entries: list[Entry] = []
    for node in root:
        if node.tag not in ("folder", "file"):
            continue  # skip parent-folder and unknown elements

        name = node.get("name")
        if not name:
            continue

        size: int | None = None
        raw_size = node.get("size")
        if raw_size is not None:
            try:
                size = int(raw_size)
            except ValueError:
                size = None

        entries.append(
            Entry(
                name=name,
                is_dir=(node.tag == "folder"),
                size=size,
                modified=_parse_time(node.get("modified")),
                user_perm=node.get("user-perm"),
                mem_type=node.get("mem-type"),
                label=node.get("label"),
                attrs=dict(node.attrib),
            )
        )

    entries.sort(key=Entry.sort_key)
    return entries


def format_time(value: datetime | None) -> str:
    if value is None:
        return "-"
    return value.strftime("%Y-%m-%d %H:%M")


def human_size(size: int | None) -> str:
    if size is None:
        return "-"
    units = ("B", "KiB", "MiB", "GiB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
