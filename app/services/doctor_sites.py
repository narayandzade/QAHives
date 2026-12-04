import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

from app.services.doctor_core import ROOT, env_value, slug

SCAN_DEPTH = 2
SKIP_DIRS = {"vendor", "node_modules", "storage", "public", "cgi-bin", "tmp", "cache", "logs"}


def is_laravel(path: Path) -> bool:
    return (path / "artisan").is_file() and (path / "bootstrap" / "app.php").is_file()


def scan_roots() -> list[Path]:
    raw = env_value("DOCTOR_SCAN_ROOTS")
    roots = [Path(p.strip()).expanduser() for p in raw.split(",") if p.strip()]
    return roots or [ROOT.parent]


def walk(directory: Path, depth: int) -> Iterator[Path]:
    try:
        children = sorted(
            p for p in directory.iterdir()
            if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS
        )
    except OSError:
        return
    for child in children:
        if child.resolve() == ROOT:
            continue
        if is_laravel(child):
            yield child
        elif depth > 1:
            yield from walk(child, depth - 1)


def unique_name(base: Path, path: Path, taken: set[str]) -> str:
    try:
        parts = list(path.relative_to(base).parts)
    except ValueError:
        parts = [path.name]
    if len(parts) > 1 and parts[-1] == "public_html":
        parts = parts[:-1]
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", "-".join(parts)).strip("_") or "site"
    candidate = name
    counter = 2
    while candidate in taken:
        candidate = f"{name}_{counter}"
        counter += 1
    taken.add(candidate)
    return candidate


def read_env(root):
    data = {}
    path = root / ".env"
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return data
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def load_sites():
    php = env_value("DOCTOR_PHP") or "php"
    sites = []
    taken: set[str] = set()
    seen: set[Path] = set()
    for base in scan_roots():
        if not base.is_dir():
            continue
        for path in walk(base, SCAN_DEPTH):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            env = read_env(resolved)
            sites.append({
                "name": unique_name(base, path, taken),
                "path": str(resolved),
                "url": env.get("APP_URL", "").rstrip("/"),
                "php": php,
            })
    return sorted(sites, key=lambda s: s["name"].lower())


def find_site(sites, name):
    return next((s for s in sites if s["name"] == name), None)


def cookie_name(root, env):
    config = root / "config" / "session.php"
    if config.is_file():
        text = config.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"""['"]cookie['"]\s*=>\s*['"]([^'"]+)['"]""", text)
        if match:
            return match.group(1)
    if env.get("SESSION_COOKIE"):
        return env["SESSION_COOKIE"]
    return slug(env.get("APP_NAME", "laravel")) + "_session"


def tail(path, size=200000):
    with path.open("rb") as handle:
        handle.seek(0, 2)
        end = handle.tell()
        handle.seek(max(0, end - size))
        return handle.read().decode("utf-8", errors="ignore")


def owner_command(root, command):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        try:
            owner = Path(root).owner()
        except (KeyError, OSError):
            owner = ""
        if owner and owner != "root":
            return ["runuser", "-u", owner, "--", *command]
    return list(command)


def run_php(php, root, *args):
    try:
        done = subprocess.run(
            owner_command(root, [php, *args]), cwd=root, capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    return done.returncode == 0, (done.stdout or done.stderr).strip()


def laravel_version(php, root):
    ok, output = run_php(php, root, "artisan", "--version")
    return output.splitlines()[0] if ok and output else "unknown"