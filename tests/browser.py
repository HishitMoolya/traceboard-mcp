"""Optional smoke test with Playwright and an installed Chrome or Chromium."""
import os
import time
import shutil
import socket
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright


def check(page, url):
    page.goto(url)
    expect(page.locator("#status")).to_have_text("Connected")
    expect(page.locator("#out")).to_contain_text("build_temporal_edges")
    assert page.locator("#out a").first.get_attribute("href").endswith("graphguard/graph.py#L9")
    page.screenshot(path="playground.png", full_page=True)
    cases = {
        "Plan a change": "2 candidate tests",
        "Trace imports": "tests/test_graph.py imports",
        "Inspect file": "build_temporal_edges",
        "Compare repos": "Shared languages",
        "Browse files": "graphguard/graph.py",
        "Repositories": "folio-rag",
        "Search code": "build_temporal_edges",
    }
    for label, result in cases.items():
        page.get_by_role("button", name=label, exact=True).click()
        expect(page.locator("#out")).to_contain_text(result)
        page.locator("#json").click()
        expect(page.locator("#out")).to_contain_text("structuredContent")
        page.locator("#results").click()
    page.get_by_role("button", name="forecast", exact=True).click()
    expect(page.locator("#out")).to_contain_text("recursive_forecast")
    page.set_viewport_size({"width": 375, "height": 810})
    page.get_by_role("button", name="Plan a change").click()
    expect(page.locator("#out")).to_contain_text("2 candidate tests")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


if __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    proc = subprocess.Popen([sys.executable, "-m", "traceboard.server", "--http", "--port", port])
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN") or
                                         shutil.which("google-chrome") or shutil.which("chromium"))
            page = browser.new_page(viewport={"width": 1280, "height": 910})
            for _ in range(80):
                if proc.poll() is not None:
                    raise RuntimeError("Server stopped during startup")
                try:
                    with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Server did not start")
            check(page, f"http://127.0.0.1:{port}/")
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
