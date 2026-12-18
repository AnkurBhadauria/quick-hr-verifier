"""Cold email templating and authenticated SMTP campaign sender."""

from __future__ import annotations

import asyncio
import mimetypes
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app.email_verifier import ROLE_LOCAL_PARTS, validate_email_syntax

PLACEHOLDER_REGEX = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


class MailRecipient(BaseModel):
    """Target contact queued for cold email outreach."""

    name: str = ""
    first_name: str = ""
    email: str
    title: str = ""
    company: str = ""
    verification_status: str = ""
    bounce_risk: str = ""


class SendCampaignRequest(BaseModel):
    """Payload to preview or send a cold email campaign."""

    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    use_ssl: bool = False
    username: str = ""
    password: str = ""
    from_name: str = ""
    from_email: str = ""
    reply_to: str | None = None
    subject_template: str = Field(..., min_length=1, max_length=300)
    body_template: str = Field(..., min_length=1, max_length=20000)
    delay_seconds: float = Field(default=4.0, ge=0.0, le=60.0)
    dry_run: bool = False
    block_high_risk: bool = True
    recipients: list[MailRecipient] = Field(..., min_length=1, max_length=100)


class RecipientSendResult(BaseModel):
    """Per-recipient send status and rendered preview."""

    email: str
    name: str
    company: str
    rendered_subject: str
    rendered_body_preview: str
    status: Literal["queued", "sent", "dry_run", "failed", "skipped"]
    detail: str = ""
    timestamp: str


class SendCampaignState(BaseModel):
    """Live progress and audit log of a cold email campaign."""

    campaign_id: str
    status: Literal["queued", "running", "completed", "failed"]
    dry_run: bool
    total: int
    sent_count: int = 0
    failed_count: int = 0
    current_recipient: str = ""
    logs: list[str] = Field(default_factory=list)
    results: list[RecipientSendResult] = Field(default_factory=list)
    error: str | None = None
    created_at: str
    finished_at: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def render_template(template: str, recipient: MailRecipient) -> str:
    """Substitute {{first_name}}, {{last_name}}, {{full_name}}, {{company}}, {{title}}, {{email}}."""
    full_name = (recipient.name or recipient.first_name or "").strip()
    parts = full_name.split()
    first_name = (recipient.first_name or (parts[0] if parts else "")).strip() or "there"
    last_name = (parts[-1] if len(parts) > 1 else "").strip()

    values = {
        "first_name": first_name,
        "last_name": last_name,
        "full_name": full_name or first_name,
        "name": full_name or first_name,
        "company": (recipient.company or "your team").strip(),
        "title": (recipient.title or "HR / Talent Team").strip(),
        "email": recipient.email.strip(),
    }

    def repl(match: re.Match[str]) -> str:
        key = match.group(1).lower()
        return values.get(key, match.group(0))

    return PLACEHOLDER_REGEX.sub(repl, template)


def build_email_message(
    *,
    from_name: str,
    from_email: str,
    reply_to: str | None,
    to_email: str,
    subject: str,
    body: str,
    attachment_name: str | None = None,
    attachment_bytes: bytes | None = None,
) -> EmailMessage:
    """Construct a standards-compliant EmailMessage with optional file attachment."""
    msg = EmailMessage()
    msg["From"] = f"{from_name} <{from_email}>" if from_name.strip() else from_email
    msg["To"] = to_email
    msg["Subject"] = subject
    if reply_to and reply_to.strip():
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(body)

    if attachment_name and attachment_bytes:
        ctype, encoding = mimetypes.guess_type(attachment_name)
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(
            attachment_bytes,
            maintype=maintype,
            subtype=subtype,
            filename=attachment_name,
        )
    return msg


def _open_smtp_connection(
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
    timeout: float = 20.0,
) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if use_ssl or port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
    if username and password:
        server.login(username, password)
    return server


def test_smtp_credentials(
    *,
    host: str,
    port: int,
    use_ssl: bool,
    username: str,
    password: str,
) -> tuple[bool, str]:
    """Verify SMTP server connectivity and login credentials without sending mail."""
    if not host or not username or not password:
        return False, "SMTP host, username, and password/app-password are required."
    try:
        server = _open_smtp_connection(host, port, use_ssl, username, password)
        server.quit()
        return True, f"Authenticated cleanly to {host}:{port} as {username}."
    except Exception as exc:
        return False, f"SMTP connection/auth failed: {exc}"


SmtpSendBatchFn = Callable[[SendCampaignRequest, list[tuple[MailRecipient, str, str]], str | None, bytes | None], list[tuple[str, bool, str]]]


class ColdMailer:
    """Executes personalized cold email campaigns with rate limiting and dry-run support."""

    def __init__(
        self,
        send_fn: SmtpSendBatchFn | None = None,
        suppressed_fn: Callable[[], dict[str, dict[str, str]]] | None = None,
        on_bounce_fn: Callable[[str, str], object] | None = None,
    ) -> None:
        self._send_fn = send_fn
        self._suppressed_fn = suppressed_fn
        self._on_bounce_fn = on_bounce_fn

    async def run_campaign(
        self,
        request: SendCampaignRequest,
        state: SendCampaignState,
        *,
        attachment_name: str | None = None,
        attachment_bytes: bytes | None = None,
        on_update: Callable[[SendCampaignState], None] | None = None,
    ) -> SendCampaignState:
        """Send (or dry-run preview) personalized messages to all recipients."""

        def log(msg: str) -> None:
            state.logs.append(f"[{_utc_now_iso()[11:19]}] {msg}")
            if on_update:
                on_update(state)

        state.status = "running"
        log(
            f"Starting {'DRY-RUN preview' if request.dry_run else 'live SMTP send'} "
            f"for {len(request.recipients)} recipient(s)."
        )

        try:
            sender_email = (request.from_email or request.username).strip()
            if not request.dry_run:
                if not request.smtp_host or not request.username or not request.password or not sender_email:
                    raise RuntimeError(
                        "SMTP host, username, password (or Gmail App Password), and from_email are required for live sending."
                    )

            suppressed_map = self._suppressed_fn() if self._suppressed_fn else {}

            deduped: list[MailRecipient] = []
            seen_addrs: set[str] = set()
            for r in request.recipients:
                addr = r.email.strip().lower()
                if not addr or addr in seen_addrs:
                    continue
                seen_addrs.add(addr)
                deduped.append(r.model_copy(update={"email": addr}))

            eligible: list[MailRecipient] = []
            for r in deduped:
                subj = render_template(request.subject_template, r)
                body = render_template(request.body_template, r)
                if r.email in suppressed_map:
                    state.results.append(
                        RecipientSendResult(
                            email=r.email,
                            name=r.name,
                            company=r.company,
                            rendered_subject=subj,
                            rendered_body_preview=body[:180],
                            status="skipped",
                            detail=f"Suppressed locally ({suppressed_map[r.email]['reason']})",
                            timestamp=_utc_now_iso(),
                        )
                    )
                    log(f"Suppressed {r.email} (previously bounced/blocked)")
                    continue
                local_part = r.email.split("@", 1)[0] if "@" in r.email else ""
                if request.block_high_risk and local_part in ROLE_LOCAL_PARTS:
                    state.results.append(
                        RecipientSendResult(
                            email=r.email,
                            name=r.name,
                            company=r.company,
                            rendered_subject=subj,
                            rendered_body_preview=body[:180],
                            status="skipped",
                            detail="Blocked generic role address (high bounce/spam risk)",
                            timestamp=_utc_now_iso(),
                        )
                    )
                    log(f"Skipped role address {r.email}")
                    continue
                if request.block_high_risk and not request.dry_run and (
                    r.bounce_risk == "high"
                    or r.verification_status in {"invalid", "port_blocked", "greylisted", "smtp_error"}
                ):
                    state.results.append(
                        RecipientSendResult(
                            email=r.email,
                            name=r.name,
                            company=r.company,
                            rendered_subject=subj,
                            rendered_body_preview=body[:180],
                            status="skipped",
                            detail=f"Blocked by bounce-protection guardrail ({r.verification_status or 'high risk'})",
                            timestamp=_utc_now_iso(),
                        )
                    )
                    log(f"Blocked high-risk recipient {r.email}")
                    continue
                eligible.append(r)

            deduped = eligible
            state.total = len(deduped)

            if self._send_fn is not None and not request.dry_run:
                rendered_items = [
                    (r, render_template(request.subject_template, r), render_template(request.body_template, r))
                    for r in deduped
                ]
                outcomes = await asyncio.to_thread(
                    self._send_fn, request, rendered_items, attachment_name, attachment_bytes
                )
                for (r, subj, body), (_, ok, detail) in zip(rendered_items, outcomes):
                    if ok:
                        state.sent_count += 1
                    else:
                        state.failed_count += 1
                    state.results.append(
                        RecipientSendResult(
                            email=r.email,
                            name=r.name or r.first_name,
                            company=r.company,
                            rendered_subject=subj,
                            rendered_body_preview=body[:180],
                            status="sent" if ok else "failed",
                            detail=detail,
                            timestamp=_utc_now_iso(),
                        )
                    )
                state.status = "completed"
                state.finished_at = _utc_now_iso()
                log(f"Campaign finished: {state.sent_count} sent, {state.failed_count} failed.")
                return state

            smtp_conn: smtplib.SMTP | None = None
            try:
                if not request.dry_run:
                    log(f"Connecting to {request.smtp_host}:{request.smtp_port}...")
                    smtp_conn = await asyncio.to_thread(
                        _open_smtp_connection,
                        request.smtp_host,
                        request.smtp_port,
                        request.use_ssl,
                        request.username,
                        request.password,
                    )
                    log("SMTP authenticated successfully.")

                for idx, recipient in enumerate(deduped):
                    state.current_recipient = recipient.email
                    subject = render_template(request.subject_template, recipient)
                    body = render_template(request.body_template, recipient)

                    if not validate_email_syntax(recipient.email):
                        state.failed_count += 1
                        state.results.append(
                            RecipientSendResult(
                                email=recipient.email,
                                name=recipient.name,
                                company=recipient.company,
                                rendered_subject=subject,
                                rendered_body_preview=body[:180],
                                status="failed",
                                detail="Invalid email syntax",
                                timestamp=_utc_now_iso(),
                            )
                        )
                        log(f"[{idx + 1}/{len(deduped)}] Skipped invalid email {recipient.email}")
                        continue

                    if request.dry_run:
                        state.sent_count += 1
                        state.results.append(
                            RecipientSendResult(
                                email=recipient.email,
                                name=recipient.name,
                                company=recipient.company,
                                rendered_subject=subject,
                                rendered_body_preview=body[:180],
                                status="dry_run",
                                detail="Dry-run preview generated (not transmitted)",
                                timestamp=_utc_now_iso(),
                            )
                        )
                        log(f"[{idx + 1}/{len(deduped)}] Previewed -> {recipient.email}")
                        continue

                    msg = build_email_message(
                        from_name=request.from_name,
                        from_email=sender_email,
                        reply_to=request.reply_to,
                        to_email=recipient.email,
                        subject=subject,
                        body=body,
                        attachment_name=attachment_name,
                        attachment_bytes=attachment_bytes,
                    )

                    try:
                        assert smtp_conn is not None
                        await asyncio.to_thread(smtp_conn.send_message, msg)
                        state.sent_count += 1
                        state.results.append(
                            RecipientSendResult(
                                email=recipient.email,
                                name=recipient.name,
                                company=recipient.company,
                                rendered_subject=subject,
                                rendered_body_preview=body[:180],
                                status="sent",
                                detail="Delivered to SMTP relay",
                                timestamp=_utc_now_iso(),
                            )
                        )
                        log(f"[{idx + 1}/{len(deduped)}] Sent -> {recipient.email}")
                    except smtplib.SMTPServerDisconnected:
                        # Reconnect once and retry
                        smtp_conn = await asyncio.to_thread(
                            _open_smtp_connection,
                            request.smtp_host,
                            request.smtp_port,
                            request.use_ssl,
                            request.username,
                            request.password,
                        )
                        await asyncio.to_thread(smtp_conn.send_message, msg)
                        state.sent_count += 1
                        state.results.append(
                            RecipientSendResult(
                                email=recipient.email,
                                name=recipient.name,
                                company=recipient.company,
                                rendered_subject=subject,
                                rendered_body_preview=body[:180],
                                status="sent",
                                detail="Delivered to SMTP relay (after reconnect)",
                                timestamp=_utc_now_iso(),
                            )
                        )
                        log(f"[{idx + 1}/{len(deduped)}] Sent (reconnected) -> {recipient.email}")
                    except Exception as exc:
                        err_text = str(exc)
                        if self._on_bounce_fn and (
                            isinstance(exc, smtplib.SMTPRecipientsRefused)
                            or any(code in err_text for code in ("550", "551", "553"))
                        ):
                            self._on_bounce_fn(recipient.email, f"SMTP permanent bounce: {err_text[:120]}")
                        state.failed_count += 1
                        state.results.append(
                            RecipientSendResult(
                                email=recipient.email,
                                name=recipient.name,
                                company=recipient.company,
                                rendered_subject=subject,
                                rendered_body_preview=body[:180],
                                status="failed",
                                detail=err_text,
                                timestamp=_utc_now_iso(),
                            )
                        )
                        log(f"[{idx + 1}/{len(deduped)}] Failed -> {recipient.email}: {err_text}")

                    if idx < len(deduped) - 1 and request.delay_seconds > 0:
                        await asyncio.sleep(request.delay_seconds)
            finally:
                if smtp_conn is not None:
                    try:
                        await asyncio.to_thread(smtp_conn.quit)
                    except Exception:
                        pass

            state.current_recipient = ""
            state.status = "completed"
            state.finished_at = _utc_now_iso()
            log(f"Campaign completed: {state.sent_count} succeeded, {state.failed_count} failed.")
            return state
        except Exception as exc:
            state.status = "failed"
            state.error = str(exc)
            state.finished_at = _utc_now_iso()
            log(f"Campaign failed: {exc}")
            return state
