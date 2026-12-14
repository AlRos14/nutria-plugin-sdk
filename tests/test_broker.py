import os
import socket
import struct
import threading

import pytest

from nutria_plugin import broker


@pytest.fixture
def channel(monkeypatch):
    client, server = socket.socketpair()
    with client, server:
        monkeypatch.setattr(broker, "_failed", False)
        monkeypatch.setenv(broker.BROKER_FD, str(client.fileno()))
        yield server


def read_frame(server):
    size = int.from_bytes(server.recv(4), "big")
    return broker.decode_payload(server.recv(size))


async def test_framed_invocation_round_trip(channel):
    requests = []

    def serve():
        with channel:
            send_reply()

    def send_reply():
        requests.append(read_frame(channel))
        reply = broker.encode_frame({"ok": True, "result": {"value": "á"}})
        for part in (reply[:2], reply[2:6], reply[6:]):
            channel.sendall(part)

    thread = threading.Thread(target=serve)
    thread.start()
    result = await broker.exchange_async("lookup", {"ref": "123"})
    thread.join(2)
    assert requests == [{"route": "lookup", "fields": {"ref": "123"}}]
    assert result == {"value": "á"}


@pytest.mark.parametrize(
    "reply",
    [
        broker.encode_frame({"ok": False, "result": {"secret": "sensitive"}}),
        broker.encode_frame({"ok": 1, "result": {}}),
        broker.encode_frame({"ok": True, "result": {}, "extra": True}),
        struct.pack("!I", broker.MAX_FRAME_BYTES + 1),
        b"\x00\x00\x00\x04{}",
    ],
)
def test_bad_response_is_terminal_and_redacted(channel, reply):
    channel.sendall(reply)
    channel.shutdown(socket.SHUT_WR)
    with pytest.raises(broker.TransmissionError) as error:
        broker.exchange("lookup", {})
    assert "sensitive" not in str(error.value)
    assert read_frame(channel)["route"] == "lookup"
    with pytest.raises(broker.TransmissionError):
        broker.exchange("lookup", {})
    channel.setblocking(False)
    with pytest.raises(BlockingIOError):
        channel.recv(1)


@pytest.mark.parametrize(
    "body",
    [
        b"null",
        b"[]",
        b'{"a":1,"a":2}',
        b'{"a":NaN}',
        b'{"a":1e999}',
        b'{"a":"\\ud800"}',
        b'{"x":{"dup":1,"dup":2}}',
        b"\xff",
        b"{}{}",
    ],
)
def test_invalid_json_rejected(body):
    with pytest.raises(broker.TransmissionError):
        broker.decode_payload(body)


def test_no_channel_no_fallback(monkeypatch):
    monkeypatch.delenv(broker.BROKER_FD, raising=False)
    assert broker.BROKER_FD not in os.environ
    with pytest.raises(broker.TransmissionError):
        broker.exchange("read", {"data": "private"})
    with pytest.raises(broker.TransmissionError):
        broker.exchange("https://example.com", {})
    with pytest.raises(broker.TransmissionError):
        broker.encode_frame({"a": float("inf")})
