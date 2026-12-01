"""OBEX FTP session for the Nokia N73.

This module contains the protocol-facing code:

* CONNECT with the Folder Browsing service Target UUID (as ObexFTP does);
* directory navigation (SETPATH) with support for ``C:``/``E:`` volumes;
* listing (``x-obex/folder-listing``), GET, streaming PUT, DELETE, MKDIR;
* verification that the N73 does not expose OBEX Push over USB
  (see docs/validation.md).

The USB transport and the CLI know nothing about OBEX details; this module is
the boundary between them.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import BinaryIO, Callable

from PyOBEX import client as pyobex_client
from PyOBEX import headers, requests, responses
from PyOBEX.common import UnknownResponse

from . import usb as usbdev
from .errors import ObexRefused, PathError, ProtocolError, TransportError
from .listing import Entry, parse as parse_listing
from .log import LOG
from .paths import RemotePath, split_parent
from .transport import ObexUsbSocket

#: Folder Browsing Service (ObexFTP UUID_FBS).
FBS_UUID = bytes.fromhex("f9ec7bc4953c11d2984e525400dc9e09")

#: OBEX Object Push, 128-bit Bluetooth UUID 0x1105.
OPP_UUID = bytes.fromhex("0000110500001000800000805f9b34fb")

#: Maximum packet size we are willing to send in one OBEX packet.
SAFE_MTU = 0x4000

MIME_BY_SUFFIX = {
    ".sis": "application/vnd.symbian.install",
    ".sisx": "application/vnd.symbian.install",
    ".jar": "application/java-archive",
    ".jad": "text/vnd.sun.j2me.app-descriptor",
    ".txt": "text/plain",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".3gp": "video/3gpp",
}

RESPONSE_NAMES = {
    0x80: "Continue",
    0x90: "Continue",
    0xA0: "Success",
    0xC0: "Bad Request",
    0xC1: "Unauthorized",
    0xC2: "Payment Required",
    0xC3: "Forbidden",
    0xC4: "Not Found",
    0xC5: "Not Acceptable",
    0xC6: "Conflict",
    0xC7: "Gone",
    0xC8: "Precondition Failed",
    0xC9: "Request Entity Too Large",
    0xCA: "Request URL Too Large",
    0xCB: "Unsupported Media Type",
    0xCC: "Internal Server Error",
    0xCD: "Not Implemented",
    0xCE: "Database Full",
    0xCF: "Database Locked",
}

Progress = Callable[[int, int | None], None]


def _response_name(code: int) -> str:
    return RESPONSE_NAMES.get(code, f"0x{code:02X}")


def _fail(action: str, response) -> ObexRefused:
    code = getattr(response, "code", 0)
    return ObexRefused(
        f"{action}: phone replied '{_response_name(code)}' (0x{code:02X})",
        hint=_hint_for_code(code),
    )


def _hint_for_code(code: int) -> str | None:
    if code == 0xC1:
        return "the phone requires authorization; unusual for OBEX FTP"
    if code == 0xC3:
        return "the service or directory is forbidden in this USB mode"
    if code == 0xC4:
        return "check the path and volume (C:/ or E:/); list volumes with: n73ctl ls"
    if code == 0xC5:
        return "the phone does not accept this file type; check the extension/MIME"
    if code == 0xCB:
        return "unsupported MIME type for OBEX Push"
    if code == 0xCE:
        return "the phone is out of space"
    return None


def _is_success(response) -> bool:
    return isinstance(response, responses.Success) and not isinstance(
        response, responses.Continue)


class ObexSession:
    """One OBEX session over an open USB channel."""

    def __init__(self, sock: ObexUsbSocket, mtu_cap: int = SAFE_MTU):
        self.sock = sock
        self._mtu_cap = max(64, min(mtu_cap, SAFE_MTU))
        # Use the base Client, not BrowserClient: BrowserClient always adds
        # the FBS UUID, while OBEX Push needs CONNECT without a Target.
        self.client = pyobex_client.Client(None, None)
        self.client.set_socket(sock)
        self._cwd = RemotePath(None, ())
        self._mtu = SAFE_MTU
        self._connected = False

    # --- lifecycle ------------------------------------------------------------

    @classmethod
    def open(cls, channel: usbdev.ObexChannel, timeout_ms: int = 20000,
             mtu_cap: int = SAFE_MTU) -> "ObexSession":
        sock = ObexUsbSocket(channel, timeout_ms=timeout_ms).open()
        session = cls(sock, mtu_cap=mtu_cap)
        try:
            session.connect()
        except Exception:
            sock.close()
            raise
        return session

    def connect(self, target: bytes | None = FBS_UUID) -> None:
        header_list = [headers.Target(target)] if target is not None else []
        response = self.client.connect(header_list=header_list)

        if not isinstance(response, responses.ConnectSuccess):
            raise _fail("CONNECT", response)

        remote = response.max_packet_length or SAFE_MTU
        self._mtu = max(64, min(remote, self._mtu_cap))
        self._connected = True
        LOG.debug(
            "CONNECT ok: OBEX %d.%d, mtu=%d (phone advertised %d)",
            response.obex_version.major, response.obex_version.minor,
            self._mtu, remote,
        )

    @property
    def mtu(self) -> int:
        return self._mtu

    def close(self) -> None:
        if self._connected:
            try:
                response = self.client.disconnect()
                if not _is_success(response):
                    LOG.debug("DISCONNECT: %s", _response_name(getattr(response, "code", 0)))
            except (TransportError, ProtocolError) as exc:
                LOG.debug("DISCONNECT failed: %s", exc)
            self._connected = False
        self.sock.close()

    def __enter__(self) -> "ObexSession":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # --- low level ------------------------------------------------------------

    def _send(self, request, header_list=(), with_connection_id: bool = True):
        """Send one request and read one response.

        ConnectionId is added only to the first packet of an operation: the
        N73 (like OpenOBEX) does not expect it in PUT continuations.
        """
        items = list(header_list)
        if with_connection_id and self.client.connection_id is not None:
            items.insert(0, self.client.connection_id)
        request.header_data = items
        packet = request.encode()

        if len(packet) > self._mtu:
            raise ProtocolError(
                f"packet {len(packet)} B exceeds negotiated MTU {self._mtu} B")

        self.sock.sendall(packet)
        return self.client.response_handler.decode(self.sock)

    def _require(self, response, action: str):
        if _is_success(response):
            return response
        raise _fail(action, response)

    # --- navigation -----------------------------------------------------------

    def goto(self, target: RemotePath, create: bool = False) -> None:
        """Move from the session's current directory to ``target``."""
        if target.volume is None:
            if target.parts:
                raise PathError(
                    f"specify the volume explicitly, e.g. C:/{'/'.join(target.parts)}",
                    hint="list volumes with: n73ctl ls",
                )
            if self._cwd.is_root:
                return
            target = RemotePath(None, ())

        if not self._cwd.is_root and self._cwd.volume != target.volume:
            raise PathError(
                f"switching volumes within one session is not supported "
                f"({self._cwd.volume}: -> {target.volume}:)",
                hint="run operations on different volumes as separate commands",
            )

        if self._cwd.is_root:
            self._setpath(f"{target.volume}:", create=False)
            self._cwd = RemotePath(target.volume, ())

        common = 0
        while (common < len(self._cwd.parts) and common < len(target.parts)
               and self._cwd.parts[common] == target.parts[common]):
            common += 1

        while len(self._cwd.parts) > common:
            self._setpath("", create=False, to_parent=True)
            self._cwd = self._cwd.parent()

        for name in target.parts[common:]:
            self._descend(name, create=create)
            self._cwd = self._cwd.child(name)

    def _descend(self, name: str, create: bool) -> None:
        """Enter a directory; with ``create``, create it only if missing.

        The N73 replies ``Unauthorized`` to SETPATH with the create flag for
        an existing directory, so always try a normal entry first.
        """
        response = self.client.setpath(name, create_dir=False)
        if _is_success(response):
            LOG.debug("SETPATH '%s' ok (cwd=%s)", name, self._cwd)
            return

        code = getattr(response, "code", 0)
        if create and code == 0xC4:  # Not Found: the directory really is absent
            self._setpath(name, create=True)
            return

        raise _fail(f"SETPATH '{name}'", response)

    def _setpath(self, name: str, create: bool, to_parent: bool = False) -> None:
        response = self.client.setpath(name, create_dir=create, to_parent=to_parent)
        action = "MKDIR" if create else "SETPATH"
        self._require(response, f"{action} '{name}'")
        LOG.debug("%s '%s' ok (cwd=%s)", action, name, self._cwd)

    # --- operations -----------------------------------------------------------

    def listdir(self, path: RemotePath | None = None) -> list[Entry]:
        if path is not None:
            self.goto(path)

        result = self.client.get(
            "",
            header_list=[headers.Type(b"x-obex/folder-listing")],
        )
        if not isinstance(result, tuple):
            raise _fail(f"LIST '{self._cwd}'", result)

        _headers, body = result
        entries = parse_listing(body)
        LOG.debug("LIST %s: %d entries, %d B XML", self._cwd, len(entries), len(body))
        return entries

    def get(self, path: RemotePath, fileobj: BinaryIO,
            progress: Progress | None = None) -> int:
        parent, name = split_parent(path)
        self.goto(parent)

        written = 0
        expected: int | None = None

        def on_response(response):
            nonlocal written, expected
            if isinstance(response, responses.FailureResponse) or isinstance(
                    response, UnknownResponse):
                raise _fail(f"GET '{path}'", response)

            for header in response.header_data:
                if isinstance(header, (headers.Body, headers.EndOfBody)):
                    fileobj.write(header.data)
                    written += len(header.data)
                    if progress:
                        progress(written, expected)
                elif isinstance(header, headers.Length):
                    expected = header.decode()

        self.client.get(name, callback=on_response)

        if expected is not None and written != expected:
            raise ProtocolError(
                f"GET '{path}': received {written} B, phone advertised {expected} B")

        LOG.debug("GET '%s': %d B", path, written)
        return written

    def put(self, path: RemotePath, fileobj: BinaryIO, size: int,
            mime: str | None = None, progress: Progress | None = None) -> int:
        parent, name = split_parent(path)
        self.goto(parent)
        return self._stream_put(name, fileobj, size, mime=mime, progress=progress)

    def _stream_put(self, name: str, fileobj: BinaryIO, size: int,
                    mime: str | None = None,
                    progress: Progress | None = None) -> int:
        """Streaming PUT: never keeps the whole file in memory."""
        header_list = [headers.Name(name), headers.Length(size)]
        if mime:
            # PyOBEX Type.encode expects bytes, not str.
            header_list.append(headers.Type(mime.encode("ascii", "replace")))

        response = self._send(requests.Put(), header_list)
        if isinstance(response, responses.FailureResponse) or isinstance(
                response, UnknownResponse):
            raise _fail(f"PUT '{name}'", response)

        # Empty file: the server may reply Success immediately.
        if _is_success(response):
            if size:
                raise ProtocolError(f"PUT '{name}': server finished before data was sent")
            return 0

        if not isinstance(response, responses.Continue):
            raise _fail(f"PUT '{name}'", response)

        # 3 B for the request header, 3 B for the Body/EndOfBody prefix.
        # Keep 5 B in reserve: ConnectionId is present only in the first
        # packet, but it is safer not to approach the MTU limit on a real phone.
        overhead = 6 + (5 if self.client.connection_id is not None else 0)
        chunk_size = max(64, self._mtu - overhead)
        sent = 0

        while True:
            chunk = fileobj.read(chunk_size)
            sent += len(chunk)
            last = sent >= size or not chunk

            if last:
                request = requests.PutFinal()
                header = headers.EndOfBody(chunk)
            else:
                request = requests.Put()
                header = headers.Body(chunk)

            response = self._send(request, [header], with_connection_id=False)
            if progress:
                progress(sent, size)

            if last:
                self._require(response, f"PUT '{name}'")
                break

            if isinstance(response, responses.FailureResponse) or isinstance(
                    response, UnknownResponse):
                raise _fail(f"PUT '{name}'", response)
            if not isinstance(response, responses.Continue):
                raise _fail(f"PUT '{name}'", response)

        LOG.debug("PUT '%s': %d B", name, sent)
        return sent

    def delete(self, path: RemotePath) -> None:
        parent, name = split_parent(path)
        self.goto(parent)
        response = self.client.delete(name)
        self._require(response, f"DELETE '{path}'")
        LOG.debug("DELETE '%s' ok", path)

    def mkdir(self, path: RemotePath) -> None:
        parent, name = split_parent(path)
        self.goto(parent)
        self._setpath(name, create=True)
        self._cwd = self._cwd.child(name)
        LOG.debug("MKDIR '%s' ok", path)

    def capability(self) -> bytes | None:
        """``x-obex/capability``; many phones do not support it."""
        result = self.client.get(header_list=[headers.Type(b"x-obex/capability")])
        if not isinstance(result, tuple):
            LOG.debug("CAPABILITY: %s", _response_name(getattr(result, "code", 0)))
            return None
        _headers, body = result
        return body


def mime_for(path: Path) -> str | None:
    """Return the MIME type for the file types n73ctl cares about."""
    suffix = path.suffix.lower()
    if suffix in MIME_BY_SUFFIX:
        return MIME_BY_SUFFIX[suffix]
    return mimetypes.guess_type(path.name)[0]
