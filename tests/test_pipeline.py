"""End-to-end pipeline and FastAPI endpoint tests."""

from __future__ import annotations

from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

from app.email_verifier import EmailVerifier, SmtpProbeResult
from app.exporter import export_job_to_csv
from app.main import app
from app.models import PipelineJobRequest, PipelineJobState, SearchResult
from app.pipeline import HRMailPipeline
from app.sheets_sync import build_sheet_payload


class EndToEndMockSearch:
    async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
        if "official website" in query:
            return [
                SearchResult(
                    title="Nimbus Labs",
                    link="https://www.nimbuslabs.io/",
                    snippet="Nimbus Labs official homepage",
                    query=query,
                )
            ]
        if "careers OR jobs" in query or "email format" in query:
            return []

        if '"HR" OR "Human Resources"' in query:
            people = [
                ("Alice Cooper", "HR Manager"),
                ("Brian Hall", "Human Resources Lead"),
                ("Chloe Young", "HR Business Partner"),
                ("Daniel King", "HR Specialist"),
                ("Eva Wright", "HR Director"),
            ]
        elif '"Recruiter" OR "Talent Acquisition"' in query:
            people = [
                ("Farah Patel", "Technical Recruiter"),
                ("George Adams", "Talent Acquisition Manager"),
                ("Hannah Scott", "Senior Recruiter"),
                ("Ian Baker", "Recruiting Lead"),
                ("Julia Nelson", "Talent Partner"),
                ("Kevin Carter", "People & Talent Recruiter"),
            ]
        else:
            people = []

        return [
            SearchResult(
                title=f"{name} - {role} - Nimbus Labs | LinkedIn",
                link=f"https://www.linkedin.com/in/{name.lower().replace(' ', '-')}",
                snippet=f"{role} at Nimbus Labs.",
                query=query,
            )
            for name, role in people
        ]


@pytest.mark.asyncio
async def test_full_pipeline_finds_10_plus_hrs_and_learns_company_pattern(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "nimbuslabs.io")

    probed_emails: list[str] = []

    def fake_probe(mx_host: str, email: str, helo: str, sender: str, timeout: float) -> SmtpProbeResult:
        probed_emails.append(email)
        if email.startswith("zxq_nonexistent_"):
            return SmtpProbeResult(code=550, message="5.1.1 No such user")
        # Company pattern is flast@nimbuslabs.io
        local = email.split("@")[0]
        if local in {
            "acooper", "bhall", "cyoung", "dking", "ewright",
            "fpatel", "gadams", "hscott", "ibaker", "jnelson", "kcarter",
        }:
            return SmtpProbeResult(code=250, message="2.1.5 OK")
        return SmtpProbeResult(code=550, message="5.1.1 No such user")

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx.nimbuslabs.io"] if dom == "nimbuslabs.io" else [],
        smtp_probe_fn=fake_probe,
    )
    pipeline = HRMailPipeline(search_client=EndToEndMockSearch(), verifier=verifier)

    req = PipelineJobRequest(company_name="Nimbus Labs", min_hr_count=10)
    job = PipelineJobState(
        job_id="test-job",
        company_name="Nimbus Labs",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)

    assert final.status == "completed"
    assert final.domain_discovery is not None
    assert final.domain_discovery.primary_domain == "nimbuslabs.io"
    assert final.hr_contacts_found >= 10
    assert final.verified_count == 11
    assert final.detected_company_pattern == "flast"
    assert all(r.status == "valid" for r in final.results)
    assert final.results[0].best_email == "acooper@nimbuslabs.io"

    # Once contact 1 confirmed flast, subsequent contacts should probe flast first (1 probe each)
    # 2 catch-all probes + 3 probes for contact 1 (first.last, firstlast, flast) + 10*1 probes = 15
    assert len(probed_emails) == 15
    assert all(r.bounce_risk == "low" for r in final.results)

    csv_text = export_job_to_csv(final)
    assert "acooper@nimbuslabs.io" in csv_text
    assert "Nimbus Labs" in csv_text
    assert "linkedin_url" in csv_text.splitlines()[0]
    assert "https://www.linkedin.com/in/alice-cooper" in csv_text
    assert final.results[0].contact.linkedin_url == "https://www.linkedin.com/in/alice-cooper"


def test_web_api_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CSE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CSE_CX", raising=False)
    # Prevent load_dotenv from reading a developer's local .env during test
    monkeypatch.setattr("app.config.load_dotenv", lambda **kwargs: False)

    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "HR Mail Finder" in home.text
    assert "<span>Quick</span>" in home.text
    assert "Ankur Bhadauria" in home.text
    assert "https://www.linkedin.com/in/ankur77/" in home.text
    assert "no-store" in home.headers.get("cache-control", "")
    assert 'id="searchModeSwitch"' in home.text
    assert 'id="hrDirectHeroInput"' in home.text
    assert '<input id="companyName" type="text" placeholder=' in home.text
    assert "required" not in home.text.split('id="companyName"', 1)[1].split(">", 1)[0]

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert cfg.json()["active_provider"] is None
    assert cfg.json()["owner_linkedin_url"] == "https://www.linkedin.com/in/ankur77/"

    bad_job = client.post("/api/jobs", json={"company_name": "Acme"})
    assert bad_job.status_code == 400
    assert "No Search API credentials" in bad_job.json()["detail"]


def test_web_api_job_lifecycle_and_export(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: object,
) -> None:
    import time
    from pathlib import Path

    tmp_dir = Path(str(tmp_path))
    monkeypatch.setattr("app.history_store.HISTORY_JSON_PATH", tmp_dir / "hist.json")
    monkeypatch.setattr("app.history_store.HISTORY_CSV_PATH", tmp_dir / "hist.csv")
    monkeypatch.setattr(
        "app.main.save_job_to_history",
        lambda job, **kw: {"job_id": job.job_id},
    )
    monkeypatch.setattr("app.config.load_dotenv", lambda **kwargs: False)
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "nimbuslabs.io")
    monkeypatch.setattr("app.main.GoogleSearchClient", lambda creds: EndToEndMockSearch())
    monkeypatch.setattr(
        "app.main.EmailVerifier",
        lambda **kwargs: EmailVerifier(
            delay_seconds=0.0,
            mx_lookup_fn=lambda dom: ["mx.nimbuslabs.io"] if dom == "nimbuslabs.io" else [],
            smtp_probe_fn=lambda mx, email, helo, sender, t: SmtpProbeResult(
                code=550 if email.startswith("zxq_nonexistent_") else (250 if email.startswith("acooper@") else 550),
                message="OK",
            ),
        ),
    )

    with TestClient(app) as client:
        resp = client.post(
            "/api/jobs",
            json={
                "company_name": "Nimbus Labs",
                "min_hr_count": 10,
                "search_provider": "serper",
                "serper_api_key": "fake-key",
            },
        )
        assert resp.status_code == 200
        job_id = resp.json()["job_id"]

        final_state = None
        for _ in range(40):
            poll = client.get(f"/api/jobs/{job_id}")
            assert poll.status_code == 200
            data = poll.json()
            if data["status"] in ("completed", "failed"):
                final_state = data
                break
            time.sleep(0.05)

        assert final_state is not None
        assert final_state["status"] == "completed"
        assert final_state["hr_contacts_found"] >= 10

        csv_resp = client.get(f"/api/jobs/{job_id}/export?format=csv")
        assert csv_resp.status_code == 200
        assert "acooper@nimbuslabs.io" in csv_resp.text

        json_resp = client.get(f"/api/jobs/{job_id}/export?format=json")
        assert json_resp.status_code == 200
        assert json_resp.json()["company_name"] == "Nimbus Labs"

        single_bad = client.post("/api/verify-single", json={"email": "not-an-email"})
        assert single_bad.status_code == 200
        assert single_bad.json()["result"]["status"] == "invalid"

        # Submitting ONLY hr_linkedin_url (no company_name) must be accepted cleanly
        direct_resp = client.post(
            "/api/jobs",
            json={
                "company_name": "",
                "hr_linkedin_url": "https://www.linkedin.com/in/alice-cooper",
                "only_direct_hr": True,
                "search_provider": "serper",
                "serper_api_key": "fake-key",
            },
        )
        assert direct_resp.status_code == 200
        assert direct_resp.json()["job_id"]


@pytest.mark.asyncio
async def test_catch_all_domain_upgrades_candidate_confirmed_via_web(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "zomato.com")

    class CatchAllWebSearch:
        async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
            if "email format" in query:
                return [
                    SearchResult(
                        title="Zomato Email Format",
                        link="https://rocketreach.co/zomato-email-format",
                        snippet="Most common Zomato email format is [first].[last] (ex. jane.doe@zomato.com).",
                    )
                ]
            if query == "Pankhuri Muchhal Zomato email":
                return [
                    SearchResult(
                        title="Pankhuri Muchhal Email | Zomato",
                        link="https://contactout.com/pankhuri-muchhal",
                        snippet="Email Pankhuri Muchhal at pankhuri.muchhal@zomato.com.",
                    )
                ]
            if "LinkedIn" in query or "linkedin.com" in query:
                return [
                    SearchResult(
                        title="Pankhuri Muchhal - People and Operations at Zomato | LinkedIn",
                        link="https://in.linkedin.com/in/pankhuri-muchhal",
                        snippet="People and Operations at Zomato",
                    )
                ]
            return []

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["aspmx.l.google.com"] if dom == "zomato.com" else [],
        smtp_probe_fn=lambda mx, email, helo, sender, t: SmtpProbeResult(code=250, message="2.1.5 OK"),
    )
    pipeline = HRMailPipeline(search_client=CatchAllWebSearch(), verifier=verifier)
    req = PipelineJobRequest(
        company_name="Zomato",
        min_hr_count=1,
        verify_catch_all_via_web=True,
    )
    job = PipelineJobState(
        job_id="catchall-job",
        company_name="Zomato",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)
    assert final.status == "completed"
    assert len(final.results) == 1
    assert final.results[0].best_email == "pankhuri.muchhal@zomato.com"
    assert final.results[0].status == "probable"
    assert final.results[0].confidence == 92
    assert final.results[0].contact.linkedin_url == "https://www.linkedin.com/in/pankhuri-muchhal"


@pytest.mark.asyncio
async def test_pipeline_company_linkedin_url_and_sheets_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "connectwise.com")
    seen_queries: list[str] = []

    class LinkedInGuidedSearch:
        async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
            seen_queries.append(query)
            if "official website" in query or "site:linkedin.com/company/" in query:
                return [
                    SearchResult(
                        title="ConnectWise | LinkedIn",
                        link="https://www.connectwise.com/",
                        snippet="ConnectWise software platform",
                    )
                ]
            if "connectwise" in query.lower() or "ConnectWise" in query:
                return [
                    SearchResult(
                        title="Priya Sharma - Talent Acquisition Lead - ConnectWise | LinkedIn",
                        link="https://in.linkedin.com/in/priya-sharma-cw",
                        snippet="Talent Acquisition Lead at ConnectWise",
                    )
                ]
            return []

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx.connectwise.com"] if dom == "connectwise.com" else [],
        smtp_probe_fn=lambda mx, email, helo, sender, t: SmtpProbeResult(
            code=550 if email.startswith("zxq_nonexistent_") else (250 if email.startswith("priya.sharma@") else 550),
            message="OK",
        ),
    )
    pipeline = HRMailPipeline(search_client=LinkedInGuidedSearch(), verifier=verifier)
    req = PipelineJobRequest(
        company_name="ConnectWise",
        company_linkedin_url="https://www.linkedin.com/company/connectwise/",
        min_hr_count=1,
    )
    job = PipelineJobState(
        job_id="li-job",
        company_name="ConnectWise",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)
    assert final.status == "completed"
    assert any("site:linkedin.com/company/connectwise" in q for q in seen_queries)
    assert len(final.results) == 1
    assert final.results[0].contact.linkedin_url == "https://www.linkedin.com/in/priya-sharma-cw"

    sheet_payload = build_sheet_payload(final)
    assert sheet_payload["contacts"][0]["linkedin_url"] == "https://www.linkedin.com/in/priya-sharma-cw"


@pytest.mark.asyncio
async def test_direct_hr_linkedin_url_only_infers_company_and_verifies_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "finflow.io")

    class DirectProfileSearch:
        async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
            if query == "site:linkedin.com/in/ananya-sen-4455":
                return [
                    SearchResult(
                        title="Ananya Sen - Technical Recruiter at FinFlow | LinkedIn",
                        link="https://www.linkedin.com/in/ananya-sen-4455",
                        snippet="Experience: FinFlow · Location: Bengaluru",
                    )
                ]
            if "official website" in query and "FinFlow" in query:
                return [
                    SearchResult(
                        title="FinFlow",
                        link="https://finflow.io/",
                        snippet="FinFlow official site",
                    )
                ]
            return []

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx.finflow.io"] if dom == "finflow.io" else [],
        smtp_probe_fn=lambda mx, email, helo, sender, t: SmtpProbeResult(
            code=550 if email.startswith("zxq_nonexistent_") else (250 if email == "ananya.sen@finflow.io" else 550),
            message="2.1.5 OK",
        ),
    )
    pipeline = HRMailPipeline(search_client=DirectProfileSearch(), verifier=verifier)
    req = PipelineJobRequest(
        company_name="",
        hr_linkedin_url="https://in.linkedin.com/in/ananya-sen-4455",
    )
    job = PipelineJobState(
        job_id="direct-hr-only",
        company_name="LinkedIn Direct Lookup",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)
    assert final.status == "completed"
    assert final.company_name == "FinFlow"
    assert final.domain_discovery is not None
    assert final.domain_discovery.primary_domain == "finflow.io"
    assert len(final.results) == 1
    assert final.results[0].contact.full_name == "Ananya Sen"
    assert final.results[0].contact.linkedin_url == "https://www.linkedin.com/in/ananya-sen-4455"
    assert final.results[0].best_email == "ananya.sen@finflow.io"
    assert final.results[0].status == "valid"


@pytest.mark.asyncio
async def test_direct_hr_linkedin_url_combined_with_company_puts_direct_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "nimbuslabs.io")

    class HybridMockSearch(EndToEndMockSearch):
        async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
            if query == "site:linkedin.com/in/priya-nair-77":
                return [
                    SearchResult(
                        title="Priya Nair - Head of People - Nimbus Labs | LinkedIn",
                        link="https://www.linkedin.com/in/priya-nair-77",
                        snippet="Head of People at Nimbus Labs.",
                    )
                ]
            return await super().search(query, num=num, page=page)

    valid_locals = {
        "pnair", "acooper", "bhall", "cyoung", "dking", "ewright",
        "fpatel", "gadams", "hscott", "ibaker", "jnelson", "kcarter",
    }
    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx.nimbuslabs.io"] if dom == "nimbuslabs.io" else [],
        smtp_probe_fn=lambda mx, email, helo, sender, t: SmtpProbeResult(
            code=550 if email.startswith("zxq_nonexistent_") else (250 if email.split("@")[0] in valid_locals else 550),
            message="2.1.5 OK",
        ),
    )
    pipeline = HRMailPipeline(search_client=HybridMockSearch(), verifier=verifier)
    req = PipelineJobRequest(
        company_name="Nimbus Labs",
        hr_linkedin_url="https://www.linkedin.com/in/priya-nair-77",
        min_hr_count=10,
    )
    job = PipelineJobState(
        job_id="direct-plus-search",
        company_name="Nimbus Labs",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)
    assert final.status == "completed"
    assert len(final.results) == 12
    assert final.results[0].contact.full_name == "Priya Nair"
    assert final.results[0].best_email == "pnair@nimbuslabs.io"
    assert final.results[0].contact.linkedin_url == "https://www.linkedin.com/in/priya-nair-77"

    with pytest.raises(Exception):
        PipelineJobRequest(company_name="   ")


@pytest.mark.asyncio
async def test_direct_hr_linkedin_url_tests_all_email_combinations_automatically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.domain_finder.has_mx_record", lambda dom: dom == "acmecorp.io")
    probed: list[str] = []

    class DirectComboSearch:
        async def search(self, query: str, *, num: int = 10, page: int = 1) -> list[SearchResult]:
            if query == "site:linkedin.com/in/neha-gupta-10":
                return [
                    SearchResult(
                        title="Neha Gupta - HR Manager - AcmeCorp | LinkedIn",
                        link="https://www.linkedin.com/in/neha-gupta-10",
                        snippet="Experience: AcmeCorp",
                    )
                ]
            if "official website" in query and "AcmeCorp" in query:
                return [
                    SearchResult(
                        title="AcmeCorp",
                        link="https://acmecorp.io/",
                        snippet="AcmeCorp",
                    )
                ]
            return []

    verifier = EmailVerifier(
        delay_seconds=0.0,
        mx_lookup_fn=lambda dom: ["mx.acmecorp.io"] if dom == "acmecorp.io" else [],
        smtp_probe_fn=lambda mx, email, helo, sender, t: (
            probed.append(email)
            or SmtpProbeResult(
                code=550
                if email.startswith("zxq_nonexistent_")
                else (250 if email == "neha_gupta@acmecorp.io" else 550),
                message="2.1.5 OK",
            )
        ),
    )
    pipeline = HRMailPipeline(search_client=DirectComboSearch(), verifier=verifier)
    req = PipelineJobRequest(
        hr_linkedin_url="https://www.linkedin.com/in/neha-gupta-10",
        only_direct_hr=True,
    )
    job = PipelineJobState(
        job_id="direct-all-combos",
        company_name="LinkedIn Direct Lookup",
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    final = await pipeline.run(req, job)
    assert final.status == "completed"
    assert final.results[0].best_email == "neha_gupta@acmecorp.io"
    assert final.results[0].best_pattern == "first_last"
    assert len(probed) >= 14  # double catch-all + all non-middle-name combinations tested

