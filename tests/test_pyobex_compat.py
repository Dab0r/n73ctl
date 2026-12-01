"""Compatibility of vendored PyOBEX 0.31 with current Python (no phone).

CONNECT, ConnectionId, folder-listing, PUT, GET and DELETE are exercised on a
fake socket with pre-built OBEX packets.
"""

import struct
import unittest

import n73ctl  # noqa: F401  (adds vendor/PyOBEX to sys.path)
from PyOBEX import client, headers, responses


class FakeSocket:
    def __init__(self):
        self.answers = bytearray()
        self.sent = []

    def queue(self, data: bytes) -> None:
        self.answers += data

    def sendall(self, data: bytes) -> None:
        self.sent.append(bytes(data))

    def recv(self, n: int, flags: int = 0) -> bytes:
        if len(self.answers) < n:
            raise AssertionError(f"recv({n}): only {len(self.answers)} B queued")
        data = bytes(self.answers[:n])
        del self.answers[:n]
        return data

    def close(self) -> None:
        pass


def packet(code: int, data: bytes = b"", hdrs: bytes = b"") -> bytes:
    return struct.pack(">BH", code, 3 + len(data) + len(hdrs)) + data + hdrs


def connect_ok(max_packet: int = 0x4000, conn_id: int = 0x1234) -> bytes:
    hdr = struct.pack(">BI", 0xCB, conn_id)
    return packet(0xA0, bytes([0x10, 0x00]) + struct.pack(">H", max_packet), hdr)


def body_header(data: bytes, end: bool = False) -> bytes:
    # Body/EndOfBody use a 2-byte length, not a 4-byte one.
    return struct.pack(">BH", 0x49 if end else 0x48, len(data) + 3) + data


FOLDER_XML = b"""<?xml version="1.0"?>
<!DOCTYPE folder-listing SYSTEM "obex-folder-listing.dtd">
<folder-listing version="1.0">
 <parent-folder/>
 <folder name="C:"/>
 <folder name="E:"/>
 <file name="test.txt" size="5" modified="20260101T120000Z" type="text/plain"/>
</folder-listing>"""


class PyObexCompatTests(unittest.TestCase):
    def setUp(self):
        self.sock = FakeSocket()
        self.client = client.BrowserClient(None, None)
        self.client.set_socket(self.sock)

    def test_full_session(self):
        self.sock.queue(connect_ok())
        result = self.client.connect()
        self.assertIsInstance(result, responses.ConnectSuccess)
        self.assertEqual(result.max_packet_length, 0x4000)
        # ConnectionId is stored already encoded (ID + 4 bytes).
        self.assertEqual(self.client.connection_id.data, struct.pack(">BI", 0xCB, 0x1234))

        self.sock.queue(packet(0xA0, hdrs=body_header(FOLDER_XML, end=True)))
        _hdrs, data = self.client.listdir()
        self.assertIn(b"folder-listing", data)
        self.assertIn(b"\xcb\x00\x00\x12\x34", b"".join(self.sock.sent))

        self.sock.queue(packet(0x90))
        self.sock.queue(packet(0xA0))
        result = self.client.put("test.txt", b"hello",
                                 header_list=[headers.Type(b"text/plain")])
        self.assertIsInstance(result, responses.Success)
        sent = b"".join(self.sock.sent)
        self.assertIn("test.txt".encode("utf_16_be"), sent)
        self.assertIn(b"hello", sent)

        self.sock.queue(packet(0x90, hdrs=body_header(b"hel")))
        self.sock.queue(packet(0xA0, hdrs=body_header(b"lo", end=True)))
        _hdrs, data = self.client.get("test.txt")
        self.assertEqual(data, b"hello")

        self.sock.queue(packet(0xA0))
        self.assertIsInstance(self.client.delete("test.txt"), responses.Success)


if __name__ == "__main__":
    unittest.main()
