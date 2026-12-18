"""Tests for local DNS/MX, catch-all detection, and SMTP RCPT TO verification."""

from __future__ import annotations

import pytest

from app.email_verifier import (
    EmailVerifier,
    SmtpProbeResult,
    pick_best_candidate,
    validate_email_syntax,
)
from app.models import EmailCandidate


def test_validate_email_syntax() -> None:
    assert validate_email_syntax("jane.doe@acme.com") is True
    assert validate_email_syntax("invalid..dots@acme.com") is False
    assert validate_email_syntax("missing-at.com") is False
    assert validate_email_syntax("user@localhost") is False


@pytest.mark.asyncio
async def test_verifier_confirms_valid_non_catch_all_mailbox() -> None:
    def fake_probe(mx_host: str, email: str, helo: str, sender: str, timeout: float) -> SmtpProbeResult:
        if email.startswith("zxq_nonexistent_"):
            return SmtpProbeResult(code=550, message="5.1.1 User unknown")
        if email == "jdoe@acme.com":
            return SmtpProbeResult(code=250, message="2.1.5 OK")
        return SmtpProbeResult(code=550, message="5.1.1 User unknown")

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["aspmx.l.google.com"],
        smtp_probe_fn=fake_probe,
    )
    domain_info = await verifier.inspect_domain("acme.com")
    assert domain_info.mx_valid is True
    assert domain_info.provider_hint == "Google Workspace"
    assert domain_info.is_catch_all is False
    assert domain_info.port_25_reachable is True

    candidates = [
        EmailCandidate(email="jane.doe@acme.com", pattern="first.last"),
        EmailCandidate(email="jdoe@acme.com", pattern="flast"),
        EmailCandidate(email="jane@acme.com", pattern="first"),
    ]
    tested = await verifier.verify_candidates(candidates, domain_info)
    assert tested[0].status == "invalid"
    assert tested[1].status == "valid"
    assert tested[1].confidence >= 95
    assert tested[2].status == "skipped"
    best = pick_best_candidate(tested)
    assert best is not None
    assert best.email == "jdoe@acme.com"


@pytest.mark.asyncio
async def test_verifier_detects_catch_all_domain() -> None:
    def fake_probe(mx_host: str, email: str, helo: str, sender: str, timeout: float) -> SmtpProbeResult:
        return SmtpProbeResult(code=250, message="2.1.5 Recipient OK")

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["acme-com.mail.protection.outlook.com"],
        smtp_probe_fn=fake_probe,
    )
    domain_info = await verifier.inspect_domain("acme.com")
    assert domain_info.provider_hint == "Microsoft 365"
    assert domain_info.is_catch_all is True

    candidates = [
        EmailCandidate(email="jane.doe@acme.com", pattern="first.last"),
        EmailCandidate(email="jdoe@acme.com", pattern="flast"),
    ]
    tested = await verifier.verify_candidates(candidates, domain_info)
    assert all(item.status == "catch_all" for item in tested)
    assert tested[0].confidence > tested[1].confidence


@pytest.mark.asyncio
async def test_verifier_handles_port_25_blocked_gracefully() -> None:
    probe_calls = 0

    def blocked_probe(mx_host: str, email: str, helo: str, sender: str, timeout: float) -> SmtpProbeResult:
        nonlocal probe_calls
        probe_calls += 1
        return SmtpProbeResult(code=None, message="", port_blocked=True, error="TimeoutError: timed out")

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mail.acme.com"],
        smtp_probe_fn=blocked_probe,
    )
    domain_info = await verifier.inspect_domain("acme.com")
    assert domain_info.mx_valid is True
    assert domain_info.port_25_reachable is False
    assert probe_calls == 1

    candidates = [
        EmailCandidate(email="jane.doe@acme.com", pattern="observed"),
        EmailCandidate(email="jdoe@acme.com", pattern="flast"),
    ]
    tested = await verifier.verify_candidates(candidates, domain_info)
    assert probe_calls == 1  # Did not keep retrying blocked port 25
    assert tested[0].status == "probable"
    assert tested[1].status == "port_blocked"


@pytest.mark.asyncio
async def test_verifier_double_catchall_and_greylist_retry() -> None:
    def realistic_catchall_probe(
        mx_host: str, email: str, helo: str, sender: str, timeout: float
    ) -> SmtpProbeResult:
        if email.startswith("zxq_nonexistent_"):
            return SmtpProbeResult(code=550, message="Gibberish rejected")
        # Gateway still accepts realistic fake names!
        return SmtpProbeResult(code=250, message="OK")

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx1.acme.com", "mx2.acme.com"],
        smtp_probe_fn=realistic_catchall_probe,
    )
    info = await verifier.inspect_domain("acme.com")
    assert info.is_catch_all is True

    # Greylist retry succeeds on mx2
    calls: list[str] = []

    def greylist_then_ok(
        mx_host: str, email: str, helo: str, sender: str, timeout: float
    ) -> SmtpProbeResult:
        calls.append(mx_host)
        if email.startswith("zxq_nonexistent_") or email.startswith("alex.zznonexistent"):
            return SmtpProbeResult(code=550, message="User unknown")
        if mx_host == "mx1.acme.com":
            return SmtpProbeResult(code=451, message="Greylisted, try again")
        return SmtpProbeResult(code=250, message="OK")

    v2 = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx1.acme.com", "mx2.acme.com"],
        smtp_probe_fn=greylist_then_ok,
    )
    info2 = await v2.inspect_domain("acme.com")
    assert info2.is_catch_all is False
    tested = await v2.verify_candidates(
        [EmailCandidate(email="jane.doe@acme.com", pattern="first.last")],
        info2,
    )
    assert tested[0].status == "valid"
    assert "mx2.acme.com" in calls
