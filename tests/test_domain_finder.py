"""Tests for company domain discovery and email pattern inference."""

from __future__ import annotations

import pytest

from app.domain_finder import discover_company_domain, normalize_domain
from app.models import SearchResult


class FakeSearchClient:
    def __init__(self, responses: dict[str, list[SearchResult]]) -> None:
        self.responses = responses
        self.queries: list[str] = []

    async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
        self.queries.append(query)
        return self.responses.get(query, [])


def test_normalize_domain_strips_scheme_and_common_subdomains() -> None:
    assert normalize_domain("https://www.stripe.com/en-in/jobs") == "stripe.com"
    assert normalize_domain("https://careers.acme.io/openings") == "acme.io"
    assert normalize_domain("@Freshworks.COM") == "freshworks.com"


@pytest.mark.asyncio
async def test_discover_company_domain_prefers_official_site_and_infers_pattern(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "acme.com")

    responses = {
        '"Acme" official website': [
            SearchResult(
                title="Acme | LinkedIn",
                link="https://www.linkedin.com/company/acme",
                snippet="Acme on LinkedIn",
            ),
            SearchResult(
                title="Acme Official Site",
                link="https://www.acme.com/",
                snippet="Welcome to Acme Corp.",
            ),
        ],
        '"Acme" careers OR jobs': [
            SearchResult(
                title="Careers at Acme",
                link="https://careers.acme.com/jobs",
                snippet="Questions? Email recruiting@acme.com",
            ),
        ],
        "Acme email format": [
            SearchResult(
                title="Acme Email Format",
                link="https://rocketreach.co/acme-email-format",
                snippet="Most common Acme email format is [first].[last] (ex. jane.doe@acme.com).",
            ),
        ],
        "Acme hr email": [],
    }

    client = FakeSearchClient(responses)
    result = await discover_company_domain(client, "Acme")

    assert result.primary_domain == "acme.com"
    assert "linkedin.com" not in result.candidate_domains
    assert "rocketreach.co" not in result.candidate_domains
    assert "first.last" in result.inferred_patterns
    assert "recruiting@acme.com" in result.observed_emails


@pytest.mark.asyncio
async def test_discover_company_domain_respects_override() -> None:
    client = FakeSearchClient(
        {
            "Acme email format": [
                SearchResult(
                    title="Acme Email Format",
                    link="https://leadiq.com/acme",
                    snippet="Common format is [first].[last]@acme-corp.io",
                )
            ]
        }
    )
    result = await discover_company_domain(client, "Acme", domain_override="https://www.acme-corp.io")
    assert result.primary_domain == "acme-corp.io"
    assert result.inferred_patterns == ["first.last"]
    assert client.queries == ["Acme email format"]
