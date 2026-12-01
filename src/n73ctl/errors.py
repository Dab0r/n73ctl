"""Single error taxonomy for n73ctl.

Every error carries a short code (for scripts) and an optional hint (for
humans). The CLI prints ``code: message`` and, if present, ``hint: ...``.
"""

from __future__ import annotations


class N73Error(Exception):
    """Base error. ``exit_code`` is used by the CLI."""

    code = "error"
    exit_code = 1

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


class DeviceNotFound(N73Error):
    code = "device-not-found"
    exit_code = 2


class PermissionDenied(N73Error):
    code = "permission-denied"
    exit_code = 3


class DeviceBusy(N73Error):
    code = "device-busy"
    exit_code = 4


class TransportError(N73Error):
    code = "transport-error"
    exit_code = 5


class TransportTimeout(TransportError):
    code = "transport-timeout"


class ProtocolError(N73Error):
    code = "protocol-error"
    exit_code = 6


class ObexRefused(ProtocolError):
    """The server replied with an OBEX failure code (Forbidden, NotFound, ...)."""

    code = "obex-refused"


class ListingError(N73Error):
    code = "bad-listing"
    exit_code = 7


class PathError(N73Error):
    code = "bad-path"
    exit_code = 8


class LocalFileError(N73Error):
    code = "local-file"
    exit_code = 9


class Unsupported(N73Error):
    code = "unsupported"
    exit_code = 10
