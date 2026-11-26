import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.services import export
from app.services.report import Report
from app.services.settings import smtp_config

ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "web" / "templates"
SENDER_NAME = "QAHives - SupportHives"
FAILING_LIMIT = 15
FINDINGS_LIMIT = 5
CODES_LIMIT = 8
ERROR_LIMIT = 300

STATUS_TONES = {
    "passed": {"bg": "#dcfce7", "fg": "#166534"},
    "failed": {"bg": "#fee2e2", "fg": "#991b1b"},
    "error": {"bg": "#fee2e2", "fg": "#991b1b"},
    "cancelled": {"bg": "#fef3c7", "fg": "#92400e"},
}
DEFAULT_TONE = {"bg": "#e2e8f0", "fg": "#475569"}

environment = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    autoescape=select_autoescape(["html"]),
)


class MailError(Exception):
    pass


def parse_recipients(raw: str) -> list[str]:
    items = [item.strip() for item in re.split(r"[,;\s]+", raw or "") if item.strip()]
    unique = list(dict.fromkeys(items))
    invalid = [item for item in unique if not ADDRESS.match(item)]
    if invalid:
        raise MailError(f"Invalid email address: {', '.join(invalid)}")
    if not unique:
        raise MailError("Enter at least one recipient email address.")
    return unique


def subject_line(report: Report) -> str:
    return (
        f"QA Report | {report.project_name} | Run #{report.run_id} | "
        f"{report.status.upper()} | {report.pass_rate}% passed"
    )


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def error_summary(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    if lines[0].startswith("CONSOLE_ERRORS"):
        return clip(lines[-1], ERROR_LIMIT)
    summary = clip(lines[0], ERROR_LIMIT)
    extra = len(lines) - 1
    return f"{summary} (+{extra} more)" if extra else summary


def codes_label(codes: list[str]) -> str:
    shown = ", ".join(codes[:CODES_LIMIT])
    hidden = len(codes) - CODES_LIMIT
    return f"{shown} +{hidden} more" if hidden > 0 else shown


def text_body(report: Report) -> str:
    lines = [
        f"QA test report for {report.project_name} ({report.project_url})",
        f"Environment: {report.env}",
        f"Run: #{report.run_id} | Status: {report.status.upper()} | Duration: {report.duration}",
        f"Started: {report.started_at} | Finished: {report.finished_at}",
        "",
        f"Total: {report.total} | Passed: {report.passed} | Failed: {report.failed} | "
        f"Errors: {report.errors} | Skipped: {report.skipped} | Pass rate: {report.pass_rate}%",
    ]
    if report.remark:
        lines += ["", "Remark:", report.remark]
    if report.findings:
        lines += ["", f"Key findings ({len(report.findings)} distinct issues):"]
        for finding in report.findings[:FINDINGS_LIMIT]:
            lines.append(
                f"- {finding.count} test(s) [{finding.priority}] {codes_label(finding.codes)}: "
                f"{error_summary(finding.message)}"
            )
    failing = [row for row in report.rows if row.status in ("failed", "error")]
    if failing:
        lines += ["", "Failing tests:"]
        for row in failing[:FAILING_LIMIT]:
            lines.append(f"- {row.code} ({row.browser}): {row.title}")
            lines.append(f"    Expected: {row.expected}")
            lines.append(f"    Actual: {error_summary(row.actual)}")
        if len(failing) > FAILING_LIMIT:
            lines.append(f"+ {len(failing) - FAILING_LIMIT} more in the attached report.")
    return "\n".join(lines)


def bar_color(report: Report) -> str:
    if report.pass_rate >= 90:
        return "#22c55e"
    if report.pass_rate >= 60:
        return "#f59e0b"
    return "#ef4444"


def html_body(report: Report, attachments: list[str]) -> str:
    failing_rows = [row for row in report.rows if row.status in ("failed", "error")]
    failing = [
        {
            "code": row.code,
            "title": row.title,
            "browser": row.browser,
            "priority": row.priority,
            "status": row.status,
            "expected": row.expected,
            "actual": error_summary(row.actual),
        }
        for row in failing_rows[:FAILING_LIMIT]
    ]
    findings = [
        {
            "count": finding.count,
            "priority": finding.priority,
            "codes": codes_label(finding.codes),
            "message": error_summary(finding.message),
        }
        for finding in report.findings[:FINDINGS_LIMIT]
    ]
    stats = [
        ("Total", report.total, "#0f172a", "#f8fafc"),
        ("Passed", report.passed, "#166534", "#f0fdf4"),
        ("Failed", report.failed, "#991b1b", "#fef2f2"),
        ("Errors", report.errors, "#991b1b", "#fef2f2"),
        ("Skipped", report.skipped, "#475569", "#f8fafc"),
        ("Flaky", report.flaky, "#92400e", "#fffbeb"),
    ]
    return environment.get_template("email_report.html").render(
        report=report,
        subject=subject_line(report),
        tone=STATUS_TONES.get(report.status, DEFAULT_TONE),
        stats=stats,
        bar_color=bar_color(report),
        failing=failing,
        failing_total=len(failing_rows),
        failing_more=max(len(failing_rows) - FAILING_LIMIT, 0),
        findings=findings,
        findings_total=len(report.findings),
        findings_more=max(len(report.findings) - FINDINGS_LIMIT, 0),
        attachments=attachments,
    )


def build_message(report: Report, recipients: list[str], formats: list[str], config: dict) -> EmailMessage:
    files = [export.render(report, fmt) for fmt in formats]
    message = EmailMessage()
    message["Subject"] = subject_line(report)
    message["From"] = formataddr((SENDER_NAME, config["sender"]))
    message["To"] = ", ".join(recipients)
    message.set_content(text_body(report))
    message.add_alternative(html_body(report, [name for name, _, _ in files]), subtype="html")
    for filename, media_type, data in files:
        maintype, subtype = media_type.split("/", 1)
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return message


def deliver(message: EmailMessage, config: dict) -> None:
    host, port, security = config["host"], config["port"], config["security"]
    try:
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if security == "starttls":
                server.starttls()
            if config["user"]:
                server.login(config["user"], config["password"])
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("SMTP login failed. Check the SMTP user and password in Settings.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"Could not send the email: {exc}") from exc


def send_report(db: Session, report: Report, recipients_raw: str, formats: list[str]) -> list[str]:
    config = smtp_config(db)
    if not config["host"] or not config["sender"]:
        raise MailError("Email is not set up. Add the SMTP host and sender address in Settings.")
    recipients = parse_recipients(recipients_raw)
    selected = [fmt for fmt in formats if fmt in export.FORMATS]
    if not selected:
        raise MailError("Select at least one report format to attach.")
    message = build_message(report, recipients, selected, config)
    deliver(message, config)
    return recipients