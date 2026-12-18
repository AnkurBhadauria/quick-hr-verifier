"""Google Sheets reader and webhook-based search history sync."""

from __future__ import annotations

import csv
import io
from typing import Any
import httpx

from app.models import PipelineJobState

APPS_SCRIPT_TEMPLATE = """function doPost(e) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var payload = JSON.parse(e.postData.contents);

  var hist = ss.getSheetByName("Search History") || ss.insertSheet("Search History");
  if (hist.getLastRow() === 0) {
    hist.appendRow(["Timestamp", "Job ID", "Company", "Domain", "Pattern", "HR Found", "Low Risk", "Confirmed", "Catch-All", "MX Provider", "Top Emails"]);
  }
  var s = payload.summary;
  hist.appendRow([s.timestamp, s.job_id, s.company_name, s.domain, s.pattern, s.hr_contacts_found, s.low_risk_count, s.verified_count, s.is_catch_all, s.mx_provider, s.top_emails]);

  var contactsSheet = ss.getSheetByName("HR Contacts") || ss.insertSheet("HR Contacts");
  if (contactsSheet.getLastRow() === 0) {
    contactsSheet.appendRow(["Timestamp", "Company", "Name", "Title", "Email", "Pattern", "Status", "Bounce Risk", "Confidence", "Source URL", "LinkedIn URL"]);
  }
  (payload.contacts || []).forEach(function(c) {
    contactsSheet.appendRow([s.timestamp, s.company_name, c.name, c.title, c.email, c.pattern, c.status, c.bounce_risk, c.confidence, c.source_url, c.linkedin_url]);
  });

  return ContentService.createTextOutput(JSON.stringify({ok: true})).setMimeType(ContentService.MimeType.JSON);
}"""


def build_sheet_url(sheet_id: str) -> str:
    """Return the browser URL for a Google Sheet ID."""
    clean = sheet_id.strip()
    return f"https://docs.google.com/spreadsheets/d/{clean}/edit" if clean else ""


def build_sheet_payload(job: PipelineJobState) -> dict[str, Any]:
    """Serialize a completed PipelineJobState into summary + per-contact rows for Google Sheets."""
    dd = job.domain_discovery
    dv = job.domain_verification
    low_risk = sum(1 for r in job.results if r.bounce_risk == "low")
    top_emails = ", ".join(r.best_email for r in job.results if r.best_email)[:300]
    summary = {
        "timestamp": job.finished_at or job.created_at,
        "job_id": job.job_id,
        "company_name": job.company_name,
        "domain": dd.primary_domain if dd and dd.primary_domain else "",
        "pattern": job.detected_company_pattern or (dd.inferred_patterns[0] if dd and dd.inferred_patterns else ""),
        "hr_contacts_found": job.hr_contacts_found,
        "low_risk_count": low_risk,
        "verified_count": job.verified_count,
        "is_catch_all": "" if not dv or dv.is_catch_all is None else str(dv.is_catch_all),
        "mx_provider": dv.provider_hint or (dv.mx_hosts[0] if dv and dv.mx_hosts else "") if dv else "",
        "top_emails": top_emails,
    }
    contacts = [
        {
            "name": r.contact.full_name,
            "title": r.contact.title,
            "email": r.best_email or "",
            "pattern": r.best_pattern or "",
            "status": r.status,
            "bounce_risk": r.bounce_risk,
            "confidence": r.confidence,
            "source_url": r.contact.source_url,
            "linkedin_url": r.contact.linkedin_url,
        }
        for r in job.results
    ]
    return {"summary": summary, "contacts": contacts}


async def push_job_to_sheets_webhook(
    job: PipelineJobState,
    webhook_url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bool, str]:
    """POST job summary and contacts to a Google Apps Script Web App URL."""
    url = webhook_url.strip()
    if not url:
        return False, "No GOOGLE_SHEETS_WEBHOOK_URL configured."
    payload = build_sheet_payload(job)
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, transport=transport) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                return False, f"Webhook returned HTTP {resp.status_code}: {resp.text[:200]}"
        return True, "Synced search history & HR contacts to Google Sheet."
    except Exception as exc:
        return False, f"Google Sheet sync failed: {exc}"


async def read_public_sheet_rows(
    sheet_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Read rows from a link-accessible Google Sheet via its CSV export URL."""
    clean = sheet_id.strip()
    if not clean:
        return {"ok": False, "rows": [], "headers": [], "error": "No GOOGLE_SHEET_ID configured."}
    export_url = f"https://docs.google.com/spreadsheets/d/{clean}/export?format=csv"
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, transport=transport) as client:
            resp = await client.get(export_url)
            if resp.status_code >= 400:
                return {
                    "ok": False,
                    "rows": [],
                    "headers": [],
                    "error": f"Sheet export returned HTTP {resp.status_code}",
                }
        text = resp.text.strip()
        if not text:
            return {"ok": True, "rows": [], "headers": [], "sheet_url": build_sheet_url(clean)}
        reader = list(csv.reader(io.StringIO(text)))
        headers = reader[0] if reader else []
        rows = reader[1:] if len(reader) > 1 else []
        return {
            "ok": True,
            "headers": headers,
            "rows": rows[:100],
            "total_rows": len(rows),
            "sheet_url": build_sheet_url(clean),
        }
    except Exception as exc:
        return {"ok": False, "rows": [], "headers": [], "error": str(exc)}
