"""Pydantic data models for the HR email discovery and verification pipeline."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, model_validator

SearchProviderName = Literal["auto", "serper", "serpapi", "google_cse"]
BounceRisk = Literal["low", "medium", "high"]
VerificationStatus = Literal[
    "valid",
    "catch_all",
    "probable",
    "invalid",
    "greylisted",
    "port_blocked",
    "smtp_error",
    "skipped",
]


class SearchResult(BaseModel):
    """Normalized Google search result item."""

    title: str
    link: str
    snippet: str = ""
    query: str = ""


class DomainDiscoveryResult(BaseModel):
    """Detected company email domain(s) and public email patterns."""

    primary_domain: str | None = None
    candidate_domains: list[str] = Field(default_factory=list)
    observed_emails: list[str] = Field(default_factory=list)
    inferred_patterns: list[str] = Field(default_factory=list)
    queries_executed: list[str] = Field(default_factory=list)


class HRContact(BaseModel):
    """Extracted HR / Recruiting contact discovered via search."""

    id: str
    full_name: str
    first_name: str
    middle_name: str = ""
    last_name: str
    title: str = ""
    source_url: str = ""
    linkedin_url: str = ""
    source_snippet: str = ""
    search_query: str = ""
    directly_found_email: str | None = None


class EmailCandidate(BaseModel):
    """Generated candidate email address and its naming pattern."""

    email: str
    pattern: str


class CandidateVerification(BaseModel):
    """Detailed verification outcome for a single candidate email."""

    email: str
    pattern: str
    status: VerificationStatus
    confidence: int = 0
    syntax_valid: bool = False
    mx_valid: bool = False
    mx_host: str | None = None
    smtp_code: int | None = None
    smtp_message: str = ""
    is_catch_all: bool | None = None
    provider_hint: str | None = None


class DomainVerificationInfo(BaseModel):
    """Domain-level MX, mail provider, catch-all, and port 25 diagnostics."""

    domain: str
    mx_valid: bool
    mx_hosts: list[str] = Field(default_factory=list)
    provider_hint: str | None = None
    is_catch_all: bool | None = None
    port_25_reachable: bool | None = None
    spf_valid: bool | None = None
    dmarc_valid: bool | None = None
    gateway_caution: bool = False
    diagnostic_note: str = ""


class VerifiedHRResult(BaseModel):
    """Final per-HR result combining contact info, best email, and tested candidates."""

    contact: HRContact
    best_email: str | None = None
    best_pattern: str | None = None
    status: VerificationStatus
    confidence: int = 0
    bounce_risk: BounceRisk = "high"
    stale_warning: str | None = None
    is_catch_all: bool | None = None
    mx_host: str | None = None
    provider_hint: str | None = None
    summary_reason: str = ""
    candidates_tested: list[CandidateVerification] = Field(default_factory=list)


class PipelineLogEntry(BaseModel):
    """Timestamped progress log entry streamed to the Web UI."""

    timestamp: str
    level: Literal["info", "success", "warning", "error"] = "info"
    step: str
    message: str


class PipelineJobRequest(BaseModel):
    """Request payload to start a pipeline run."""

    company_name: str = Field(default="", max_length=160)
    domain_override: str | None = Field(default=None, max_length=160)
    company_linkedin_url: str | None = Field(default=None, max_length=300)
    hr_linkedin_url: str | None = Field(default=None, max_length=600)
    only_direct_hr: bool = False
    min_hr_count: int = Field(default=10, ge=1, le=50)
    location_hint: str | None = Field(default=None, max_length=100)
    test_all_permutations: bool = False
    verify_catch_all_via_web: bool = True
    minimize_bounces: bool = True
    search_provider: SearchProviderName = "auto"
    serper_api_key: str | None = None
    serpapi_api_key: str | None = None
    google_cse_api_key: str | None = None
    google_cse_cx: str | None = None
    sheets_webhook_url: str | None = None

    @model_validator(mode="after")
    def _validate_target_present(self) -> "PipelineJobRequest":
        if (
            not self.company_name.strip()
            and not (self.company_linkedin_url and self.company_linkedin_url.strip())
            and not (self.hr_linkedin_url and self.hr_linkedin_url.strip())
        ):
            raise ValueError(
                "Provide a company name, company LinkedIn URL, or HR LinkedIn profile URL."
            )
        return self


class PipelineJobState(BaseModel):
    """Live and completed state for a pipeline job."""

    job_id: str
    company_name: str
    status: Literal["queued", "running", "completed", "failed"]
    current_step: str
    progress_percent: int = 0
    logs: list[PipelineLogEntry] = Field(default_factory=list)
    queries_executed: list[str] = Field(default_factory=list)
    domain_discovery: DomainDiscoveryResult | None = None
    domain_verification: DomainVerificationInfo | None = None
    hr_contacts_found: int = 0
    verified_count: int = 0
    detected_company_pattern: str | None = None
    results: list[VerifiedHRResult] = Field(default_factory=list)
    error: str | None = None
    created_at: str
    finished_at: str | None = None
