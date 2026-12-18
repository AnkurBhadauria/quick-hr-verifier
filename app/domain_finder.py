"""Discover a company's official email domain suffix and any public email patterns."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import unquote, urlparse
import dns.resolver

from app.models import DomainDiscoveryResult, SearchResult
from app.search_client import (
    SearchAuthError,
    SearchClientError,
    SearchNetworkError,
    SearchProvider,
    SearchQuotaError,
)

EMAIL_REGEX = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

NON_COMPANY_DOMAINS = {
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "tiktok.com",
    "wikipedia.org",
    "wikidata.org",
    "bloomberg.com",
    "crunchbase.com",
    "zoominfo.com",
    "rocketreach.co",
    "signalhire.com",
    "lusha.com",
    "apollo.io",
    "leadiq.com",
    "contactout.com",
    "hunter.io",
    "skrapp.io",
    "clearbit.com",
    "github.com",
    "medium.com",
    "reddit.com",
    "yelp.com",
    "ambitionbox.com",
    "naukri.com",
    "lever.co",
    "greenhouse.io",
    "workday.com",
    "myworkdayjobs.com",
    "ashbyhq.com",
    "icims.com",
    "smartrecruiters.com",
    "bamboohr.com",
    "wellfound.com",
    "angel.co",
    "forbes.com",
    "reuters.com",
    "techcrunch.com",
    "businessinsider.com",
    "yahoo.com",
    "bing.com",
    "google.com",
    "apple.com",
    "play.google.com",
    "apps.apple.com",
    "pitchbook.com",
    "dnb.com",
    "g2.com",
    "trustpilot.com",
    "comparably.com",
    "ziprecruiter.com",
    "monster.com",
}

FREE_WEBMAIL_OR_PLACEHOLDER_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "protonmail.com",
    "proton.me",
    "aol.com",
    "zoho.com",
    "mail.com",
    "example.com",
    "domain.com",
    "email.com",
    "company.com",
    "test.com",
}

COMMON_SUBDOMAIN_PREFIXES = {"www", "careers", "jobs", "about", "blog", "support", "help", "docs", "mail"}

PATTERN_HINT_CHECKS: list[tuple[str, re.Pattern[str]]] = [
    (
        "first.last",
        re.compile(
            r"(\[first\]\.\[last\]|\{first\}\.\{last\}|\bfirst\.last\b|jane\.doe|john\.doe|john\.smith)",
            re.I,
        ),
    ),
    (
        "firstlast",
        re.compile(
            r"(\[first\]\[last\]|\{first\}\{last\}|\bfirstlast\b|janedoe|johndoe|johnsmith)",
            re.I,
        ),
    ),
    (
        "flast",
        re.compile(
            r"(\[first_initial\]\[last\]|\[f\]\[last\]|\{f\}\{last\}|\bflast\b|jdoe|jsmith)",
            re.I,
        ),
    ),
    (
        "f.last",
        re.compile(
            r"(\[first_initial\]\.\[last\]|\[f\]\.\[last\]|\{f\}\.\{last\}|\bf\.last\b|j\.doe|j\.smith)",
            re.I,
        ),
    ),
    (
        "first",
        re.compile(r"(\[first\]@|\{first\}@|\bfirst@|\bjane@|\bjohn@)", re.I),
    ),
    (
        "first.l",
        re.compile(r"(\[first\]\.\[last_initial\]|\[first\]\.\[l\]|\bfirst\.l\b)", re.I),
    ),
    (
        "first_last",
        re.compile(r"(\[first\]_\[last\]|\{first\}_\{last\}|\bfirst_last\b|jane_doe|john_doe)", re.I),
    ),
    (
        "last.first",
        re.compile(r"(\[last\]\.\[first\]|\{last\}\.\{first\}|\blast\.first\b|doe\.jane|doe\.john)", re.I),
    ),
]


def normalize_domain(raw: str) -> str:
    """Normalize a domain or URL to a bare lowercase host suitable for email suffixes."""
    cleaned = raw.strip().lower()
    if "://" in cleaned:
        cleaned = urlparse(cleaned).netloc
    cleaned = cleaned.split("/")[0].split(":")[0].lstrip("@")
    parts = cleaned.split(".")
    while len(parts) > 2 and parts[0] in COMMON_SUBDOMAIN_PREFIXES:
        parts = parts[1:]
    return ".".join(parts)


def is_ignored_domain(domain: str) -> bool:
    """Return True if domain belongs to a third-party directory, job board, or free webmail."""
    d = domain.lower()
    if d in NON_COMPANY_DOMAINS or d in FREE_WEBMAIL_OR_PLACEHOLDER_DOMAINS:
        return True
    return any(d.endswith(f".{blocked}") for blocked in NON_COMPANY_DOMAINS)


def has_mx_record(domain: str) -> bool:
    """Check whether a domain has valid DNS MX records."""
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=4.0)
        return len(answers) > 0
    except Exception:
        return False


def _company_tokens(company_name: str) -> list[str]:
    stop_words = {"inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co", "pvt", "private", "technologies", "tech", "group", "solutions"}
    tokens = [t for t in re.findall(r"[a-z0-9]+", company_name.lower()) if t not in stop_words]
    return tokens or re.findall(r"[a-z0-9]+", company_name.lower())


def _score_domain(domain: str, company_name: str, url_hits: int, email_hits: int, mx_ok: bool) -> float:
    tokens = _company_tokens(company_name)
    joined = "".join(tokens)
    acronym = "".join(t[0] for t in tokens if t)
    root = domain.split(".")[0]

    score = url_hits * 2.5 + email_hits * 4.5
    if mx_ok:
        score += 5.0
    if root == joined:
        score += 12.0
    elif any(t in root for t in tokens if len(t) >= 3):
        score += 7.0
    elif acronym and len(acronym) >= 2 and root == acronym:
        score += 6.0

    if domain.endswith(".com"):
        score += 1.5
    elif domain.endswith((".io", ".co", ".ai", ".org", ".net", ".in", ".co.uk")):
        score += 1.0
    return score


def _infer_patterns_from_text(text: str, domain: str) -> list[str]:
    counts: Counter[str] = Counter()
    for pattern_name, regex in PATTERN_HINT_CHECKS:
        matches = regex.findall(text)
        if matches:
            counts[pattern_name] += len(matches)

    role_prefixes = {
        "hr", "careers", "jobs", "recruiting", "recruitment", "talent",
        "people", "info", "contact", "hello", "support", "press", "sales",
        "admin", "noreply", "no-reply", "privacy", "legal", "security",
    }
    for email in EMAIL_REGEX.findall(text):
        local, _, dom = email.lower().partition("@")
        if dom != domain or local in role_prefixes:
            continue
        if "." in local:
            parts = local.split(".")
            if len(parts) == 2 and len(parts[0]) == 1 and len(parts[1]) > 1:
                counts["f.last"] += 2
            elif len(parts) == 2 and len(parts[0]) > 1 and len(parts[1]) == 1:
                counts["first.l"] += 2
            elif len(parts) == 2 and len(parts[0]) > 1 and len(parts[1]) > 1:
                counts["first.last"] += 2
        elif "_" in local:
            counts["first_last"] += 2
        elif "-" in local:
            counts["first-last"] += 2
    return [pattern for pattern, _ in counts.most_common()]


LINKEDIN_COMPANY_PATH_REGEX = re.compile(
    r"linkedin\.com/(?:company|showcase|school)/([^/?#]+)",
    re.IGNORECASE,
)


def extract_linkedin_company_slug(raw_url: str | None) -> str | None:
    """Extract the company slug from a LinkedIn company URL or plain slug."""
    if not raw_url:
        return None
    cleaned = unquote(raw_url.strip())
    if not cleaned:
        return None

    match = LINKEDIN_COMPANY_PATH_REGEX.search(cleaned)
    if match:
        slug = match.group(1).strip(" /._").lower()
        return slug or None

    if "linkedin.com" in cleaned.lower():
        parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
        parts = [p for p in parsed.path.split("/") if p]
        for marker in ("company", "showcase", "school"):
            if marker in parts:
                idx = parts.index(marker)
                if idx + 1 < len(parts):
                    slug = parts[idx + 1].strip(" /._").lower()
                    if slug:
                        return slug
        return None

    if "/" not in cleaned and "." not in cleaned and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", cleaned):
        return cleaned.lower()

    return None


async def discover_company_domain(
    search_client: SearchProvider,
    company_name: str,
    *,
    domain_override: str | None = None,
    company_linkedin_url: str | None = None,
) -> DomainDiscoveryResult:
    """Discover the company's official domain suffix and any public email format clues."""
    if domain_override and domain_override.strip():
        clean_override = normalize_domain(domain_override)
        format_query = f"{company_name} email format"
        format_texts: list[str] = []
        observed_override_emails: list[str] = []
        executed_override: list[str] = []
        try:
            executed_override.append(format_query)
            format_results = await search_client.search(format_query, num=5, page=1)
            for item in format_results:
                text = f"{item.title} {item.snippet}"
                format_texts.append(text)
                for match in EMAIL_REGEX.findall(text):
                    email_lower = match.lower()
                    if normalize_domain(email_lower.split("@", 1)[1]) == clean_override:
                        if email_lower not in observed_override_emails:
                            observed_override_emails.append(email_lower)
        except (SearchAuthError, SearchQuotaError, SearchNetworkError):
            raise
        except SearchClientError:
            pass

        return DomainDiscoveryResult(
            primary_domain=clean_override,
            candidate_domains=[clean_override],
            observed_emails=observed_override_emails[:20],
            inferred_patterns=_infer_patterns_from_text("\n".join(format_texts), clean_override),
            queries_executed=executed_override,
        )

    queries = [
        f'"{company_name}" official website',
        f'"{company_name}" careers OR jobs',
        f"{company_name} email format",
        f"{company_name} hr email",
    ]
    linkedin_slug = extract_linkedin_company_slug(company_linkedin_url)
    if linkedin_slug:
        slug_phrase = linkedin_slug.replace("-", " ").replace("_", " ").strip()
        queries.insert(1, f"site:linkedin.com/company/{linkedin_slug}")
        if slug_phrase and slug_phrase.lower() != company_name.lower():
            queries.insert(2, f'"{slug_phrase}" official website')

    all_results: list[SearchResult] = []
    executed_queries: list[str] = []
    for query in queries:
        try:
            executed_queries.append(query)
            results = await search_client.search(query, num=10, page=1)
            all_results.extend(results)
        except (SearchAuthError, SearchQuotaError, SearchNetworkError):
            raise
        except SearchClientError:
            continue

    url_counts: Counter[str] = Counter()
    email_counts: Counter[str] = Counter()
    observed_emails: list[str] = []
    combined_texts: list[str] = []

    for item in all_results:
        combined_text = f"{item.title} {item.snippet}"
        combined_texts.append(combined_text)

        domain = normalize_domain(item.link)
        if domain and "." in domain and not is_ignored_domain(domain):
            url_counts[domain] += 1

        for match in EMAIL_REGEX.findall(combined_text):
            email_lower = match.lower()
            email_domain = normalize_domain(email_lower.split("@", 1)[1])
            if email_domain and not is_ignored_domain(email_domain):
                email_counts[email_domain] += 1
                if email_lower not in observed_emails:
                    observed_emails.append(email_lower)

    candidates = set(url_counts.keys()) | set(email_counts.keys())
    scored: list[tuple[float, str]] = []
    for cand in candidates:
        mx_ok = has_mx_record(cand)
        score = _score_domain(
            cand,
            company_name,
            url_hits=url_counts[cand],
            email_hits=email_counts[cand],
            mx_ok=mx_ok,
        )
        scored.append((score, cand))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    ordered_domains = [dom for _, dom in scored[:8]]
    primary = ordered_domains[0] if ordered_domains else None

    inferred_patterns: list[str] = []
    if primary:
        full_blob = "\n".join(combined_texts)
        inferred_patterns = _infer_patterns_from_text(full_blob, primary)

    return DomainDiscoveryResult(
        primary_domain=primary,
        candidate_domains=ordered_domains,
        observed_emails=observed_emails[:20],
        inferred_patterns=inferred_patterns,
        queries_executed=executed_queries,
    )
