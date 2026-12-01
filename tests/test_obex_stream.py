"""Regression tests for PUT protocol logic (no phone required).

The main case is an N73 requirement: ConnectionId is added only to the first
packet of an operation. If it is repeated in Body packets, the phone stops
responding (verified on real hardware).
"""

import io
import struct
import unittest

from n73ctl import obex
from n73ctl.obex import ObexSession
from PyOBEX import headers, responses


class FakeSocket:
    def __init__(self, incoming: bytes):
        self.incoming = bytearray(incoming)
        self.sent: list[bytes] = []
        self.closed = False

    def sendall(self, data: bytes) -> None:
        self.sent.append(bytes(data))

    def recv(self, n: int, flags: int = 0) -> bytes:
        if len(self.incoming) < n:
            raise AssertionError(f"recv({n}): only {len(self.incoming)} B queued")
        data = bytes(self.incoming[:n])
        del self.incoming[:n]
        return data

    def close(self) -> None:
        self.closed = True


def response(code: int) -> bytes:
    return struct.pack(">BH", code, 3)


class PutStreamTests(unittest.TestCase):
    def make_session(self, payload: bytes, mtu: int = 128):
        # One response for the initial PUT plus one per Body packet.
        chunk = mtu - 6 - 5  # headers + ConnectionId
        packets = 1 + max(1, (len(payload) + chunk - 1) // chunk)
        incoming = response(0x90) * (packets - 1) + response(0xA0)
        sock = FakeSocket(incoming)
        session = ObexSession(sock)
        session._mtu = mtu
        session.client.connection_id = headers.ConnectionId(0x11223344)
        session.client.remote_info = responses.ConnectSuccess()
        session.client.remote_info.max_packet_length = mtu
        return session, sock

    def test_connection_id_only_in_first_packet(self):
        payload = b"x" * 300
        session, sock = self.make_session(payload)

        sent = session._stream_put("f.txt", io.BytesIO(payload), len(payload))

        self.assertEqual(sent, len(payload))
        self.assertGreaterEqual(len(sock.sent), 3)

        conn_id = b"\xcb\x11\x22\x33\x44"
        self.assertIn(conn_id, sock.sent[0])
        for packet in sock.sent[1:]:
            self.assertNotIn(conn_id, packet)

        self.assertTrue(all(len(p) <= session._mtu for p in sock.sent))
        self.assertEqual(sock.sent[0][0], 0x02)   # Put
        self.assertEqual(sock.sent[-1][0], 0x82)  # PutFinal
        self.assertIn(b"\x49", sock.sent[-1][:12])  # EndOfBody

    def test_body_bytes_are_complete(self):
        payload = bytes(range(256)) * 4
        session, sock = self.make_session(payload)

        session._stream_put("f.bin", io.BytesIO(payload), len(payload))

        body = b""
        for packet in sock.sent[1:]:
            # Body/EndOfBody: ID + 2-byte length + data
            body += packet[6:]
        self.assertEqual(body, payload)

    def test_single_chunk_file(self):
        payload = b"hello"
        session, sock = self.make_session(payload)
        session._stream_put("f.txt", io.BytesIO(payload), len(payload))
        # Initial PUT + final PutFinal
        self.assertEqual(len(sock.sent), 2)
        self.assertEqual(sock.sent[-1][0], 0x82)


class PacketLimitTests(unittest.TestCase):
    def test_oversized_packet_is_rejected(self):
        sock = FakeSocket(b"")
        session = ObexSession(sock)
        session._mtu = 64
        with self.assertRaises(obex.ProtocolError):
            session._send(obex.requests.Put(), [headers.Name("x" * 100)])


if __name__ == "__main__":
    unittest.main()
