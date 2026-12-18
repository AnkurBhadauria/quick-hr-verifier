"""Local store for the merged 1,508-company and 172+ executive directories."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.domain_finder import normalize_domain

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
COMPANIES_CSV_PATH = DATA_DIR / "companies_directory.csv"
EXECUTIVES_CSV_PATH = DATA_DIR / "executives_directory.csv"
SUPPRESSED_CSV_PATH = DATA_DIR / "suppressed_emails.csv"


@dataclass(frozen=True)
class DirectoryCompanyHint:
    """Known domain and verified email pattern from the merged company directory."""

    company_name: str
    primary_domain: str
    patterns: list[str]
    known_hr_contact: str
    career_url: str
    mx_host: str
    mail_provider: str


def _parse_syntax_pattern(raw_pattern: str) -> str | None:
    """Map directory pattern formula like '{first}.{last}@zomato.com' to generator pattern ID."""
    local = raw_pattern.strip().lower().split("@", 1)[0]
    mapping = {
        "{first}.{last}": "first.last",
        "{first}{last}": "firstlast",
        "{f}{last}": "flast",
        "{f}.{last}": "f.last",
        "{first}": "first",
        "{first}.{l}": "first.l",
        "{first}_{last}": "first_last",
        "{first}-{last}": "first-last",
        "{first}{l}": "firstl",
        "{first}_{l}": "first_l",
        "{last}.{first}": "last.first",
        "{last}{f}": "lastf",
        "{last}": "last",
        "{f}_{last}": "f_last",
        "{alias}": "flast",
    }
    return mapping.get(local)


def _normalize_company_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.strip().lower())


def load_companies(csv_path: Path = COMPANIES_CSV_PATH) -> list[dict[str, str]]:
    """Read all companies from the CSV directory."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_executives(csv_path: Path = EXECUTIVES_CSV_PATH) -> list[dict[str, str]]:
    """Read all named executives/HRs from the CSV directory."""
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def lookup_company_hint(
    company_name: str,
    *,
    csv_path: Path = COMPANIES_CSV_PATH,
) -> DirectoryCompanyHint | None:
    """Look up known domain and verified email pattern for a company."""
    target_lower = company_name.strip().lower()
    target_norm = _normalize_company_key(company_name)
    if not target_norm:
        return None

    rows = load_companies(csv_path)
    exact_row: dict[str, str] | None = None
    partial_row: dict[str, str] | None = None

    for row in rows:
        row_name = (row.get("Company Name") or "").strip()
        row_norm = _normalize_company_key(row_name)
        if row_name.lower() == target_lower or row_norm == target_norm:
            exact_row = row
            break
        if len(target_norm) >= 4 and (target_norm in row_norm or row_norm in target_norm):
            if partial_row is None:
                partial_row = row

    matched = exact_row or partial_row
    if matched is None:
        return None

    domain = normalize_domain(matched.get("Primary Domain") or "")
    if not domain:
        return None

    patterns: list[str] = []
    for col in ("Verified Corporate Email Syntax Format", "Alternative Syntax Pattern"):
        parsed = _parse_syntax_pattern(matched.get(col) or "")
        if parsed and parsed not in patterns:
            patterns.append(parsed)

    return DirectoryCompanyHint(
        company_name=(matched.get("Company Name") or company_name).strip(),
        primary_domain=domain,
        patterns=patterns,
        known_hr_contact=(matched.get("Verified Executive / HR Contact (Direct Deliverable)") or "").strip(),
        career_url=(matched.get("Official Career Portal URL") or "").strip(),
        mx_host=(matched.get("Active Domain MX Host") or "").strip(),
        mail_provider=(matched.get("Hosting / Mail Gateway Provider") or "").strip(),
    )


def query_companies(
    *,
    search: str = "",
    sector: str = "ALL",
    page: int = 1,
    page_size: int = 50,
    csv_path: Path = COMPANIES_CSV_PATH,
) -> dict[str, Any]:
    """Search, filter by sector, and paginate the merged company directory."""
    rows = load_companies(csv_path)
    sectors = sorted({(r.get("Category / Sector") or "").strip() for r in rows if r.get("Category / Sector")})

    q = search.strip().lower()
    filtered = []
    for row in rows:
        if sector and sector != "ALL" and (row.get("Category / Sector") or "").strip() != sector:
            continue
        if q:
            hay = " ".join(
                [
                    row.get("Company Name", ""),
                    row.get("Primary Domain", ""),
                    row.get("Category / Sector", ""),
                    row.get("Hosting / Mail Gateway Provider", ""),
                    row.get("Verified Executive / HR Contact (Direct Deliverable)", ""),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(row)

    total = len(filtered)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(page, 1), total_pages)
    start = (safe_page - 1) * page_size
    return {
        "total": total,
        "total_all": len(rows),
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "sectors": sectors,
        "items": filtered[start : start + page_size],
    }


def query_executives(
    *,
    search: str = "",
    page: int = 1,
    page_size: int = 50,
    csv_path: Path = EXECUTIVES_CSV_PATH,
) -> dict[str, Any]:
    """Search and paginate the verified executives & HR decision-makers directory."""
    rows = load_executives(csv_path)
    q = search.strip().lower()
    filtered = []
    for row in rows:
        if q:
            hay = " ".join(
                [
                    row.get("Company Name", ""),
                    row.get("Executive Name", ""),
                    row.get("Target Role Category", ""),
                    row.get("Official Designation", ""),
                    row.get("Verified Work Email", ""),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(row)

    total = len(filtered)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(page, 1), total_pages)
    start = (safe_page - 1) * page_size
    return {
        "total": total,
        "total_all": len(rows),
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "items": filtered[start : start + page_size],
    }


def save_leads_to_executives_directory(
    company_name: str,
    domain: str,
    leads: list[dict[str, str]],
    *,
    csv_path: Path = EXECUTIVES_CSV_PATH,
) -> dict[str, int]:
    """Append newly discovered HR contacts to the merged executives CSV directory."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "ID",
        "Company Name",
        "Executive Name",
        "Target Role Category",
        "Official Designation",
        "Verified Work Email",
        "Alternative Email",
        "Primary Domain",
        "LinkedIn Profile Search",
        "Deliverability Status",
        "Verifalia Direct Test Link",
    ]
    existing = load_executives(csv_path)
    seen_emails = {(r.get("Verified Work Email") or "").strip().lower() for r in existing if r.get("Verified Work Email")}
    next_id = max((int(r["ID"]) for r in existing if str(r.get("ID", "")).isdigit()), default=0) + 1

    added = 0
    skipped = 0
    for lead in leads:
        email = (lead.get("email") or "").strip().lower()
        name = (lead.get("name") or "").strip()
        if not email or not name or email in seen_emails:
            skipped += 1
            continue
        seen_emails.add(email)
        title = (lead.get("title") or "HR / Talent Acquisition").strip()
        status = (lead.get("status") or "probable").strip().upper()
        alt = (lead.get("alt_email") or "").strip().lower()
        linkedin_url = (lead.get("source_url") or "").strip() or (
            f"https://www.linkedin.com/search/results/all/?keywords={name.replace(' ', '%20')}%20{company_name.replace(' ', '%20')}"
        )
        existing.append(
            {
                "ID": str(next_id),
                "Company Name": company_name.strip(),
                "Executive Name": name,
                "Target Role Category": "HR / Talent Acquisition",
                "Official Designation": title,
                "Verified Work Email": email,
                "Alternative Email": alt,
                "Primary Domain": domain.strip().lower(),
                "LinkedIn Profile Search": linkedin_url,
                "Deliverability Status": status,
                "Verifalia Direct Test Link": f"https://verifalia.com/validate-email?email={email}",
            }
        )
        next_id += 1
        added += 1

    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in existing:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    return {"added": added, "skipped": skipped, "total": len(existing)}


def load_suppressed_emails(
    csv_path: Path = SUPPRESSED_CSV_PATH,
) -> dict[str, dict[str, str]]:
    """Load permanently suppressed / hard-bounced email addresses keyed lowercase."""
    if not csv_path.exists():
        return {}
    suppressed: dict[str, dict[str, str]] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            email = (row.get("email") or "").strip().lower()
            if email:
                suppressed[email] = {
                    "email": email,
                    "reason": (row.get("reason") or "Hard bounce / suppressed").strip(),
                    "timestamp": (row.get("timestamp") or "").strip(),
                }
    return suppressed


def add_suppressed_email(
    email: str,
    reason: str = "Hard bounce / invalid mailbox",
    *,
    csv_path: Path = SUPPRESSED_CSV_PATH,
) -> dict[str, str]:
    """Persist a bounced or risky email address so future campaigns never resend to it."""
    clean = email.strip().lower()
    if not clean:
        return {"email": "", "reason": reason, "timestamp": ""}
    records = load_suppressed_emails(csv_path)
    ts = datetime.now(timezone.utc).isoformat()
    records[clean] = {"email": clean, "reason": reason.strip(), "timestamp": ts}
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["email", "reason", "timestamp"])
        writer.writeheader()
        for entry in sorted(records.values(), key=lambda x: x["email"]):
            writer.writerow(entry)
    return records[clean]


def remove_suppressed_email(
    email: str,
    *,
    csv_path: Path = SUPPRESSED_CSV_PATH,
) -> bool:
    """Remove an email from the suppression list."""
    clean = email.strip().lower()
    records = load_suppressed_emails(csv_path)
    if clean not in records:
        return False
    del records[clean]
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["email", "reason", "timestamp"])
        writer.writeheader()
        for entry in sorted(records.values(), key=lambda x: x["email"]):
            writer.writerow(entry)
    return True
