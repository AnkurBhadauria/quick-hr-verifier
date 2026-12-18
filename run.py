"""Convenience entry point to start the Local Web UI or run the pipeline from CLI."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uvicorn

from app.config import load_settings
from app.email_verifier import EmailVerifier
from app.exporter import export_job_to_csv
from app.models import PipelineJobRequest, PipelineJobState
from app.pipeline import HRMailPipeline
from app.search_client import GoogleSearchClient, SearchCredentials


async def _run_cli(
    company: str | None,
    domain: str | None,
    min_hr: int,
    location: str | None,
    csv_out: str | None,
    linkedin: str | None = None,
    hr_linkedin: str | None = None,
    only_direct_hr: bool = False,
) -> int:
    settings = load_settings()
    credentials = SearchCredentials.from_settings(settings)
    client = GoogleSearchClient(credentials)
    verifier = EmailVerifier(
        helo_domain=settings.smtp_helo_domain,
        from_email=settings.smtp_from_email,
        timeout=settings.smtp_timeout_seconds,
        delay_seconds=settings.smtp_delay_seconds,
    )
    pipeline = HRMailPipeline(search_client=client, verifier=verifier)
    req = PipelineJobRequest(
        company_name=company or "",
        domain_override=domain,
        company_linkedin_url=linkedin,
        hr_linkedin_url=hr_linkedin,
        only_direct_hr=only_direct_hr,
        min_hr_count=min_hr,
        location_hint=location,
    )
    from datetime import datetime, timezone
    job = PipelineJobState(
        job_id="cli",
        company_name=company or (linkedin or "LinkedIn Direct Lookup"),
        status="queued",
        current_step="Queued",
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    def on_update(state: PipelineJobState) -> None:
        if state.logs:
            last = state.logs[-1]
            print(f"[{last.step}] {last.message}")

    final = await pipeline.run(req, job, on_update=on_update)
    if csv_out:
        with open(csv_out, "w", encoding="utf-8", newline="") as fh:
            fh.write(export_job_to_csv(final))
        print(f"Saved CSV to {csv_out}")
    else:
        print(json.dumps(final.model_dump(mode="json"), indent=2))
    return 0 if final.status == "completed" else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Quick — HR Mail Finder & Local Verifier")
    parser.add_argument("--company", help="Run once in CLI mode for this company name")
    parser.add_argument("--domain", help="Optional explicit company domain (e.g. stripe.com)")
    parser.add_argument("--linkedin", help="Optional company LinkedIn URL (e.g. https://www.linkedin.com/company/stripe/)")
    parser.add_argument("--hr-linkedin", help="Direct HR LinkedIn profile URL (e.g. https://www.linkedin.com/in/jane-doe)")
    parser.add_argument("--only-direct-hr", action="store_true", help="Only verify the provided direct HR LinkedIn URL(s)")
    parser.add_argument("--min-hr", type=int, default=10, help="Minimum HR contacts to find (default: 10)")
    parser.add_argument("--location", help="Optional location hint for Google search")
    parser.add_argument("--csv", help="Optional CSV output path in CLI mode")
    parser.add_argument("--host", help="Web server host (default from .env or 127.0.0.1)")
    parser.add_argument("--port", type=int, help="Web server port (default from .env or 8000)")
    args = parser.parse_args()

    if args.company or args.hr_linkedin or args.linkedin:
        sys.exit(
            asyncio.run(
                _run_cli(
                    args.company,
                    args.domain,
                    args.min_hr,
                    args.location,
                    args.csv,
                    args.linkedin,
                    args.hr_linkedin,
                    args.only_direct_hr,
                )
            )
        )

    settings = load_settings()
    host = args.host or settings.host
    port = args.port or settings.port
    print(f"Starting Quick — HR Mail Finder & Verifier Web UI at http://{host}:{port}")
    uvicorn.run("app.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
