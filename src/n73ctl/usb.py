"""USB OBEX channel discovery for the Nokia N73.

The logic follows OpenOBEX ``usb1obex.c``:

* control interface: CDC class ``0x02`` + subclass ``0x0B`` (OBEX);
* data interface: the slave from the CDC Union descriptor;
* the data interface has an idle altsetting (no endpoints) and an active
  altsetting (two bulk endpoints, one IN and one OUT).

Interface numbers are not hard-coded: they are read from the descriptors, so
the code also works with other Nokia/S60 phones that use the same CDC-OBEX
profile.
"""

from __future__ import annotations

from dataclasses import dataclass

import usb.core
import usb.util

from .errors import (DeviceBusy, DeviceNotFound, PermissionDenied, ProtocolError,
                     TransportTimeout)
from .log import LOG

VENDOR_ID = 0x0421
PRODUCT_ID = 0x0486

CDC_CLASS = 0x02
CDC_OBEX_SUBCLASS = 0x0B
CDC_UNION_DESCRIPTOR = 0x06
USB_CLASS_CDC_DATA = 0x0A
ENDPOINT_TYPE_BULK = 0x02


@dataclass(frozen=True)
class ObexChannel:
    """One CDC-OBEX channel (control + data + endpoints)."""

    index: int                  # ordinal used by -u/--channel
    control_interface: int
    control_altsetting: int
    data_interface: int
    data_altsetting: int
    ep_in: int
    ep_out: int
    max_packet_size: int
    label: str

    def describe(self) -> str:
        return (
            f"[{self.index}] {self.label or '(unnamed)'}: "
            f"control if={self.control_interface} alt={self.control_altsetting}, "
            f"data if={self.data_interface} alt={self.data_altsetting}, "
            f"IN=0x{self.ep_in:02x} OUT=0x{self.ep_out:02x}, "
            f"bulk {self.max_packet_size} B"
        )


def find_device() -> usb.core.Device:
    """Find the N73 specifically (0421:0486). Other Nokia devices are ignored."""
    try:
        device = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
    except usb.core.NoBackendError as exc:
        raise DeviceNotFound("libusb backend is unavailable",
                             hint="make sure libusb is installed") from exc
    except usb.core.USBError as exc:
        raise _translate(exc, "device discovery") from exc

    if device is None:
        raise DeviceNotFound(
            "Nokia N73 (0421:0486) not found",
            hint=("check the cable and USB mode 'PC Suite'; "
                  "`lsusb -d 0421:0486` should show the device"),
        )
    return device


def _label(device: usb.core.Device, index: int) -> str:
    if not index:
        return ""
    try:
        return usb.util.get_string(device, index) or ""
    except (usb.core.USBError, ValueError):
        return ""


def _parse_union_slave(extra: bytes) -> int | None:
    """Find CDC Union (0x24,0x06) and return bSlaveInterface."""
    i = 0
    while i + 2 <= len(extra):
        length = extra[i]
        if length < 2:
            break
        if i + length > len(extra):
            break
        if extra[i + 1] == 0x24 and i + 3 < len(extra) and extra[i + 2] == CDC_UNION_DESCRIPTOR:
            return extra[i + 4] if i + 4 < len(extra) else None
        i += length
    return None


def _bulk_pair(setting) -> tuple[int, int, int] | None:
    """Return (ep_in, ep_out, max_packet) for an altsetting with two bulk endpoints."""
    eps = list(setting.endpoints())
    if len(eps) != 2:
        return None
    if any((ep.bmAttributes & 0x03) != ENDPOINT_TYPE_BULK for ep in eps):
        return None
    ep_in = next((ep for ep in eps if ep.bEndpointAddress & usb.util.ENDPOINT_IN), None)
    ep_out = next((ep for ep in eps if not ep.bEndpointAddress & usb.util.ENDPOINT_IN), None)
    if ep_in is None or ep_out is None:
        return None
    size = min(ep_in.wMaxPacketSize, ep_out.wMaxPacketSize)
    return ep_in.bEndpointAddress, ep_out.bEndpointAddress, size


def channels(device: usb.core.Device) -> list[ObexChannel]:
    """Enumerate all CDC-OBEX channels of the device."""
    try:
        config = device[0]
    except IndexError as exc:
        raise ProtocolError("device has no USB configuration") from exc
    except usb.core.USBError as exc:
        raise _translate(exc, "reading USB configuration") from exc

    found: list[ObexChannel] = []
    # Configuration.__iter__ yields every altsetting as an Interface, so the
    # control variant is found among them rather than through interface[0].
    for control_alt in config:
        if (control_alt.bInterfaceClass != CDC_CLASS
                or control_alt.bInterfaceSubClass != CDC_OBEX_SUBCLASS):
            continue

        slave = _parse_union_slave(bytes(control_alt.extra_descriptors or b""))
        if slave is None:
            LOG.debug("channel if=%d: no CDC Union, skipping",
                      control_alt.bInterfaceNumber)
            continue

        try:
            data_interface = config[(slave, 0)]
        except (IndexError, ValueError, KeyError):
            LOG.debug("channel if=%d: slave if=%d is absent",
                      control_alt.bInterfaceNumber, slave)
            continue

        if data_interface.bInterfaceClass != USB_CLASS_CDC_DATA:
            LOG.debug("channel if=%d: slave if=%d is not CDC Data (class=0x%02x)",
                      control_alt.bInterfaceNumber, slave,
                      data_interface.bInterfaceClass)
            continue

        chosen = None
        for alt_index in range(32):
            try:
                setting = config[(slave, alt_index)]
            except (IndexError, ValueError, KeyError):
                break
            pair = _bulk_pair(setting)
            if pair:
                chosen = (setting.bAlternateSetting, *pair)
                break

        if chosen is None:
            LOG.debug("channel if=%d: slave if=%d has no two bulk endpoints",
                      control_alt.bInterfaceNumber, slave)
            continue

        data_alt, ep_in, ep_out, packet = chosen
        found.append(
            ObexChannel(
                index=len(found),
                control_interface=control_alt.bInterfaceNumber,
                control_altsetting=control_alt.bAlternateSetting,
                data_interface=slave,
                data_altsetting=data_alt,
                ep_in=ep_in,
                ep_out=ep_out,
                max_packet_size=packet,
                label=_label(device, control_alt.iInterface),
            )
        )

    if not found:
        raise ProtocolError(
            "no CDC-OBEX channel found",
            hint="make sure the phone is in 'PC Suite' USB mode, not 'Mass storage'",
        )
    return found


def select(channel_list: list[ObexChannel], wanted: int | None) -> ObexChannel:
    """Select a channel: explicit index or 'PC Suite Services' by label."""
    if wanted is not None:
        for channel in channel_list:
            if channel.index == wanted:
                return channel
        raise ProtocolError(
            f"channel {wanted} does not exist (available: "
            f"{', '.join(str(c.index) for c in channel_list)})"
        )

    for channel in channel_list:
        if "pc suite" in channel.label.casefold():
            return channel

    if len(channel_list) > 1:
        LOG.warning("channel labels are unavailable; using the last one (index %d)",
                    channel_list[-1].index)
        return channel_list[-1]

    return channel_list[0]


def _translate(exc: usb.core.USBError, context: str) -> Exception:
    """Turn a USBError into a readable n73ctl error."""
    text = str(exc)
    errno = getattr(exc, "errno", None)
    backend = getattr(exc, "backend_error_code", None)

    if errno == 13 or backend == -3 or "Access denied" in text or "Permission" in text:
        return PermissionDenied(
            f"{context}: no access to the USB device",
            hint=("install the udev rule: sudo ./scripts/setup-usb.sh, "
                  "then replug the cable"),
        )
    if errno == 16 or backend == -6 or "busy" in text.casefold():
        return DeviceBusy(
            f"{context}: device is busy with another process",
            hint="close Nokia PC Suite, obexftp, gammu and other clients",
        )
    if backend == -7 or "timed out" in text.casefold():
        return TransportTimeout(f"{context}: USB operation timed out")
    return ProtocolError(f"{context}: {text}")
