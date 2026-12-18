"""Tests for multi-query HR contact discovery and name parsing."""

from __future__ import annotations

import pytest

from app.domain_finder import extract_linkedin_company_slug
from app.hr_finder import (
    build_hr_search_queries,
    detect_stale_company_warning,
    extract_hr_linkedin_urls,
    find_hr_contacts,
    parse_name_from_linkedin_slug,
    parse_person_name,
    resolve_contacts_from_linkedin_urls,
)
from app.models import SearchResult


class FakeHRSearchClient:
    def __init__(self, pages: dict[tuple[str, int], list[SearchResult]]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, int]] = []

    async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
        self.calls.append((query, page))
        return self.pages.get((query, page), [])


def test_parse_person_name_cleans_credentials_and_rejects_junk() -> None:
    assert parse_person_name("Priya Sharma, SHRM-CP") == ("Priya Sharma", "Priya", "", "Sharma")
    assert parse_person_name("Dr. Alex O'Connor (She/Her)") == ("Alex O'Connor", "Alex", "", "O'Connor")
    assert parse_person_name("Jean-Luc Picard") == ("Jean-Luc Picard", "Jean-Luc", "", "Picard")
    assert parse_person_name("John D.") is None
    assert parse_person_name("100+ HR Jobs at Acme") is None
    assert parse_person_name("Human Resources Team") is None


@pytest.mark.asyncio
async def test_find_hr_contacts_collects_at_least_10_unique_contacts() -> None:
    queries = build_hr_search_queries("Acme", domain="acme.com")

    def make_result(idx: int, name: str, role: str, slug: str, extra: str = "") -> SearchResult:
        return SearchResult(
            title=f"{name} - {role} - Acme | LinkedIn",
            link=f"https://www.linkedin.com/in/{slug}",
            snippet=f"{role} at Acme. {extra}",
        )

    pages = {
        (queries[0], 1): [
            make_result(1, "Alice Johnson", "HR Manager", "alice-johnson"),
            make_result(2, "Bob Williams", "Human Resources Partner", "bob-williams"),
            make_result(3, "Carol Davis", "HR Business Partner", "carol-davis"),
            make_result(4, "Not A Person Jobs", "Human Resources", "invalid-page"),
            # Unrelated company should be filtered out
            SearchResult(
                title="Someone Else - HR Director - BetaCorp | LinkedIn",
                link="https://www.linkedin.com/in/someone-else",
                snippet="HR Director at BetaCorp",
            ),
        ],
        (queries[1], 1): [
            # Duplicate Alice should be deduplicated
            make_result(1, "Alice Johnson", "HR Manager", "alice-johnson"),
            make_result(5, "David Brown", "Technical Recruiter", "david-brown"),
            make_result(6, "Elena Martinez", "Talent Acquisition Lead", "elena-martinez"),
            make_result(7, "Frank Miller", "Senior Recruiter", "frank-miller"),
        ],
        (queries[2], 1): [
            make_result(8, "Grace Taylor", "People Operations Manager", "grace-taylor"),
            make_result(9, "Henry Wilson", "People Partner", "henry-wilson"),
            make_result(10, "Isabella Moore", "HRBP", "isabella-moore"),
            make_result(
                11,
                "Jack Anderson",
                "Head of People",
                "jack-anderson",
                extra="Reach out at jack.anderson@acme.com",
            ),
        ],
    }

    client = FakeHRSearchClient(pages)
    contacts, executed = await find_hr_contacts(client, "Acme", domain="acme.com", min_count=10)

    assert len(contacts) == 10
    assert len(executed) == 3  # Stopped once 10 unique HR contacts reached
    names = [c.full_name for c in contacts]
    assert len(set(names)) == 10
    jack = next(c for c in contacts if c.full_name == "Jack Anderson")
    assert jack.directly_found_email == "jack.anderson@acme.com"


@pytest.mark.asyncio
async def test_find_hr_contacts_filters_demo_and_parses_contactout_title() -> None:
    queries = build_hr_search_queries("Zomato", domain="zomato.com")
    pages = {
        (queries[0], 1): [
            SearchResult(
                title="Umesh Nagar - Hr operation at Zomato Demo | LinkedIn",
                link="https://in.linkedin.com/in/umesh-nagar-demo",
                snippet="Hr operation at Zomato Demo",
            ),
            SearchResult(
                title="Nikita Khatter Email & Phone Number | Zomato",
                link="https://contactout.com/nikita-khatter",
                snippet="Human Resources Manager at Zomato. Email nikita.khatter@zomato.com",
            ),
        ]
    }
    client = FakeHRSearchClient(pages)
    contacts, _ = await find_hr_contacts(client, "Zomato", domain="zomato.com", min_count=1)
    assert len(contacts) == 1
    assert contacts[0].full_name == "Nikita Khatter"
    assert contacts[0].directly_found_email == "nikita.khatter@zomato.com"


def test_detect_stale_company_warning() -> None:
    assert (
        detect_stale_company_warning(
            "Talent Acquisition Manager @ Zomato (March 2018 - March 2023)", "Zomato"
        )
        is not None
    )
    assert (
        detect_stale_company_warning("Ex-Zomato HR Manager, now at Acme", "Zomato")
        is not None
    )
    assert (
        detect_stale_company_warning("HR@Zomato | Ex- NITI AAYOG", "Zomato")
        is None
    )


def test_extract_linkedin_company_slug() -> None:
    assert (
        extract_linkedin_company_slug("https://www.linkedin.com/company/connectwise/")
        == "connectwise"
    )
    assert (
        extract_linkedin_company_slug("linkedin.com/company/tata-consultancy-services/people/")
        == "tata-consultancy-services"
    )
    assert extract_linkedin_company_slug("https://in.linkedin.com/school/iit-delhi") == "iit-delhi"
    assert extract_linkedin_company_slug("stripe") == "stripe"
    assert extract_linkedin_company_slug("https://www.linkedin.com/in/some-person") is None
    assert extract_linkedin_company_slug("") is None


def test_build_hr_search_queries_with_company_linkedin_url() -> None:
    queries = build_hr_search_queries(
        "TCS",
        domain="tcs.com",
        company_linkedin_url="https://www.linkedin.com/company/tata-consultancy-services/",
    )
    assert any("tata consultancy services" in q for q in queries)
    assert any("linkedin.com/company/tata-consultancy-services" in q for q in queries)


@pytest.mark.asyncio
async def test_find_hr_contacts_enriches_linkedin_urls_and_matches_slug() -> None:
    queries = build_hr_search_queries(
        "TCS",
        domain="tcs.com",
        company_linkedin_url="https://www.linkedin.com/company/tata-consultancy-services/",
    )
    pages = {
        (queries[0], 1): [
            SearchResult(
                title="Nikita Khatter Email & Phone Number | Tata Consultancy Services",
                link="https://contactout.com/nikita-khatter",
                snippet="Human Resources Manager at Tata Consultancy Services. nikita.khatter@tcs.com",
            ),
            SearchResult(
                title="Rohan Verma - Talent Acquisition Lead - Tata Consultancy Services",
                link="https://rocketreach.co/rohan-verma-123",
                snippet="Talent Acquisition Lead at Tata Consultancy Services",
            ),
        ],
        (queries[1], 1): [
            SearchResult(
                title="Nikita Khatter - HR Manager - Tata Consultancy Services | LinkedIn",
                link="https://in.linkedin.com/in/nikita-khatter?trk=public_profile",
                snippet="HR Manager at Tata Consultancy Services",
            ),
            SearchResult(
                title="Meera Nair - Technical Recruiter - Tata Consultancy Services | LinkedIn",
                link="https://www.linkedin.com/in/meera-nair-hr",
                snippet="Technical Recruiter at Tata Consultancy Services",
            ),
        ],
    }

    client = FakeHRSearchClient(pages)
    contacts, _ = await find_hr_contacts(
        client,
        "TCS",
        domain="tcs.com",
        min_count=3,
        company_linkedin_url="https://www.linkedin.com/company/tata-consultancy-services/",
    )

    assert [c.full_name for c in contacts] == ["Nikita Khatter", "Rohan Verma", "Meera Nair"]
    assert contacts[0].linkedin_url == "https://www.linkedin.com/in/nikita-khatter"
    assert contacts[0].directly_found_email == "nikita.khatter@tcs.com"
    assert contacts[1].linkedin_url.startswith("https://www.linkedin.com/search/results/all/?keywords=")
    assert contacts[2].linkedin_url == "https://www.linkedin.com/in/meera-nair-hr"


def test_extract_hr_linkedin_urls_and_parse_name_from_slug() -> None:
    urls = extract_hr_linkedin_urls(
        "https://in.linkedin.com/in/rohit-srivastava-9a4b12?trk=x, linkedin.com/in/jane-doe"
    )
    assert urls == [
        "https://www.linkedin.com/in/rohit-srivastava-9a4b12",
        "https://www.linkedin.com/in/jane-doe",
    ]
    assert parse_name_from_linkedin_slug("https://www.linkedin.com/in/rohit-srivastava-9a4b12") == (
        "Rohit Srivastava",
        "Rohit",
        "",
        "Srivastava",
    )
    assert parse_name_from_linkedin_slug("sarah-j-oconnor-4512") == (
        "Sarah J Oconnor",
        "Sarah",
        "J",
        "Oconnor",
    )
    assert parse_name_from_linkedin_slug("wei-li-1234") == ("Wei Li", "Wei", "", "Li")


@pytest.mark.asyncio
async def test_resolve_contacts_from_linkedin_urls_search_and_slug_fallback() -> None:
    pages = {
        ("site:linkedin.com/in/pankhuri-muchhal-1122", 1): [
            SearchResult(
                title="Pankhuri Muchhal - HR Lead - Zomato | LinkedIn",
                link="https://in.linkedin.com/in/pankhuri-muchhal-1122",
                snippet="Experience: Zomato · Contact pankhuri.muchhal@zomato.com",
            )
        ],
    }
    client = FakeHRSearchClient(pages)
    contacts, queries, inferred_comp, inferred_dom = await resolve_contacts_from_linkedin_urls(
        client,
        [
            "https://www.linkedin.com/in/pankhuri-muchhal-1122",
            "https://in.linkedin.com/in/rohit-srivastava-8a9b10",
        ],
        domain="zomato.com",
    )

    assert len(contacts) == 2
    assert contacts[0].full_name == "Pankhuri Muchhal"
    assert contacts[0].directly_found_email == "pankhuri.muchhal@zomato.com"
    assert contacts[0].linkedin_url == "https://www.linkedin.com/in/pankhuri-muchhal-1122"
    assert contacts[1].full_name == "Rohit Srivastava"
    assert contacts[1].linkedin_url == "https://www.linkedin.com/in/rohit-srivastava-8a9b10"
    assert inferred_comp == "Zomato"
    assert inferred_dom == "zomato.com"
    assert "site:linkedin.com/in/pankhuri-muchhal-1122" in queries


@pytest.mark.asyncio
async def test_resolve_contact_infers_company_when_slug_not_indexed_and_avoids_role_false_positive() -> None:
    pages = {
        (
            'site:linkedin.com/in/ "Karan Mehta" ("HR" OR "Human Resources" OR "Recruiter" OR "Talent" OR "People")',
            1,
        ): [
            SearchResult(
                title="Karan Mehta - HR Manager | LinkedIn",
                link="https://in.linkedin.com/in/karan-mehta-hr",
                snippet="Currently working as Senior HR Manager at Razorpay. Education: XLRI",
            )
        ]
    }
    client = FakeHRSearchClient(pages)
    contacts, queries, inferred_comp, _ = await resolve_contacts_from_linkedin_urls(
        client,
        ["https://www.linkedin.com/in/karan-mehta-9988"],
    )
    assert len(contacts) == 1
    assert contacts[0].full_name == "Karan Mehta"
    assert inferred_comp == "Razorpay"
    assert len(queries) >= 2
