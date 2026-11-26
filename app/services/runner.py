from app.services.provision import provision
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Project
from app.services import settings as settings_service
from app.services.site_config import SiteInvalidError, ensure_register, run_payload

ROOT = Path(__file__).resolve().parents[2]


def credentials_env(payload: dict, common: dict[str, str] | None = None) -> dict[str, str]:
    base = dict(common or {})
    login_env = payload.get("login_env")
    if not login_env:
        return base
    values = {**dotenv_values(ROOT / ".env"), **os.environ}
    email = values.get(login_env["email"])
    password = values.get(login_env["password"])
    if not email or not password:
        return base
    return {**base, "QA_USER_EMAIL": email, "QA_USER_PASSWORD": password}


def pytest_command(pointers: list[str], output: Path, headed: bool = False, reporter: bool = False) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "pytest",
        "tests/suite",
        "--tids",
        ",".join(pointers),
        "--tracing",
        "retain-on-failure",
        "--video",
        "retain-on-failure",
        "--screenshot",
        "only-on-failure",
        "--output",
        str(output),
    ]
    if reporter:
        command.extend(["-p", "plugins.qa_reporter"])
    if headed:
        command.append("--headed")
    return command


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.services.runner")
    parser.add_argument("slug")
    parser.add_argument("--tids", default="")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()

    tids = [item.strip() for item in args.tids.split(",") if item.strip()]

    print(provision(args.slug))

    with SessionLocal() as db:
        project = db.scalar(select(Project).where(Project.slug == args.slug))
        if project is None:
            print(f"site '{args.slug}' not found")
            return 2
        ensure_register(db, project)
        try:
            payload = run_payload(db, project, tids or None)
        except SiteInvalidError as error:
            print("site cannot run:")
            for message in error.errors:
                print(f"  - {message}")
            return 1
        common = settings_service.common_env(db)

    output = ROOT / "artifacts" / args.slug / datetime.now().strftime("%Y%m%d-%H%M%S")
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as directory:
        project_file = Path(directory) / "project.json"
        project_file.write_text(json.dumps(payload))

        env = {**os.environ, "QA_PROJECT_JSON": str(project_file), **credentials_env(payload, common)}
        command = pytest_command(payload["pointers"], output, headed=args.headed)

        print(f"{args.slug}: running {len(payload['pointers'])} pointers, artifacts in {output}")
        return subprocess.run(command, cwd=ROOT, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())