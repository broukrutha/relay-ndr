"""Email through any SMTP server. With Gmail: the address and an app password."""

from __future__ import annotations

import html
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate

from relay.notifications.delivery import Gone, Rejected, TryLater

SENDER_NAME = "Dellivery Relay"
PAGE = """<!doctype html><html><body style="margin:0;padding:24px;background:#faf7f1;font:16px/1.55 system-ui,sans-serif;color:#1e2a26">
<div style="max-width:520px;margin:0 auto;padding:26px 28px;background:#fffefb;border-radius:10px">
<p dir="auto" style="margin:0 0 4px;font-size:14px;color:#5c6560">{heading}</p>
<p dir="auto" style="margin:0 0 20px;font-size:18px;white-space:pre-wrap">{text}</p>{button}
<p dir="auto" style="margin:22px 0 0;padding-top:14px;border-top:1px solid #e8e1d3;font-size:13px;color:#5c6560">{footer}</p>
</div></body></html>"""
BUTTON = (
    '<a href="{url}" style="display:inline-block;padding:11px 20px;border-radius:6px;background:#0d5647;'
    'color:#fff;font-weight:600;text-decoration:none">{label}</a>'
)


class Mailer:
    def __init__(
        self, host: str, port: int, user: str, password: str, sender: str, *, tls: ssl.SSLContext | None = None
    ):
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender
        self.tls = tls or ssl.create_default_context()

    def _connect(self) -> smtplib.SMTP:
        if self.port == 465:
            return smtplib.SMTP_SSL(self.host, self.port, timeout=12, context=self.tls)
        server = smtplib.SMTP(self.host, self.port, timeout=12)
        try:
            server.starttls(context=self.tls)  # never send the password in clear
        except BaseException:
            server.close()
            raise
        return server

    def send(
        self,
        to: str,
        subject: str,
        text: str,
        *,
        heading: str,
        footer: str,
        reference: str,
        url: str | None = None,
        label: str = "",
        unsubscribe: str | None = None,
        unsubscribe_label: str = "Stop these emails",
        reply_to: str | None = None,
        thread: str | None = None,
    ) -> None:
        mail = EmailMessage()
        mail["From"] = formataddr((SENDER_NAME, self.sender))
        mail["To"] = to
        mail["Subject"] = " ".join(subject.split())[:150]
        mail["Date"] = formatdate()
        # The same reference on a repeated send lets the mailbox drop the copy.
        mail["Message-ID"] = f"<{reference}@{self.sender.rpartition('@')[2]}>"
        mail["Auto-Submitted"] = "auto-generated"
        if reply_to:
            mail["Reply-To"] = formataddr((SENDER_NAME, reply_to))
        if thread:  # the emails of one chat stand together in the mailbox
            mail["References"] = mail["In-Reply-To"] = f"<{thread}@{self.sender.rpartition('@')[2]}>"
        if unsubscribe:
            mail["List-Unsubscribe"] = f"<{unsubscribe}>"
            mail["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        lines = [heading, "", text, *(["", f"{label}: {url}"] if url else []), "", footer]
        if unsubscribe:
            lines.append(f"{unsubscribe_label}: {unsubscribe}")
        mail.set_content("\n".join(lines))
        stop = f' <a href="{html.escape(unsubscribe)}" style="color:#5c6560">{html.escape(unsubscribe_label)}</a>' if unsubscribe else ""
        mail.add_alternative(
            PAGE.format(
                heading=html.escape(heading),
                text=html.escape(text),
                button=BUTTON.format(url=html.escape(url), label=html.escape(label)) if url else "",
                footer=html.escape(footer) + stop,
            ),
            subtype="html",
        )
        try:
            with self._connect() as server:
                server.login(self.user, self.password)
                server.send_message(mail)
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _ in exc.recipients.values()]
            if codes and all(code >= 500 for code in codes):
                raise Gone("mailbox does not exist") from None
            raise TryLater("recipient deferred") from None
        except smtplib.SMTPAuthenticationError:
            raise Rejected("the mail server refused the sign-in") from None
        except smtplib.SMTPResponseException as exc:
            if 500 <= exc.smtp_code < 600:
                raise Rejected(f"SMTP {exc.smtp_code}") from None
            raise TryLater(f"SMTP {exc.smtp_code}") from None
        except (smtplib.SMTPException, OSError) as exc:
            raise TryLater(type(exc).__name__) from None
