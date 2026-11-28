import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.run import Run, RunResult
from app.models.test_case import TestCase
from app.services.groups import group_titles

FAILED_STATUSES = ("failed", "error")
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


@dataclass
class ReportRow:
    code: str
    group: str
    title: str
    expected: str
    priority: str
    browser: str
    status: str
    duration: str
    error: str
    actual: str = ""


@dataclass
class GroupSummary:
    code: str
    title: str
    total: int
    passed: int
    failed: int
    other: int


@dataclass
class Finding:
    message: str
    codes: list[str]
    priority: str

    @property
    def count(self) -> int:
        return len(self.codes)


@dataclass
class Report:
    run_id: int
    filename: str
    project_name: str
    project_url: str
    env: str
    trigger: str
    status: str
    queued_at: str
    started_at: str
    finished_at: str
    duration: str
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    flaky: int
    pass_rate: float
    remark: str
    rows: list[ReportRow]
    groups: list[GroupSummary]
    findings: list[Finding] = field(default_factory=list)


def stamp(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "-"


def format_seconds(total: float) -> str:
    total = int(total)
    minutes, seconds = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m {seconds}s"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def run_duration(run: Run) -> str:
    if not run.started_at or not run.finished_at:
        return "-"
    return format_seconds((run.finished_at - run.started_at).total_seconds())


def actual_result(status: str, error: str) -> str:
    if status == "passed":
        return "As expected"
    if status == "skipped":
        return re.sub(r"^Skipped:\s*", "", error, flags=re.IGNORECASE) or "Skipped"
    return error or "The test failed without recording a message."


def issue_key(text: str) -> str:
    text = re.sub(r"'[^']*'", "'…'", text)
    text = re.sub(r"\d+(?:\.\d+)?", "#", text)
    return " ".join(text.lower().split())


def priority_rank(priority: str) -> int:
    return PRIORITY_RANK.get(priority.upper(), len(PRIORITY_RANK))


def build_findings(rows: list[ReportRow]) -> list[Finding]:
    buckets: dict[str, Finding] = {}
    for row in rows:
        if row.status not in FAILED_STATUSES:
            continue
        key = issue_key(row.actual)
        finding = buckets.get(key)
        if finding is None:
            buckets[key] = Finding(message=row.actual, codes=[row.code], priority=row.priority)
            continue
        if row.code not in finding.codes:
            finding.codes.append(row.code)
        if priority_rank(row.priority) < priority_rank(finding.priority):
            finding.priority = row.priority
    return sorted(
        buckets.values(),
        key=lambda item: (priority_rank(item.priority), -item.count, item.codes[0]),
    )


def build_groups(rows: list[ReportRow], titles: dict[str, str]) -> list[GroupSummary]:
    buckets: dict[str, list[ReportRow]] = {}
    for row in rows:
        buckets.setdefault(row.group, []).append(row)
    order = {code: index for index, code in enumerate(titles)}
    groups = []
    for code in sorted(buckets, key=lambda item: (order.get(item, len(order)), item)):
        items = buckets[code]
        passed = sum(1 for item in items if item.status == "passed")
        failed = sum(1 for item in items if item.status in FAILED_STATUSES)
        groups.append(
            GroupSummary(
                code=code,
                title=titles.get(code, code),
                total=len(items),
                passed=passed,
                failed=failed,
                other=len(items) - passed - failed,
            )
        )
    return groups


def build_report(db: Session, run_id: int) -> Report | None:
    run = db.get(Run, run_id)
    if run is None:
        return None
    project = db.get(Project, run.project_id)
    if project is None:
        return None

    query = (
        select(RunResult, TestCase)
        .join(TestCase, TestCase.id == RunResult.test_case_id)
        .where(RunResult.run_id == run.id)
        .order_by(TestCase.code, RunResult.browser)
    )
    rows = []
    for result, case in db.execute(query).all():
        error = (result.error_message or "").strip()
        rows.append(
            ReportRow(
                code=case.code,
                group=case.group_code,
                title=case.title,
                expected=case.expected,
                priority=case.priority,
                browser=result.browser,
                status=result.status,
                duration=f"{result.duration_ms / 1000:.1f}s",
                error=error,
                actual=actual_result(result.status, error),
            )
        )

    def count(status: str) -> int:
        return sum(1 for row in rows if row.status == status)

    passed = count("passed")
    skipped = count("skipped")
    executed = len(rows) - skipped
    pass_rate = round(passed * 100 / executed, 1) if executed else 0.0

    return Report(
        run_id=run.id,
        filename=f"qahives-{project.slug}-run-{run.id}",
        project_name=project.name,
        project_url=project.base_url,
        env=project.env,
        trigger=run.trigger_type,
        status=run.status,
        queued_at=stamp(run.queued_at),
        started_at=stamp(run.started_at),
        finished_at=stamp(run.finished_at),
        duration=run_duration(run),
        total=len(rows),
        passed=passed,
        failed=count("failed"),
        errors=count("error"),
        skipped=skipped,
        flaky=count("flaky"),
        pass_rate=pass_rate,
        remark=(run.remark or "").strip(),
        rows=rows,
        groups=build_groups(rows, group_titles(db)),
        findings=build_findings(rows),
    )