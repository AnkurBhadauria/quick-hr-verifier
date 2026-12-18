"""Generate ordered corporate email permutations from an HR contact's name and domain."""

from __future__ import annotations

import re
import unicodedata

from app.models import EmailCandidate, HRContact

DEFAULT_PATTERN_ORDER: list[str] = [
    "first.last",
    "firstlast",
    "flast",
    "f.last",
    "first",
    "first.l",
    "first_last",
    "first-last",
    "firstl",
    "first_l",
    "last.first",
    "lastf",
    "last",
    "f_last",
    "first.m.last",
    "fmlast",
]


def normalize_name_token(value: str) -> str:
    """Transliterate Unicode accents to ASCII and strip non-alphanumeric characters."""
    nfkd = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", ascii_only.lower())


def _build_local_part(pattern: str, f: str, m: str, l: str) -> str | None:
    if not f or not l:
        return None
    fi = f[0]
    li = l[0]
    mi = m[0] if m else ""

    mapping: dict[str, str | None] = {
        "first.last": f"{f}.{l}",
        "firstlast": f"{f}{l}",
        "flast": f"{fi}{l}",
        "f.last": f"{fi}.{l}",
        "first": f"{f}",
        "first.l": f"{f}.{li}",
        "first_last": f"{f}_{l}",
        "first-last": f"{f}-{l}",
        "firstl": f"{f}{li}",
        "first_l": f"{f}_{li}",
        "last.first": f"{l}.{f}",
        "lastf": f"{l}{fi}",
        "last": f"{l}",
        "f_last": f"{fi}_{l}",
        "first.m.last": f"{f}.{mi}.{l}" if mi else None,
        "fmlast": f"{fi}{mi}{l}" if mi else None,
    }
    return mapping.get(pattern)


def generate_email_candidates(
    contact: HRContact,
    domain: str,
    *,
    preferred_patterns: list[str] | None = None,
) -> list[EmailCandidate]:
    """Generate deduplicated email candidates ordered by preferred and common patterns."""
    clean_domain = domain.strip().lower().lstrip("@")
    f = normalize_name_token(contact.first_name)
    l = normalize_name_token(contact.last_name)
    m = normalize_name_token(contact.middle_name)

    ordered_patterns: list[str] = []
    for pat in (preferred_patterns or []) + DEFAULT_PATTERN_ORDER:
        if pat in DEFAULT_PATTERN_ORDER and pat not in ordered_patterns:
            ordered_patterns.append(pat)

    candidates: list[EmailCandidate] = []
    seen_emails: set[str] = set()

    if contact.directly_found_email:
        direct = contact.directly_found_email.strip().lower()
        if direct.endswith(f"@{clean_domain}") and direct not in seen_emails:
            seen_emails.add(direct)
            candidates.append(EmailCandidate(email=direct, pattern="observed"))

    for pattern in ordered_patterns:
        local = _build_local_part(pattern, f, m, l)
        if not local:
            continue
        email = f"{local}@{clean_domain}"
        if email not in seen_emails:
            seen_emails.add(email)
            candidates.append(EmailCandidate(email=email, pattern=pattern))

    return candidates
