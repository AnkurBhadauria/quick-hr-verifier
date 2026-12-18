"""End-to-end pipeline orchestrator connecting discovery, generation, and verification."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Callable

from app.directory_store import (
    DirectoryCompanyHint,
    load_suppressed_emails,
    lookup_company_hint,
)
from app.domain_finder import (
    EMAIL_REGEX,
    LINKEDIN_COMPANY_PATH_REGEX,
    discover_company_domain,
    extract_linkedin_company_slug,
    normalize_domain,
)
from app.email_generator import generate_email_candidates
from app.email_verifier import (
    EmailVerifier,
    compute_bounce_risk,
    pick_best_candidate,
)
from app.hr_finder import (
    LINKEDIN_SLUG_REGEX,
    _strip_accents_lower,
    detect_stale_company_warning,
    extract_direct_email,
    extract_hr_linkedin_urls,
    find_hr_contacts,
    normalize_linkedin_profile_url,
    resolve_contacts_from_linkedin_urls,
)
from app.models import (
    CandidateVerification,
    DomainVerificationInfo,
    HRContact,
    PipelineJobRequest,
    PipelineJobState,
    PipelineLogEntry,
    VerifiedHRResult,
)
from app.search_client import (
    SearchAuthError,
    SearchClientError,
    SearchNetworkError,
    SearchProvider,
    SearchQuotaError,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _verify_contact_via_web(
    search_client: SearchProvider,
    contact: HRContact,
    company_name: str,
    primary_domain: str,
    candidates_tested: list[CandidateVerification],
    domain_info: DomainVerificationInfo,
    suppressed_emails: dict[str, dict[str, str]] | None = None,
) -> tuple[list[CandidateVerification], str | None, str | None, str | None]:
    """Check public Google search snippets for an exact email match, domain hint, or stale-job signal."""
    query = f"{contact.full_name} {company_name} email"
    suppressed = suppressed_emails or {}
    try:
        results = await search_client.search(query, num=5, page=1)
    except (SearchAuthError, SearchQuotaError, SearchNetworkError):
        raise
    except SearchClientError:
        return candidates_tested, None, query, None

    candidate_by_email = {c.email.lower(): idx for idx, c in enumerate(candidates_tested)}
    local_to_pattern = {
        c.email.split("@", 1)[0].lower(): c.pattern for c in candidates_tested if "@" in c.email
    }

    matched_pattern: str | None = None
    extra_domain_hint: str | None = None
    stale_warning: str | None = None

    for item in results:
        stale_warning = detect_stale_company_warning(f"{item.title} {item.snippet}", company_name)
        if stale_warning:
            break

    for item in results:
        if not LINKEDIN_SLUG_REGEX.search(contact.linkedin_url):
            canonical_li = normalize_linkedin_profile_url(item.link)
            if canonical_li:
                contact.linkedin_url = canonical_li

        blob = f"{item.title} {item.snippet}"
        blob_lower = blob.lower()

        # Check exact email addresses mentioned in snippets
        for raw_email in EMAIL_REGEX.findall(blob):
            email_lower = raw_email.lower()
            if email_lower in suppressed:
                continue
            local, _, raw_dom = email_lower.partition("@")
            norm_dom = normalize_domain(raw_dom)

            if email_lower in candidate_by_email:
                idx = candidate_by_email[email_lower]
                existing = candidates_tested[idx]
                candidates_tested[idx] = existing.model_copy(
                    update={
                        "status": "probable",
                        "confidence": 92 if not stale_warning else 74,
                        "smtp_message": f"Confirmed on public web ({item.link}) + MX/SMTP accepted",
                    }
                )
                matched_pattern = existing.pattern
                return candidates_tested, matched_pattern, query, stale_warning

            # Check subdomain email (e.g. name@ext.company.com) matching a generated local-part
            if (
                norm_dom != primary_domain
                and norm_dom.endswith(f".{primary_domain}")
                and local in local_to_pattern
            ):
                candidates_tested.insert(
                    0,
                    CandidateVerification(
                        email=email_lower,
                        pattern=local_to_pattern[local],
                        status="probable",
                        confidence=90 if not stale_warning else 72,
                        syntax_valid=True,
                        mx_valid=domain_info.mx_valid,
                        mx_host=domain_info.mx_hosts[0] if domain_info.mx_hosts else None,
                        smtp_message=f"Subdomain email confirmed on public web ({item.link})",
                        is_catch_all=domain_info.is_catch_all,
                        provider_hint=domain_info.provider_hint,
                    ),
                )
                matched_pattern = local_to_pattern[local]
                return candidates_tested, matched_pattern, query, stale_warning

        # Note partial directory domain clue (e.g. "@ext.zomato.com")
        if f"@{primary_domain}" in blob_lower or f".{primary_domain}" in blob_lower:
            for token in blob_lower.split():
                if token.startswith("@") and primary_domain in token:
                    extra_domain_hint = token.strip(".,;()[]")

    if extra_domain_hint:
        for idx, item in enumerate(candidates_tested):
            if item.status == "catch_all":
                candidates_tested[idx] = item.model_copy(
                    update={
                        "smtp_message": f"{item.smtp_message}; web profile also references {extra_domain_hint}"
                    }
                )
                break

    return candidates_tested, matched_pattern, query, stale_warning


class HRMailPipeline:
    """Runs the 4-stage HR email finder and local verifier pipeline."""

    def __init__(
        self,
        *,
        search_client: SearchProvider,
        verifier: EmailVerifier,
        directory_lookup_fn: Callable[[str], DirectoryCompanyHint | None] | None = None,
        suppressed_lookup_fn: Callable[[], dict[str, dict[str, str]]] | None = None,
    ) -> None:
        self.search_client = search_client
        self.verifier = verifier
        self._directory_lookup_fn = directory_lookup_fn or lookup_company_hint
        self._suppressed_lookup_fn = suppressed_lookup_fn or load_suppressed_emails

    async def run(
        self,
        request: PipelineJobRequest,
        job: PipelineJobState,
        on_update: Callable[[PipelineJobState], None] | None = None,
    ) -> PipelineJobState:
        """Execute all pipeline stages and update `job` incrementally."""

        def log(
            step: str,
            message: str,
            level: str = "info",
            progress: int | None = None,
        ) -> None:
            job.current_step = step
            if progress is not None:
                job.progress_percent = progress
            job.logs.append(
                PipelineLogEntry(
                    timestamp=_utc_now_iso(),
                    level=level,  # type: ignore[arg-type]
                    step=step,
                    message=message,
                )
            )
            if on_update:
                on_update(job)

        job.status = "running"
        raw_company_input = request.company_name.strip()
        raw_company_linkedin = request.company_linkedin_url
        raw_hr_linkedin = request.hr_linkedin_url or ""

        # Handle users pasting a LinkedIn URL directly into the company input field
        user_supplied_company_name = True
        if LINKEDIN_SLUG_REGEX.search(raw_company_input):
            raw_hr_linkedin = f"{raw_hr_linkedin}\n{raw_company_input}".strip()
            raw_company_input = ""
            user_supplied_company_name = False
        elif LINKEDIN_COMPANY_PATH_REGEX.search(raw_company_input):
            if not raw_company_linkedin:
                raw_company_linkedin = raw_company_input
            slug_from_input = extract_linkedin_company_slug(raw_company_input)
            raw_company_input = slug_from_input.replace("-", " ").title() if slug_from_input else ""
            user_supplied_company_name = bool(raw_company_input)

        if not raw_company_input:
            user_supplied_company_name = False

        direct_hr_urls = extract_hr_linkedin_urls(raw_hr_linkedin)
        only_direct_hr = bool(request.only_direct_hr or (direct_hr_urls and not user_supplied_company_name))

        log(
            "Initializing",
            f"Starting HR email discovery pipeline for '{raw_company_input or direct_hr_urls[0]}'",
            progress=5,
        )

        try:
            pre_resolved_direct_contacts: list[HRContact] = []
            pre_inferred_domain: str | None = None

            if not raw_company_input and direct_hr_urls:
                log(
                    "Direct LinkedIn Lookup",
                    f"Resolving profile & company details from {len(direct_hr_urls)} HR LinkedIn URL(s)...",
                    level="info",
                    progress=7,
                )
                (
                    pre_resolved_direct_contacts,
                    direct_queries,
                    inferred_comp,
                    pre_inferred_domain,
                ) = await resolve_contacts_from_linkedin_urls(
                    self.search_client,
                    direct_hr_urls,
                )
                job.queries_executed.extend(direct_queries)
                if inferred_comp:
                    raw_company_input = inferred_comp
                elif pre_inferred_domain:
                    raw_company_input = pre_inferred_domain.split(".")[0].capitalize()
                elif request.domain_override:
                    raw_company_input = normalize_domain(request.domain_override).split(".")[0].capitalize()
                elif raw_company_linkedin:
                    li_slug = extract_linkedin_company_slug(raw_company_linkedin)
                    raw_company_input = li_slug.replace("-", " ").title() if li_slug else ""

                if not raw_company_input:
                    raise RuntimeError(
                        "Could not automatically detect the company from Google results for that LinkedIn profile URL. "
                        "Enter the domain in 'domain.com (auto)' (e.g. stripe.com) or add the Company Name."
                    )
                job.company_name = raw_company_input
                log(
                    "Direct LinkedIn Lookup",
                    f"Inferred company '{raw_company_input}'"
                    + (f" (domain hint @{pre_inferred_domain})" if pre_inferred_domain else ""),
                    level="success",
                    progress=8,
                )
            elif not raw_company_input and raw_company_linkedin:
                li_slug = extract_linkedin_company_slug(raw_company_linkedin)
                raw_company_input = li_slug.replace("-", " ").title() if li_slug else ""
                if not raw_company_input:
                    raise RuntimeError("Could not parse a company name from the Company LinkedIn URL.")
                job.company_name = raw_company_input

            linkedin_slug = extract_linkedin_company_slug(raw_company_linkedin)
            if linkedin_slug:
                log(
                    "LinkedIn Page",
                    f"Using company LinkedIn slug '{linkedin_slug}' to guide discovery & profile matching",
                    level="info",
                    progress=8,
                )

            # Check merged directory hint first
            dir_hint = self._directory_lookup_fn(raw_company_input)
            effective_override = request.domain_override or (
                dir_hint.primary_domain if dir_hint else None
            )
            if dir_hint and not request.domain_override:
                log(
                    "Directory Hint",
                    f"Matched '{dir_hint.company_name}' in merged directory (@{dir_hint.primary_domain}, pattern: {', '.join(dir_hint.patterns) or '—'})",
                    level="info",
                    progress=9,
                )

            # Step 1: Discover company domain & public email patterns
            log("Domain Discovery", "Checking official domain suffix and company email format...", progress=12)
            domain_discovery = await discover_company_domain(
                self.search_client,
                raw_company_input,
                domain_override=effective_override,
                company_linkedin_url=raw_company_linkedin,
            )
            if not domain_discovery.primary_domain and pre_inferred_domain:
                domain_discovery.primary_domain = pre_inferred_domain
                if pre_inferred_domain not in domain_discovery.candidate_domains:
                    domain_discovery.candidate_domains.insert(0, pre_inferred_domain)
            job.domain_discovery = domain_discovery
            job.queries_executed.extend(domain_discovery.queries_executed)

            if not domain_discovery.primary_domain:
                raise RuntimeError(
                    f"Could not determine a valid company domain for '{raw_company_input}'. "
                    "Please supply an explicit domain override (e.g., acme.com) and try again."
                )

            primary_domain = domain_discovery.primary_domain
            # Merge web-inferred patterns with merged-directory verified patterns
            merged_inferred: list[str] = []
            for pat in domain_discovery.inferred_patterns + (dir_hint.patterns if dir_hint else []):
                if pat not in merged_inferred:
                    merged_inferred.append(pat)
            domain_discovery.inferred_patterns = merged_inferred

            log(
                "Domain Discovery",
                f"Selected domain suffix '@{primary_domain}'"
                + (
                    f" (format patterns: {', '.join(merged_inferred)})"
                    if merged_inferred
                    else ""
                ),
                level="success",
                progress=25,
            )

            # Step 2: Inspect MX records, port 25 reachability, and catch-all behavior
            log("Mail Server Check", f"Checking MX records & SMTP catch-all status for {primary_domain}...", progress=32)
            domain_info = await self.verifier.inspect_domain(primary_domain)
            job.domain_verification = domain_info
            log(
                "Mail Server Check",
                domain_info.diagnostic_note,
                level="success" if domain_info.mx_valid and domain_info.port_25_reachable else "warning",
                progress=40,
            )

            # Step 3: Resolve direct HR LinkedIn URL(s) + optionally search for more HR contacts
            direct_contacts: list[HRContact] = []
            if direct_hr_urls:
                if pre_resolved_direct_contacts:
                    for contact in pre_resolved_direct_contacts:
                        if not contact.directly_found_email:
                            contact.directly_found_email = extract_direct_email(
                                f"{contact.title} {contact.source_snippet}", primary_domain
                            )
                    direct_contacts = pre_resolved_direct_contacts
                else:
                    log(
                        "Direct LinkedIn Lookup",
                        f"Resolving {len(direct_hr_urls)} direct HR LinkedIn URL(s)...",
                        progress=43,
                    )
                    direct_contacts, direct_queries, _, _ = await resolve_contacts_from_linkedin_urls(
                        self.search_client,
                        direct_hr_urls,
                        company_name=raw_company_input,
                        domain=primary_domain,
                    )
                    job.queries_executed.extend(direct_queries)
                if direct_contacts:
                    log(
                        "Direct LinkedIn Lookup",
                        f"Resolved {len(direct_contacts)} contact(s) from direct LinkedIn URL(s): "
                        + ", ".join(c.full_name for c in direct_contacts),
                        level="success",
                        progress=45,
                    )

            searched_contacts: list[HRContact] = []
            hr_queries: list[str] = []
            if not only_direct_hr:
                log(
                    "HR Search",
                    f"Running Google search variations to find at least {request.min_hr_count} HR contacts...",
                    progress=46,
                )

                def on_hr_query(query: str, count: int, target: int) -> None:
                    pct = min(68, 46 + int((count / max(target, 1)) * 21))
                    log("HR Search", f"Found {count}/{target} HR contacts after query: {query}", progress=pct)

                prefer_public = bool(
                    request.minimize_bounces
                    and (domain_info.is_catch_all is True or domain_info.port_25_reachable is False)
                )
                searched_contacts, hr_queries = await find_hr_contacts(
                    self.search_client,
                    raw_company_input,
                    domain=primary_domain,
                    min_count=request.min_hr_count,
                    location_hint=request.location_hint,
                    company_linkedin_url=raw_company_linkedin,
                    prefer_public_emails=prefer_public,
                    on_query_progress=on_hr_query,
                )
                job.queries_executed.extend(hr_queries)

            # Merge direct HR LinkedIn contacts first, deduplicating against searched contacts
            contacts: list[HRContact] = []
            direct_contact_ids: set[str] = set()
            seen_direct_keys: set[str] = set()
            seen_direct_slugs: set[str] = set()

            for c in direct_contacts:
                norm_key = f"{_strip_accents_lower(c.first_name)}|{_strip_accents_lower(c.last_name)}"
                slug_m = LINKEDIN_SLUG_REGEX.search(c.linkedin_url)
                slug_k = slug_m.group(1).lower() if slug_m else ""
                seen_direct_keys.add(norm_key)
                if slug_k:
                    seen_direct_slugs.add(slug_k)
                contacts.append(c)

            for c in searched_contacts:
                norm_key = f"{_strip_accents_lower(c.first_name)}|{_strip_accents_lower(c.last_name)}"
                slug_m = LINKEDIN_SLUG_REGEX.search(c.linkedin_url)
                slug_k = slug_m.group(1).lower() if slug_m else ""
                if norm_key in seen_direct_keys or (slug_k and slug_k in seen_direct_slugs):
                    # Enrich title/direct email onto the direct contact if missing
                    for dc in direct_contacts:
                        dc_key = f"{_strip_accents_lower(dc.first_name)}|{_strip_accents_lower(dc.last_name)}"
                        if dc_key == norm_key:
                            if not dc.directly_found_email and c.directly_found_email:
                                dc.directly_found_email = c.directly_found_email
                            if (not dc.title or dc.title == "HR / Recruiting") and c.title:
                                dc.title = c.title
                            break
                    continue
                contacts.append(c)

            for idx, contact in enumerate(contacts):
                contact.id = f"hr-{idx + 1:02d}"
            for dc in direct_contacts:
                direct_contact_ids.add(dc.id)

            job.hr_contacts_found = len(contacts)

            if not contacts:
                log(
                    "HR Search",
                    f"No HR contacts matched '{raw_company_input}'. Try adding a domain override or checking the company name / LinkedIn URL.",
                    level="warning",
                    progress=100,
                )
                job.status = "completed"
                job.finished_at = _utc_now_iso()
                if on_update:
                    on_update(job)
                return job

            log(
                "HR Search",
                f"Collected {len(contacts)} unique HR contact(s) across {len(hr_queries)} discovery queries"
                + (f" (including {len(direct_contacts)} direct LinkedIn URL match)." if direct_contacts else "."),
                level="success" if (only_direct_hr or len(contacts) >= request.min_hr_count) else "warning",
                progress=70,
            )

            # Step 4: Generate email combinations and verify locally (+ public web check on catch-all/blocked)
            suppressed_map = self._suppressed_lookup_fn()
            preferred_patterns = list(domain_discovery.inferred_patterns)
            verified_pattern_counts: Counter[str] = Counter()
            results: list[VerifiedHRResult] = []

            needs_web_check = bool(
                request.verify_catch_all_via_web
                and (domain_info.is_catch_all is True or domain_info.port_25_reachable is False)
            )
            if needs_web_check:
                log(
                    "Email Verification",
                    "Domain is catch-all or port 25 blocked; checking public web results per contact alongside SMTP...",
                    level="info",
                    progress=71,
                )

            for idx, contact in enumerate(contacts):
                pct = 72 + int(((idx + 1) / len(contacts)) * 26)
                top_verified = [pat for pat, _ in verified_pattern_counts.most_common(2)]
                merged_preferred: list[str] = []
                for pat in top_verified + preferred_patterns:
                    if pat not in merged_preferred:
                        merged_preferred.append(pat)

                candidates = generate_email_candidates(
                    contact,
                    primary_domain,
                    preferred_patterns=merged_preferred,
                )
                effective_test_all = bool(request.test_all_permutations or only_direct_hr)
                tested = await self.verifier.verify_candidates(
                    candidates,
                    domain_info,
                    test_all=effective_test_all,
                )

                # Suppress any previously bounced email
                for t_idx, t_item in enumerate(tested):
                    if t_item.email.lower() in suppressed_map:
                        reason = suppressed_map[t_item.email.lower()]["reason"]
                        tested[t_idx] = t_item.model_copy(
                            update={
                                "status": "invalid",
                                "confidence": 0,
                                "smtp_message": f"Suppressed locally ({reason})",
                            }
                        )

                stale_warning = detect_stale_company_warning(
                    f"{contact.title} {contact.source_snippet}", raw_company_input
                )
                best = pick_best_candidate(tested)

                if (needs_web_check or only_direct_hr) and (
                    best is None or best.status not in {"valid", "probable"}
                ):
                    tested, matched_pat, web_query, web_stale = await _verify_contact_via_web(
                        self.search_client,
                        contact,
                        raw_company_input,
                        primary_domain,
                        tested,
                        domain_info,
                        suppressed_emails=suppressed_map,
                    )
                    if web_stale and not stale_warning:
                        stale_warning = web_stale
                    if web_query:
                        job.queries_executed.append(web_query)
                    if matched_pat and matched_pat != "observed":
                        verified_pattern_counts[matched_pat] += 1
                    best = pick_best_candidate(tested)

                # If catch-all matches a strongly inferred company format, reflect format consensus
                if (
                    best
                    and best.status == "catch_all"
                    and best.pattern in preferred_patterns[:1]
                ):
                    updated_msg = (
                        f"Catch-all domain (SMTP 250 for all); matches confirmed company format ({best.pattern})"
                    )
                    best = best.model_copy(update={"confidence": max(best.confidence, 78), "smtp_message": updated_msg})
                    for t_idx, t_item in enumerate(tested):
                        if t_item.email == best.email:
                            tested[t_idx] = best
                            break

                if best and best.status == "valid" and best.pattern != "observed":
                    verified_pattern_counts[best.pattern] += 1
                    job.detected_company_pattern = verified_pattern_counts.most_common(1)[0][0]
                elif best and best.status == "probable" and best.pattern not in {"observed", "manual"}:
                    verified_pattern_counts[best.pattern] += 1
                    job.detected_company_pattern = verified_pattern_counts.most_common(1)[0][0]

                if best and best.status in {"valid", "probable"}:
                    job.verified_count += 1

                if best:
                    best_email = best.email if best.status != "invalid" else None
                    best_pattern = best.pattern if best_email else None
                    status = best.status
                    confidence = best.confidence
                    summary_reason = best.smtp_message
                else:
                    best_email = None
                    best_pattern = None
                    status = "invalid"
                    confidence = 0
                    summary_reason = "No valid email candidates generated"

                bounce_risk = compute_bounce_risk(
                    status,
                    confidence,
                    gateway_caution=domain_info.gateway_caution,
                    stale_warning=stale_warning,
                )
                if stale_warning:
                    summary_reason = f"{summary_reason} | Warning: {stale_warning}"

                results.append(
                    VerifiedHRResult(
                        contact=contact,
                        best_email=best_email,
                        best_pattern=best_pattern,
                        status=status,
                        confidence=confidence,
                        bounce_risk=bounce_risk,
                        stale_warning=stale_warning,
                        is_catch_all=domain_info.is_catch_all,
                        mx_host=domain_info.mx_hosts[0] if domain_info.mx_hosts else None,
                        provider_hint=domain_info.provider_hint,
                        summary_reason=summary_reason,
                        candidates_tested=tested,
                    )
                )
                job.results = list(results)
                log(
                    "Email Verification",
                    f"[{idx + 1}/{len(contacts)}] {contact.full_name} -> {best_email or 'None'} ({status}, {bounce_risk} bounce risk, {confidence}%)",
                    level="success" if bounce_risk == "low" else "info",
                    progress=pct,
                )

            if not job.detected_company_pattern and domain_discovery.inferred_patterns:
                job.detected_company_pattern = domain_discovery.inferred_patterns[0]

            risk_order = {"low": 0, "medium": 1, "high": 2}
            results.sort(
                key=lambda r: (
                    0 if r.contact.id in direct_contact_ids else 1,
                    risk_order.get(r.bounce_risk, 2),
                    -r.confidence,
                )
            )
            job.results = list(results)
            low_risk_count = sum(1 for r in results if r.bounce_risk == "low")

            job.status = "completed"
            job.finished_at = _utc_now_iso()
            log(
                "Completed",
                f"Pipeline finished: {len(results)} HR contacts processed, {low_risk_count} low-bounce-risk emails, {job.verified_count} confirmed (SMTP/public web).",
                level="success",
                progress=100,
            )
            return job
        except Exception as exc:
            job.status = "failed"
            job.error = str(exc)
            job.finished_at = _utc_now_iso()
            log("Failed", f"Pipeline error: {exc}", level="error", progress=100)
            return job
