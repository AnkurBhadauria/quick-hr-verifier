"""FastAPI server providing HR finder/verifier, merged directory, and cold mail sender APIs."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import load_settings
from app.directory_store import (
    COMPANIES_CSV_PATH,
    EXECUTIVES_CSV_PATH,
    add_suppressed_email,
    load_suppressed_emails,
    query_companies,
    query_executives,
    remove_suppressed_email,
    save_leads_to_executives_directory,
)
from app.email_verifier import EmailVerifier, pick_best_candidate, validate_email_syntax
from app.exporter import export_job_to_csv, export_job_to_json
from app.history_store import (
    HISTORY_CSV_PATH,
    delete_history_entry,
    get_history_job,
    list_history_summaries,
    save_job_to_history,
    update_history_sync_status,
)
from app.mailer import (
    ColdMailer,
    SendCampaignRequest,
    SendCampaignState,
    test_smtp_credentials,
)
from app.models import (
    CandidateVerification,
    EmailCandidate,
    PipelineJobRequest,
    PipelineJobState,
)
from app.pipeline import HRMailPipeline
from app.search_client import GoogleSearchClient, SearchConfigError, SearchCredentials
from app.sheets_sync import (
    APPS_SCRIPT_TEMPLATE,
    build_sheet_url,
    push_job_to_sheets_webhook,
    read_public_sheet_rows,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Quick — HR Mail Finder, Directory & Cold Mailer", version="2.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

JOB_STORE: dict[str, PipelineJobState] = {}
JOB_EVENTS: dict[str, asyncio.Event] = {}
CAMPAIGN_STORE: dict[str, SendCampaignState] = {}
CAMPAIGN_EVENTS: dict[str, asyncio.Event] = {}


class SingleVerifyRequest(BaseModel):
    """Payload for standalone single-email verification."""

    email: str = Field(..., min_length=3, max_length=254)


class SaveLeadsRequest(BaseModel):
    """Payload to save verified HR contacts into the merged executives CSV directory."""

    company_name: str = Field(..., min_length=1)
    domain: str = Field(..., min_length=1)
    leads: list[dict[str, str]] = Field(default_factory=list)


class SmtpTestRequest(BaseModel):
    """Payload to test sender SMTP authentication."""

    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    use_ssl: bool = False
    username: str = ""
    password: str = ""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _notify_job(job_id: str) -> None:
    event = JOB_EVENTS.get(job_id)
    if event is not None:
        event.set()


def _notify_campaign(campaign_id: str) -> None:
    event = CAMPAIGN_EVENTS.get(campaign_id)
    if event is not None:
        event.set()


@app.get("/")
async def index() -> FileResponse:
    """Serve the unified local Web UI."""
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/api/config")
async def get_config_status() -> dict[str, object]:
    """Return configured Search API and Sender SMTP defaults without exposing secrets."""
    settings = load_settings()
    return {
        "search_provider": settings.search_provider,
        "active_provider": settings.resolve_provider(),
        "providers": {
            "serper": bool(settings.serper_api_key),
            "serpapi": bool(settings.serpapi_api_key),
            "google_cse": bool(settings.google_cse_api_key and settings.google_cse_cx),
        },
        "sender_defaults": {
            "smtp_host": settings.sender_smtp_host,
            "smtp_port": settings.sender_smtp_port,
            "username": settings.sender_smtp_username,
            "password_configured": bool(settings.sender_smtp_password),
            "from_name": settings.sender_from_name,
            "from_email": settings.sender_from_email or settings.sender_smtp_username,
        },
        "google_sheets": {
            "sheet_id": settings.google_sheet_id,
            "sheet_url": build_sheet_url(settings.google_sheet_id),
            "webhook_configured": bool(settings.google_sheets_webhook_url),
        },
        "owner_linkedin_url": settings.owner_linkedin_url,
    }


@app.post("/api/jobs")
async def create_job(payload: PipelineJobRequest) -> dict[str, object]:
    """Validate credentials and launch an asynchronous HR email discovery & verification job."""
    settings = load_settings()
    try:
        credentials = SearchCredentials.from_settings(
            settings,
            provider=payload.search_provider,
            serper_api_key=payload.serper_api_key,
            serpapi_api_key=payload.serpapi_api_key,
            google_cse_api_key=payload.google_cse_api_key,
            google_cse_cx=payload.google_cse_cx,
        )
    except SearchConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job_id = uuid.uuid4().hex[:12]
    initial_company = (
        payload.company_name.strip()
        or (payload.company_linkedin_url or "").strip()
        or "LinkedIn Direct Lookup"
    )
    job = PipelineJobState(
        job_id=job_id,
        company_name=initial_company,
        status="queued",
        current_step="Queued",
        progress_percent=0,
        created_at=_utc_now_iso(),
    )
    JOB_STORE[job_id] = job
    JOB_EVENTS[job_id] = asyncio.Event()

    search_client = GoogleSearchClient(credentials)
    verifier = EmailVerifier(
        helo_domain=settings.smtp_helo_domain,
        from_email=settings.smtp_from_email,
        timeout=settings.smtp_timeout_seconds,
        delay_seconds=settings.smtp_delay_seconds,
    )
    pipeline = HRMailPipeline(search_client=search_client, verifier=verifier)

    async def runner() -> None:
        await pipeline.run(payload, job, on_update=lambda _: _notify_job(job_id))
        if job.status == "completed":
            webhook_url = (payload.sheets_webhook_url or settings.google_sheets_webhook_url).strip()
            synced = False
            sync_note = "Saved locally (configure Google Sheets webhook URL to auto-sync)"
            if webhook_url:
                synced, sync_note = await push_job_to_sheets_webhook(job, webhook_url)
            save_job_to_history(job, sheet_synced=synced, sheet_sync_note=sync_note)
        _notify_job(job_id)

    asyncio.create_task(runner())
    return {"job_id": job_id, "state": job.model_dump(mode="json")}


@app.get("/api/jobs")
async def list_jobs() -> list[dict[str, object]]:
    """Return recent jobs ordered newest-first."""
    jobs = sorted(JOB_STORE.values(), key=lambda j: j.created_at, reverse=True)
    return [
        {
            "job_id": j.job_id,
            "company_name": j.company_name,
            "status": j.status,
            "current_step": j.current_step,
            "progress_percent": j.progress_percent,
            "hr_contacts_found": j.hr_contacts_found,
            "verified_count": j.verified_count,
            "created_at": j.created_at,
        }
        for j in jobs[:20]
    ]


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> PipelineJobState:
    """Return full state and results for a specific pipeline job."""
    job = JOB_STORE.get(job_id) or get_history_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    """Stream live job updates via Server-Sent Events."""
    job = JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_stream() -> AsyncIterator[str]:
        event = JOB_EVENTS.setdefault(job_id, asyncio.Event())
        while True:
            snapshot = json.dumps(job.model_dump(mode="json"))
            yield f"data: {snapshot}\n\n"
            if job.status in ("completed", "failed"):
                break
            event.clear()
            try:
                await asyncio.wait_for(event.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                continue

    return StreamingResponse(event_stream(), media_type="text/event-stream")


class SuppressEmailRequest(BaseModel):
    """Payload to add an email address to the bounce suppression list."""

    email: str = Field(..., min_length=3, max_length=254)
    reason: str = "Manual suppression / hard bounce"


@app.get("/api/mail/suppressed")
async def get_suppressed_emails() -> list[dict[str, str]]:
    """Return permanently suppressed / bounced email addresses."""
    return list(load_suppressed_emails().values())


@app.post("/api/mail/suppressed")
async def suppress_email(payload: SuppressEmailRequest) -> dict[str, str]:
    """Add an email address to the permanent suppression list."""
    return add_suppressed_email(payload.email, payload.reason)


@app.delete("/api/mail/suppressed")
async def unsuppress_email(email: str = Query(..., min_length=3)) -> dict[str, bool]:
    """Remove an email address from the suppression list."""
    return {"removed": remove_suppressed_email(email)}


# ---------------------------------------------------------------------------
# Search History & Google Sheets Sync APIs
# ---------------------------------------------------------------------------


class SheetSyncRequest(BaseModel):
    """Payload to push a saved history job to the configured Google Sheet webhook."""

    job_id: str
    webhook_url: str | None = None


@app.get("/api/history")
async def get_search_history() -> dict[str, object]:
    """Return persisted search history summaries and Google Sheet link info."""
    settings = load_settings()
    return {
        "sheet_id": settings.google_sheet_id,
        "sheet_url": build_sheet_url(settings.google_sheet_id),
        "webhook_configured": bool(settings.google_sheets_webhook_url),
        "apps_script": APPS_SCRIPT_TEMPLATE,
        "items": list_history_summaries(),
    }


@app.get("/api/history/export")
async def export_history() -> FileResponse:
    """Download the persistent search history CSV file."""
    if not HISTORY_CSV_PATH.exists():
        raise HTTPException(status_code=404, detail="No search history saved yet.")
    return FileResponse(
        HISTORY_CSV_PATH,
        media_type="text/csv; charset=utf-8",
        filename="hr_search_history.csv",
    )


@app.get("/api/history/{job_id}")
async def load_history_entry(job_id: str) -> PipelineJobState:
    """Load full saved results for a past search."""
    job = get_history_job(job_id) or JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History entry not found")
    return job


@app.delete("/api/history/{job_id}")
async def remove_history_entry(job_id: str) -> dict[str, bool]:
    """Delete a saved search history entry."""
    return {"deleted": delete_history_entry(job_id)}


@app.get("/api/sheets/read")
async def read_linked_google_sheet() -> dict[str, object]:
    """Read current rows from the linked Google Sheet via its CSV export endpoint."""
    settings = load_settings()
    return await read_public_sheet_rows(settings.google_sheet_id)


@app.post("/api/sheets/sync")
async def sync_history_job_to_sheet(payload: SheetSyncRequest) -> dict[str, object]:
    """Sync a saved search history job to the Google Sheet via Apps Script webhook."""
    settings = load_settings()
    webhook_url = (payload.webhook_url or settings.google_sheets_webhook_url).strip()
    if not webhook_url:
        raise HTTPException(
            status_code=400,
            detail="No Google Sheets Apps Script Web App URL configured. Paste it in the History tab setup panel or set GOOGLE_SHEETS_WEBHOOK_URL in .env.",
        )
    job = get_history_job(payload.job_id) or JOB_STORE.get(payload.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History entry not found")
    ok, message = await push_job_to_sheets_webhook(job, webhook_url)
    update_history_sync_status(payload.job_id, sheet_synced=ok, sheet_sync_note=message)
    if not ok:
        raise HTTPException(status_code=502, detail=message)
    return {"ok": True, "message": message}


@app.get("/api/jobs/{job_id}/export")
async def export_job(
    job_id: str,
    format: str = Query(default="csv", pattern="^(csv|json)$"),
) -> Response:
    """Download job results as CSV or JSON."""
    job = JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    slug = re.sub(r"[^a-z0-9]+", "-", job.company_name.lower()).strip("-") or "company"
    if format == "csv":
        content = export_job_to_csv(job)
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="hr-emails-{slug}.csv"'},
        )

    content = export_job_to_json(job)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="hr-emails-{slug}.json"'},
    )


@app.post("/api/verify-single")
async def verify_single_email(payload: SingleVerifyRequest) -> dict[str, object]:
    """Run local syntax, MX, catch-all, and SMTP RCPT TO verification on one email."""
    email = payload.email.strip().lower()
    if not validate_email_syntax(email):
        return {
            "domain_info": None,
            "result": CandidateVerification(
                email=email,
                pattern="manual",
                status="invalid",
                confidence=0,
                syntax_valid=False,
                mx_valid=False,
                smtp_message="Invalid email syntax",
            ).model_dump(mode="json"),
        }

    domain = email.split("@", 1)[1]
    settings = load_settings()
    verifier = EmailVerifier(
        helo_domain=settings.smtp_helo_domain,
        from_email=settings.smtp_from_email,
        timeout=settings.smtp_timeout_seconds,
        delay_seconds=0.0,
    )
    domain_info = await verifier.inspect_domain(domain)
    tested = await verifier.verify_candidates(
        [EmailCandidate(email=email, pattern="manual")],
        domain_info,
        test_all=True,
    )
    best = pick_best_candidate(tested)
    return {
        "domain_info": domain_info.model_dump(mode="json"),
        "result": best.model_dump(mode="json") if best else None,
    }


# ---------------------------------------------------------------------------
# Merged Directory APIs (from C:\Users\ASUS\Desktop\Apply)
# ---------------------------------------------------------------------------


@app.get("/api/directory/companies")
async def get_directory_companies(
    search: str = "",
    sector: str = "ALL",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
    """Search and paginate the 1,508-company directory."""
    return query_companies(search=search, sector=sector, page=page, page_size=page_size)


@app.get("/api/directory/executives")
async def get_directory_executives(
    search: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
    """Search and paginate the verified executives & HR decision-makers directory."""
    return query_executives(search=search, page=page, page_size=page_size)


@app.post("/api/directory/save-leads")
async def save_directory_leads(payload: SaveLeadsRequest) -> dict[str, int]:
    """Persist discovered HR leads into the merged executives directory CSV."""
    return save_leads_to_executives_directory(
        payload.company_name,
        payload.domain,
        payload.leads,
    )


@app.get("/api/directory/export")
async def export_directory_csv(
    dataset: str = Query(default="executives", pattern="^(companies|executives)$"),
) -> FileResponse:
    """Download the merged companies or executives directory CSV."""
    path = COMPANIES_CSV_PATH if dataset == "companies" else EXECUTIVES_CSV_PATH
    if not path.exists():
        raise HTTPException(status_code=404, detail="Directory CSV not found")
    filename = (
        "1500_Tech_Companies_Cold_Email_Directory.csv"
        if dataset == "companies"
        else "Real_Executive_Decision_Makers_Directory.csv"
    )
    return FileResponse(path, media_type="text/csv; charset=utf-8", filename=filename)


# ---------------------------------------------------------------------------
# Cold Mail Sender APIs
# ---------------------------------------------------------------------------


@app.post("/api/mail/test-connection")
async def test_mail_connection(payload: SmtpTestRequest) -> dict[str, object]:
    """Test SMTP login credentials using UI values or .env defaults."""
    settings = load_settings()
    host = (payload.smtp_host or settings.sender_smtp_host).strip()
    port = payload.smtp_port or settings.sender_smtp_port
    username = (payload.username or settings.sender_smtp_username).strip()
    password = payload.password or settings.sender_smtp_password
    ok, message = await asyncio.to_thread(
        test_smtp_credentials,
        host=host,
        port=port,
        use_ssl=payload.use_ssl,
        username=username,
        password=password,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message}


@app.post("/api/mail/campaigns")
async def create_mail_campaign(
    payload_json: str = Form(...),
    attachment: UploadFile | None = File(default=None),
) -> dict[str, object]:
    """Create and execute a personalized cold email campaign (dry-run or live SMTP)."""
    try:
        raw_dict = json.loads(payload_json)
        req = SendCampaignRequest.model_validate(raw_dict)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid campaign payload: {exc}") from exc

    settings = load_settings()
    merged_req = req.model_copy(
        update={
            "smtp_host": (req.smtp_host or settings.sender_smtp_host).strip(),
            "smtp_port": req.smtp_port or settings.sender_smtp_port,
            "username": (req.username or settings.sender_smtp_username).strip(),
            "password": req.password or settings.sender_smtp_password,
            "from_name": (req.from_name or settings.sender_from_name).strip(),
            "from_email": (req.from_email or settings.sender_from_email or req.username or settings.sender_smtp_username).strip(),
        }
    )

    if not merged_req.dry_run and (
        not merged_req.smtp_host
        or not merged_req.username
        or not merged_req.password
        or not merged_req.from_email
    ):
        raise HTTPException(
            status_code=400,
            detail="SMTP host, username, password (or Gmail App Password), and sender email are required unless Dry-Run mode is enabled.",
        )

    attachment_name: str | None = None
    attachment_bytes: bytes | None = None
    if attachment is not None and attachment.filename:
        attachment_name = Path(attachment.filename).name
        attachment_bytes = await attachment.read()
        if len(attachment_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Attachment exceeds 10 MB limit.")

    campaign_id = uuid.uuid4().hex[:12]
    state = SendCampaignState(
        campaign_id=campaign_id,
        status="queued",
        dry_run=merged_req.dry_run,
        total=len(merged_req.recipients),
        created_at=_utc_now_iso(),
    )
    CAMPAIGN_STORE[campaign_id] = state
    CAMPAIGN_EVENTS[campaign_id] = asyncio.Event()

    mailer = ColdMailer(
        suppressed_fn=load_suppressed_emails,
        on_bounce_fn=add_suppressed_email,
    )

    async def runner() -> None:
        await mailer.run_campaign(
            merged_req,
            state,
            attachment_name=attachment_name,
            attachment_bytes=attachment_bytes,
            on_update=lambda _: _notify_campaign(campaign_id),
        )
        _notify_campaign(campaign_id)

    asyncio.create_task(runner())
    return {"campaign_id": campaign_id, "state": state.model_dump(mode="json")}


@app.get("/api/mail/campaigns/{campaign_id}")
async def get_mail_campaign(campaign_id: str) -> SendCampaignState:
    """Return status and per-recipient results for a cold mail campaign."""
    state = CAMPAIGN_STORE.get(campaign_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return state


@app.get("/api/mail/campaigns/{campaign_id}/events")
async def stream_mail_campaign_events(campaign_id: str) -> StreamingResponse:
    """Stream live cold mail campaign updates via SSE."""
    state = CAMPAIGN_STORE.get(campaign_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Campaign not found")

    async def event_stream() -> AsyncIterator[str]:
        event = CAMPAIGN_EVENTS.setdefault(campaign_id, asyncio.Event())
        while True:
            snapshot = json.dumps(state.model_dump(mode="json"))
            yield f"data: {snapshot}\n\n"
            if state.status in ("completed", "failed"):
                break
            event.clear()
            try:
                await asyncio.wait_for(event.wait(), timeout=1.5)
            except asyncio.TimeoutError:
                continue

    return StreamingResponse(event_stream(), media_type="text/event-stream")


class SuppressEmailRequest(BaseModel):
    """Payload to add an email address to the bounce suppression list."""

    email: str = Field(..., min_length=3, max_length=254)
    reason: str = "Manual suppression / hard bounce"


@app.get("/api/mail/suppressed")
async def get_suppressed_emails() -> list[dict[str, str]]:
    """Return permanently suppressed / bounced email addresses."""
    return list(load_suppressed_emails().values())


@app.post("/api/mail/suppressed")
async def suppress_email(payload: SuppressEmailRequest) -> dict[str, str]:
    """Add an email address to the permanent suppression list."""
    return add_suppressed_email(payload.email, payload.reason)


@app.delete("/api/mail/suppressed")
async def unsuppress_email(email: str = Query(..., min_length=3)) -> dict[str, bool]:
    """Remove an email address from the suppression list."""
    return {"removed": remove_suppressed_email(email)}


# ---------------------------------------------------------------------------
# Search History & Google Sheets Sync APIs
# ---------------------------------------------------------------------------


class SheetSyncRequest(BaseModel):
    """Payload to push a saved history job to the configured Google Sheet webhook."""

    job_id: str
    webhook_url: str | None = None


@app.get("/api/history")
async def get_search_history() -> dict[str, object]:
    """Return persisted search history summaries and Google Sheet link info."""
    settings = load_settings()
    return {
        "sheet_id": settings.google_sheet_id,
        "sheet_url": build_sheet_url(settings.google_sheet_id),
        "webhook_configured": bool(settings.google_sheets_webhook_url),
        "apps_script": APPS_SCRIPT_TEMPLATE,
        "items": list_history_summaries(),
    }


@app.get("/api/history/export")
async def export_history() -> FileResponse:
    """Download the persistent search history CSV file."""
    if not HISTORY_CSV_PATH.exists():
        raise HTTPException(status_code=404, detail="No search history saved yet.")
    return FileResponse(
        HISTORY_CSV_PATH,
        media_type="text/csv; charset=utf-8",
        filename="hr_search_history.csv",
    )


@app.get("/api/history/{job_id}")
async def load_history_entry(job_id: str) -> PipelineJobState:
    """Load full saved results for a past search."""
    job = get_history_job(job_id) or JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History entry not found")
    return job


@app.delete("/api/history/{job_id}")
async def remove_history_entry(job_id: str) -> dict[str, bool]:
    """Delete a saved search history entry."""
    return {"deleted": delete_history_entry(job_id)}


@app.get("/api/sheets/read")
async def read_linked_google_sheet() -> dict[str, object]:
    """Read current rows from the linked Google Sheet via its CSV export endpoint."""
    settings = load_settings()
    return await read_public_sheet_rows(settings.google_sheet_id)


@app.post("/api/sheets/sync")
async def sync_history_job_to_sheet(payload: SheetSyncRequest) -> dict[str, object]:
    """Sync a saved search history job to the Google Sheet via Apps Script webhook."""
    settings = load_settings()
    webhook_url = (payload.webhook_url or settings.google_sheets_webhook_url).strip()
    if not webhook_url:
        raise HTTPException(
            status_code=400,
            detail="No Google Sheets Apps Script Web App URL configured. Paste it in the History tab setup panel or set GOOGLE_SHEETS_WEBHOOK_URL in .env.",
        )
    job = get_history_job(payload.job_id) or JOB_STORE.get(payload.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History entry not found")
    ok, message = await push_job_to_sheets_webhook(job, webhook_url)
    update_history_sync_status(payload.job_id, sheet_synced=ok, sheet_sync_note=message)
    if not ok:
        raise HTTPException(status_code=502, detail=message)
    return {"ok": True, "message": message}
