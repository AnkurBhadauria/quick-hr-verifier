"""Application configuration loaded from environment variables and request overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv


@dataclass(frozen=True)
class AppSettings:
    """Runtime settings for Search API providers, SMTP probing, and web server."""

    search_provider: str
    serper_api_key: str
    serpapi_api_key: str
    google_cse_api_key: str
    google_cse_cx: str
    smtp_helo_domain: str
    smtp_from_email: str
    smtp_timeout_seconds: float
    smtp_delay_seconds: float
    host: str
    port: int
    sender_smtp_host: str = "smtp.gmail.com"
    sender_smtp_port: int = 587
    sender_smtp_username: str = ""
    sender_smtp_password: str = ""
    sender_from_name: str = ""
    sender_from_email: str = ""
    google_sheet_id: str = "1mU61oa1rl_uUc9r8KZFf9iNlyIZwiYCmAtUAGdWScGg"
    google_sheets_webhook_url: str = ""
    owner_linkedin_url: str = "https://www.linkedin.com/in/ankur77/"

    def resolve_provider(self, preferred: str | None = None) -> str | None:
        """Return the concrete search provider name or None if no credentials exist."""
        choice = (preferred or self.search_provider or "auto").strip().lower()
        available = {
            "serper": bool(self.serper_api_key),
            "serpapi": bool(self.serpapi_api_key),
            "google_cse": bool(self.google_cse_api_key and self.google_cse_cx),
        }
        if choice != "auto":
            return choice if available.get(choice) else None
        for candidate in ("serper", "serpapi", "google_cse"):
            if available[candidate]:
                return candidate
        return None


def load_settings() -> AppSettings:
    """Load current settings from .env and process environment."""
    load_dotenv(override=True)
    return AppSettings(
        search_provider=os.getenv("SEARCH_PROVIDER", "auto").strip().lower(),
        serper_api_key=os.getenv("SERPER_API_KEY", "").strip(),
        serpapi_api_key=os.getenv("SERPAPI_API_KEY", "").strip(),
        google_cse_api_key=os.getenv("GOOGLE_CSE_API_KEY", "").strip(),
        google_cse_cx=os.getenv("GOOGLE_CSE_CX", "").strip(),
        smtp_helo_domain=os.getenv("SMTP_HELO_DOMAIN", "verifier.local").strip(),
        smtp_from_email=os.getenv("SMTP_FROM_EMAIL", "verify@verifier.local").strip(),
        smtp_timeout_seconds=float(os.getenv("SMTP_TIMEOUT_SECONDS", "8")),
        smtp_delay_seconds=float(os.getenv("SMTP_DELAY_SECONDS", "0.4")),
        host=os.getenv("HOST", "127.0.0.1").strip(),
        port=int(os.getenv("PORT", "8000")),
        sender_smtp_host=os.getenv("SENDER_SMTP_HOST", "smtp.gmail.com").strip(),
        sender_smtp_port=int(os.getenv("SENDER_SMTP_PORT", "587")),
        sender_smtp_username=os.getenv("SENDER_SMTP_USERNAME", "").strip(),
        sender_smtp_password=os.getenv("SENDER_SMTP_PASSWORD", "").strip(),
        sender_from_name=os.getenv("SENDER_FROM_NAME", "").strip(),
        sender_from_email=os.getenv("SENDER_FROM_EMAIL", "").strip(),
        google_sheet_id=os.getenv(
            "GOOGLE_SHEET_ID",
            "1mU61oa1rl_uUc9r8KZFf9iNlyIZwiYCmAtUAGdWScGg",
        ).strip(),
        google_sheets_webhook_url=os.getenv("GOOGLE_SHEETS_WEBHOOK_URL", "").strip(),
        owner_linkedin_url=os.getenv(
            "OWNER_LINKEDIN_URL",
            "https://www.linkedin.com/in/ankur77/",
        ).strip(),
    )
