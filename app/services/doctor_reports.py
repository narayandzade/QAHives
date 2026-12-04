import json

from app.services.doctor_core import REPORT_ID, REPORTS_DIR, ensure_dirs


def save_report(report):
    ensure_dirs()
    (REPORTS_DIR / f"{report['id']}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def load_report(rid):
    if not REPORT_ID.match(rid):
        return None
    path = REPORTS_DIR / f"{rid}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def list_reports():
    if not REPORTS_DIR.is_dir():
        return []
    rows = []
    for path in sorted(REPORTS_DIR.glob("*.json"), reverse=True):
        report = load_report(path.stem)
        if not report:
            continue
        real = [a for a in report["actions"] if a["code"] != "CACHE"]
        rows.append({
            "id": report["id"],
            "created": report["created"],
            "sites": ", ".join(s["site"] for s in report["sites"]),
            "applied": sum(1 for a in real if a["status"] == "applied"),
            "failed": sum(1 for a in real if a["status"] == "failed"),
            "rolled_back": report["rolled_back"],
        })
    return rows