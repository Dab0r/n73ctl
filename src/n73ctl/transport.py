"""USB transport for OBEX: a socket-like object on top of libusb.

PyOBEX only needs ``sendall(bytes)`` and ``recv(n, flags)`` with "exactly n
bytes" semantics (it calls ``recv(n, MSG_WAITALL)``). That is what this module
implements.

The open sequence follows OpenOBEX ``usb1obex.c``:
claim the control interface -> SET_INTERFACE(control alt) -> claim the data
interface -> SET_INTERFACE(data alt with the bulk endpoints).
"""

from __future__ import annotations

import usb.core
import usb.util

from . import usb as usbdev
from .errors import ProtocolError, TransportError, TransportTimeout
from .log import LOG, hexdump

READ_CHUNK = 16 * 1024
WRITE_CHUNK = 16 * 1024


class ObexUsbSocket:
    """Minimal socket-compatible object for PyOBEX."""

    def __init__(self, channel: usbdev.ObexChannel, timeout_ms: int = 20000):
        self.channel = channel
        self.timeout_ms = timeout_ms
        self._device: usb.core.Device | None = None
        self._buffer = bytearray()
        self._closed = True
        self._claimed: list[int] = []
        self.tx_bytes = 0
        self.rx_bytes = 0

    # --- connection management ------------------------------------------------

    def open(self) -> "ObexUsbSocket":
        device = usbdev.find_device()
        self._device = device

        try:
            usb.util.claim_interface(device, self.channel.control_interface)
            self._claimed.append(self.channel.control_interface)

            device.set_interface_altsetting(
                interface=self.channel.control_interface,
                alternate_setting=self.channel.control_altsetting,
            )

            usb.util.claim_interface(device, self.channel.data_interface)
            self._claimed.append(self.channel.data_interface)

            device.set_interface_altsetting(
                interface=self.channel.data_interface,
                alternate_setting=self.channel.data_altsetting,
            )
        except usb.core.USBError as exc:
            self._release()
            raise usbdev._translate(exc, "opening the OBEX channel") from exc

        self._closed = False
        LOG.debug("channel opened: %s", self.channel.describe())
        return self

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._release()
        LOG.debug("channel closed (tx=%d B, rx=%d B)", self.tx_bytes, self.rx_bytes)

    def _release(self) -> None:
        device = self._device
        if device is None:
            return
        for interface in reversed(self._claimed):
            try:
                usb.util.release_interface(device, interface)
            except usb.core.USBError as exc:  # pragma: no cover - rare path
                LOG.debug("release if=%d: %s", interface, exc)
        self._claimed.clear()
        try:
            usb.util.dispose_resources(device)
        except usb.core.USBError as exc:  # pragma: no cover
            LOG.debug("dispose_resources: %s", exc)
        self._device = None

    def __enter__(self) -> "ObexUsbSocket":
        return self.open()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # --- socket API -----------------------------------------------------------

    def sendall(self, data: bytes) -> None:
        device = self._require_open()
        view = memoryview(data)
        total = len(view)

        LOG.trace("USB -> %d B: %s", total, hexdump(data, 32))

        offset = 0
        while offset < total:
            chunk = view[offset:offset + WRITE_CHUNK]
            try:
                written = device.write(self.channel.ep_out, chunk,
                                       timeout=self.timeout_ms)
            except usb.core.USBError as exc:
                raise usbdev._translate(exc, "USB write") from exc
            if written <= 0:
                raise TransportError("USB write returned 0 bytes")
            offset += written

        self.tx_bytes += total

    def recv(self, bufsize: int, flags: int = 0) -> bytes:
        device = self._require_open()
        if bufsize <= 0:
            return b""

        while len(self._buffer) < bufsize:
            try:
                chunk = device.read(self.channel.ep_in, READ_CHUNK,
                                    timeout=self.timeout_ms)
            except usb.core.USBError as exc:
                if getattr(exc, "backend_error_code", None) == -7:
                    raise TransportTimeout(
                        f"phone did not respond within {self.timeout_ms} ms",
                        hint="check that the phone is not busy with another application",
                    ) from exc
                raise usbdev._translate(exc, "USB read") from exc

            if not chunk:
                # Zero-length packet: for USB this is a normal end-of-transfer
                # marker, but the OBEX packet is not complete yet, so keep waiting.
                LOG.trace("USB <- ZLP")
                continue

            self._buffer += bytes(chunk)
            self.rx_bytes += len(chunk)
            LOG.trace("USB <- %d B: %s", len(chunk), hexdump(bytes(chunk), 32))

        data = bytes(self._buffer[:bufsize])
        del self._buffer[:bufsize]
        return data

    def _require_open(self) -> usb.core.Device:
        if self._closed or self._device is None:
            raise ProtocolError("USB channel is not open")
        return self._device
