from __future__ import annotations

import html
import re
import smtplib
import ssl
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from typing import TYPE_CHECKING, Any

from .models import (
    SPONSORSHIP_EXCLUDED,
    SPONSORSHIP_OFFERED,
    SPONSORSHIP_UNCLEAR,
    SPONSORSHIP_UNKNOWN,
    Job,
)

if TYPE_CHECKING:
    from .config import Search

SPONSORSHIP_LABELS = {
    SPONSORSHIP_OFFERED: "Mentions visa or relocation support",
    SPONSORSHIP_UNCLEAR: "Sponsorship unclear, check the ad",
    SPONSORSHIP_UNKNOWN: "Sponsorship not mentioned",
    SPONSORSHIP_EXCLUDED: "Says no sponsorship",
}


_ADDRESS = re.compile(r"^[^@\s,;=]+@[^@\s,;=]+\.[^@\s,;=]+$")


class NotifyError(Exception):
    """The digest could not be delivered."""


class Notifier:
    def send(
        self,
        jobs: Sequence[Job],
        *,
        extra: int = 0,
        failed: Sequence[str] = (),
        search: Search | None = None,
    ) -> None:
        raise NotImplementedError


def parse_recipients(text: str, searches: Iterable[str]) -> dict[str, list[str]]:
    """Read "search=address" entries separated by ";", with "," between addresses.

    A search without an entry goes to the sending address. Errors never repeat an address,
    because they end up in logs.
    """
    names = sorted(searches)
    recipients: dict[str, list[str]] = {}
    if text.strip().lower() in {"", "none"}:
        return recipients
    for entry in text.split(";"):
        if not entry.strip():
            continue
        name, sep, addresses = entry.partition("=")
        if not sep:
            raise ValueError("EMAIL_RECIPIENTS: use search=address entries separated by ;")
        name = name.strip().lower()
        if name not in names:
            raise ValueError(f"EMAIL_RECIPIENTS: unknown search {name!r}, use one of {names}")
        found = [address.strip() for address in addresses.split(",") if address.strip()]
        if not found or not all(_ADDRESS.match(address) for address in found):
            raise ValueError(f"EMAIL_RECIPIENTS: check the addresses for {name!r}")
        recipients[name] = found
    return recipients


def location_summary(job: Job, limit: int = 3) -> str:
    if not job.locations:
        return "Remote" if job.remote else "Location not listed"
    text = ", ".join(job.locations[:limit])
    if len(job.locations) > limit:
        text += f" +{len(job.locations) - limit} more"
    return text


def details(job: Job) -> str:
    text = SPONSORSHIP_LABELS.get(job.sponsorship, job.sponsorship)
    if job.flags:
        text += " · " + ", ".join(job.flags)
    return text


def fit_summary(job: Job) -> str:
    if job.fit is None:
        return ""
    text = f"Fit {job.fit}%"
    if job.skills:
        text += " · you have: " + ", ".join(job.skills[:6])
    if job.gaps:
        text += " · also asks for: " + ", ".join(job.gaps[:5])
    return text


def footer_lines(extra: int, failed: Sequence[str]) -> list[str]:
    lines = []
    if extra:
        lines.append(f"{extra} more will come in the next run.")
    if failed:
        lines.append("Could not read: " + ", ".join(failed))
    return lines


def plain_text(jobs: Sequence[Job], *, extra: int = 0, failed: Sequence[str] = ()) -> str:
    blocks = [
        "\n".join(
            line
            for line in (
                job.title,
                f"{job.company} · {location_summary(job)}",
                details(job),
                fit_summary(job),
                job.url,
            )
            if line
        )
        for job in jobs
    ]
    return "\n\n".join([*blocks, *footer_lines(extra, failed)]) + "\n"


def html_text(jobs: Sequence[Job], *, extra: int = 0, failed: Sequence[str] = ()) -> str:
    parts = []
    for job in jobs:
        title = html.escape(job.title)
        if job.url.startswith(("https://", "http://")):
            title = f'<a href="{html.escape(job.url, quote=True)}">{title}</a>'
        place = html.escape(f"{job.company} · {location_summary(job)}")
        info = html.escape(details(job))
        if fit_summary(job):
            info += "<br>" + html.escape(fit_summary(job))
        parts.append(f'<p><b>{title}</b><br>{place}<br><span style="color:#666">{info}</span></p>')
    footer = "<br>".join(html.escape(line) for line in footer_lines(extra, failed))
    if footer:
        parts.append(f'<p style="color:#666">{footer}</p>')
    return "<html><body>\n" + "\n".join(parts) + "\n</body></html>\n"


def build_email(
    jobs: Sequence[Job],
    *,
    address: str,
    to: Sequence[str] = (),
    title: str = "",
    extra: int = 0,
    failed: Sequence[str] = (),
    now: datetime | None = None,
) -> EmailMessage:
    now = now or datetime.now(UTC)
    total = len(jobs) + extra
    roles = f"{title} role" if title else "role"
    # The date keeps Gmail from threading every digest into one conversation.
    subject = f"Job Radar: {total} new {roles}{'' if total == 1 else 's'} ({now.day} {now:%b})"
    message = _new_message(address, subject, now, to)
    message.set_content(plain_text(jobs, extra=extra, failed=failed))
    message.add_alternative(html_text(jobs, extra=extra, failed=failed), subtype="html")
    return message


def _new_message(address: str, subject: str, now: datetime, to: Sequence[str] = ()) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr(("Job Radar", address))
    message["To"] = ", ".join(to) if to else address
    message["Date"] = format_datetime(now)
    message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2])
    return message


class EmailNotifier(Notifier):
    """Emails each search's digest over SMTP with TLS, to its recipients or the address itself."""

    def __init__(
        self,
        address: str,
        password: str,
        *,
        recipients: Mapping[str, Sequence[str]] | None = None,
        host: str = "smtp.gmail.com",
        port: int = 465,
        smtp: Callable[..., Any] = smtplib.SMTP_SSL,
        timeout: float = 30,
    ) -> None:
        if "@" not in address or not password:
            raise ValueError("An email address and an app password are required")
        self._address = address.strip()
        self._password = "".join(password.split())  # Google shows app passwords in groups of four
        self._recipients = {name: list(to) for name, to in (recipients or {}).items()}
        self._host = host
        self._port = port
        self._smtp = smtp
        self._timeout = timeout

    def send(
        self,
        jobs: Sequence[Job],
        *,
        extra: int = 0,
        failed: Sequence[str] = (),
        search: Search | None = None,
    ) -> None:
        to = self._recipients.get(search.name, ()) if search else ()
        message = build_email(
            jobs,
            address=self._address,
            to=to,
            title=search.title if search else "",
            extra=extra,
            failed=failed,
        )
        self._deliver(message)

    def send_test(self) -> None:
        message = _new_message(self._address, "Job Radar test", datetime.now(UTC))
        message.set_content("Your Job Radar email settings work.\n")
        self._deliver(message)

    def _deliver(self, message: EmailMessage) -> None:
        tls = ssl.create_default_context()
        try:
            with self._smtp(self._host, self._port, timeout=self._timeout, context=tls) as server:
                server.login(self._address, self._password)
                server.send_message(message)
        except smtplib.SMTPServerDisconnected as exc:
            # Gmail hangs up, without an error code, on a login for an unknown address.
            raise NotifyError(
                "The mail server closed the connection; check the address and app password"
            ) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise NotifyError(f"Could not send the email: {exc}") from exc


class ConsoleNotifier(Notifier):
    """Prints the digest instead of sending it. Used by dry runs."""

    def __init__(self, write: Callable[[str], Any] = print) -> None:
        self._write = write

    def send(
        self,
        jobs: Sequence[Job],
        *,
        extra: int = 0,
        failed: Sequence[str] = (),
        search: Search | None = None,
    ) -> None:
        roles = f"{search.title} role(s)" if search else "role(s)"
        self._write(f"== {len(jobs) + extra} new {roles}\n")
        self._write(plain_text(jobs, extra=extra, failed=failed))
