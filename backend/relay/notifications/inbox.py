"""Answers to Relay's emails, read over IMAP. With Gmail: the same address and app password as sending.

The mailbox is opened read-only and nothing in it changes. Of every new mail Relay
reads the address lines. It opens only those sent to one of its own reply addresses,
such as relay+r4f…@gmail.com.
"""

from __future__ import annotations

import html
import imaplib
import re
import ssl
from collections.abc import Iterator
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses

from relay.conversation.ordinary import ALSO_NAMES, WORD, ordinary
from relay.core.text import canonical
from relay.notifications.mailer import SENDER_NAME

NEWEST = 60  # mails looked at in one go
DAYS = 2  # an older answer is no longer about this delivery
LARGEST = 200_000  # bytes read of one mail: the text comes before the attachments
TAG = re.compile(r"\+(r[0-9a-f]{20})@", re.I)


class Inbox:
    def __init__(self, host: str, user: str, password: str, *, port: int = 993, tls: ssl.SSLContext | None = None):
        self.host, self.port, self.user, self.password = host, port, user, password
        self.tls = tls or ssl.create_default_context()

    def address(self, tag: str) -> str:
        """Mail to name+anything@domain arrives in the mailbox name@domain."""
        name, _, domain = self.user.rpartition("@")
        return f"{name}+{tag}@{domain}"

    def answers(self, after: int, now: datetime) -> Iterator[tuple[int, str | None, EmailMessage | None]]:
        """Every new mail, oldest first: (its number, the tag it was sent to, the mail).
        A mail that is not for Relay has neither, and stays closed."""
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        day = now - timedelta(days=DAYS)
        with imaplib.IMAP4_SSL(self.host, self.port, timeout=8, ssl_context=self.tls) as box:
            box.login(self.user, self.password)
            box.select("INBOX", readonly=True)
            _, found = box.uid("SEARCH", "SINCE", f"{day.day:02d}-{months[day.month - 1]}-{day.year}")
            new = sorted(n for n in map(int, (found[0] or b"").split()) if n > after)[-NEWEST:]
            heads = self._read(box, new, "BODY.PEEK[HEADER.FIELDS (TO CC DELIVERED-TO)]") if new else {}
            for number in sorted(heads):
                tag = TAG.search(" ".join(str(value) for value in heads[number].values()))
                mail = self._read(box, [number], f"BODY.PEEK[]<0.{LARGEST}>").get(number) if tag else None
                yield number, tag and tag[1].lower(), mail

    @staticmethod
    def _read(box: imaplib.IMAP4, numbers: list[int], part: str) -> dict[int, EmailMessage]:
        _, data = box.uid("FETCH", ",".join(map(str, numbers)), f"({part})")
        read = {}
        for item, after in zip(data, [*data[1:], b""], strict=True):  # (b"1 (UID 7 BODY[…] {24}", the bytes), b")"
            if isinstance(item, tuple):
                number = re.search(rb"UID (\d+)", item[0] + b" " + (after if isinstance(after, bytes) else b""))
                if number:
                    read[int(number[1])] = message_from_bytes(item[1], policy=policy.default)
        return read


def sender(mail: EmailMessage) -> str:
    return next((address for _, address in getaddresses([str(mail.get("From", ""))])), "")


def automatic(mail: EmailMessage) -> bool:
    """An out-of-office note or a delivery report is not the customer speaking."""
    return (
        str(mail.get("Auto-Submitted", "no")).strip().lower() != "no"
        or str(mail.get("Precedence", "")).strip().lower() in ("bulk", "junk", "list", "auto_reply")
        or any(name in mail for name in ("X-Autoreply", "X-Autorespond", "X-Auto-Response-Suppress"))
        and "In-Reply-To" not in mail
    )


_TAGS = re.compile(r"(?is)<(style|script|head|title)\b.*?</\1>|<blockquote\b.*|<div[^>]+(?:gmail_quote|appendonsend|divRplyFwdMsg).*")
_LINE_END = re.compile(r"(?i)<br\s*/?>|</(?:p|div|li|tr|h\d)>")
_SIGNATURE = re.compile(r"--\s?|_{8,}|-{3,}.*(?:original|forwarded).*", re.I)
_DEVICE = re.compile(r"(?:sent (?:from|via|with)|get outlook)\b.{0,60}", re.I)
_DATED = re.compile(r"\b20\d\d\b.*\d{1,2}[:.]\d{2}")
_GOODBYE = re.compile(
    r"(?:(?:many )?thanks|thank you|thanks (?:and|&) regards|(?:best|kind|warm|with)? ?regards|cheers|yours \w+|dhanyavaad|shukriya"
    r"|धन्यवाद|शुक्रिया|நன்றி|ధన్యవాదాలు|ಧನ್ಯವಾದಗಳು|നന്ദി|ধন্যবাদ|ধন্যবাদ|આભાર|ਧੰਨਵਾਦ|ଧନ୍ୟବାଦ|شکریہ)[\s,.!।]*",
    re.I,
)


def own_words(mail: EmailMessage, mailbox: str) -> str:
    """What the customer typed: without the quoted mail below it, the signature and the closing words."""
    try:
        body = mail.get_body(("plain", "html"))
        text = body.get_content() if body else ""
    except (LookupError, AttributeError, UnicodeError):  # an unknown alphabet or a broken part
        return ""
    if body and body.get_content_subtype() == "html":
        text = html.unescape(re.sub(r"<[^>]+>", "", _LINE_END.sub("\n", _TAGS.sub("", text))))
    name, _, domain = mailbox.partition("@")
    quoted = re.compile(rf"{re.escape(name)}(?:\+\w+)?@{re.escape(domain)}", re.I)
    lines: list[str] = []
    for line in text.replace("\xa0", " ").splitlines():
        line = line.strip()
        if line.startswith(">") or _SIGNATURE.fullmatch(line):
            break
        if quoted.search(line):  # "On Fri, 25 Dec 2026 at 17:31, Dellivery Relay <…> wrote:", in any language
            if lines and (_DATED.search(lines[-1]) or SENDER_NAME in lines[-1]):
                lines.pop()  # the same sentence, broken over two lines
            break
        if not _DEVICE.fullmatch(line):
            lines.append(line)
    lines = [line for line in lines if line]
    for i, line in enumerate(lines[1:], 1):
        names = WORD.findall(canonical(" ".join(lines[i + 1 :])).casefold())
        if _GOODBYE.fullmatch(line) and len(names) <= 12 and not any(ordinary(word) and word not in ALSO_NAMES for word in names):
            return "\n".join(lines[:i])  # "Thanks, Asha Rao": but never "Thanks" and then a wish
    return "\n".join(lines)
