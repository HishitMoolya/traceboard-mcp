"""Read-only snapshot queries. No user-controlled file or network access."""
from collections import Counter, defaultdict, deque
from math import log
from typing import Literal
from urllib.parse import quote
import json
import re

from pydantic import BaseModel, Field

from .indexer import NAME, eligible


class Source(BaseModel):
    language: str
    test: bool
    lines: int = Field(ge=0)
    status: Literal["ok", "parse_error"]
    symbols: list[tuple[int, str, str]]
    imports: dict[str, int]


class Project(BaseModel):
    name: str = Field(pattern="^" + NAME.pattern + "$")
    commit: str | None = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
    total_files: int = Field(ge=0)
    files: dict[str, Source]


class Hit(BaseModel):
    repo: str
    path: str
    kind: str
    name: str
    line: int | None
    url: str
    score: float


class Results(BaseModel):
    matched: int
    hits: list[Hit]


def tokens(text):
    split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return re.findall("[a-z0-9]+", split.lower())


class Index:
    def __init__(self, path):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["schema"] != 1 or not NAME.fullmatch(raw["owner"]):
            raise ValueError("Invalid snapshot schema or owner")
        self.owner = raw["owner"]
        self.projects = {}
        self.incoming = defaultdict(dict)
        self.rows = []
        self.df = Counter()
        for item in raw["repos"]:
            project = Project.model_validate(item)
            name = project.name
            if name in self.projects or (not project.commit and project.files):
                raise ValueError("Duplicate repository or missing revision")
            self.projects[name] = project
            for filename, file in project.files.items():
                if not eligible(filename):
                    raise ValueError("Invalid source path")
                for target, line in file.imports.items():
                    if target not in project.files or not 1 <= line <= file.lines:
                        raise ValueError("Invalid import location")
                    self.incoming[name, target][filename] = line
                for line, kind, label in [(None, "file", filename), *file.symbols]:
                    if line is not None and not 1 <= line <= file.lines:
                        raise ValueError("Invalid symbol location")
                    # Repeat the label to favor matches on the definition itself.
                    terms = Counter(tokens(f"{label} {label} {filename} {file.language}"))
                    self.rows.append((name, filename, line, kind, label, terms, terms.total()))
                    self.df.update(terms.keys())
        self.avg = sum(row[-1] for row in self.rows) / max(1, len(self.rows)) or 1

    def repo(self, name):
        if name not in self.projects:
            raise ValueError("Unknown repository. Use list_repositories for exact names.")
        return self.projects[name]

    def file(self, name, path):
        project = self.repo(name)
        if path not in project.files:
            raise ValueError("Unknown file. Use list_files for indexed paths.")
        return project.files[path]

    def link(self, name, path=None, line=None):
        root = f"https://github.com/{self.owner}/{name}"
        commit = self.repo(name).commit
        if path is None:
            return f"{root}/tree/{commit}" if commit else root
        return f"{root}/blob/{commit}/{quote(path)}" + (f"#L{line}" if line else "")

    def summary(self, name):
        project = self.repo(name)
        files = project.files.values()
        return dict(repo=name, commit=project.commit, url=self.link(name),
                    total_files=project.total_files, indexed=len(files),
                    languages=dict(Counter(f.language for f in files)),
                    symbols=sum(len(f.symbols) for f in files),
                    imports=sum(len(f.imports) for f in files),
                    test_files=sum(f.test for f in files),
                    parse_errors=sum(f.status != "ok" for f in files))

    def search(self, query, repo=None, kind="all", limit=8):
        if repo is not None:
            self.repo(repo)
        wanted = set(tokens(query))
        if not wanted:
            raise ValueError("Enter an identifier, path or search terms.")
        hits = []
        for name, path, line, tag, label, terms, size in self.rows:
            if repo is not None and name != repo:
                continue
            if kind != "all" and kind != tag:
                continue
            overlap = wanted.intersection(terms)
            if not overlap:
                continue
            score = 0.0
            for term in sorted(overlap):
                df = self.df[term]
                idf = log(1 + (len(self.rows) - df + 0.5) / (df + 0.5))
                score += idf * terms[term] * 2.2 / (terms[term] + 1.2 * (0.25 + 0.75 * size / self.avg))
            score *= len(overlap) / len(wanted)
            if query.casefold().strip() == label.casefold():
                score += 20
            hits.append(Hit(repo=name, path=path, kind=tag, name=label, line=line,
                            url=self.link(name, path, line), score=round(score, 4)))
        hits.sort(key=lambda h: (-h.score, h.repo, h.path, h.line or 0))
        return Results(matched=len(hits), hits=hits[:limit])

    def traverse(self, repo, path, direction, depth):
        """One shortest path per reachable file. Edge citations always point to importers."""
        self.file(repo, path)
        queue = deque([(path, [])])
        seen = {path}
        nodes = []
        while queue:
            current, chain = queue.popleft()
            if len(chain) >= depth:
                continue
            reverse = direction == "dependents"
            edges = self.incoming.get((repo, current), {}) if reverse else self.file(repo, current).imports
            for dest, line in sorted(edges.items()):
                if dest in seen:
                    continue
                seen.add(dest)
                importer, imported = (dest, current) if reverse else (current, dest)
                steps = chain + [dict(importer=importer, imported=imported,
                                      line=line, url=self.link(repo, importer, line))]
                nodes.append(dict(path=dest, test=self.file(repo, dest).test,
                                  distance=len(steps), chain=steps))
                queue.append((dest, steps))
        return nodes

    def review(self, repo, paths, depth):
        affected = {}
        for path in dict.fromkeys(paths):
            file = self.file(repo, path)
            if file.test:
                affected[path] = dict(path=path, test=True, distance=0, chain=[])
            for node in self.traverse(repo, path, "dependents", depth):
                key = node["path"]
                if key not in affected or node["distance"] < affected[key]["distance"]:
                    affected[key] = node
        tests = sorted((n for n in affected.values() if n["test"]),
                       key=lambda n: (n["distance"], n["path"]))
        return dict(changed=list(dict.fromkeys(paths)), depth=depth,
                    dependents=sorted(affected.keys() - set(paths))[:50],
                    dependent_count=len(affected.keys() - set(paths)),
                    candidate_tests=tests[:12], test_count=len(tests),
                    note="Static import paths only. Run the full suite before merging.")
