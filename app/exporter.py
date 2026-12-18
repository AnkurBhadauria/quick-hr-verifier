"""Export pipeline results to CSV and JSON formats."""

from __future__ import annotations

import csv
import io
import json
from app.models import PipelineJobState


def export_job_to_csv(job: PipelineJobState) -> str:
    """Serialize verified HR results from a job into a UTF-8 CSV string."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "company_name",
            "full_name",
            "first_name",
            "last_name",
            "title",
            "best_email",
            "pattern",
            "status",
            "confidence",
            "bounce_risk",
            "stale_warning",
            "is_catch_all",
            "mx_host",
            "provider_hint",
            "source_url",
            "linkedin_url",
            "summary_reason",
            "alternative_candidates",
        ]
    )
    for row in job.results:
        alternatives = "; ".join(
            f"{c.email} [{c.status}]"
            for c in row.candidates_tested
            if c.email != row.best_email and c.status != "invalid"
        )
        writer.writerow(
            [
                row.contact.id,
                job.company_name,
                row.contact.full_name,
                row.contact.first_name,
                row.contact.last_name,
                row.contact.title,
                row.best_email or "",
                row.best_pattern or "",
                row.status,
                row.confidence,
                row.bounce_risk,
                row.stale_warning or "",
                "" if row.is_catch_all is None else str(row.is_catch_all),
                row.mx_host or "",
                row.provider_hint or "",
                row.contact.source_url,
                row.contact.linkedin_url,
                row.summary_reason,
                alternatives,
            ]
        )
    return output.getvalue()


def export_job_to_json(job: PipelineJobState) -> str:
    """Serialize complete job state and verified results into formatted JSON."""
    return json.dumps(job.model_dump(mode="json"), indent=2)
