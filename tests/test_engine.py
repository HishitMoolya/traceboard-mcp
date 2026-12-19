import json
import tempfile
import unittest
from pathlib import Path

import httpx

from traceboard.engine import Index
from traceboard.indexer import collect, eligible, extract, save
from traceboard.server import BASE


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = Index(BASE / "snapshot.json")

    def test_golden_queries(self):
        cases = [
            ("temporal edges", "GraphGuard", "build_temporal_edges"),
            ("forecast", "foregrid-sales-intelligence", "recursive_forecast"),
            ("retrieve", "folio-rag", "retrieve"),
            ("score_match", "ai-job-match-analyser", "score_match"),
        ]
        for query, project, symbol in cases:
            with self.subTest(query=query):
                hit = self.index.search(query).hits[0]
                self.assertEqual((hit.repo, hit.name), (project, symbol))
                self.assertIn(self.index.repo(project).commit, hit.url)
                self.assertTrue(hit.url.endswith(f"#L{hit.line}"))

    def test_empty_and_filtered(self):
        self.assertFalse(self.index.search("unknownsymbol12345").hits)
        self.assertFalse(self.index.search("temporal", "hishitm").hits)
        self.assertEqual(self.index.summary("E-commerce-website")["indexed"], 0)
        self.assertTrue(all(h.kind == "file" for h in self.index.search("app", kind="file").hits))

    def test_navigation_rejects_unknown_input(self):
        for path in ["/etc/hosts", "../file.py", "https://example.org/"]:
            with self.assertRaises(ValueError):
                self.index.file("GraphGuard", path)
        with self.assertRaises(ValueError):
            self.index.repo("missing")

    def test_reverse_evidence(self):
        report = self.index.review("GraphGuard", ["graphguard/graph.py"] * 2, 3)
        self.assertEqual(report["test_count"], 2)
        proof = report["candidate_tests"][-1]["chain"][0]
        self.assertTrue(proof["url"].endswith("/tests/test_graph.py#L3"))
        self.assertEqual(proof["imported"], "graphguard/graph.py")

    def test_all_edges_and_symbols(self):
        for repo in self.index.projects.values():
            for p, f in repo.files.items():
                self.assertEqual(f.status, "ok")
                for node in self.index.traverse(repo.name, p, "dependencies", 1):
                    self.assertIn(node["path"], f.imports)
                    self.assertIn(p, self.index.incoming[repo.name, node["path"]])


class BuilderTests(unittest.TestCase):
    def test_cycles_shortest_path_and_depth(self):
        source = {"pkg/a.py": "from . import b", "pkg/b.py": "import pkg.a",
                  "src.js": "export const hello = () => 3",
                  "util.ts": "import {hello} from './src.js'",
                  "tests/a.js": "const mod = require('../util')",
                  "broken.py": "def :"}
        repo = extract("tiny", "a"*40, source, source)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            save("test", [repo], path)
            index = Index(path)
            self.assertEqual(index.summary("tiny")["parse_errors"], 1)
            self.assertEqual(len(index.traverse("tiny", "pkg/b.py", "dependencies", 5)), 1)
            self.assertEqual(index.review("tiny", ["src.js"], 1)["test_count"], 0)
            self.assertEqual(index.review("tiny", ["src.js"], 2)["test_count"], 1)
            self.assertEqual(index.review("tiny", ["src.js", "util.ts"], 2)["candidate_tests"][0]["distance"], 1)

    def test_public_only_and_pinned(self):
        def responder(request):
            self.assertNotIn("Authorization", request.headers)
            url = str(request.url)
            if "/users/" in url:
                return httpx.Response(200, json=[
                    dict(name=n, owner={"login": "demo"}, private=priv, visibility=visibility,
                         default_branch="main")
                    for n, priv, visibility in [("svc", False, "public"), ("closed", True, "private"),
                                                ("internal", False, "internal")]])
            self.assertIn("/demo/svc/", url)
            if "/commits/" in url:
                return httpx.Response(200, json={"sha": "f"*40})
            self.assertIn("f"*40, url)
            if "/trees/" in url:
                return httpx.Response(200, json={"truncated": False, "tree": [
                    {"path": "main.py", "type": "blob", "size": 90, "mode": "100644"}]})
            return httpx.Response(200, text="def run():\n    return 'omitted literal'")
        with httpx.Client(transport=httpx.MockTransport(responder)) as client:
            repos = collect(client, "demo", set())
        self.assertEqual(len(repos), 1)
        self.assertNotIn("omitted literal", json.dumps(repos))
        self.assertEqual(repos[0]["files"]["main.py"]["symbols"], [[1, "function", "run"]])

    def test_excludes(self):
        for name in ["../file.py", ".env", "dist/app.js", "node_modules/x/y.js", "test.min.js"]:
            self.assertFalse(eligible(name))

    def test_invalid_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            repo = extract("demo", "a"*40, ["x.py"], {"x.py": "def x(): pass"})
            repo["files"]["x.py"]["imports"]["bad.py"] = 3
            save("demo", [repo], path)
            with self.assertRaises(ValueError):
                Index(path)
