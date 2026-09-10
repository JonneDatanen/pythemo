"""Regression tests: authentication must not mutate a shared httpx client.

Background: authenticate() used to stamp the bearer token onto
``client.headers``. Any caller passing a shared httpx.AsyncClient (e.g. Home
Assistant's get_async_client()) leaked the Themo token into unrelated
requests — observed as ElevenLabs API 401s
(api_key_with_authorization_header_not_allowed). These tests pin the fixed
behavior: token stored on the client object, sent per-request only.
"""

import asyncio

import httpx

from pythemo.client import ThemoClient

SEEN_HEADERS: dict[str, str | None] = {}


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/api/auth/login"):
        return httpx.Response(200, json={"Token": "test-token-123"})
    SEEN_HEADERS[path] = request.headers.get("authorization")
    if path.endswith("/api/environments"):
        return httpx.Response(200, json=[])
    return httpx.Response(200, json=[])


def test_authenticate_does_not_mutate_shared_client() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    the_client = ThemoClient("user", "pass", client=client)
    asyncio.run(the_client.authenticate())

    assert the_client._token == "test-token-123"
    assert "authorization" not in client.headers
    assert SEEN_HEADERS.get("/api/environments") == "Bearer test-token-123"
