# -*- coding: utf-8 -*-
"""Web Recorder tests: masking, DevTools tab list and an end-to-end live recording
(local Chromium + local HTTP server only; skipped when Playwright/Chromium is missing)."""
import http.server
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nexusx.codex.redact import MASK  # noqa: E402
from nexusx.web import cdp_browser  # noqa: E402
from nexusx.web.sanitize import URL_MASK, mask_body, mask_url, safe_filename  # noqa: E402


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class SanitizeTests(unittest.TestCase):
    def test_mask_url_oauth(self):
        u = "https://sdc.example.test/?code=1.ATwAzTuu&state=%2Findex.html&expanded=llm-gateway"
        m = mask_url(u)
        self.assertNotIn("1.ATwAzTuu", m)
        self.assertNotIn("index.html", m)
        self.assertEqual(m, "https://sdc.example.test/?code=REDACTED&state=REDACTED&expanded=llm-gateway")
        self.assertIn(URL_MASK, m)

    def test_mask_url_fragment_and_creds(self):
        m = mask_url("https://user:pw123@host.example.test/cb#access_token=abc.def&token_type=Bearer")
        self.assertNotIn("pw123", m)
        self.assertNotIn("abc.def", m)
        self.assertIn("token_type=Bearer", m)

    def test_mask_url_untouched(self):
        for u in ("https://docs.example.test/a/b.html?h=desktop", "data:image/png;base64,xx", "", "not a url"):
            self.assertEqual(mask_url(u), u)

    def test_mask_body_json(self):
        body = json.dumps({"consumerKey": "AbCdEf123456", "apiKey": "zzz", "name": "LLM Gateway",
                           "items": [{"date": "2026-12-08", "model": "claude-x", "cost": 4.56, "access_token": "q"}],
                           "callback": "https://x.example.test/cb?code=SECRET1"})
        out, is_json = mask_body(body, "application/json")
        self.assertTrue(is_json)
        for secret in ("AbCdEf123456", "zzz", "SECRET1", '"q"'):
            self.assertNotIn(secret, out)
        data = json.loads(out)
        self.assertEqual(data["items"][0]["cost"], 4.56)
        self.assertEqual(data["name"], "LLM Gateway")

    def test_mask_body_text(self):
        out, is_json = mask_body("Authorization: Bearer abcdefghijkl123", "text/plain")
        self.assertFalse(is_json)
        self.assertNotIn("abcdefghijkl123", out)

    def test_safe_filename(self):
        self.assertEqual(safe_filename("sdc.example.test/api/core/v1?x=1"), "sdc.example.test_api_core_v1_x_1")
        self.assertEqual(safe_filename(""), "page")


class _DevToolsStub(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/json/version":
            data = {"Browser": "Chrome/140.0"}
        elif self.path == "/json/list":
            data = [{"id": "T1", "type": "page", "title": "Docs", "url": "https://docs.example.test/"},
                    {"id": "T2", "type": "service_worker", "title": "sw", "url": "https://docs.example.test/sw.js"},
                    {"id": "T3", "type": "page", "title": "ext", "url": "chrome-extension://abc/x.html"}]
        else:
            self.send_response(404)
            self.end_headers()
            return
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)


class TabListTests(unittest.TestCase):
    def test_list_tabs_filters(self):
        port = free_port()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), _DevToolsStub)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            tabs = cdp_browser.list_tabs([port])
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual([t["id"] for t in tabs], ["T1"])
        self.assertEqual(tabs[0]["browser"], "Chrome")
        self.assertEqual(tabs[0]["port"], port)

    def test_closed_port(self):
        self.assertEqual(cdp_browser.list_tabs([free_port()]), [])


MAIN_HTML = """<!doctype html><html><head><title>Main Test Page</title></head><body>
<main><h1>Setup guide</h1><p>Use the <a href="/second.html">second page</a> and <code>claude --version</code>.</p>
<table><tr><th>Field</th><th>Value</th></tr><tr><td>Base URL</td><td>https://llm.example.test</td></tr></table>
<ul><li>one</li><li>two<ul><li>nested</li></ul></li></ul>
<pre>echo hello</pre><div style="display:none">HIDDEN TEXT</div>
<details><summary>More</summary><p>Inside details</p></details></main>
<script>
fetch('/api/costs?code=OAUTHCODE1').then(r => r.json()).then(d => { document.getElementById('out').textContent = 'Total: ' + d.total; });
setTimeout(() => window.open('/second.html', '_blank'), 400);
</script><div id="out">loading</div></body></html>"""

SECOND_HTML = "<!doctype html><html><head><title>Second Tab</title></head><body><h2>Second page body</h2></body></html>"


class _Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/costs"):
            raw, ct = json.dumps({"total": 10.09, "apiKey": "TOPSECRETKEY", "days": [{"d": "2026-12-08", "eur": 6.51}]}).encode(), "application/json"
        elif self.path.startswith("/second"):
            raw, ct = SECOND_HTML.encode(), "text/html; charset=utf-8"
        elif self.path.startswith("/forbidden"):
            self.send_response(403)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>403 Forbidden</h1>")
            return
        else:
            raw, ct = MAIN_HTML.encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.end_headers()
        self.wfile.write(raw)


def _chromium_path():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            p = pw.chromium.executable_path
        return p if p and Path(p).exists() else None
    except Exception:
        return None


@unittest.skipUnless(_chromium_path(), "Playwright Chromium not installed")
class LiveRecorderE2E(unittest.TestCase):
    def test_multi_tab_recording(self):
        from nexusx.web.live_recorder import LiveRecorder
        tmp = Path(tempfile.mkdtemp())
        site_port, dbg_port = free_port(), free_port()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", site_port), _Site)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        proc = subprocess.Popen([_chromium_path(), "--headless=new", f"--remote-debugging-port={dbg_port}",
                                 f"--user-data-dir={tmp / 'profile'}", "--no-first-run", "--disable-popup-blocking",
                                 "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                if cdp_browser.port_info(dbg_port):
                    break
                time.sleep(0.25)
            self.assertTrue(cdp_browser.port_info(dbg_port), "DevTools port did not open")
            done = threading.Event()
            logs = []
            rec = LiveRecorder(dbg_port, tmp / "out", {k: True for k in ("text", "html", "links", "meta", "forms", "dom", "snap",
                                                                          "bodies", "console", "storage", "cookies", "perf")},
                               urls=[f"http://127.0.0.1:{site_port}/main.html", f"http://127.0.0.1:{site_port}/forbidden"],
                               on_log=lambda m, t="info": logs.append(m), on_done=lambda sd: done.set())
            rec.start()
            time.sleep(9)
            rec.stop()
            self.assertTrue(done.wait(60), "recorder did not finish")
            sd = rec.session_dir
            self.assertTrue((sd / "web_analysis_report.md").exists(), "\n".join(logs))
            titles = {p["title"] for p in rec.pages}
            self.assertIn("Main Test Page", titles, "\n".join(logs))
            self.assertIn("Second Tab", titles, "new tab opened by the page must be recorded")
            main = next(p for p in rec.pages if p["title"] == "Main Test Page")
            md = (sd / main["folder"] / "page.md").read_text(encoding="utf-8")
            self.assertIn("# Setup guide", md)
            self.assertIn("| Base URL | https://llm.example.test |", md)
            self.assertIn("`claude --version`", md)
            self.assertIn("  - nested", md)
            self.assertIn("```\necho hello\n```", md)
            self.assertIn("Inside details", md)
            self.assertNotIn("HIDDEN TEXT", md)
            self.assertTrue(any(p["status"] == 403 for p in rec.pages), "403 page must be flagged")
            net = json.loads((sd / "network" / "network_log.json").read_text(encoding="utf-8"))
            api = [h for h in net if "/api/costs" in h["url"]]
            self.assertTrue(api and api[0]["method"] == "GET" and api[0]["status"] == 200)
            self.assertNotIn("OAUTHCODE1", json.dumps(net))
            body = (sd / api[0]["body_file"]).read_text(encoding="utf-8")
            self.assertIn("10.09", body)
            self.assertNotIn("TOPSECRETKEY", body)
            allt = (sd / "ALL_PAGES_TEXT.md").read_text(encoding="utf-8")
            self.assertIn("Second page body", allt)
            self.assertTrue(cdp_browser.port_info(dbg_port), "recorder must not close the user's browser")
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except Exception:
                proc.kill()
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
