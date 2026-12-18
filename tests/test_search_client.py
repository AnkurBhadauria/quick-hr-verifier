"""Tests for SearchCredentials and GoogleSearchClient provider adapters."""

from __future__ import annotations

import httpx
import pytest

from app.config import AppSettings
from app.search_client import (
    GoogleSearchClient,
    SearchAuthError,
    SearchConfigError,
    SearchCredentials,
    SearchNetworkError,
    SearchQuotaError,
)


def _settings(**overrides: object) -> AppSettings:
    defaults = {
        "search_provider": "auto",
        "serper_api_key": "",
        "serpapi_api_key": "",
        "google_cse_api_key": "",
        "google_cse_cx": "",
        "smtp_helo_domain": "verifier.local",
        "smtp_from_email": "verify@verifier.local",
        "smtp_timeout_seconds": 5.0,
        "smtp_delay_seconds": 0.0,
        "host": "127.0.0.1",
        "port": 8000,
    }
    defaults.update(overrides)
    return AppSettings(**defaults)  # type: ignore[arg-type]


def test_search_credentials_auto_resolution_and_missing_error() -> None:
    with pytest.raises(SearchConfigError):
        SearchCredentials.from_settings(_settings())

    creds = SearchCredentials.from_settings(_settings(serper_api_key="key-123"))
    assert creds.provider == "serper"
    assert creds.serper_api_key == "key-123"


@pytest.mark.asyncio
async def test_google_search_client_serper_parsing_and_caching() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers["X-API-KEY"] == "serper-secret"
        return httpx.Response(
            200,
            json={
                "organic": [
                    {
                        "title": "Jane Doe - HR Manager - Acme | LinkedIn",
                        "link": "https://www.linkedin.com/in/jane-doe",
                        "snippet": "HR Manager at Acme",
                    }
                ]
            },
        )

    client = GoogleSearchClient(
        SearchCredentials(provider="serper", serper_api_key="serper-secret"),
        transport=httpx.MockTransport(handler),
    )
    first = await client.search('site:linkedin.com/in/ "Acme" HR')
    second = await client.search('site:linkedin.com/in/ "Acme" HR')

    assert calls == 1
    assert len(first) == 1
    assert first[0].title.startswith("Jane Doe")
    assert second == first


@pytest.mark.asyncio
async def test_google_search_client_auth_and_quota_errors() -> None:
    auth_client = GoogleSearchClient(
        SearchCredentials(provider="serpapi", serpapi_api_key="bad"),
        transport=httpx.MockTransport(lambda req: httpx.Response(401, text="error")),
    )
    with pytest.raises(SearchAuthError):
        await auth_client.search("test")

    quota_client = GoogleSearchClient(
        SearchCredentials(provider="serpapi", serpapi_api_key="limit"),
        transport=httpx.MockTransport(lambda req: httpx.Response(429, text="rate limit")),
    )
    with pytest.raises(SearchQuotaError):
        await quota_client.search("test")


@pytest.mark.asyncio
async def test_google_search_client_network_error_retries_and_formats_message() -> None:
    attempts = 0

    def failing_dns(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=request)

    net_client = GoogleSearchClient(
        SearchCredentials(provider="serper", serper_api_key="k"),
        transport=httpx.MockTransport(failing_dns),
    )
    with pytest.raises(SearchNetworkError, match="Network/DNS error reaching serper"):
        await net_client.search("test")
    assert attempts == 2
