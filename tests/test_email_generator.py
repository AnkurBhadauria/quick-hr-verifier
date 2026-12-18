"""Tests for email permutation generation."""

from __future__ import annotations

from app.email_generator import generate_email_candidates
from app.models import HRContact


def test_generate_email_candidates_transliterates_and_orders_patterns() -> None:
    contact = HRContact(
        id="hr-01",
        full_name="José María García",
        first_name="José",
        middle_name="María",
        last_name="García",
        title="Talent Acquisition",
    )

    candidates = generate_email_candidates(
        contact,
        "acme.com",
        preferred_patterns=["flast"],
    )

    emails = [c.email for c in candidates]
    assert candidates[0].email == "jgarcia@acme.com"
    assert candidates[0].pattern == "flast"
    assert "jose.garcia@acme.com" in emails
    assert "jose.m.garcia@acme.com" in emails
    assert len(emails) == len(set(emails))


def test_observed_direct_email_comes_first() -> None:
    contact = HRContact(
        id="hr-02",
        full_name="Jane Doe",
        first_name="Jane",
        last_name="Doe",
        title="HR Manager",
        directly_found_email="jane.doe@acme.com",
    )
    candidates = generate_email_candidates(contact, "acme.com", preferred_patterns=["flast"])
    assert candidates[0].email == "jane.doe@acme.com"
    assert candidates[0].pattern == "observed"
