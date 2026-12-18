"""Unified Google Search API client supporting Serper, SerpAPI, and Google CSE."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol
import httpx

from app.config import AppSettings
from app.models import SearchResult


class SearchClientError(RuntimeError):
    """Base error raised when executing a search query fails."""


class SearchConfigError(SearchClientError):
    """Raised when no valid search API credentials are configured."""


class SearchAuthError(SearchClientError):
    """Raised when the search API rejects credentials (401/403)."""


class SearchQuotaError(SearchClientError):
    """Raised when the search API rate limit or quota is exceeded (429)."""


class SearchNetworkError(SearchClientError):
    """Raised when DNS resolution, connection, or timeout fails reaching the Search API."""


class SearchProvider(Protocol):
    """Protocol implemented by search provider adapters and test doubles."""

    async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
        ...


@dataclass(frozen=True)
class SearchCredentials:
    """Resolved credentials for a specific search request."""

    provider: str
    serper_api_key: str = ""
    serpapi_api_key: str = ""
    google_cse_api_key: str = ""
    google_cse_cx: str = ""

    @classmethod
    def from_settings(
        cls,
        settings: AppSettings,
        *,
        provider: str | None = None,
        serper_api_key: str | None = None,
        serpapi_api_key: str | None = None,
        google_cse_api_key: str | None = None,
        google_cse_cx: str | None = None,
    ) -> "SearchCredentials":
        """Merge runtime settings with per-job UI overrides."""
        merged_settings = AppSettings(
            search_provider=(provider or settings.search_provider or "auto").strip().lower(),
            serper_api_key=(serper_api_key or settings.serper_api_key).strip(),
            serpapi_api_key=(serpapi_api_key or settings.serpapi_api_key).strip(),
            google_cse_api_key=(google_cse_api_key or settings.google_cse_api_key).strip(),
            google_cse_cx=(google_cse_cx or settings.google_cse_cx).strip(),
            smtp_helo_domain=settings.smtp_helo_domain,
            smtp_from_email=settings.smtp_from_email,
            smtp_timeout_seconds=settings.smtp_timeout_seconds,
            smtp_delay_seconds=settings.smtp_delay_seconds,
            host=settings.host,
            port=settings.port,
        )
        resolved = merged_settings.resolve_provider(provider)
        if not resolved:
            raise SearchConfigError(
                "No Search API credentials configured. Set SERPER_API_KEY, SERPAPI_API_KEY, "
                "or GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX in .env or in the Search Settings panel."
            )
        return cls(
            provider=resolved,
            serper_api_key=merged_settings.serper_api_key,
            serpapi_api_key=merged_settings.serpapi_api_key,
            google_cse_api_key=merged_settings.google_cse_api_key,
            google_cse_cx=merged_settings.google_cse_cx,
        )


class GoogleSearchClient:
    """Async Google search client with per-session query caching."""

    def __init__(
        self,
        credentials: SearchCredentials,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.credentials = credentials
        self._timeout = timeout
        self._transport = transport
        self._cache: dict[tuple[str, str, int, int], list[SearchResult]] = {}

    async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
        """Run a Google search query through the configured provider."""
        cache_key = (self.credentials.provider, query, num, page)
        if cache_key in self._cache:
            return self._cache[cache_key]

        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                    if self.credentials.provider == "serper":
                        results = await self._search_serper(client, query, num=num, page=page)
                    elif self.credentials.provider == "serpapi":
                        results = await self._search_serpapi(client, query, num=num, page=page)
                    elif self.credentials.provider == "google_cse":
                        results = await self._search_google_cse(client, query, num=num, page=page)
                    else:
                        raise SearchConfigError(f"Unsupported search provider: {self.credentials.provider}")
                self._cache[cache_key] = results
                return results
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(0.5)
                    continue
                raise SearchNetworkError(
                    f"Network/DNS error reaching {self.credentials.provider} "
                    f"(check your internet connection or DNS): {exc}"
                ) from exc

        raise SearchNetworkError(f"Network/DNS error reaching {self.credentials.provider}: {last_exc}")

    @staticmethod
    def _raise_for_status(response: httpx.Response, provider: str) -> None:
        if response.status_code in (401, 403):
            raise SearchAuthError(
                f"{provider} rejected the API key (HTTP {response.status_code}). "
                "Please verify your Search API credentials."
            )
        if response.status_code == 429:
            raise SearchQuotaError(
                f"{provider} rate limit or quota exceeded (HTTP 429). Wait and try again."
            )
        if response.status_code >= 400:
            detail = response.text[:300].strip()
            raise SearchClientError(f"{provider} error (HTTP {response.status_code}): {detail}")

    async def _search_serper(
        self, client: httpx.AsyncClient, query: str, *, num: int, page: int
    ) -> list[SearchResult]:
        response = await client.post(
            "https://google.serper.dev/search",
            headers={
                "X-API-KEY": self.credentials.serper_api_key,
                "Content-Type": "application/json",
            },
            json={"q": query, "num": min(max(num, 1), 100), "page": max(page, 1)},
        )
        self._raise_for_status(response, "Serper.dev")
        payload = response.json()
        return [
            SearchResult(
                title=item.get("title", ""),
                link=item.get("link", ""),
                snippet=item.get("snippet", ""),
                query=query,
            )
            for item in payload.get("organic", [])
            if item.get("link")
        ]

    async def _search_serpapi(
        self, client: httpx.AsyncClient, query: str, *, num: int, page: int
    ) -> list[SearchResult]:
        count = min(max(num, 1), 100)
        start = (max(page, 1) - 1) * count
        response = await client.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google",
                "q": query,
                "num": count,
                "start": start,
                "api_key": self.credentials.serpapi_api_key,
            },
        )
        self._raise_for_status(response, "SerpAPI")
        payload = response.json()
        if "error" in payload:
            raise SearchClientError(f"SerpAPI error: {payload['error']}")
        return [
            SearchResult(
                title=item.get("title", ""),
                link=item.get("link", ""),
                snippet=item.get("snippet", ""),
                query=query,
            )
            for item in payload.get("organic_results", [])
            if item.get("link")
        ]

    async def _search_google_cse(
        self, client: httpx.AsyncClient, query: str, *, num: int, page: int
    ) -> list[SearchResult]:
        count = min(max(num, 1), 10)
        start = min((max(page, 1) - 1) * 10 + 1, 91)
        response = await client.get(
            "https://www.googleapis.com/customsearch/v1",
            params={
                "key": self.credentials.google_cse_api_key,
                "cx": self.credentials.google_cse_cx,
                "q": query,
                "num": count,
                "start": start,
            },
        )
        self._raise_for_status(response, "Google CSE")
        payload = response.json()
        return [
            SearchResult(
                title=item.get("title", ""),
                link=item.get("link", ""),
                snippet=item.get("snippet", ""),
                query=query,
            )
            for item in payload.get("items", [])
            if item.get("link")
        ]
