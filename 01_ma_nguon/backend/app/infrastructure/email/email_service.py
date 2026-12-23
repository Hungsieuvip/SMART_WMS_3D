"""Email delivery service supporting configurable SMTP and non-production DevEmailSink."""

from __future__ import annotations

import asyncio
import json
import smtplib
import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from app.core.config import get_settings


class DevEmailSink:
    """Thread-safe + multi-process-safe development email capture sink (strictly disabled in production)."""

    def __init__(self, max_items: int = 200) -> None:
        self._lock = threading.Lock()
        self._buffer: deque[dict[str, Any]] = deque(maxlen=max_items)

    def _sink_dir(self) -> Path | None:
        settings = get_settings()
        raw_dir = settings.effective_dev_email_sink_dir
        if not raw_dir:
            return None
        path = Path(raw_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def record(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> dict[str, Any]:
        settings = get_settings()
        if settings.is_production or not settings.effective_dev_email_sink:
            raise RuntimeError("DevEmailSink is strictly disabled in production or when sink is off.")

        now = datetime.now(UTC)
        item = {
            "id": uuid.uuid4().hex,
            "to_email": to_email,
            "subject": subject,
            "html_body": html_body,
            "text_body": text_body,
            "sent_at": now.isoformat(),
        }
        with self._lock:
            self._buffer.appendleft(item)
            sink_dir = self._sink_dir()
            if sink_dir is not None:
                fname = f"{now.strftime('%Y%m%dT%H%M%S%f')}_{item['id']}.json"
                (sink_dir / fname).write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        return item

    def list_emails(self, *, recipient: str | None = None) -> list[dict[str, Any]]:
        settings = get_settings()
        if settings.is_production or not settings.effective_dev_email_sink:
            return []

        norm_recipient = recipient.strip().lower() if recipient else None
        with self._lock:
            sink_dir = self._sink_dir()
            if sink_dir is not None:
                items: list[dict[str, Any]] = []
                for fpath in sorted(sink_dir.glob("*.json"), reverse=True):
                    try:
                        data = json.loads(fpath.read_text(encoding="utf-8"))
                        items.append(data)
                    except (OSError, json.JSONDecodeError):
                        continue
            else:
                items = list(self._buffer)

        if norm_recipient:
            items = [i for i in items if str(i.get("to_email", "")).strip().lower() == norm_recipient]
        return items

    def clear(self) -> int:
        with self._lock:
            count = len(self._buffer)
            self._buffer.clear()
            sink_dir = self._sink_dir()
            if sink_dir is not None and sink_dir.exists():
                for fpath in sink_dir.glob("*.json"):
                    try:
                        fpath.unlink()
                        count += 1
                    except OSError:
                        pass
        return count


dev_email_sink = DevEmailSink()


def _send_via_smtp_sync(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST is not configured.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if settings.smtp_use_ssl:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            if settings.smtp_use_tls:
                server.starttls()
                server.ehlo()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)


async def send_email(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> str:
    """Deliver email via SMTP if configured, otherwise via non-production DevEmailSink."""
    settings = get_settings()
    mode = settings.email_delivery_mode.strip().lower()

    if mode == "disabled":
        return "disabled"

    if settings.smtp_host and mode in ("auto", "smtp"):
        await asyncio.to_thread(
            _send_via_smtp_sync,
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )
        return "smtp"

    if not settings.is_production and settings.effective_dev_email_sink and mode in ("auto", "dev_sink"):
        dev_email_sink.record(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )
        return "dev_sink"

    return "disabled"
