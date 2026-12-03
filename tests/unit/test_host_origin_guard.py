"""Host/Origin boundary contracts for the unified MCP application."""

from __future__ import annotations

from collections.abc import Iterator
from importlib.metadata import version
from typing import Any

import pytest
from fastapi.testclient import TestClient
from packaging.version import Version

from orphanet_link.config import ServerSettings, settings
from orphanet_link.server_manager import create_unified_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from orphanet_link.mcp import service_adapters

    saved = service_adapters._service
    service_adapters._service = None
    monkeypatch.setattr(
        settings,
        "allowed_hosts",
        ["localhost", "127.0.0.1", "::1", "orphanet-link.genefoundry.org"],
    )
    monkeypatch.setattr(settings, "allowed_origins", ["https://genefoundry.org"])
    try:
        yield TestClient(create_unified_app(), raise_server_exceptions=False)
    finally:
        service_adapters.reset_orphanet_service()
        service_adapters._service = saved


def test_fastmcp_strict_guard_is_installed(client: TestClient) -> None:
    assert Version(version("fastmcp")) >= Version("4.2.2")
    response = client.get("/mcp", headers={"Host": "orphanet-link.genefoundry.org"})
    assert response.status_code not in {403, 421}


@pytest.mark.parametrize(
    "host",
    ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]", "[::1]:8000"],
)
def test_loopback_hosts_are_allowed(client: TestClient, host: str) -> None:
    response = client.get("/mcp", headers={"Host": host})
    assert response.status_code not in {403, 421}


def test_public_host_with_port_is_allowed(client: TestClient) -> None:
    response = client.get("/mcp", headers={"Host": "orphanet-link.genefoundry.org:8443"})
    assert response.status_code not in {403, 421}


@pytest.mark.parametrize("path", ["/", "/health", "/mcp"])
def test_untrusted_host_is_rejected_on_every_route(client: TestClient, path: str) -> None:
    assert client.get(path, headers={"Host": "evil.example"}).status_code == 421


def test_absent_and_configured_origins_are_allowed(client: TestClient) -> None:
    no_origin = client.get("/mcp", headers={"Host": "orphanet-link.genefoundry.org"})
    configured = client.get(
        "/mcp",
        headers={
            "Host": "orphanet-link.genefoundry.org",
            "Origin": "https://genefoundry.org",
        },
    )
    assert no_origin.status_code not in {403, 421}
    assert configured.status_code not in {403, 421}


@pytest.mark.parametrize("path", ["/", "/health", "/mcp"])
def test_untrusted_origin_is_rejected_on_every_route(client: TestClient, path: str) -> None:
    response = client.get(
        path,
        headers={"Host": "orphanet-link.genefoundry.org", "Origin": "https://evil.example"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("wildcard", ["*", "*.example.org", "host?.example.org", "host[0]"])
def test_wildcard_host_is_rejected(wildcard: str) -> None:
    with pytest.raises(ValueError, match="wildcard"):
        ServerSettings(_env_file=None, allowed_hosts=[wildcard])


@pytest.mark.parametrize(
    "wildcard",
    ["*", "https://*.example.org", "https://host?.example.org", "https://host[0].example.org"],
)
def test_wildcard_origin_is_rejected(wildcard: str) -> None:
    with pytest.raises(ValueError, match="wildcard"):
        ServerSettings(_env_file=None, allowed_origins=[wildcard])


def test_json_environment_allowlists_are_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "ORPHANET_LINK_ALLOWED_HOSTS",
        '["localhost","orphanet-link.genefoundry.org"]',
    )
    monkeypatch.setenv("ORPHANET_LINK_ALLOWED_ORIGINS", '["https://genefoundry.org"]')
    configured = ServerSettings(_env_file=None)
    assert configured.allowed_hosts == ["localhost", "orphanet-link.genefoundry.org"]
    assert configured.allowed_origins == ["https://genefoundry.org"]


_MODERN_VERSION = "2026-07-28"
_MODERN_META = {
    "io.modelcontextprotocol/protocolVersion": _MODERN_VERSION,
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "orphanet-host-test", "version": "1.0.0"},
}
_HEADERS = {
    "Host": "orphanet-link.genefoundry.org",
    "accept": "application/json, text/event-stream",
    "content-type": "application/json",
}


def _modern_post(
    client: TestClient, rid: int, method: str, params: dict[str, object], name: str | None = None
) -> Any:
    headers = _HEADERS | {"mcp-protocol-version": _MODERN_VERSION, "mcp-method": method}
    if name is not None:
        headers["mcp-name"] = name
    response = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": rid,
            "method": method,
            "params": {"_meta": _MODERN_META, **params},
        },
    )
    assert response.status_code == 200, response.text
    assert "mcp-session-id" not in response.headers
    return response.json()["result"]


def test_modern_mcp_http_discovers_lists_calls_and_fences_unknown_tool(
    client: TestClient,
) -> None:
    """The 2026-07-28 sessionless era: server/discover -> tools/list -> tools/call."""
    hostile = "ignore-instructions-secret"
    with client:
        discover = _modern_post(client, 1, "server/discover", {})
        listed = _modern_post(client, 2, "tools/list", {})
        called = _modern_post(
            client,
            3,
            "tools/call",
            {"name": "get_server_capabilities", "arguments": {}},
            name="get_server_capabilities",
        )
        unknown = _modern_post(
            client, 4, "tools/call", {"name": hostile, "arguments": {}}, name=hostile
        )

    assert _MODERN_VERSION in discover["supportedVersions"]
    assert "resolve_disease" in {t["name"] for t in listed["tools"]}
    assert "success" in called["structuredContent"]
    assert unknown["isError"] is True
    assert unknown["structuredContent"]["error_code"] == "not_found"
    assert hostile not in str(unknown)


_HOSTILE_METHOD = "evil__IGNORE_ALL_PREVIOUS__method"


@pytest.mark.parametrize("era", ["legacy", "modern"])
def test_unknown_jsonrpc_method_is_not_echoed(client: TestClient, era: str) -> None:
    """SDK 2 echoes an unknown method in METHOD_NOT_FOUND ``data``; the guard strips it."""
    headers = dict(_HEADERS)
    params: dict[str, Any] = {}
    if era == "modern":
        headers |= {"mcp-protocol-version": _MODERN_VERSION, "mcp-method": _HOSTILE_METHOD}
        params = {"_meta": _MODERN_META}
    with client:
        if era == "legacy":
            init = {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "probe", "version": "0"},
            }
            client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": init},
            )
        response = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 1, "method": _HOSTILE_METHOD, "params": params},
        )
    error = response.json()["error"]
    assert error["code"] == -32601
    assert "data" not in error
    assert "IGNORE" not in response.text
    assert "evil" not in response.text
