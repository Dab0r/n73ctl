"""Logging for n73ctl.

Two independent streams: regular logs (stderr or a file) and OBEX packet
tracing. Tracing is enabled by ``--trace`` and writes a hex dump of every
packet at the DEBUG level.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

LOG = logging.getLogger("n73ctl")

TRACE = 5  # below DEBUG; enabled by --trace

logging.addLevelName(TRACE, "TRACE")


def _trace(self: logging.Logger, msg: str, *args, **kwargs) -> None:
    if self.isEnabledFor(TRACE):
        self._log(TRACE, msg, args, **kwargs)


logging.Logger.trace = _trace  # type: ignore[attr-defined]


def setup(level: str = "warning", log_file: str | None = None, trace: bool = False) -> None:
    """Configure the ``n73ctl`` logger.

    ``level`` is a standard level name (debug/info/warning/error).
    ``trace`` additionally enables TRACE (hex dumps of packets).
    """
    numeric = getattr(logging, level.upper(), logging.WARNING)
    if trace:
        numeric = TRACE

    logger = logging.getLogger("n73ctl")
    logger.setLevel(numeric)
    for handler in logger.handlers:
        try:
            handler.close()
        except Exception:  # pragma: no cover - closing must not break the CLI
            pass
    logger.handlers.clear()
    logger.propagate = False

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                            datefmt="%H:%M:%S")

    handler: logging.Handler
    if log_file:
        path = Path(log_file).expanduser()
        handler = logging.FileHandler(path, encoding="utf-8")
    else:
        handler = logging.StreamHandler(sys.stderr)

    handler.setFormatter(fmt)
    logger.addHandler(handler)


def hexdump(data: bytes, limit: int | None = None) -> str:
    """Compact hex dump for tracing."""
    view = data if limit is None else data[:limit]
    text = view.hex(" ")
    if limit is not None and len(data) > limit:
        text += f" … (+{len(data) - limit} B)"
    return text
