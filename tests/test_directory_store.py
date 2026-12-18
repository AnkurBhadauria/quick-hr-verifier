"""Tests for the merged ColdReach company & executive directory store."""

from __future__ import annotations

from pathlib import Path

from app.directory_store import (
    lookup_company_hint,
    query_companies,
    query_executives,
    save_leads_to_executives_directory,
)


def test_lookup_company_hint_finds_zomato_in_merged_directory() -> None:
    hint = lookup_company_hint("zomato")
    assert hint is not None
    assert hint.primary_domain == "zomato.com"
    assert "first.last" in hint.patterns


def test_query_companies_and_executives() -> None:
    comp = query_companies(search="Zomato")
    assert comp["total"] >= 1
    assert any(row["Primary Domain"] == "zomato.com" for row in comp["items"])

    execs = query_executives(search="Zomato")
    assert execs["total"] >= 1
    assert any("@zomato.com" in row["Verified Work Email"] for row in execs["items"])


def test_save_leads_to_executives_directory_deduplicates(tmp_path: Path) -> None:
    csv_path = tmp_path / "execs.csv"
    first_res = save_leads_to_executives_directory(
        "Zomato",
        "zomato.com",
        [
            {"name": "Pankhuri Muchhal", "email": "pankhuri.muchhal@zomato.com", "title": "People Ops", "status": "probable"},
            {"name": "Rohit Srivastava", "email": "rohit.srivastava@zomato.com", "title": "HR", "status": "catch_all"},
        ],
        csv_path=csv_path,
    )
    assert first_res == {"added": 2, "skipped": 0, "total": 2}

    second_res = save_leads_to_executives_directory(
        "Zomato",
        "zomato.com",
        [
            {"name": "Pankhuri Muchhal", "email": "pankhuri.muchhal@zomato.com", "title": "People Ops"},
            {"name": "Diksha Bisht", "email": "diksha.bisht@zomato.com", "title": "HR Associate"},
        ],
        csv_path=csv_path,
    )
    assert second_res == {"added": 1, "skipped": 1, "total": 3}
