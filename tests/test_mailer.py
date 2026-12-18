"""Tests for cold email template rendering, campaign sending, and directory/mail routes."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.mailer import (
    ColdMailer,
    MailRecipient,
    SendCampaignRequest,
    SendCampaignState,
    build_email_message,
    render_template,
)
from app.main import app


def test_render_template_and_attachment_message() -> None:
    rec = MailRecipient(
        name="Pankhuri Muchhal",
        email="pankhuri.muchhal@zomato.com",
        title="People and Operations",
        company="Zomato",
    )
    subj = render_template("Role at {{company}} - {{first_name}}", rec)
    body = render_template("Hi {{first_name}} ({{title}}), reaching {{email}}", rec)
    assert subj == "Role at Zomato - Pankhuri"
    assert body == "Hi Pankhuri (People and Operations), reaching pankhuri.muchhal@zomato.com"

    msg = build_email_message(
        from_name="Alex Dev",
        from_email="alex@example.com",
        reply_to=None,
        to_email=rec.email,
        subject=subj,
        body=body,
        attachment_name="resume.pdf",
        attachment_bytes=b"%PDF-1.4 fake",
    )
    assert msg["Subject"] == subj
    attachments = list(msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "resume.pdf"


@pytest.mark.asyncio
async def test_cold_mailer_dry_run_and_mocked_send() -> None:
    req = SendCampaignRequest(
        subject_template="Hi {{first_name}} at {{company}}",
        body_template="Body for {{full_name}}",
        delay_seconds=0.0,
        dry_run=True,
        recipients=[
            MailRecipient(name="Jane Doe", email="jane.doe@acme.com", company="Acme"),
            MailRecipient(name="Jane Doe Dup", email="JANE.DOE@acme.com", company="Acme"),
            MailRecipient(name="Bad Addr", email="not-valid", company="Acme"),
        ],
    )
    state = SendCampaignState(
        campaign_id="c1",
        status="queued",
        dry_run=True,
        total=3,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    mailer = ColdMailer()
    final = await mailer.run_campaign(req, state)
    assert final.status == "completed"
    assert final.total == 2  # Deduplicated email
    assert final.sent_count == 1
    assert final.failed_count == 1
    assert final.results[0].status == "dry_run"
    assert final.results[1].status == "failed"

    # Live send path using injected send_fn
    captured: list[str] = []

    def fake_send_fn(r: SendCampaignRequest, items: list[tuple[MailRecipient, str, str]], att_name: str | None, att_bytes: bytes | None) -> list[tuple[str, bool, str]]:
        for rec, _, _ in items:
            captured.append(rec.email)
        return [(rec.email, True, "Sent OK") for rec, _, _ in items]

    live_req = req.model_copy(
        update={
            "dry_run": False,
            "smtp_host": "smtp.gmail.com",
            "username": "me@gmail.com",
            "password": "app-password",
            "from_email": "me@gmail.com",
            "recipients": [MailRecipient(name="Jane Doe", email="jane.doe@acme.com", company="Acme")],
        }
    )
    live_state = SendCampaignState(
        campaign_id="c2",
        status="queued",
        dry_run=False,
        total=1,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    live_final = await ColdMailer(send_fn=fake_send_fn).run_campaign(live_req, live_state)
    assert live_final.status == "completed"
    assert live_final.sent_count == 1
    assert captured == ["jane.doe@acme.com"]


def test_merged_directory_and_campaign_api_routes() -> None:
    with TestClient(app) as client:
        comp = client.get("/api/directory/companies?search=Zomato")
        assert comp.status_code == 200
        assert comp.json()["total"] >= 1

        execs = client.get("/api/directory/executives?search=Google")
        assert execs.status_code == 200
        assert execs.json()["total"] >= 1

        payload = {
            "subject_template": "Hello {{first_name}} at {{company}}",
            "body_template": "Testing cold mailer for {{email}}",
            "delay_seconds": 0,
            "dry_run": True,
            "recipients": [
                {
                    "name": "Pankhuri Muchhal",
                    "email": "pankhuri.muchhal@zomato.com",
                    "company": "Zomato",
                    "title": "People Ops",
                }
            ],
        }
        res = client.post(
            "/api/mail/campaigns",
            data={"payload_json": json.dumps(payload)},
            files={"attachment": ("resume.pdf", b"%PDF-1.4 sample", "application/pdf")},
        )
        assert res.status_code == 200
        cid = res.json()["campaign_id"]

        final = None
        for _ in range(30):
            poll = client.get(f"/api/mail/campaigns/{cid}")
            assert poll.status_code == 200
            if poll.json()["status"] in ("completed", "failed"):
                final = poll.json()
                break
            time.sleep(0.05)

        assert final is not None
        assert final["status"] == "completed"
        assert final["sent_count"] == 1
        assert final["results"][0]["rendered_subject"] == "Hello Pankhuri at Zomato"


@pytest.mark.asyncio
async def test_cold_mailer_blocks_suppressed_role_and_high_risk() -> None:
    req = SendCampaignRequest(
        subject_template="Hello {{first_name}}",
        body_template="Body",
        delay_seconds=0.0,
        dry_run=False,
        block_high_risk=True,
        smtp_host="smtp.gmail.com",
        username="me@gmail.com",
        password="secret",
        from_email="me@gmail.com",
        recipients=[
            MailRecipient(name="Bounced", email="old@acme.com", company="Acme"),
            MailRecipient(name="Role", email="info@acme.com", company="Acme"),
            MailRecipient(
                name="Risky",
                email="guess@acme.com",
                company="Acme",
                verification_status="catch_all",
                bounce_risk="high",
            ),
            MailRecipient(
                name="Safe",
                email="real@acme.com",
                company="Acme",
                verification_status="valid",
                bounce_risk="low",
            ),
        ],
    )
    state = SendCampaignState(
        campaign_id="guard",
        status="queued",
        dry_run=False,
        total=4,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    mailer = ColdMailer(
        send_fn=lambda r, items, an, ab: [(rec.email, True, "OK") for rec, _, _ in items],
        suppressed_fn=lambda: {"old@acme.com": {"email": "old@acme.com", "reason": "550 bounce", "timestamp": ""}},
    )
    final = await mailer.run_campaign(req, state)
    assert final.sent_count == 1
    assert final.total == 1
    skipped_emails = [r.email for r in final.results if r.status == "skipped"]
    assert skipped_emails == ["old@acme.com", "info@acme.com", "guess@acme.com"]
    sent_emails = [r.email for r in final.results if r.status == "sent"]
    assert sent_emails == ["real@acme.com"]
