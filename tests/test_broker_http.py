import base64

import httpx
import pytest

from nutria_plugin import broker_http as transport
from nutria_plugin.broker import TransmissionError


@pytest.mark.parametrize("asynchronous", [True, False])
async def test_exact_wire_fields_and_response(monkeypatch, asynchronous):
    calls = []

    def step(route, fields):
        calls.append((route, fields))
        return {"status": 201, "headers": [["content-type", "text/plain"]], "body_base64": "b2s="}

    async def astep(route, fields):
        return step(route, fields)

    monkeypatch.setattr(transport, "exchange", step)
    monkeypatch.setattr(transport, "exchange_async", astep)
    url = "https://api.example.org/path?key=a%20b&key=c"
    headers = [("x-test", "1"), ("x-test", "2")]
    if asynchronous:
        async with httpx.AsyncClient(transport=transport.AsyncHostTransport("api")) as client:
            response = await client.post(url, content=b"\x00\xff", headers=headers)
    else:
        with httpx.Client(transport=transport.HostTransport("api")) as client:
            response = client.post(url, content=b"\x00\xff", headers=headers)
    assert response.status_code == 201 and response.text == "ok"
    ((route, fields),) = calls
    assert route == "api"
    assert fields["url"] == url
    assert fields["method"] == "POST"
    assert [v for k, v in fields["headers"] if k == "x-test"] == ["1", "2"]
    assert base64.b64decode(fields["body_base64"]) == b"\x00\xff"


def test_invalid_broker_reply_is_terminal(monkeypatch):
    monkeypatch.setattr(
        transport, "exchange", lambda *_: {"status": 200, "headers": [], "body_base64": "?"}
    )
    with httpx.Client(transport=transport.HostTransport("api")) as client:
        with pytest.raises(TransmissionError):
            client.get("https://example.org")
