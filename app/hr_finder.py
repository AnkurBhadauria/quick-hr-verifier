"""Discover at least N HR / Recruiting contacts for a company via multiple Google queries."""

from __future__ import annotations

import re
import unicodedata
from typing import Callable
from urllib.parse import quote_plus, unquote

from app.domain_finder import (
    EMAIL_REGEX,
    FREE_WEBMAIL_OR_PLACEHOLDER_DOMAINS,
    extract_linkedin_company_slug,
    is_ignored_domain,
    normalize_domain,
)
from app.models import HRContact, SearchResult
from app.search_client import (
    SearchAuthError,
    SearchClientError,
    SearchNetworkError,
    SearchProvider,
    SearchQuotaError,
)

HR_KEYWORDS_REGEX = re.compile(
    r"\b("
    r"hr|human\s+resources|recruit(er|ing|ment)?|talent(\s+acquisition|\s+partner)?|"
    r"people(\s+operations|\s+partner|\s+ops|\s+team)?|hrbp|staffing|head\s+of\s+people|"
    r"chief\s+people|workforce|campus\s+recruiting|university\s+recruiting|"
    r"sourcer|sourcing|hiring|onboarding|compensation|benefits"
    r")\b",
    re.IGNORECASE,
)

PRONOUN_REGEX = re.compile(
    r"\(\s*(she/her|he/him|they/them|she/they|he/they|any pronouns)[^)]*\)",
    re.IGNORECASE,
)

CREDENTIAL_TOKENS = {
    "mba",
    "phr",
    "sphr",
    "gphr",
    "shrm",
    "shrm-cp",
    "shrm-scp",
    "cipd",
    "phd",
    "pmp",
    "csm",
    "lssgb",
    "assoc",
    "msc",
    "bsc",
    "ma",
    "ba",
}

HONORIFIC_PREFIXES = {"dr", "mr", "mrs", "ms", "miss", "prof"}

INVALID_NAME_WORDS = {
    "linkedin",
    "jobs",
    "job",
    "careers",
    "career",
    "hiring",
    "human",
    "resources",
    "recruiter",
    "recruiting",
    "recruitment",
    "talent",
    "acquisition",
    "people",
    "operations",
    "department",
    "team",
    "profiles",
    "directory",
    "company",
    "inc",
    "llc",
    "ltd",
    "corp",
    "corporation",
    "solutions",
    "technologies",
    "services",
    "top",
    "best",
    "contact",
    "email",
    "about",
    "official",
    "portal",
    "board",
    "glassdoor",
    "indeed",
    "zoominfo",
    "rocketreach",
    "apollo",
    "employees",
    "employee",
    "staff",
    "members",
    "alumni",
    "leaders",
    "executives",
    "management",
    "founders",
    "interns",
    "workers",
    "candidates",
    "partners",
    "reviews",
    "salaries",
}

LINKEDIN_SLUG_REGEX = re.compile(r"linkedin\.com/in/([^/?#\s,;\"'<>()]+)", re.IGNORECASE)


def normalize_linkedin_profile_url(raw_url: str | None) -> str | None:
    """Return a clean canonical LinkedIn profile URL when `raw_url` contains `/in/<slug>`."""
    if not raw_url:
        return None
    match = LINKEDIN_SLUG_REGEX.search(raw_url)
    if not match:
        return None
    slug = unquote(match.group(1)).strip(" /")
    if not slug:
        return None
    return f"https://www.linkedin.com/in/{slug}"


def extract_hr_linkedin_urls(raw_text: str | None) -> list[str]:
    """Extract unique canonical `/in/<slug>` LinkedIn profile URLs from text."""
    if not raw_text:
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for match in LINKEDIN_SLUG_REGEX.finditer(raw_text):
        canonical = normalize_linkedin_profile_url(match.group(0))
        if not canonical:
            continue
        key = canonical.lower()
        if key not in seen:
            seen.add(key)
            urls.append(canonical)
    return urls


def parse_name_from_linkedin_slug(url_or_slug: str) -> tuple[str, str, str, str] | None:
    """Infer a person's name from a LinkedIn `/in/<slug>` URL by stripping numeric/hash suffixes."""
    match = LINKEDIN_SLUG_REGEX.search(url_or_slug)
    slug = match.group(1) if match else url_or_slug
    slug = unquote(slug).strip(" /")
    if not slug:
        return None

    parts = [p for p in re.split(r"[-_.]+", slug) if p]
    suffix_stop_words = CREDENTIAL_TOKENS | {"hr", "recruiter", "talent", "linkedin", "official"}
    while len(parts) > 2 and (
        any(ch.isdigit() for ch in parts[-1]) or parts[-1].lower() in suffix_stop_words
    ):
        parts.pop()
    if len(parts) >= 2 and any(ch.isdigit() for ch in parts[-1]):
        parts.pop()

    if len(parts) < 2:
        return None

    candidate = " ".join(parts).title()
    return parse_person_name(candidate)


def build_linkedin_search_url(full_name: str, company_name: str = "") -> str:
    """Build a direct LinkedIn search URL fallback when no `/in/` URL was observed."""
    keywords = f"{full_name} {company_name}".strip()
    return f"https://www.linkedin.com/search/results/all/?keywords={quote_plus(keywords)}"


def _strip_accents_lower(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _clean_person_name_segment(raw_segment: str) -> str:
    """Strip LinkedIn suffixes, pronouns, credentials, and decorative symbols."""
    text = raw_segment.split("|")[0]
    text = PRONOUN_REGEX.sub("", text)
    text = text.replace("...", " ").strip()

    # Keep content before comma if the right side looks like credentials
    if "," in text:
        left, right = text.split(",", 1)
        right_words = {w.strip(".").lower() for w in re.split(r"[\s,/]+", right) if w.strip()}
        if right_words and right_words.issubset(CREDENTIAL_TOKENS | {"hr", "cp", "scp"}):
            text = left

    # Remove emojis / symbols while preserving letters, spaces, hyphens, apostrophes, dots
    cleaned_chars: list[str] = []
    for ch in text:
        if ch.isalpha() or ch in {" ", "-", "'", "’", "."}:
            cleaned_chars.append(ch)
        else:
            cleaned_chars.append(" ")
    cleaned = re.sub(r"\s+", " ", "".join(cleaned_chars)).strip(" .-_")
    return cleaned


def parse_person_name(raw_name: str) -> tuple[str, str, str, str] | None:
    """Validate and split a raw name into (full_name, first, middle, last) or None."""
    cleaned = _clean_person_name_segment(raw_name)
    if not cleaned:
        return None

    parts = [p.strip(".") for p in cleaned.split() if p.strip(".")]
    while parts and parts[0].lower() in HONORIFIC_PREFIXES:
        parts.pop(0)
    while parts and parts[-1].lower() in CREDENTIAL_TOKENS:
        parts.pop()

    if not (2 <= len(parts) <= 4):
        return None

    for part in parts:
        ascii_part = _strip_accents_lower(part).replace("-", "").replace("'", "").replace("’", "")
        if len(ascii_part) < 1 or not ascii_part.isalpha():
            return None
        if ascii_part in INVALID_NAME_WORDS:
            return None

    first = parts[0]
    last = parts[-1]
    middle = " ".join(parts[1:-1]) if len(parts) > 2 else ""

    if len(_strip_accents_lower(first)) < 2 or len(_strip_accents_lower(last)) < 2:
        # Reject single-letter last names like "John D." from anonymized LinkedIn results
        return None

    full_name = " ".join(parts)
    return full_name, first, middle, last


def _extract_name_and_title(item: SearchResult) -> tuple[tuple[str, str, str, str] | None, str]:
    """Extract candidate person name and HR role title from a SearchResult."""
    title_text = item.title.strip()
    # Split on common title separators: " - ", " – ", " — ", " | "
    segments = [seg.strip() for seg in re.split(r"\s+(?:-|–|—|\|)\s+", title_text) if seg.strip()]
    if not segments:
        return None, ""

    # Filter out trailing "LinkedIn" segment
    segments = [seg for seg in segments if seg.lower() not in {"linkedin", "linkedin.com"}]
    if not segments:
        return None, ""

    raw_person = re.sub(
        r"\s+(email\s*(?:&|and)\s*phone(?:\s*number)?|email\s*address|email)$",
        "",
        segments[0],
        flags=re.IGNORECASE,
    ).strip()

    parsed_name = parse_person_name(raw_person)
    if parsed_name is None:
        return None, ""

    role_parts = segments[1:]
    role_title = " - ".join(role_parts).strip()
    if not role_title and item.snippet:
        # Grab first clause of snippet as role context
        role_title = item.snippet.split(".")[0][:120].strip()

    return parsed_name, role_title


def _matches_company(
    text: str,
    link: str,
    company_name: str,
    domain: str | None,
    company_linkedin_slug: str | None = None,
) -> bool:
    """Check whether search result plausibly refers to the target company."""
    blob = _strip_accents_lower(f"{text} {link}")
    company_lower = _strip_accents_lower(company_name)
    if "demo" not in company_lower and re.search(
        rf"\b{re.escape(company_lower)}\s+demo\b", blob
    ):
        return False

    if company_linkedin_slug:
        slug_lower = _strip_accents_lower(company_linkedin_slug)
        slug_phrase = slug_lower.replace("-", " ").replace("_", " ").strip()
        if (len(slug_lower) >= 2 and slug_lower in blob) or (
            len(slug_phrase) >= 2 and slug_phrase in blob
        ):
            return True

    stop_words = {
        "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
        "co", "pvt", "private", "group", "technologies", "tech", "solutions", "the",
    }
    tokens = [
        t for t in re.findall(r"[a-z0-9]+", company_lower)
        if t not in stop_words and len(t) >= 2
    ]
    if not tokens:
        tokens = re.findall(r"[a-z0-9]+", company_lower)

    if domain:
        domain_root = domain.split(".")[0].lower()
        if len(domain_root) >= 2 and domain_root in blob:
            return True

    if len(tokens) == 1:
        return tokens[0] in blob

    matched = sum(1 for token in tokens if token in blob)
    return matched >= max(1, len(tokens) // 2)


def build_public_email_hunter_queries(
    company_name: str,
    domain: str | None = None,
    location_hint: str | None = None,
) -> list[str]:
    """Build queries targeting public pages that publish direct HR emails."""
    loc = f' "{location_hint.strip()}"' if location_hint and location_hint.strip() else ""
    queries = [
        f'site:contactout.com "{company_name}" ("HR" OR "Human Resources" OR "Recruiter" OR "Talent" OR "People"){loc}',
        f'site:rocketreach.co "{company_name}" ("HR" OR "Human Resources" OR "Recruiter" OR "Talent") email{loc}',
        f'"{company_name}" ("Human Resources" OR "Talent Acquisition" OR "Recruiter" OR "People") email {domain or ""}{loc}'.strip(),
    ]
    return queries


def detect_stale_company_warning(text: str, company_name: str) -> str | None:
    """Return a warning if text indicates the contact previously worked at `company_name`."""
    blob = _strip_accents_lower(text)
    comp = _strip_accents_lower(company_name).strip()
    if not comp:
        return None
    escaped = re.escape(comp)
    if re.search(rf"\b(ex|former|previously)\s*[-:@]?\s*{escaped}\b", blob):
        return f"Profile indicates former employment at {company_name}"
    if re.search(rf"{escaped}\s*\([^)]*(?:19|20)\d{{2}}[^)]*[-–][^)]*(?:201\d|202[0-5])[^)]*\)", blob):
        return f"Profile indicates past date range at {company_name}"
    return None


def build_hr_search_queries(
    company_name: str,
    domain: str | None = None,
    location_hint: str | None = None,
    company_linkedin_url: str | None = None,
) -> list[str]:
    """Build diverse Google search queries designed to uncover >=10 HR contacts."""
    loc = f' "{location_hint.strip()}"' if location_hint and location_hint.strip() else ""
    linkedin_slug = extract_linkedin_company_slug(company_linkedin_url)

    company_expr = f'"{company_name}"'
    extra_linkedin_queries: list[str] = []
    if linkedin_slug:
        slug_phrase = linkedin_slug.replace("-", " ").replace("_", " ").strip()
        if slug_phrase and slug_phrase.lower() != company_name.lower():
            company_expr = f'("{company_name}" OR "{slug_phrase}")'
            extra_linkedin_queries.append(
                f'site:linkedin.com/in/ "{slug_phrase}" ("HR" OR "Human Resources" OR "Recruiter" OR "Talent" OR "People"){loc}'
            )
        extra_linkedin_queries.append(
            f'linkedin.com/company/{linkedin_slug} ("HR" OR "Human Resources" OR "Recruiter" OR "Talent Acquisition" OR "People"){loc}'
        )

    queries = extra_linkedin_queries + [
        f'site:linkedin.com/in/ {company_expr} ("HR" OR "Human Resources"){loc}',
        f'site:linkedin.com/in/ {company_expr} ("Recruiter" OR "Talent Acquisition"){loc}',
        f'site:linkedin.com/in/ {company_expr} ("People Operations" OR "People Partner" OR "HRBP"){loc}',
        f'site:linkedin.com/in/ {company_expr} ("Head of HR" OR "HR Manager" OR "Chief People" OR "VP People"){loc}',
        f'site:linkedin.com/in/ {company_expr} ("Technical Recruiter" OR "Talent Partner" OR "Recruiting Manager"){loc}',
        f'site:linkedin.com/in/ {company_expr} ("Campus Recruiter" OR "HR Executive" OR "HR Specialist" OR "Staffing"){loc}',
        f'{company_expr} ("Human Resources" OR "Talent Acquisition" OR "Recruiter") ("email" OR "contact"){loc}',
    ]
    if domain:
        queries.append(
            f'{company_name} "hr" OR "recruiter" OR "talent acquisition" email {domain}{loc}'
        )
    return queries


def extract_direct_email(text: str, domain: str | None) -> str | None:
    if not domain:
        return None
    non_hr_roles = {"info", "support", "sales", "admin", "contact", "hello", "noreply", "no-reply", "billing", "press", "legal"}
    for match in EMAIL_REGEX.findall(text):
        email = match.lower()
        local, _, dom_raw = email.partition("@")
        email_dom = normalize_domain(dom_raw)
        if email_dom == domain and local not in non_hr_roles:
            return email
    return None


_extract_direct_email = extract_direct_email


def _infer_company_and_domain_from_results(results: list[SearchResult]) -> tuple[str | None, str | None]:
    """Infer company name and corporate email domain from Google results for a LinkedIn profile."""
    inferred_domain: str | None = None
    inferred_company: str | None = None

    for item in results:
        for match in EMAIL_REGEX.findall(f"{item.title} {item.snippet}"):
            dom = normalize_domain(match.split("@", 1)[1])
            if dom and "." in dom and not is_ignored_domain(dom) and dom not in FREE_WEBMAIL_OR_PLACEHOLDER_DOMAINS:
                inferred_domain = dom
                break
        if inferred_domain:
            break

    location_like_tokens = {
        "india", "usa", "uk", "united states", "united kingdom", "canada",
        "australia", "singapore", "germany", "france", "bengaluru", "bangalore",
        "mumbai", "delhi", "new delhi", "gurugram", "gurgaon", "noida", "pune",
        "hyderabad", "chennai", "london", "new york", "san francisco",
    }

    def _clean_company_candidate(raw: str) -> str | None:
        cand = re.sub(r"\s+", " ", raw).strip(" .,-:;·•")
        if not cand or len(cand) < 2:
            return None
        low = cand.lower()
        if "linkedin" in low or low in location_like_tokens:
            return None
        # Reject pure generic HR job titles like "HR Manager" or "Talent Acquisition"
        words = low.split()
        role_only_words = {
            "hr", "human", "resources", "recruiter", "recruiting", "recruitment",
            "talent", "acquisition", "partner", "manager", "lead", "head", "director",
            "specialist", "executive", "coordinator", "associate", "officer", "vp",
            "chief", "people", "operations", "ops", "hrbp", "staffing", "generalist",
            "senior", "sr", "junior", "jr", "global", "regional", "technical",
            "university", "campus", "intern", "of", "and", "&",
        }
        if words and all(w.strip(".,") in role_only_words for w in words):
            return None
        return cand

    for item in results:
        exp_match = re.search(r"\bExperience:\s*([^·|•\n]+)", item.snippet, re.IGNORECASE)
        if exp_match:
            cand = _clean_company_candidate(exp_match.group(1))
            if cand:
                inferred_company = cand
                break

        segments = [
            seg.strip()
            for seg in re.split(r"\s+(?:-|–|—|\|)\s+", item.title.strip())
            if seg.strip() and seg.strip().lower() not in {"linkedin", "linkedin.com"}
        ]
        for text_chunk in segments[1:] + [item.snippet]:
            at_match = re.search(
                r"\b(?:at|@)\s+([A-Z][A-Za-z0-9&.,' -]{1,50}?)(?=\s*(?:\||·|•|\(|,|;|\n|$|\.(?:\s|$)|\s+(?:in|since|from|for|to|and|who|with|where)\b))",
                text_chunk,
            )
            if at_match:
                cand = _clean_company_candidate(at_match.group(1))
                if cand:
                    inferred_company = cand
                    break
        if inferred_company:
            break

        if len(segments) >= 3 and parse_person_name(segments[0]) is not None:
            cand = _clean_company_candidate(segments[-1])
            if cand:
                inferred_company = cand
                break
        if len(segments) == 2 and parse_person_name(segments[0]) is not None:
            cand = _clean_company_candidate(segments[1])
            if cand:
                inferred_company = cand
                break

    if not inferred_company and inferred_domain:
        inferred_company = inferred_domain.split(".")[0].capitalize()

    return inferred_company, inferred_domain


async def resolve_contacts_from_linkedin_urls(
    search_client: SearchProvider,
    linkedin_urls: list[str],
    *,
    company_name: str = "",
    domain: str | None = None,
) -> tuple[list[HRContact], list[str], str | None, str | None]:
    """Resolve one or more direct HR LinkedIn profile URLs into HRContact records via Google."""
    contacts: list[HRContact] = []
    executed_queries: list[str] = []
    inferred_company: str | None = None
    inferred_domain: str | None = None
    seen_slugs: set[str] = set()

    for raw_url in linkedin_urls:
        canonical_li = normalize_linkedin_profile_url(raw_url)
        if not canonical_li:
            continue
        slug_match = LINKEDIN_SLUG_REGEX.search(canonical_li)
        if not slug_match:
            continue
        slug = slug_match.group(1)
        slug_lower = slug.lower()
        if slug_lower in seen_slugs:
            continue
        seen_slugs.add(slug_lower)

        url_results: list[SearchResult] = []
        primary_query = f"site:linkedin.com/in/{slug}"
        executed_queries.append(primary_query)
        try:
            url_results.extend(await search_client.search(primary_query, num=5, page=1))
        except (SearchAuthError, SearchQuotaError, SearchNetworkError):
            raise
        except SearchClientError:
            pass

        slug_parsed = parse_name_from_linkedin_slug(slug)
        comp_so_far, dom_so_far = _infer_company_and_domain_from_results(url_results)

        fallback_queries: list[str] = []
        if not url_results:
            fallback_queries.append(f"linkedin.com/in/{slug}")
        if slug_parsed and (
            not url_results or (not company_name.strip() and not comp_so_far and not dom_so_far)
        ):
            if company_name.strip():
                fallback_queries.append(f'"{slug_parsed[0]}" "{company_name}"')
            else:
                fallback_queries.append(
                    f'site:linkedin.com/in/ "{slug_parsed[0]}" ("HR" OR "Human Resources" OR "Recruiter" OR "Talent" OR "People")'
                )

        for fallback_query in fallback_queries:
            executed_queries.append(fallback_query)
            try:
                url_results.extend(await search_client.search(fallback_query, num=5, page=1))
            except (SearchAuthError, SearchQuotaError, SearchNetworkError):
                raise
            except SearchClientError:
                continue
            comp_so_far, dom_so_far = _infer_company_and_domain_from_results(url_results)
            if (comp_so_far or dom_so_far) and url_results:
                break

        exact_hit: SearchResult | None = None
        for item in url_results:
            item_li = normalize_linkedin_profile_url(item.link)
            if item_li and item_li.lower() == canonical_li.lower():
                exact_hit = item
                break

        parsed_name: tuple[str, str, str, str] | None = None
        role_title = ""
        chosen_hit = exact_hit
        if exact_hit is not None:
            parsed_name, role_title = _extract_name_and_title(exact_hit)

        if parsed_name is None:
            for item in url_results:
                cand_name, cand_role = _extract_name_and_title(item)
                if cand_name is not None:
                    if slug_parsed is None or _strip_accents_lower(cand_name[3]) == _strip_accents_lower(slug_parsed[3]):
                        parsed_name = cand_name
                        role_title = role_title or cand_role
                        chosen_hit = chosen_hit or item
                        break

        if parsed_name is None:
            parsed_name = slug_parsed
            if url_results and not chosen_hit:
                chosen_hit = url_results[0]
            if not role_title and chosen_hit and chosen_hit.snippet:
                role_title = chosen_hit.snippet.split(".")[0][:120].strip()

        if parsed_name is None:
            continue

        comp_guess, dom_guess = _infer_company_and_domain_from_results(url_results)
        if not inferred_company and comp_guess:
            inferred_company = comp_guess
        if not inferred_domain and dom_guess:
            inferred_domain = dom_guess

        combined_snippets = " | ".join(
            f"{item.title} {item.snippet}" for item in url_results if item.snippet or item.title
        )
        direct_email = extract_direct_email(combined_snippets, domain)
        full_name, first, middle, last = parsed_name

        contacts.append(
            HRContact(
                id=f"hr-li-{len(contacts) + 1:02d}",
                full_name=full_name,
                first_name=first,
                middle_name=middle,
                last_name=last,
                title=role_title or "HR / Recruiting",
                source_url=chosen_hit.link if chosen_hit else canonical_li,
                linkedin_url=canonical_li,
                source_snippet=(chosen_hit.snippet if chosen_hit else "") or combined_snippets[:320],
                search_query=f"Direct LinkedIn URL ({canonical_li})",
                directly_found_email=direct_email,
            )
        )

    return contacts, executed_queries, inferred_company, inferred_domain


async def find_hr_contacts(
    search_client: SearchProvider,
    company_name: str,
    *,
    domain: str | None = None,
    min_count: int = 10,
    location_hint: str | None = None,
    company_linkedin_url: str | None = None,
    prefer_public_emails: bool = False,
    on_query_progress: Callable[[str, int, int], None] | None = None,
) -> tuple[list[HRContact], list[str]]:
    """Run multiple Google search variations until at least `min_count` HR contacts are found."""
    linkedin_slug = extract_linkedin_company_slug(company_linkedin_url)
    linkedin_queries = build_hr_search_queries(
        company_name,
        domain=domain,
        location_hint=location_hint,
        company_linkedin_url=company_linkedin_url,
    )
    if prefer_public_emails:
        public_queries = build_public_email_hunter_queries(
            company_name, domain=domain, location_hint=location_hint
        )
        queries = public_queries + linkedin_queries
    else:
        queries = linkedin_queries
    contacts: list[HRContact] = []
    seen_by_name: dict[str, int] = {}
    seen_slugs: set[str] = set()
    executed_queries: list[str] = []

    def process_results(results: list[SearchResult], query_label: str) -> None:
        for item in results:
            combined_text = f"{item.title} {item.snippet}"
            if not HR_KEYWORDS_REGEX.search(combined_text):
                continue
            if not _matches_company(
                combined_text,
                item.link,
                company_name,
                domain,
                company_linkedin_slug=linkedin_slug,
            ):
                continue

            parsed_name, role_title = _extract_name_and_title(item)
            if parsed_name is None:
                continue

            full_name, first, middle, last = parsed_name
            norm_key = f"{_strip_accents_lower(first)}|{_strip_accents_lower(last)}"

            canonical_li = normalize_linkedin_profile_url(item.link)
            if not canonical_li:
                snippet_li = normalize_linkedin_profile_url(combined_text)
                if snippet_li:
                    slug_part = _strip_accents_lower(snippet_li.rsplit("/", 1)[-1])
                    if (
                        _strip_accents_lower(last) in slug_part
                        or _strip_accents_lower(first) in slug_part
                    ):
                        canonical_li = snippet_li

            slug_match = LINKEDIN_SLUG_REGEX.search(canonical_li or "")
            slug_key = slug_match.group(1).lower() if slug_match else ""
            direct_email = _extract_direct_email(combined_text, domain)

            if norm_key in seen_by_name:
                existing = contacts[seen_by_name[norm_key]]
                if canonical_li and not LINKEDIN_SLUG_REGEX.search(existing.linkedin_url):
                    existing.linkedin_url = canonical_li
                if direct_email and not existing.directly_found_email:
                    existing.directly_found_email = direct_email
                if role_title and not existing.title:
                    existing.title = role_title
                if slug_key:
                    seen_slugs.add(slug_key)
                continue

            if slug_key and slug_key in seen_slugs:
                continue

            seen_by_name[norm_key] = len(contacts)
            if slug_key:
                seen_slugs.add(slug_key)

            linkedin_url = canonical_li or build_linkedin_search_url(full_name, company_name)
            contact_id = f"hr-{len(contacts) + 1:02d}"
            contacts.append(
                HRContact(
                    id=contact_id,
                    full_name=full_name,
                    first_name=first,
                    middle_name=middle,
                    last_name=last,
                    title=role_title,
                    source_url=item.link,
                    linkedin_url=linkedin_url,
                    source_snippet=item.snippet,
                    search_query=query_label,
                    directly_found_email=direct_email,
                )
            )

    # Pass 1: page 1 across query variations until target reached
    for query in queries:
        if len(contacts) >= min_count:
            break
        executed_queries.append(query)
        try:
            results = await search_client.search(query, num=10, page=1)
        except (SearchAuthError, SearchQuotaError, SearchNetworkError):
            raise
        except SearchClientError:
            continue
        process_results(results, query)
        if on_query_progress:
            on_query_progress(query, len(contacts), min_count)

    # Pass 2: page 2 on top queries if still below min_count
    if len(contacts) < min_count:
        for query in linkedin_queries[:4]:
            if len(contacts) >= min_count:
                break
            page2_label = f"{query} [page 2]"
            executed_queries.append(page2_label)
            try:
                results = await search_client.search(query, num=10, page=2)
            except (SearchAuthError, SearchQuotaError, SearchNetworkError):
                raise
            except SearchClientError:
                continue
            process_results(results, page2_label)
            if on_query_progress:
                on_query_progress(page2_label, len(contacts), min_count)

    return contacts, executed_queries
