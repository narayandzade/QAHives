import sys

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import Base, SessionLocal, engine
from app.models import Project, ProjectTest, TestCase
from app.schemas.site import SiteConfig


class SiteInvalidError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def format_errors(error: ValidationError) -> list[str]:
    messages: list[str] = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"])
        text = item["msg"].removeprefix("Value error, ")
        for part in text.split("; "):
            messages.append(f"{location}: {part}" if location else part)
    return messages


def ensure_register(db: Session, project: Project) -> int:
    existing = set(db.scalars(select(ProjectTest.test_case_id).where(ProjectTest.project_id == project.id)).all())
    case_ids = db.scalars(select(TestCase.id)).all()
    missing = [ProjectTest(project_id=project.id, test_case_id=case_id) for case_id in case_ids if case_id not in existing]
    if missing:
        db.add_all(missing)
        db.commit()
    return len(missing)


def selected_statement(project_id: int):
    return (
        select(TestCase.code)
        .join(ProjectTest, ProjectTest.test_case_id == TestCase.id)
        .where(
            ProjectTest.project_id == project_id,
            ProjectTest.applicable.is_(True),
            TestCase.is_active.is_(True),
        )
        .order_by(TestCase.id)
    )


def get_selected(db: Session, project_id: int) -> list[str]:
    return list(db.scalars(selected_statement(project_id)))


def get_pointers(db: Session, project_id: int) -> list[str]:
    statement = selected_statement(project_id).where(ProjectTest.status != "blocked")
    return list(db.scalars(statement))


def set_pointers(db: Session, project: Project, codes: list[str]) -> None:
    wanted = {code.strip().upper() for code in codes if code.strip()}
    testcases = {code: case_id for code, case_id in db.execute(select(TestCase.code, TestCase.id)).all()}
    unknown = sorted(wanted - set(testcases))
    if unknown:
        raise ValueError(f"unknown pointers: {', '.join(unknown)}")

    ensure_register(db, project)
    rows = db.scalars(select(ProjectTest).where(ProjectTest.project_id == project.id)).all()
    case_ids = {testcases[code] for code in wanted}
    for row in rows:
        row.applicable = row.test_case_id in case_ids
        if row.applicable and row.status == "skipped":
            row.status = "todo"
        elif not row.applicable:
            row.status = "skipped"
    db.commit()


def site_payload(db: Session, project: Project) -> dict:
    payload = {key: value for key, value in (project.config or {}).items() if not key.startswith("_")}
    payload.update(
        slug=project.slug,
        name=project.name,
        stack=project.stack,
        env=project.env,
        base_url=project.base_url,
        pointers=get_pointers(db, project.id),
    )
    return payload


def site_errors(db: Session, project: Project) -> list[str]:
    try:
        SiteConfig(**site_payload(db, project))
    except ValidationError as error:
        return format_errors(error)
    return []


def run_payload(db: Session, project: Project, tids: list[str] | None = None) -> dict:
    payload = site_payload(db, project)
    errors = site_errors(db, project)
    if not payload["pointers"]:
        errors.append("no pointers are selected for this site")
    if errors:
        raise SiteInvalidError(errors)
    if tids:
        wanted = [code.strip().upper() for code in tids if code.strip()]
        outside = [code for code in wanted if code not in payload["pointers"]]
        if outside:
            raise SiteInvalidError([f"{code} is not a pointer of this site" for code in outside])
        payload["pointers"] = wanted
    return payload


def main() -> int:
    Base.metadata.create_all(bind=engine)
    exit_code = 0
    with SessionLocal() as db:
        for project in db.scalars(select(Project).order_by(Project.slug)).all():
            ensure_register(db, project)
            pointers = get_pointers(db, project.id)
            print(f"{project.slug}: {len(pointers)} pointers, env={project.env}")
            for message in site_errors(db, project):
                print(f"  - {message}")
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())