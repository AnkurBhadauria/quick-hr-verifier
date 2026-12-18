"""Persistent local search history store backed by JSON and CSV."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from app.models import PipelineJobState

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
HISTORY_JSON_PATH = DATA_DIR / "search_history.json"
HISTORY_CSV_PATH = DATA_DIR / "search_history.csv"


def _load_raw_history(json_path: Path = HISTORY_JSON_PATH) -> list[dict[str, Any]]:
    if not json_path.exists():
        return []
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_history_files(
    records: list[dict[str, Any]],
    *,
    json_path: Path = HISTORY_JSON_PATH,
    csv_path: Path = HISTORY_CSV_PATH,
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(records, indent=2), encoding="utf-8")

    fieldnames = [
        "job_id",
        "timestamp",
        "company_name",
        "domain",
        "pattern",
        "hr_contacts_found",
        "low_risk_count",
        "verified_count",
        "is_catch_all",
        "mx_provider",
        "top_emails",
        "sheet_synced",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec.get(k, "") for k in fieldnames})


def summarize_job(
    job: PipelineJobState,
    *,
    sheet_synced: bool = False,
    sheet_sync_note: str = "",
) -> dict[str, Any]:
    """Build a compact history summary + full job snapshot for persistence."""
    dd = job.domain_discovery
    dv = job.domain_verification
    low_risk_count = sum(1 for r in job.results if r.bounce_risk == "low")
    top_emails = ", ".join(r.best_email for r in job.results if r.best_email)[:300]
    return {
        "job_id": job.job_id,
        "timestamp": job.finished_at or job.created_at,
        "company_name": job.company_name,
        "domain": dd.primary_domain if dd and dd.primary_domain else "",
        "pattern": job.detected_company_pattern or (dd.inferred_patterns[0] if dd and dd.inferred_patterns else ""),
        "hr_contacts_found": job.hr_contacts_found,
        "low_risk_count": low_risk_count,
        "verified_count": job.verified_count,
        "is_catch_all": "" if not dv or dv.is_catch_all is None else str(dv.is_catch_all),
        "mx_provider": dv.provider_hint or (dv.mx_hosts[0] if dv and dv.mx_hosts else "") if dv else "",
        "top_emails": top_emails,
        "sheet_synced": sheet_synced,
        "sheet_sync_note": sheet_sync_note,
        "job_state": job.model_dump(mode="json"),
    }


def save_job_to_history(
    job: PipelineJobState,
    *,
    sheet_synced: bool = False,
    sheet_sync_note: str = "",
    json_path: Path = HISTORY_JSON_PATH,
    csv_path: Path = HISTORY_CSV_PATH,
) -> dict[str, Any]:
    """Insert or update a job record in persistent search history (newest first)."""
    records = _load_raw_history(json_path)
    entry = summarize_job(job, sheet_synced=sheet_synced, sheet_sync_note=sheet_sync_note)
    records = [r for r in records if r.get("job_id") != job.job_id]
    records.insert(0, entry)
    records = records[:100]
    _write_history_files(records, json_path=json_path, csv_path=csv_path)
    return entry


def update_history_sync_status(
    job_id: str,
    *,
    sheet_synced: bool,
    sheet_sync_note: str = "",
    json_path: Path = HISTORY_JSON_PATH,
    csv_path: Path = HISTORY_CSV_PATH,
) -> None:
    """Update Google Sheets sync status for a saved history entry."""
    records = _load_raw_history(json_path)
    changed = False
    for rec in records:
        if rec.get("job_id") == job_id:
            rec["sheet_synced"] = sheet_synced
            rec["sheet_sync_note"] = sheet_sync_note
            changed = True
            break
    if changed:
        _write_history_files(records, json_path=json_path, csv_path=csv_path)


def list_history_summaries(*, json_path: Path = HISTORY_JSON_PATH) -> list[dict[str, Any]]:
    """Return history summary rows without embedding the heavy full results payload."""
    records = _load_raw_history(json_path)
    return [
        {k: v for k, v in rec.items() if k != "job_state"}
        for rec in records
    ]


def get_history_job(
    job_id: str,
    *,
    json_path: Path = HISTORY_JSON_PATH,
) -> PipelineJobState | None:
    """Load a full PipelineJobState snapshot from search history."""
    for rec in _load_raw_history(json_path):
        if rec.get("job_id") == job_id and rec.get("job_state"):
            return PipelineJobState.model_validate(rec["job_state"])
    return None


def delete_history_entry(
    job_id: str,
    *,
    json_path: Path = HISTORY_JSON_PATH,
    csv_path: Path = HISTORY_CSV_PATH,
) -> bool:
    """Remove a single entry from local search history."""
    records = _load_raw_history(json_path)
    filtered = [r for r in records if r.get("job_id") != job_id]
    if len(filtered) == len(records):
        return False
    _write_history_files(filtered, json_path=json_path, csv_path=csv_path)
    return True
