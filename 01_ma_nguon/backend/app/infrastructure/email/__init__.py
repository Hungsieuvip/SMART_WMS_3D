"""Email templates and delivery infrastructure (SMTP + non-production DevEmailSink)."""

from app.infrastructure.email.email_service import dev_email_sink, send_email
from app.infrastructure.email.templates import render_password_reset_email

__all__ = ["dev_email_sink", "render_password_reset_email", "send_email"]
