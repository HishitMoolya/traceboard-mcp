"""Offline build step. Only derived metadata survives. Never import target code."""
import argparse
import ast
import json
import os
import posixpath
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

import httpx

JS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx")
EXCLUDE = {"node_modules", ".git", ".venv", "dist", "vendor", "build", "__pycache__"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
MAX_BYTES = 256_000


def eligible(path):
    parts = path.split("/")
    return (
        0 < len(path) <= 200 and not EXCLUDE.intersection(parts)
        and all(part not in ("", ".", "..") for part in parts)
        and all(c.isprintable() for c in path) and "\\" not in path
        and path.lower().endswith(JS + (".py", ".md"))
        and not path.endswith(".min.js")
    )


def python_symbols(path, text, files):
    tree = ast.parse(text)
    symbols, edges = [], {}
    directory = path.split("/")[:-1]

    def connect(module, line, relative=False):
        target = module.replace(".", "/")
        for root in ([""] if relative else ["", "src/"]):
            for suffix in (".py", "/__init__.py"):
                candidate = root + target + suffix
                if candidate in files and candidate != path:
                    edges.setdefault(candidate, line)
                    return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            symbols.append([node.lineno, kind, node.name])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                connect(alias.name, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            if node.level > len(directory):
                continue
            parent = directory[:len(directory) - node.level + 1] if node.level else []
            module = ".".join(parent + ([node.module] if node.module else []))
            for alias in node.names:
                if not connect(f"{module}.{alias.name}", node.lineno, bool(node.level)):
                    connect(module, node.lineno, bool(node.level))
    return sorted(symbols), edges


DECL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
    r"(?:(function|class)\s+([\w$]+)|(?:const|let|var)\s+([\w$]+)\s*=\s*"
    r"(?:async\s*)?(?:function\b|(?:\([^)]*\)|[\w$]+)\s*=>))"
)
IMPORT = re.compile(r"""(?:\bfrom\s+|\bimport\s*|\b(?:require|import)\s*\(\s*)['"](\.{1,2}/[^'"]+)['"]""")


def js_symbols(path, lines, files):
    symbols, edges = [], {}
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith(("//", "*", "/*")):
            continue
        if match := DECL.match(line):
            symbols.append([number, match[1] or "function", match[2] or match[3]])
        for spec in IMPORT.findall(line):
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
            for suffix in ("", *JS, *("/index" + ext for ext in JS)):
                candidate = base + suffix
                if candidate in files and candidate != path:
                    edges.setdefault(candidate, number)
                    break
    return symbols, edges


def extract(name, commit, files, source):
    records = {}
    for path in sorted(source):
        text = source[path]
        if not eligible(path) or len(text.encode()) > MAX_BYTES or "\0" in text:
            continue
        lines = text.splitlines()
        symbols, edges = [], {}
        language = {".py": "Python", ".md": "Markdown", ".ts": "TypeScript",
                    ".tsx": "TypeScript"}.get(Path(path).suffix.lower(), "JavaScript")
        status = "ok"
        if language == "Markdown":
            for n, line in enumerate(lines, 1):
                if re.match(r"^#{1,4}\s", line):
                    label = re.sub(r"[^\w .()/+-]", "", line).strip()[:100]
                    if label:
                        symbols.append([n, "heading", label])
        elif language == "Python":
            try:
                symbols, edges = python_symbols(path, text, source)
            except (SyntaxError, ValueError, RecursionError):
                status = "parse_error"
        else:
            symbols, edges = js_symbols(path, lines, source)
        is_test = bool(re.search(r"(^|/)(tests?/|test[_.]|[^/]+[._]test\.)", path))
        records[path] = dict(language=language, test=is_test, lines=len(lines),
                             status=status, symbols=symbols, imports=edges)
    for record in records.values():
        record["imports"] = {k: v for k, v in record["imports"].items() if k in records}
    return dict(name=name, commit=commit, total_files=len(files), files=records)


def fetch(client, url, cap=2_000_000):
    with client.stream("GET", url) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes(65536):
            data.extend(block)
            if len(data) > cap:
                raise ValueError("Response too large. Snapshot unchanged.")
        return bytes(data)


def collect(client, owner, skip):
    """Use anonymous public endpoints only, pinning every file to the same commit."""
    if not NAME.fullmatch(owner):
        raise ValueError("Expected a GitHub login")
    project_list = []
    for page in range(1, 6):
        rows = json.loads(fetch(client, f"https://api.github.com/users/{owner}/repos"
                                f"?type=owner&per_page=100&page={page}"))
        project_list.extend(rows)
        if len(rows) < 100:
            break
    else:
        raise ValueError("Account too large for the small-team indexer")
    result = []
    for repo in project_list:
        name = repo["name"]
        if (repo["private"] or repo.get("visibility") != "public" or name in skip
                or repo["owner"]["login"].lower() != owner.lower() or not NAME.fullmatch(name)):
            continue
        api = f"https://api.github.com/repos/{owner}/{name}"
        try:
            sha = json.loads(fetch(client, api + "/commits/" + quote(repo["default_branch"], safe="")))["sha"]
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 409 or repo["size"]:
                raise
            result.append(extract(name, None, [], {}))
            continue
        if not re.fullmatch("[a-f0-9]{40,64}", sha):
            raise ValueError("Invalid revision")
        tree = json.loads(fetch(client, f"{api}/git/trees/{sha}?recursive=1"))
        if tree["truncated"]:
            raise ValueError(f"Truncated tree for {name}")
        files = [i for i in tree["tree"] if i["type"] == "blob"]
        source = {}
        for item in files:
            path = item["path"]
            if not eligible(path) or item["size"] > MAX_BYTES or item["mode"] == "120000":
                continue
            if len(source) >= 300:
                raise ValueError(f"Too many source files in {name}")
            url = f"https://raw.githubusercontent.com/{owner}/{name}/{sha}/{quote(path)}"
            source[path] = fetch(client, url, MAX_BYTES).decode("utf-8", errors="replace")
        result.append(extract(name, sha, files, source))
    if not result:
        raise ValueError("No public repositories found")
    return result


def save(owner, repos, target):
    data = {"schema": 1, "owner": owner, "repos": sorted(repos, key=lambda r: r["name"].lower())}
    with NamedTemporaryFile("w", dir=target.parent, prefix=".reindex-", delete=False) as temp:
        json.dump(data, temp, sort_keys=True, separators=(",", ":"))
        temp.write("\n")
    os.replace(temp.name, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner")
    parser.add_argument("--skip", action="append", default=[])
    parser.add_argument("--output", type=Path, default=Path("snapshot.json"))
    args = parser.parse_args()
    with httpx.Client(timeout=15, trust_env=False) as client:
        repos = collect(client, args.owner, set(args.skip))
    save(args.owner, repos, args.output)
    print(f"Indexed {len(repos)} public repositories into {args.output}")


if __name__ == "__main__":
    main()
