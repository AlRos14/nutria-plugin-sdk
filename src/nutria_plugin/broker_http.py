"""HTTPX transports for providers with a Host-mediated HTTP route.

These transports never connect to the target. Build requests with symbolic
credential references where the Host supplies authentication. No credentials
are inherited from HTTPX proxies or a default transport.
"""

from __future__ import annotations

import base64

import httpx

from .broker import TransmissionError, exchange, exchange_async


def _fields(request: httpx.Request, body: bytes) -> dict:
    return {
        "method": request.method,
        "url": str(request.url),
        "headers": [list(pair) for pair in request.headers.multi_items()],
        "body_base64": base64.b64encode(body).decode("ascii"),
    }


def _response(result: dict) -> httpx.Response:
    try:
        if set(result) != {"status", "headers", "body_base64"}:
            raise ValueError
        status = result["status"]
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError
        headers = result["headers"]
        if not isinstance(headers, list) or not all(
            isinstance(pair, list) and len(pair) == 2 and all(isinstance(s, str) for s in pair)
            for pair in headers
        ):
            raise ValueError
        content = base64.b64decode(result["body_base64"], validate=True)
        return httpx.Response(status, headers=headers, content=content)
    except (ValueError, TypeError, httpx.HTTPError):
        raise TransmissionError("Invalid response from HTTP broker") from None


class HostTransport(httpx.BaseTransport):
    """Send a complete request to one declared Host route, without a fallback."""

    def __init__(self, route: str) -> None:
        self.route = route

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return _response(exchange(self.route, _fields(request, request.read())))


class AsyncHostTransport(httpx.AsyncBaseTransport):
    """Asynchronous form of HostTransport."""

    def __init__(self, route: str) -> None:
        self.route = route

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return _response(await exchange_async(self.route, _fields(request, await request.aread())))
