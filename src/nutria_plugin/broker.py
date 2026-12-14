"""One private channel from an isolated provider to the Host.

The Host installs the connected file descriptor before the provider starts.
There is no network client, connection discovery, retry, or direct fallback.
The authenticated invocation, account and phase are owned by the other end.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import struct
import threading
from typing import Any

BROKER_FD = "NUTRIA_TRANSMISSION_FD"
MAX_FRAME_BYTES = 48 * 1024 * 1024
_ROUTE = re.compile(r"[a-z][a-z0-9._-]{0,95}")
_lock = threading.Lock()
_failed = False


class TransmissionError(RuntimeError):
    """The request could not be completed. Do not retry on a different transport."""


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON member")
    return obj


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite number")


def encode_frame(value: dict[str, Any]) -> bytes:
    """Encode exactly one length-prefixed UTF-8 JSON object."""
    if not isinstance(value, dict):
        raise TransmissionError("Invalid transmission frame")
    try:
        body = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    except (ValueError, TypeError, RecursionError):
        raise TransmissionError("Invalid transmission frame") from None
    if len(body) > MAX_FRAME_BYTES:
        raise TransmissionError("Transmission frame too large")
    return struct.pack("!I", len(body)) + body


def decode_payload(body: bytes) -> dict[str, Any]:
    """Decode a frame after enforcing the announced length, without coercion."""
    if len(body) > MAX_FRAME_BYTES:
        raise TransmissionError("Transmission frame too large")
    try:
        obj = json.loads(
            body.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_reject_constant
        )
        if isinstance(obj, dict):
            # Reject overflowing float exponents and unpaired Unicode surrogates.
            json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
            return obj
    except (ValueError, RecursionError):
        pass
    raise TransmissionError("Invalid transmission frame")


def _read(fd: int, count: int) -> bytes:
    buf = bytearray()
    while len(buf) < count:
        part = os.read(fd, min(count - len(buf), 65536))
        if not part:
            raise TransmissionError("Transmission channel closed")
        buf.extend(part)
    return bytes(buf)


def exchange(route: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Ask the Host to perform a declared transfer, once, on this invocation's channel."""
    global _failed
    if not isinstance(route, str) or not _ROUTE.fullmatch(route):
        raise TransmissionError("Invalid transmission route")
    if not isinstance(fields, dict) or not all(isinstance(k, str) for k in fields):
        raise TransmissionError("Invalid transmission fields")
    raw_fd = os.environ.get(BROKER_FD, "")
    if not re.fullmatch(r"[0-9]{1,9}", raw_fd) or int(raw_fd) < 3:
        raise TransmissionError("Transmission channel unavailable")
    fd = int(raw_fd)
    frame = memoryview(encode_frame({"route": route, "fields": fields}))
    with _lock:
        if _failed:
            raise TransmissionError("Transmission channel closed")
        try:
            while frame:
                written = os.write(fd, frame)
                if written <= 0:
                    raise TransmissionError("Transmission channel closed")
                frame = frame[written:]
            size = struct.unpack("!I", _read(fd, 4))[0]
            if not 0 < size <= MAX_FRAME_BYTES:
                raise TransmissionError("Invalid transmission length")
            response = decode_payload(_read(fd, size))
        except (OSError, TransmissionError):
            _failed = True
            raise TransmissionError("Transmission channel failed") from None
        if (
            set(response) != {"ok", "result"}
            or response["ok"] is not True
            or not isinstance(response["result"], dict)
        ):
            _failed = True
            raise TransmissionError("Transmission refused by Host")
        return response["result"]


async def exchange_async(route: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Keep the caller's event loop free while using the same serialized channel."""
    return await asyncio.to_thread(exchange, route, fields)
