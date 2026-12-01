"""n73ctl — a minimal CLI for file access to a Nokia N73 over USB OBEX.

PyOBEX is vendored under ``n73ctl/vendor`` (GPL-3.0-or-later) because the
PyPI package pulls in PyBluez, which does not build on Python 3.12+. PyOBEX
imports itself as a top-level ``PyOBEX`` package, so the vendor directory is
added to ``sys.path``.
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "0.1.0"

VENDOR_DIR = Path(__file__).resolve().parent / "vendor"

if VENDOR_DIR.is_dir() and str(VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(VENDOR_DIR))
