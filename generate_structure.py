import argparse
import ast
import os
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ImportError:
    tomllib = None

IGNORE_DIRS = {
    "__pycache__", "node_modules", "venv", ".venv", "env", ".git", ".idea", ".vscode",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "artifacts", "dist", "build", "htmlcov",
    "site-packages", "playwright-report", "test-results",
}
ALLOWED_DOT_DIRS = {".github"}
ALLOWED_DOT_FILES = {".env.example", ".gitignore"}
IGNORE_FILES = {".DS_Store", ".env"}
IGNORE_SUFFIX = {
    ".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".mp4", ".webm", ".zip",
    ".log", ".sqlite", ".db", ".woff", ".woff2", ".ttf", ".otf", ".jsonl",
}
HTTP_METHODS = {"get", "post", "put", "delete", "patch"}
MAX_ENTRIES = 80
MAX_DESC = 120


def keep_dir(name):
    if name in IGNORE_DIRS or name.endswith(".egg-info"):
        return False
    if name.startswith(".") and name not in ALLOWED_DOT_DIRS:
        return False
    return True


def keep_file(path):
    name = path.name
    if name in IGNORE_FILES or path.suffix.lower() in IGNORE_SUFFIX:
        return False
    if name.startswith(".") and name not in ALLOWED_DOT_FILES:
        return False
    return True


def iter_files(root):
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if keep_dir(d))
        for name in sorted(files):
            path = Path(current) / name
            if keep_file(path):
                yield path


def read(path):
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""


def trim(text, limit=MAX_DESC):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def clip(items, size=6):
    if len(items) <= size:
        return ", ".join(items)
    return ", ".join(items[:size]) + f" +{len(items) - size}"


class Project:
    def __init__(self, root):
        self.root = root
        self.files = list(iter_files(root))
        self.trees = {}
        for path in self.files:
            if path.suffix == ".py":
                try:
                    self.trees[path] = ast.parse(read(path))
                except SyntaxError:
                    self.trees[path] = None
        self.local_tops = {self.rel(p).parts[0] for p in self.trees if len(self.rel(p).parts) > 1}
        self.local_tops |= {self.rel(p).stem for p in self.trees if len(self.rel(p).parts) == 1}

    def rel(self, path):
        return path.relative_to(self.root)

    def module(self, path):
        parts = list(self.rel(path).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        return ".".join(parts)

    def describe(self, path):
        suffix = path.suffix.lower()
        text = read(path)
        if suffix == ".py":
            return self.describe_py(path)
        if suffix in (".html", ".jinja", ".j2"):
            return self.describe_html(text)
        if suffix in (".css", ".js", ".md", ".toml", ".txt", ".ini", ".cfg", ".yml", ".yaml", ".json", ".mako"):
            return f"{len(text.splitlines())} lines" if text else ""
        return ""

    def describe_py(self, path):
        tree = self.trees.get(path)
        if tree is None:
            return "unparsable python"
        doc = ast.get_docstring(tree)
        if doc:
            return trim(doc.splitlines()[0])
        classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
        funcs = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")]
        parts = []
        if classes:
            parts.append("classes: " + clip(classes))
        if funcs:
            parts.append("functions: " + clip(funcs))
        return trim("; ".join(parts))

    def describe_html(self, text):
        extends = re.search(r"{%\s*extends\s+[\"']([^\"']+)[\"']", text)
        blocks = re.findall(r"{%\s*block\s+(\w+)", text)
        title = re.search(r"<title>\s*([^<{]+?)\s*</title>", text)
        parts = []
        if extends:
            parts.append("extends " + extends.group(1))
        else:
            parts.append("standalone page")
        if blocks:
            parts.append("blocks: " + clip(blocks))
        if title and not extends:
            parts.append("title: " + title.group(1))
        return trim("; ".join(parts))

    def tree_lines(self, directory, prefix=""):
        entries = [
            e for e in sorted(directory.iterdir(), key=lambda e: (e.is_file(), e.name.lower()))
            if (keep_dir(e.name) if e.is_dir() else keep_file(e))
        ]
        hidden = max(0, len(entries) - MAX_ENTRIES)
        shown = entries[:MAX_ENTRIES]
        lines = []
        for index, entry in enumerate(shown):
            last = index == len(shown) - 1 and not hidden
            connector = "└── " if last else "├── "
            if entry.is_dir():
                lines.append(f"{prefix}{connector}{entry.name}/")
                lines.extend(self.tree_lines(entry, prefix + ("    " if last else "│   ")))
            else:
                desc = self.describe(entry)
                lines.append(f"{prefix}{connector}{entry.name}" + (f"  — {desc}" if desc else ""))
        if hidden:
            lines.append(f"{prefix}└── … {hidden} more")
        return lines

    def dependencies(self):
        names = set()
        req = self.root / "requirements.txt"
        if req.exists():
            for line in read(req).splitlines():
                line = line.strip()
                if line and not line.startswith(("#", "-")):
                    names.add(re.split(r"[<>=!~\[; ]", line)[0].lower())
        pyproject = self.root / "pyproject.toml"
        if pyproject.exists() and tomllib:
            try:
                data = tomllib.loads(read(pyproject))
            except Exception:
                data = {}
            for item in data.get("project", {}).get("dependencies", []):
                names.add(re.split(r"[<>=!~\[; ]", item.strip())[0].lower())
        return sorted(names)

    def entry_points(self):
        rows = []
        for path, tree in self.trees.items():
            if tree is None:
                continue
            module = self.module(path)
            if re.search(r"if\s+__name__\s*==\s*[\"']__main__[\"']", read(path)):
                command = f"python -m {module}" if module else f"python {self.rel(path)}"
                rows.append((str(self.rel(path)), command))
            for node in tree.body:
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and call_name(node.value.func) == "FastAPI":
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            rows.append((str(self.rel(path)), f"uvicorn {module}:{target.id} --reload"))
        return sorted(set(rows))

    def routes(self):
        rows = []
        for path, tree in self.trees.items():
            if tree is None:
                continue
            prefixes = {}
            for node in tree.body:
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and call_name(node.value.func) in ("APIRouter", "FastAPI"):
                    prefix = ""
                    for kw in node.value.keywords:
                        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                            prefix = str(kw.value.value)
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            prefixes[target.id] = prefix
            if not prefixes:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and dec.func.attr in HTTP_METHODS
                        and isinstance(dec.func.value, ast.Name)
                        and dec.func.value.id in prefixes
                        and dec.args
                        and isinstance(dec.args[0], ast.Constant)
                    ):
                        full = (prefixes[dec.func.value.id] + str(dec.args[0].value)) or "/"
                        rows.append((str(self.rel(path)), dec.func.attr.upper(), full, node.name))
        return sorted(rows, key=lambda r: (r[0], r[2], r[1]))

    def models(self):
        rows = []
        for path, tree in self.trees.items():
            if tree is None:
                continue
            for node in tree.body:
                if not isinstance(node, ast.ClassDef):
                    continue
                table, columns = None, []
                for stmt in node.body:
                    if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in stmt.targets):
                        if isinstance(stmt.value, ast.Constant):
                            table = str(stmt.value.value)
                    elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and isinstance(stmt.value, ast.Call):
                        if call_name(stmt.value.func) in ("mapped_column", "Column"):
                            columns.append(stmt.target.id)
                    elif isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call) and call_name(stmt.value.func) == "Column":
                        columns.extend(t.id for t in stmt.targets if isinstance(t, ast.Name))
                if table:
                    rows.append((table, node.name, str(self.rel(path)), columns))
        return sorted(rows)

    def tests(self):
        rows = []
        for path, tree in self.trees.items():
            if tree is None:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                    tid = ""
                    for dec in node.decorator_list:
                        if isinstance(dec, ast.Call) and call_name(dec.func) == "tid" and dec.args and isinstance(dec.args[0], ast.Constant):
                            tid = str(dec.args[0].value)
                    rows.append((str(self.rel(path)), tid, node.name))
        return sorted(rows, key=lambda r: (r[0], r[1], r[2]))

    def env_vars(self):
        pattern = re.compile(r"""(?:getenv\(|environ\.get\(|environ\[|values\.get\()\s*["']([A-Z][A-Z0-9_]*)["']""")
        found = {}
        for path in self.trees:
            for name in pattern.findall(read(path)):
                found.setdefault(name, set()).add(str(self.rel(path)))
        return sorted((name, sorted(files)) for name, files in found.items())

    def internal_imports(self):
        rows = []
        for path, tree in self.trees.items():
            if tree is None:
                continue
            mods = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    if node.module.split(".")[0] in self.local_tops:
                        mods.add(node.module)
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in self.local_tops:
                            mods.add(alias.name)
            if mods:
                rows.append((str(self.rel(path)), sorted(mods)))
        return sorted(rows)

    def templates(self):
        rows = []
        for path in self.files:
            if path.suffix.lower() == ".html" and "templates" in self.rel(path).parts:
                rows.append((str(self.rel(path)), self.describe_html(read(path))))
        return rows

    def statics(self):
        return [str(self.rel(p)) for p in self.files if "static" in self.rel(p).parts]

    def stats(self):
        py = [p for p in self.files if p.suffix == ".py"]
        lines = sum(len(read(p).splitlines()) for p in py)
        html = sum(1 for p in self.files if p.suffix.lower() == ".html")
        css = sum(1 for p in self.files if p.suffix.lower() == ".css")
        js = sum(1 for p in self.files if p.suffix.lower() == ".js")
        return f"{len(self.files)} files, {len(py)} python files ({lines} lines), {html} html, {css} css, {js} js"


def esc(text):
    return str(text).replace("|", "\\|")


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(esc(c) for c in row) + " |")
    return out


def build(project):
    lines = [
        f"# Project structure: {project.root.name}",
        "",
        f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} by `generate_structure.py`. Regenerate with `python generate_structure.py`.",
        "",
        f"Summary: {project.stats()}.",
        "",
    ]

    deps = project.dependencies()
    if deps:
        lines += ["## Dependencies", "", ", ".join(f"`{d}`" for d in deps), ""]

    entries = project.entry_points()
    if entries:
        lines += ["## Entry points", ""]
        lines += table(["File", "Command"], [(f"`{f}`", f"`{c}`") for f, c in entries])
        lines.append("")

    lines += ["## Directory tree", "", "```text", f"{project.root.name}/"]
    lines += project.tree_lines(project.root)
    lines += ["```", ""]

    routes = project.routes()
    if routes:
        lines += ["## HTTP routes", ""]
        lines += table(["Method", "Path", "Handler", "File"], [(m, f"`{p}`", f"`{h}`", f"`{f}`") for f, m, p, h in routes])
        lines.append("")

    models = project.models()
    if models:
        lines += ["## Database models", ""]
        lines += table(["Table", "Class", "File", "Columns"], [(f"`{t}`", f"`{c}`", f"`{f}`", ", ".join(cols)) for t, c, f, cols in models])
        lines.append("")

    templates = project.templates()
    if templates:
        lines += ["## Templates", ""]
        lines += table(["Template", "Notes"], [(f"`{p}`", d) for p, d in templates])
        lines.append("")

    statics = project.statics()
    if statics:
        lines += ["## Static assets", ""]
        lines += [f"- `{s}`" for s in statics]
        lines.append("")

    tests = project.tests()
    if tests:
        lines += ["## Tests", ""]
        lines += table(["File", "Pointer", "Test"], [(f"`{f}`", t or "-", f"`{n}`") for f, t, n in tests])
        lines.append("")

    env = project.env_vars()
    if env:
        lines += ["## Environment variables read by the code", ""]
        lines += table(["Variable", "Used in"], [(f"`{n}`", ", ".join(f"`{f}`" for f in files)) for n, files in env])
        lines.append("")

    imports = project.internal_imports()
    if imports:
        lines += ["## Internal imports", ""]
        for file, mods in imports:
            lines.append(f"- `{file}` → " + ", ".join(f"`{m}`" for m in mods))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", default=None)
    parser.add_argument("--out", default="PROJECT_STRUCTURE.md")
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    IGNORE_FILES.add(out.name)

    content = build(Project(root))
    if args.stdout:
        sys.stdout.write(content)
        return 0
    out.write_text(content, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())



#python generate_structure.py --out docs/STRUCTURE.md