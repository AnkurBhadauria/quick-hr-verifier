"""Tests for persistent search history and Google Sheets sync integration."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.history_store import (
    delete_history_entry,
    get_history_job,
    list_history_summaries,
    save_job_to_history,
    update_history_sync_status,
)
from app.main import app
from app.models import (
    DomainDiscoveryResult,
    DomainVerificationInfo,
    HRContact,
    PipelineJobState,
    VerifiedHRResult,
)
from app.sheets_sync import (
    build_sheet_payload,
    push_job_to_sheets_webhook,
    read_public_sheet_rows,
)


def _sample_job(job_id: str = "hist-001") -> PipelineJobState:
    return PipelineJobState(
        job_id=job_id,
        company_name="Stripe",
        status="completed",
        current_step="Completed",
        progress_percent=100,
        hr_contacts_found=1,
        verified_count=1,
        detected_company_pattern="first.last",
        domain_discovery=DomainDiscoveryResult(
            primary_domain="stripe.com",
            inferred_patterns=["first.last"],
        ),
        domain_verification=DomainVerificationInfo(
            domain="stripe.com",
            mx_valid=True,
            mx_hosts=["aspmx.l.google.com"],
            provider_hint="Google Workspace",
            is_catch_all=False,
            port_25_reachable=True,
        ),
        results=[
            VerifiedHRResult(
                contact=HRContact(
                    id="hr-01",
                    full_name="Jane Doe",
                    first_name="Jane",
                    last_name="Doe",
                    title="Technical Recruiter",
                    source_url="https://www.linkedin.com/in/jane-doe",
                ),
                best_email="jane.doe@stripe.com",
                best_pattern="first.last",
                status="valid",
                confidence=96,
                bounce_risk="low",
                summary_reason="SMTP 250 OK",
            )
        ],
        created_at=datetime.now(timezone.utc).isoformat(),
        finished_at=datetime.now(timezone.utc).isoformat(),
    )


def test_history_store_crud_and_sync_update(tmp_path: Path) -> None:
    json_path = tmp_path / "history.json"
    csv_path = tmp_path / "history.csv"
    job = _sample_job()

    save_job_to_history(job, json_path=json_path, csv_path=csv_path)
    summaries = list_history_summaries(json_path=json_path)
    assert len(summaries) == 1
    assert summaries[0]["company_name"] == "Stripe"
    assert summaries[0]["low_risk_count"] == 1
    assert summaries[0]["sheet_synced"] is False
    assert "jane.doe@stripe.com" in csv_path.read_text(encoding="utf-8-sig")

    loaded = get_history_job("hist-001", json_path=json_path)
    assert loaded is not None
    assert loaded.results[0].best_email == "jane.doe@stripe.com"

    update_history_sync_status(
        "hist-001",
        sheet_synced=True,
        sheet_sync_note="Synced OK",
        json_path=json_path,
        csv_path=csv_path,
    )
    assert list_history_summaries(json_path=json_path)[0]["sheet_synced"] is True
    assert delete_history_entry("hist-001", json_path=json_path, csv_path=csv_path) is True
    assert list_history_summaries(json_path=json_path) == []


@pytest.mark.asyncio
async def test_sheets_webhook_push_and_public_read() -> None:
    job = _sample_job()
    payload = build_sheet_payload(job)
    assert payload["summary"]["domain"] == "stripe.com"
    assert payload["contacts"][0]["email"] == "jane.doe@stripe.com"

    captured: list[dict[str, object]] = []

    def post_handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    ok, msg = await push_job_to_sheets_webhook(
        job,
        "https://script.google.com/macros/s/fake/exec",
        transport=httpx.MockTransport(post_handler),
    )
    assert ok is True
    assert len(captured) == 1
    assert captured[0]["summary"]["company_name"] == "Stripe"

    csv_body = "Timestamp,Company,Email\n2026-12-18,Stripe,jane.doe@stripe.com\n"
    read_res = await read_public_sheet_rows(
        "1mU61oa1rl_uUc9r8KZFf9iNlyIZwiYCmAtUAGdWScGg",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text=csv_body)),
    )
    assert read_res["ok"] is True
    assert read_res["headers"] == ["Timestamp", "Company", "Email"]
    assert read_res["rows"] == [["2026-12-18", "Stripe", "jane.doe@stripe.com"]]


def test_history_and_sheets_api_routes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    json_path = tmp_path / "hist.json"
    csv_path = tmp_path / "hist.csv"
    save_job_to_history(_sample_job("api-h1"), json_path=json_path, csv_path=csv_path)

    monkeypatch.setattr("app.main.list_history_summaries", lambda: list_history_summaries(json_path=json_path))
    monkeypatch.setattr("app.main.get_history_job", lambda jid: get_history_job(jid, json_path=json_path))
    monkeypatch.setattr("app.main.HISTORY_CSV_PATH", csv_path)
    monkeypatch.setattr(
        "app.main.update_history_sync_status",
        lambda jid, **kw: update_history_sync_status(jid, json_path=json_path, csv_path=csv_path, **kw),
    )

    async def fake_push(job: PipelineJobState, url: str) -> tuple[bool, str]:
        return True, "Synced cleanly"

    monkeypatch.setattr("app.main.push_job_to_sheets_webhook", fake_push)

    with TestClient(app) as client:
        hist_resp = client.get("/api/history")
        assert hist_resp.status_code == 200
        assert "1mU61oa1rl_uUc9r8KZFf9iNlyIZwiYCmAtUAGdWScGg" in hist_resp.json()["sheet_url"]
        assert len(hist_resp.json()["items"]) == 1

        one_resp = client.get("/api/history/api-h1")
        assert one_resp.status_code == 200
        assert one_resp.json()["company_name"] == "Stripe"

        exp_resp = client.get("/api/history/export")
        assert exp_resp.status_code == 200
        assert "Stripe" in exp_resp.text

        sync_resp = client.post(
            "/api/sheets/sync",
            json={"job_id": "api-h1", "webhook_url": "https://script.google.com/macros/s/fake/exec"},
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json()["ok"] is True
