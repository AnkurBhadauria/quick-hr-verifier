"""Local DNS/MX, catch-all detection, and SMTP RCPT TO email verification."""

from __future__ import annotations

import asyncio
import re
import secrets
import smtplib
import socket
from dataclasses import dataclass
from typing import Callable

import dns.exception
import dns.resolver

from app.models import (
    BounceRisk,
    CandidateVerification,
    DomainVerificationInfo,
    EmailCandidate,
    VerificationStatus,
)

CAUTION_GATEWAY_PROVIDERS = {"Proofpoint", "Mimecast", "Barracuda"}

ROLE_LOCAL_PARTS = {
    "info",
    "support",
    "sales",
    "admin",
    "contact",
    "hello",
    "noreply",
    "no-reply",
    "help",
    "billing",
    "press",
    "marketing",
    "security",
    "privacy",
    "legal",
}

EMAIL_SYNTAX_REGEX = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)

PROVIDER_SIGNATURES: list[tuple[str, str]] = [
    ("google.com", "Google Workspace"),
    ("googlemail.com", "Google Workspace"),
    ("outlook.com", "Microsoft 365"),
    ("pphosted.com", "Proofpoint"),
    ("proofpoint", "Proofpoint"),
    ("mimecast.com", "Mimecast"),
    ("zoho.", "Zoho Mail"),
    ("yahoodns.net", "Yahoo"),
    ("protonmail.ch", "Proton Mail"),
    ("messagingengine.com", "Fastmail"),
    ("secureserver.net", "GoDaddy"),
    ("amazonses.com", "Amazon SES"),
    ("barracudanetworks.com", "Barracuda"),
]


@dataclass(frozen=True)
class SmtpProbeResult:
    """Outcome of a single SMTP RCPT TO check."""

    code: int | None
    message: str
    port_blocked: bool = False
    error: str = ""


SmtpProbeFn = Callable[[str, str, str, str, float], SmtpProbeResult]


def validate_email_syntax(email: str) -> bool:
    """Return True if the email address passes RFC-style syntax validation."""
    cleaned = email.strip().lower()
    if not cleaned or len(cleaned) > 254 or "@" not in cleaned:
        return False
    local, _, domain = cleaned.partition("@")
    if not local or len(local) > 64 or ".." in local or local.startswith(".") or local.endswith("."):
        return False
    if len(domain) > 253:
        return False
    return bool(EMAIL_SYNTAX_REGEX.match(cleaned))


def detect_provider_hint(mx_hosts: list[str]) -> str | None:
    """Infer mail provider from MX hostnames."""
    joined = " ".join(mx_hosts).lower()
    for needle, label in PROVIDER_SIGNATURES:
        if needle in joined:
            return label
    return None


def lookup_spf_and_dmarc(domain: str, timeout: float = 3.5) -> tuple[bool, bool]:
    """Return (has_spf, has_dmarc) TXT flags for corporate mail hygiene diagnostics."""
    has_spf = False
    has_dmarc = False
    try:
        txt_answers = dns.resolver.resolve(domain, "TXT", lifetime=timeout)
        for rdata in txt_answers:
            txt_val = b"".join(getattr(rdata, "strings", [])).decode("utf-8", errors="ignore").lower() or str(rdata).lower()
            if "v=spf1" in txt_val:
                has_spf = True
                break
    except Exception:
        pass

    try:
        dmarc_answers = dns.resolver.resolve(f"_dmarc.{domain}", "TXT", lifetime=timeout)
        for rdata in dmarc_answers:
            txt_val = b"".join(getattr(rdata, "strings", [])).decode("utf-8", errors="ignore").lower() or str(rdata).lower()
            if "v=dmarc1" in txt_val:
                has_dmarc = True
                break
    except Exception:
        pass
    return has_spf, has_dmarc


def lookup_mx_hosts(domain: str, timeout: float = 5.0) -> list[str]:
    """Resolve MX hosts ordered by lowest preference; fallback to A record per RFC 5321."""
    clean_domain = domain.strip().lower().lstrip("@")
    if not clean_domain:
        return []
    try:
        answers = dns.resolver.resolve(clean_domain, "MX", lifetime=timeout)
        records = sorted(
            ((int(rdata.preference), str(rdata.exchange).rstrip(".").lower()) for rdata in answers),
            key=lambda item: item[0],
        )
        return [host for _, host in records if host and host != "."]
    except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        # RFC 5321 fallback: check A record if no MX record exists
        try:
            a_answers = dns.resolver.resolve(clean_domain, "A", lifetime=timeout)
            return [clean_domain] if len(a_answers) > 0 else []
        except Exception:
            return []
    except Exception:
        return []


def default_smtp_probe(
    mx_host: str,
    email: str,
    helo_domain: str,
    from_email: str,
    timeout: float,
) -> SmtpProbeResult:
    """Connect to MX host on TCP port 25 and issue EHLO -> MAIL FROM -> RCPT TO."""
    try:
        with smtplib.SMTP(host=mx_host, port=25, timeout=timeout) as server:
            server.ehlo(helo_domain)
            code, msg = server.mail(from_email)
            if code == 530:
                # Some servers mandate STARTTLS before MAIL FROM
                server.starttls()
                server.ehlo(helo_domain)
                code, msg = server.mail(from_email)

            if code >= 400:
                decoded = msg.decode("utf-8", errors="replace") if isinstance(msg, bytes) else str(msg)
                return SmtpProbeResult(code=code, message=decoded)

            rcpt_code, rcpt_msg = server.rcpt(email)
            decoded = (
                rcpt_msg.decode("utf-8", errors="replace")
                if isinstance(rcpt_msg, bytes)
                else str(rcpt_msg)
            )
            return SmtpProbeResult(code=rcpt_code, message=decoded)
    except (TimeoutError, socket.timeout, ConnectionRefusedError, PermissionError) as exc:
        return SmtpProbeResult(
            code=None,
            message="",
            port_blocked=True,
            error=f"{type(exc).__name__}: {exc}",
        )
    except OSError as exc:
        # Windows WinError 10060/10061/10013/10051 indicate blocked or unreachable port 25
        return SmtpProbeResult(
            code=None,
            message="",
            port_blocked=True,
            error=f"OSError: {exc}",
        )
    except smtplib.SMTPException as exc:
        return SmtpProbeResult(
            code=None,
            message="",
            port_blocked=False,
            error=f"{type(exc).__name__}: {exc}",
        )


def _classify_smtp_outcome(
    probe: SmtpProbeResult,
    *,
    is_catch_all: bool | None,
    pattern: str,
    pattern_rank: int,
    gateway_caution: bool = False,
) -> tuple[VerificationStatus, int, str]:
    """Map raw SMTP probe code and catch-all state to status, confidence, and note."""
    if probe.port_blocked:
        base_conf = max(15, 45 - pattern_rank * 3)
        if pattern == "observed":
            return "probable", 80, f"Published email observed; port 25 unreachable ({probe.error})"
        return "port_blocked", base_conf, f"Port 25 blocked/timeout ({probe.error})"

    if probe.code is None:
        return "smtp_error", 10, probe.error or "SMTP connection failed"

    if 200 <= probe.code < 300:
        if is_catch_all:
            if pattern == "observed":
                return "probable", 84, "Observed publicly; domain is catch-all"
            conf = max(35, 72 - pattern_rank * 4)
            return "catch_all", conf, f"SMTP 250 accepted (catch-all domain): {probe.message}"
        if gateway_caution:
            conf = 88 if pattern == "observed" else 82
            return "valid", conf, f"SMTP {probe.code} accepted by security gateway (caution): {probe.message}"
        conf = 99 if pattern == "observed" else 96
        return "valid", conf, f"SMTP {probe.code} mailbox accepted: {probe.message}"

    if 400 <= probe.code < 500:
        return "greylisted", 35, f"SMTP {probe.code} temporary deferral: {probe.message}"

    if 500 <= probe.code < 600:
        return "invalid", 0, f"SMTP {probe.code} rejected: {probe.message}"

    return "smtp_error", 10, f"Unexpected SMTP {probe.code}: {probe.message}"


class EmailVerifier:
    """Performs DNS/MX resolution, catch-all detection, and SMTP RCPT TO verification."""

    def __init__(
        self,
        *,
        helo_domain: str = "verifier.local",
        from_email: str = "verify@verifier.local",
        timeout: float = 8.0,
        delay_seconds: float = 0.4,
        mx_lookup_fn: Callable[[str], list[str]] | None = None,
        smtp_probe_fn: SmtpProbeFn | None = None,
        txt_lookup_fn: Callable[[str], tuple[bool, bool]] | None = None,
    ) -> None:
        self.helo_domain = helo_domain
        self.from_email = from_email
        self.timeout = timeout
        self.delay_seconds = delay_seconds
        self._custom_mx = mx_lookup_fn is not None
        self._mx_lookup_fn = mx_lookup_fn or (lambda dom: lookup_mx_hosts(dom, timeout=5.0))
        self._smtp_probe_fn = smtp_probe_fn or default_smtp_probe
        self._txt_lookup_fn = txt_lookup_fn or (
            (lambda dom: (True, True)) if self._custom_mx else (lambda dom: lookup_spf_and_dmarc(dom))
        )

    async def inspect_domain(self, domain: str) -> DomainVerificationInfo:
        """Check MX records, SPF/DMARC, mail provider, port 25, and double-probe catch-all status."""
        clean_domain = domain.strip().lower().lstrip("@")
        mx_hosts = await asyncio.to_thread(self._mx_lookup_fn, clean_domain)
        if not mx_hosts:
            return DomainVerificationInfo(
                domain=clean_domain,
                mx_valid=False,
                mx_hosts=[],
                provider_hint=None,
                is_catch_all=None,
                port_25_reachable=None,
                diagnostic_note=f"No MX or A mail records found for {clean_domain}.",
            )

        spf_ok, dmarc_ok = await asyncio.to_thread(self._txt_lookup_fn, clean_domain)
        provider = detect_provider_hint(mx_hosts)
        gateway_caution = provider in CAUTION_GATEWAY_PROVIDERS

        probe_emails = [
            f"zxq_nonexistent_{secrets.token_hex(6)}@{clean_domain}",
            f"alex.zznonexistent9471@{clean_domain}",
        ]

        probe_result: SmtpProbeResult | None = None
        for mx_host in mx_hosts[:2]:
            probe_result = await asyncio.to_thread(
                self._smtp_probe_fn,
                mx_host,
                probe_emails[0],
                self.helo_domain,
                self.from_email,
                self.timeout,
            )
            if not probe_result.port_blocked:
                break

        assert probe_result is not None
        if probe_result.port_blocked:
            return DomainVerificationInfo(
                domain=clean_domain,
                mx_valid=True,
                mx_hosts=mx_hosts,
                provider_hint=provider,
                is_catch_all=None,
                port_25_reachable=False,
                spf_valid=spf_ok,
                dmarc_valid=dmarc_ok,
                gateway_caution=gateway_caution,
                diagnostic_note=(
                    f"MX valid ({provider or mx_hosts[0]}), but outbound TCP port 25 is blocked or timed out "
                    f"on this network ({probe_result.error}). Using public web verification + pattern ranking."
                ),
            )

        if probe_result.code is not None and 200 <= probe_result.code < 300:
            return DomainVerificationInfo(
                domain=clean_domain,
                mx_valid=True,
                mx_hosts=mx_hosts,
                provider_hint=provider,
                is_catch_all=True,
                port_25_reachable=True,
                spf_valid=spf_ok,
                dmarc_valid=dmarc_ok,
                gateway_caution=gateway_caution,
                diagnostic_note=(
                    f"MX valid ({provider or mx_hosts[0]}). Domain is CATCH-ALL (accepts nonexistent mailboxes); "
                    "checking public web proof to minimize bounce risk."
                ),
            )

        if probe_result.code is not None and 500 <= probe_result.code < 600:
            # Second realistic fake probe to catch heuristic gibberish filters
            second_probe = await asyncio.to_thread(
                self._smtp_probe_fn,
                mx_hosts[0],
                probe_emails[1],
                self.helo_domain,
                self.from_email,
                self.timeout,
            )
            if second_probe.code is not None and 200 <= second_probe.code < 300:
                return DomainVerificationInfo(
                    domain=clean_domain,
                    mx_valid=True,
                    mx_hosts=mx_hosts,
                    provider_hint=provider,
                    is_catch_all=True,
                    port_25_reachable=True,
                    spf_valid=spf_ok,
                    dmarc_valid=dmarc_ok,
                    gateway_caution=gateway_caution,
                    diagnostic_note=(
                        f"MX valid ({provider or mx_hosts[0]}). Second fake probe accepted (catch-all); "
                        "checking public web proof to minimize bounce risk."
                    ),
                )

            caution_txt = " (gateway caution: relay may accept before internal check)" if gateway_caution else ""
            return DomainVerificationInfo(
                domain=clean_domain,
                mx_valid=True,
                mx_hosts=mx_hosts,
                provider_hint=provider,
                is_catch_all=False,
                port_25_reachable=True,
                spf_valid=spf_ok,
                dmarc_valid=dmarc_ok,
                gateway_caution=gateway_caution,
                diagnostic_note=(
                    f"MX valid ({provider or mx_hosts[0]}). Double catch-all probe rejected fake mailboxes "
                    f"(SMTP {probe_result.code}); live mailbox verification active{caution_txt}."
                ),
            )

        return DomainVerificationInfo(
            domain=clean_domain,
            mx_valid=True,
            mx_hosts=mx_hosts,
            provider_hint=provider,
            is_catch_all=None,
            port_25_reachable=True,
            spf_valid=spf_ok,
            dmarc_valid=dmarc_ok,
            gateway_caution=gateway_caution,
            diagnostic_note=(
                f"MX valid ({provider or mx_hosts[0]}). Catch-all probe inconclusive "
                f"(SMTP {probe_result.code or 'err'}: {probe_result.message or probe_result.error})."
            ),
        )

    async def verify_candidates(
        self,
        candidates: list[EmailCandidate],
        domain_info: DomainVerificationInfo,
        *,
        test_all: bool = False,
    ) -> list[CandidateVerification]:
        """Verify candidate emails for a single contact using domain diagnostics and SMTP."""
        results: list[CandidateVerification] = []
        primary_mx = domain_info.mx_hosts[0] if domain_info.mx_hosts else None

        found_confirmed_valid = False
        already_probed_blocked = False

        for idx, cand in enumerate(candidates):
            syntax_ok = validate_email_syntax(cand.email)
            if not syntax_ok:
                results.append(
                    CandidateVerification(
                        email=cand.email,
                        pattern=cand.pattern,
                        status="invalid",
                        confidence=0,
                        syntax_valid=False,
                        mx_valid=domain_info.mx_valid,
                        mx_host=primary_mx,
                        smtp_message="Invalid email syntax",
                        is_catch_all=domain_info.is_catch_all,
                        provider_hint=domain_info.provider_hint,
                    )
                )
                continue

            if not domain_info.mx_valid or not primary_mx:
                results.append(
                    CandidateVerification(
                        email=cand.email,
                        pattern=cand.pattern,
                        status="invalid",
                        confidence=0,
                        syntax_valid=True,
                        mx_valid=False,
                        mx_host=None,
                        smtp_message="Domain has no MX/A mail records",
                        is_catch_all=domain_info.is_catch_all,
                        provider_hint=domain_info.provider_hint,
                    )
                )
                continue

            if found_confirmed_valid and not test_all:
                results.append(
                    CandidateVerification(
                        email=cand.email,
                        pattern=cand.pattern,
                        status="skipped",
                        confidence=0,
                        syntax_valid=True,
                        mx_valid=True,
                        mx_host=primary_mx,
                        smtp_message="Skipped after verified match",
                        is_catch_all=domain_info.is_catch_all,
                        provider_hint=domain_info.provider_hint,
                    )
                )
                continue

            # Avoid redundant multi-second port 25 timeouts when port 25 is already known unreachable
            if domain_info.port_25_reachable is False or (already_probed_blocked and not test_all):
                if cand.pattern == "observed":
                    status: VerificationStatus = "probable"
                    conf = 80
                    msg = "Observed in search results; port 25 blocked on local network"
                else:
                    status = "port_blocked"
                    conf = max(15, 45 - idx * 3)
                    msg = "Port 25 unreachable on local network; ranked by pattern priority"
                results.append(
                    CandidateVerification(
                        email=cand.email,
                        pattern=cand.pattern,
                        status=status,
                        confidence=conf,
                        syntax_valid=True,
                        mx_valid=True,
                        mx_host=primary_mx,
                        smtp_message=msg,
                        is_catch_all=domain_info.is_catch_all,
                        provider_hint=domain_info.provider_hint,
                    )
                )
                continue

            # For catch-all domains, probe only the top candidate (plus observed) unless test_all=True
            if domain_info.is_catch_all and not test_all and idx > (1 if candidates[0].pattern == "observed" else 0):
                results.append(
                    CandidateVerification(
                        email=cand.email,
                        pattern=cand.pattern,
                        status="catch_all",
                        confidence=max(25, 65 - idx * 4),
                        syntax_valid=True,
                        mx_valid=True,
                        mx_host=primary_mx,
                        smtp_message="Not separately probed (catch-all domain); ranked alternative",
                        is_catch_all=True,
                        provider_hint=domain_info.provider_hint,
                    )
                )
                continue

            if idx > 0 and self.delay_seconds > 0:
                await asyncio.sleep(self.delay_seconds)

            probe = await asyncio.to_thread(
                self._smtp_probe_fn,
                primary_mx,
                cand.email,
                self.helo_domain,
                self.from_email,
                self.timeout,
            )
            # Retry once on secondary MX (or primary after pause) if temporary 4xx greylisting occurs
            if probe.code is not None and 400 <= probe.code < 500:
                await asyncio.sleep(min(1.5, max(0.3, self.delay_seconds)))
                fallback_mx = domain_info.mx_hosts[1] if len(domain_info.mx_hosts) > 1 else primary_mx
                probe = await asyncio.to_thread(
                    self._smtp_probe_fn,
                    fallback_mx,
                    cand.email,
                    self.helo_domain,
                    self.from_email,
                    self.timeout,
                )

            if probe.port_blocked:
                already_probed_blocked = True

            status, conf, msg = _classify_smtp_outcome(
                probe,
                is_catch_all=domain_info.is_catch_all,
                pattern=cand.pattern,
                pattern_rank=idx,
                gateway_caution=domain_info.gateway_caution,
            )
            if status == "valid":
                found_confirmed_valid = True

            results.append(
                CandidateVerification(
                    email=cand.email,
                    pattern=cand.pattern,
                    status=status,
                    confidence=conf,
                    syntax_valid=True,
                    mx_valid=True,
                    mx_host=primary_mx,
                    smtp_code=probe.code,
                    smtp_message=msg,
                    is_catch_all=domain_info.is_catch_all,
                    provider_hint=domain_info.provider_hint,
                )
            )

        return results


def pick_best_candidate(tested: list[CandidateVerification]) -> CandidateVerification | None:
    """Select the highest-confidence candidate verification result for a contact."""
    if not tested:
        return None
    priority = {
        "valid": 6,
        "probable": 5,
        "catch_all": 4,
        "greylisted": 3,
        "port_blocked": 2,
        "smtp_error": 1,
        "skipped": 0,
        "invalid": -1,
    }
    return max(tested, key=lambda item: (priority.get(item.status, 0), item.confidence))


def compute_bounce_risk(
    status: VerificationStatus,
    confidence: int,
    *,
    gateway_caution: bool = False,
    stale_warning: str | None = None,
) -> BounceRisk:
    """Classify expected bounce risk so Cold Mailer can prevent high-risk sends."""
    if status == "valid":
        return "medium" if gateway_caution else "low"
    if status == "probable":
        if stale_warning:
            return "medium"
        return "low" if confidence >= 88 else "medium"
    if status == "catch_all":
        return "medium" if confidence >= 75 else "high"
    return "high"
