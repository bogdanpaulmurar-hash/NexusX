# -*- coding: utf-8 -*-
"""
Live Web Recorder: attaches with Playwright (CDP) to a *real* Chrome / Edge started with a
local DevTools port (see cdp_browser), so pages that refuse automation browsers still work.

  • records the tabs the user picked from the open-tab list, the URLs to open (one new tab
    each) and — optionally — every tab opened during the session (links, popups, Ctrl+T)
  • one snapshot folder per page state: readable text (page.md), HTML, links, meta, forms,
    DOM map, screenshot; taken after each load/navigation, again a few seconds later
    (SPA data) and on STOP; identical states are skipped
  • network log with one entry per request (HTTP method, status, type, tab) and the bodies
    of XHR/fetch JSON/text responses, secrets masked
  • snapshots are written immediately, so closing the browser does not lose them
  • never closes the user's browser: on STOP it only disconnects
"""
from __future__ import annotations

import datetime
import hashlib
import json
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence
from urllib.parse import urlsplit

from .. import APP_NAME, APP_VERSION
from ..codex.redact import MASK
from . import page_js as J
from .recorder import TRACKER_JS
from .sanitize import mask_body, mask_url, safe_filename

Callback = Optional[Callable[..., None]]

BODY_TYPES = ("xhr", "fetch", "eventsource", "other")
TEXT_MIME = ("json", "text/", "xml", "javascript", "graphql", "csv", "x-www-form-urlencoded")
MAX_BODY = 3 * 1024 * 1024
MAX_BODIES_TOTAL = 120 * 1024 * 1024
SNAP_DELAYS = (1.5, 6.0)  # after load / navigation: first snapshot, then once more for late SPA data


class _Tab:
    def __init__(self, page, index: int, origin: str):
        self.page, self.index, self.origin = page, index, origin
        self.due: List[float] = []
        self.last_hash = ""
        self.closed = False
        self.doc_status: Dict[str, int] = {}
        self.url = ""


class LiveRecorder:
    def __init__(self, port: int, out_dir: Path, opts: Dict[str, bool], urls: Sequence[str] = (),
                 tab_ids: Sequence[str] = (), include_new_tabs: bool = True, reload_selected: bool = True,
                 mask_secrets: bool = True, browser_label: str = "Chrome",
                 on_log: Callback = None, on_event: Callback = None, on_progress: Callback = None,
                 on_done: Callback = None):
        self.port, self.out_dir, self.opts = port, Path(out_dir), opts
        self.urls = [u.strip() for u in urls if u and u.strip()]
        self.tab_ids = set(tab_ids)
        self.include_new_tabs, self.reload_selected = include_new_tabs, reload_selected
        self.mask_secrets, self.browser = mask_secrets, browser_label
        self.on_log, self.on_event, self.on_progress, self.on_done = on_log, on_event, on_progress, on_done
        self.running = False
        self.paused = False
        self.events: List[Dict] = []
        self.har: List[Dict] = []
        self.console: List[Dict] = []
        self.links: List[Dict] = []
        self.pages: List[Dict] = []
        self.session_dir: Optional[Path] = None
        self.url = self.urls[0] if self.urls else ""
        self._tabs: List[_Tab] = []
        self._resp_queue: List = []
        self._new_pages: List = []
        self._snap_now = False
        self._seq = 0
        self._body_seq = 0
        self._body_bytes = 0
        self._disconnected = False
        self._thread: Optional[threading.Thread] = None

    # ── control (UI thread) ──
    def start(self) -> None:
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def toggle_pause(self) -> bool:
        self.paused = not self.paused
        return self.paused

    def stop(self) -> None:
        self.running = False
        self.paused = False

    def snapshot_now(self) -> None:
        self._snap_now = True

    # ── helpers ──
    def _log(self, msg: str, tag: str = "info"):
        if self.on_log:
            self.on_log(msg, tag)

    def _prog(self, pct: float, label: str):
        if self.on_progress:
            self.on_progress(pct, label)

    def _mu(self, url: str) -> str:
        return mask_url(url) if self.mask_secrets else url

    def _event(self, evt: Dict):
        evt.setdefault("time", datetime.datetime.now().strftime("%H:%M:%S"))
        for k in ("url", "value", "href"):
            if isinstance(evt.get(k), str) and "://" in evt[k]:
                evt[k] = self._mu(evt[k])
        self.events.append(evt)
        if self.on_event:
            self.on_event(evt)

    @staticmethod
    def _target_id(page) -> str:
        try:
            s = page.context.new_cdp_session(page)
            try:
                return s.send("Target.getTargetInfo")["targetInfo"]["targetId"]
            finally:
                s.detach()
        except Exception:
            return ""

    # ── tab wiring ──
    def _attach(self, page, origin: str) -> _Tab:
        for t in self._tabs:
            if t.page is page:
                return t
        tab = _Tab(page, len(self._tabs) + 1, origin)
        self._tabs.append(tab)
        try:
            tab.url = page.url
        except Exception:
            pass

        def on_nav(frame, tab=tab):
            try:
                if frame != tab.page.main_frame:
                    return
                url = frame.url
            except Exception:
                return
            if url != tab.url:
                tab.url = url
                self._event({"type": "navigate", "element": f"tab {tab.index}", "value": url, "url": url, "tab": tab.index})
                self._log(f"Tab {tab.index}: {self._mu(url)[:140]}")
            now = time.time()
            tab.due = [now + d for d in SNAP_DELAYS]

        def on_load(_p=None, tab=tab):
            now = time.time()
            tab.due = [now + d for d in SNAP_DELAYS]

        def on_close(_p=None, tab=tab):
            tab.closed = True
            self._event({"type": "tab_closed", "element": f"tab {tab.index}", "value": "", "url": tab.url, "tab": tab.index})

        page.on("framenavigated", on_nav)
        page.on("load", on_load)
        page.on("close", on_close)
        page.on("response", lambda r, tab=tab: self._resp_queue.append((tab, r)))
        page.on("requestfailed", lambda rq, tab=tab: self._on_failed(tab, rq))
        if self.opts.get("console", True):
            page.on("console", lambda m, tab=tab: self.console.append(
                {"tab": tab.index, "level": m.type, "msg": (m.text or "")[:500], "time": datetime.datetime.now().isoformat(timespec="seconds")}))
        try:
            page.add_init_script(TRACKER_JS)
        except Exception:
            pass
        try:
            page.evaluate(TRACKER_JS)
        except Exception:
            pass
        tab.due = [time.time() + 0.5, time.time() + SNAP_DELAYS[1]]
        self._event({"type": "tab_attached", "element": f"tab {tab.index}", "value": origin, "url": tab.url, "tab": tab.index})
        self._log(f"Tab {tab.index} ({origin}): {self._mu(tab.url)[:140]}", "ok")
        return tab

    def _on_failed(self, tab: _Tab, rq) -> None:
        try:
            self.har.append({"tab": tab.index, "method": rq.method, "status": "FAILED", "type": rq.resource_type,
                             "mime": "", "url": self._mu(rq.url), "error": (rq.failure or "")[:200],
                             "time": datetime.datetime.now().isoformat(timespec="seconds")})
        except Exception:
            pass

    # ── network ──
    def _process_responses(self) -> None:
        q, self._resp_queue = self._resp_queue, []
        for tab, r in q:
            try:
                rq = r.request
                rtype = rq.resource_type
                ct = (r.headers or {}).get("content-type", "")
                entry = {"tab": tab.index, "method": rq.method, "status": r.status, "type": rtype, "mime": ct.split(";")[0],
                         "url": self._mu(r.url), "time": datetime.datetime.now().isoformat(timespec="seconds")}
                if rtype == "document":
                    try:
                        if rq.frame == tab.page.main_frame:
                            tab.doc_status[r.url] = r.status
                            if r.status >= 400:
                                self._log(f"⚠️ Tab {tab.index}: pagina a raspuns {r.status} — {self._mu(r.url)[:120]}", "warn")
                    except Exception:
                        pass
                if self.opts.get("bodies", True) and rtype in BODY_TYPES and 200 <= r.status < 300 \
                        and any(m in ct.lower() for m in TEXT_MIME) and self._body_bytes < MAX_BODIES_TOTAL:
                    entry.update(self._save_body(r, rq, ct))
                if rq.post_data and rtype in BODY_TYPES:
                    pd = rq.post_data[:20000]
                    entry["post_data"] = mask_body(pd, rq.headers.get("content-type", ""))[0] if self.mask_secrets else pd
                self.har.append(entry)
            except Exception:
                continue

    def _save_body(self, r, rq, ct: str) -> Dict:
        try:
            raw = r.body()
        except Exception as e:  # noqa: BLE001
            return {"body_error": str(e)[:120]}
        if len(raw) > MAX_BODY:
            return {"body_error": f"skipped ({len(raw) // 1024} KB > {MAX_BODY // 1024} KB)"}
        text = raw.decode("utf-8", "replace")
        if self.mask_secrets:
            text, is_json = mask_body(text, ct)
        else:
            is_json = "json" in ct.lower()
        self._body_seq += 1
        p = urlsplit(r.url)
        name = f"{self._body_seq:04d}_{rq.method}_{safe_filename(p.netloc + p.path, 70)}.{'json' if is_json else 'txt'}"
        bd = self.session_dir / "network" / "bodies"
        bd.mkdir(parents=True, exist_ok=True)
        (bd / name).write_text(text, encoding="utf-8")
        self._body_bytes += len(raw)
        return {"body_file": f"network/bodies/{name}", "body_size": len(raw)}

    # ── events from the in-page tracker ──
    def _drain_events(self, tab: _Tab) -> None:
        try:
            evts = tab.page.evaluate("() => { const e = window.__ucex_events || []; window.__ucex_events = []; return e; }") or []
        except Exception:
            return
        for ev in evts:
            if ev.get("type") in ("fetch", "xhr"):
                continue  # already in the network log, with status
            tag, eid = ev.get("tag", ""), ev.get("id", "")
            ev["element"] = f"<{tag}#{eid}>" if eid else (f"<{tag}>" if tag else ev.get("type", ""))
            ev["value"] = ev.get("text") or ev.get("value") or ev.get("url", "")
            ev["url"] = ev.get("url") or ev.get("page", "")
            ev["tab"] = tab.index
            self._event(ev)

    # ── snapshots ──
    def _eval(self, target, body: str, default=None):
        try:
            return target.evaluate(J.as_function(body))
        except Exception:
            return default

    def _snapshot(self, tab: _Tab, final: bool = False) -> None:
        page = tab.page
        if tab.closed:
            return
        try:
            url, title = page.url, page.title()
        except Exception:
            return
        if url.startswith(("about:blank", "chrome://", "edge://", "devtools://")) and not final:
            if url.startswith("about:blank") and not tab.due:
                tab.due = [time.time() + 1.0]  # a new tab that has not navigated yet: look again shortly
            return
        text = self._eval(page, J.PAGE_MARKDOWN_JS, "") or ""
        frames_md = []
        try:
            for fr in page.frames[1:]:
                if fr.url and not fr.url.startswith("about:"):
                    ft = self._eval(fr, J.PAGE_MARKDOWN_JS, "") or ""
                    if ft.strip():
                        frames_md.append((fr.url, ft))
        except Exception:
            pass
        h = hashlib.sha1((url + "\n" + text + "".join(f for _, f in frames_md)).encode("utf-8", "replace")).hexdigest()
        if h == tab.last_hash and not final:
            return
        changed = h != tab.last_hash
        tab.last_hash = h
        if not changed and final:
            prev = next((p for p in reversed(self.pages) if p["tab"] == tab.index), None)
            if prev:  # same content: only add final-only artefacts to the last folder
                self._final_extras(tab, self.session_dir / prev["folder"], prev)
                return
        self._seq += 1
        slug = safe_filename((urlsplit(url).netloc + "_" + (title or urlsplit(url).path))[:80], 50)
        folder = f"pages/{self._seq:02d}_tab{tab.index}_{slug}"
        pd = self.session_dir / folder
        pd.mkdir(parents=True, exist_ok=True)
        status = tab.doc_status.get(url)
        murl = self._mu(url)
        o = self.opts
        header = f"# {title or '(no title)'}\n\nURL: {murl}\nTab: {tab.index} ({tab.origin})\n" \
                 f"HTTP status: {status if status is not None else 'n/a'}\nCaptured: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n\n---\n\n"
        body = text
        for furl, ft in frames_md:
            body += f"\n\n---\n\n## [frame] {self._mu(furl)}\n\n{ft}"
        if o.get("text", True):
            (pd / "page.md").write_text(header + body + "\n", encoding="utf-8")
        files = ["page.md"] if o.get("text", True) else []
        if o.get("html", True):
            try:
                (pd / "page_source.html").write_text(page.content(), encoding="utf-8")
                files.append("page_source.html")
            except Exception:
                pass
        if o.get("links", True):
            links = self._eval(page, J.LINKS_JS, []) or []
            for fr in page.frames[1:]:
                links += self._eval(fr, J.LINKS_JS, []) or []
            for ln in links:
                ln["href"] = self._mu(ln.get("href", ""))
            self._json(pd / "links.json", links)
            seen = {ln.get("href") for ln in self.links}
            for ln in links:
                if ln.get("href") not in seen:
                    seen.add(ln.get("href"))
                    self.links.append(ln)
            files.append("links.json")
        for key, js, fn in (("meta", J.META_JS, "meta_tags.json"), ("forms", J.FORMS_JS, "forms.json"), ("dom", J.DOM_JS, "dom_map.json")):
            if o.get(key, True):
                self._json(pd / fn, self._eval(page, js, []) or [])
                files.append(fn)
        if o.get("snap", True):
            try:
                visible = final or self._eval(page, "return document.visibilityState", "") == "visible"
                if visible:
                    if final:
                        page.bring_to_front()
                    page.screenshot(path=str(pd / "screenshot.png"), full_page=True, timeout=12000)
                    files.append("screenshot.png")
            except Exception:
                pass
        info = {"seq": self._seq, "tab": tab.index, "origin": tab.origin, "title": title, "url": murl, "status": status,
                "folder": folder, "files": files, "chars": len(body), "final": final,
                "time": datetime.datetime.now().strftime("%H:%M:%S")}
        self.pages.append(info)
        if final:
            self._final_extras(tab, pd, info)
        warn = f" ⚠️ HTTP {status}" if status and status >= 400 else ""
        self._log(f"📸 Snapshot {self._seq:02d} (tab {tab.index}): {title[:60] if title else murl[:60]}{warn}", "warn" if warn else "ok")

    def _final_extras(self, tab: _Tab, pd: Path, info: Dict) -> None:
        page, o = tab.page, self.opts
        try:
            if o.get("storage", True):
                data = self._eval(page, J.STORAGE_JS, {}) or {}
                if self.mask_secrets:
                    for bucket in data.values():
                        for k in list(bucket):
                            if any(s in k.lower() for s in J.STORAGE_SECRET_WORDS):
                                bucket[k] = MASK
                self._json(pd / "storage.json", data)
                info["files"].append("storage.json")
            if o.get("cookies", True):
                cookies = page.context.cookies([page.url])
                if self.mask_secrets:
                    cookies = [dict(c, value=MASK if c.get("value") else "") for c in cookies]
                self._json(pd / "cookies.json", cookies)
                info["files"].append("cookies.json")
            if o.get("perf", True):
                self._json(pd / "performance.json", self._eval(page, J.PERF_JS, {}) or {})
                info["files"].append("performance.json")
            if o.get("css"):
                data = self._eval(page, J.CSS_JS, []) or []
                (pd / "styles.css").write_text("".join(f"/* === {x.get('href', '')} === */\n{x.get('css', '')}\n\n" for x in data), encoding="utf-8")
                info["files"].append("styles.css")
            if o.get("js"):
                data = self._eval(page, J.SCRIPTS_JS, []) or []
                (pd / "scripts.js").write_text("".join(f"// === {x.get('src', '')} ===\n{x.get('content', '')}\n\n" for x in data), encoding="utf-8")
                info["files"].append("scripts.js")
        except Exception as e:  # noqa: BLE001
            self._log(f"Extra artefacte tab {tab.index}: {e}", "warn")

    @staticmethod
    def _json(path: Path, data) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # ── main loop ──
    def _pump(self, ms: int) -> None:
        for t in self._tabs:
            if not t.closed:
                try:
                    t.page.wait_for_timeout(ms)
                    return
                except Exception:
                    t.closed = True
        time.sleep(ms / 1000.0)

    def _attach_new_pages(self) -> int:
        n = 0
        while self._new_pages:
            np_ = self._new_pages.pop(0)
            if not any(t.page is np_ for t in self._tabs):
                self._attach(np_, "new tab")
                n += 1
        return n

    def _run(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            self._log(f"EROARE import: {e}. Instaleaza playwright (Setari → dependinte).", "error")
            self.running = False
            if self.on_done:
                self.on_done(None)
            return
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = self.out_dir / f"session_{ts}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self._started = ts
        self._log("=" * 50, "title")
        self._log(f" {APP_NAME} Live Recorder v{APP_VERSION} — {self.browser} (port {self.port})", "title")
        self._log("=" * 50, "title")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}", timeout=20000)
                browser.on("disconnected", lambda _b=None: setattr(self, "_disconnected", True))
                ctx = browser.contexts[0] if browser.contexts else browser.new_context()
                self._log("Conectat la browser (CDP).", "ok")
                if self.tab_ids:
                    for c in browser.contexts:
                        for p in list(c.pages):
                            if self._target_id(p) in self.tab_ids:
                                t = self._attach(p, "selected")
                                if self.reload_selected:
                                    try:
                                        p.reload(wait_until="domcontentloaded", timeout=60000)
                                    except Exception as e:  # noqa: BLE001
                                        self._log(f"Reload tab {t.index}: {str(e)[:120]}", "warn")
                    missing = len(self.tab_ids) - len(self._tabs)
                    if missing > 0:
                        self._log(f"{missing} file selectate nu mai sunt deschise.", "warn")
                if self.include_new_tabs:
                    for c in browser.contexts:
                        c.on("page", lambda p: self._new_pages.append(p))
                for u in self.urls:
                    if not u.lower().startswith(("http://", "https://", "file:")):
                        u = "https://" + u
                    p = ctx.new_page()
                    self._attach(p, "opened")
                    try:
                        p.goto(u, wait_until="domcontentloaded", timeout=90000)
                    except Exception as e:  # noqa: BLE001
                        self._log(f"Deschidere {self._mu(u)[:100]}: {str(e).splitlines()[0][:120]}", "warn")
                    if p in self._new_pages:
                        self._new_pages.remove(p)
                if not self._tabs:
                    self._log("Nicio fila de inregistrat (alege file sau introdu linkuri).", "error")
                self._log("Inregistrare activa — navigheaza; filele noi sunt urmarite automat.", "ok")
                while self.running and not self._disconnected:
                    self._pump(300)
                    self._attach_new_pages()
                    self._process_responses()
                    if self.paused:
                        continue
                    now = time.time()
                    for t in self._tabs:
                        if t.closed:
                            continue
                        self._drain_events(t)
                        if self._snap_now or (t.due and now >= t.due[0]):
                            while t.due and now >= t.due[0]:
                                t.due.pop(0)
                            self._snapshot(t)
                    self._snap_now = False
                self._prog(10, "Snapshot final…")
                if not self._disconnected:
                    if self._attach_new_pages():  # tabs that appeared right before STOP
                        self._pump(1500)
                    self._process_responses()
                    for t in self._tabs:
                        self._drain_events(t)
                        self._snapshot(t, final=True)
                else:
                    self._log("Browserul a fost inchis — salvez ce s-a capturat.", "warn")
                # leaving the with-block disconnects Playwright; the user's browser stays open
            self._write_reports()
        except Exception as e:  # noqa: BLE001
            self._log(f"EROARE: {str(e).splitlines()[0] if str(e) else e}", "error")
            try:
                self._write_reports()
            except Exception:
                pass
        finally:
            self.running = False
            self._log("══ Sesiune incheiata ══", "title")
            if self.on_done:
                self.on_done(self.session_dir)

    # ── reports ──
    def _write_reports(self) -> None:
        sd = self.session_dir
        if not sd:
            return
        self._prog(70, "Raport…")
        if self.har:
            (sd / "network").mkdir(exist_ok=True)
            self._json(sd / "network" / "network_log.json", self.har)
        if self.events:
            self._json(sd / "events.json", self.events)
        if self.console:
            self._json(sd / "console_log.json", self.console)
        self._json(sd / "pages.json", self.pages)
        rep = [f"# {APP_NAME} v{APP_VERSION} — Web Analysis Report (live)\n\n",
               f"**Browser:** {self.browser} (DevTools port {self.port})  \n**Start:** {self._started}  \n",
               f"**Opened URLs:** {', '.join(self._mu(u) for u in self.urls) or '—'}  \n",
               f"**Tabs recorded:** {len(self._tabs)}  \n**Snapshots:** {len(self.pages)}  \n",
               f"**Secrets masked:** {'yes' if self.mask_secrets else 'NO'}\n\n",
               "All readable page texts are also concatenated in `ALL_PAGES_TEXT.md`.\n\n---\n\n## Pages\n\n",
               "| # | Tab | Status | Title | URL | Folder |\n|---|---|---|---|---|---|\n"]
        for p in self.pages:
            st = p["status"] if p["status"] is not None else ""
            flag = " ⚠️" if isinstance(st, int) and st >= 400 else ""
            rep.append(f"| {p['seq']:02d} | {p['tab']} | {st}{flag} | {(p['title'] or '').replace('|', '/')[:70]} | "
                       f"{p['url'][:110]} | `{p['folder']}` |\n")
        bad = [p for p in self.pages if isinstance(p["status"], int) and p["status"] >= 400]
        if bad:
            rep.append(f"\n> ⚠️ {len(bad)} snapshot(s) of pages that answered with an HTTP error (e.g. 403 after a login redirect). "
                       "Their text is probably an error page, not the expected content.\n")
        api = [h for h in self.har if h.get("body_file")]
        rep.append(f"\n## API responses with saved body ({len(api)})\n\n")
        if api:
            rep.append("| Tab | Method | Status | Type | URL | Body |\n|---|---|---|---|---|---|\n")
            for h in api:
                rep.append(f"| {h['tab']} | {h['method']} | {h['status']} | {h['type']} | {h['url'][:120]} | `{h['body_file']}` |\n")
        failed = [h for h in self.har if h.get("status") == "FAILED" or (isinstance(h.get("status"), int) and h["status"] >= 400)]
        rep.append(f"\n## Network\n{len(self.har)} requests — `network/network_log.json`; {len(failed)} failed or ≥ 400.\n\n")
        if failed:
            rep.append("| Tab | Method | Status | Type | URL |\n|---|---|---|---|---|\n")
            for h in failed[:60]:
                rep.append(f"| {h['tab']} | {h['method']} | {h['status']} | {h['type']} | {h['url'][:120]} |\n")
        if self.events:
            rep.append(f"\n## Interactions\n{len(self.events)} events — `events.json`\n\n| Time | Tab | Type | Element | Value | URL |\n|---|---|---|---|---|---|\n")
            for ev in self.events[:150]:
                rep.append(f"| {ev.get('time', '')} | {ev.get('tab', '')} | {ev.get('type', '')} | {str(ev.get('element', ''))[:30]} | "
                           f"{str(ev.get('value', '')).replace('|', '/')[:50]} | {str(ev.get('url', ''))[:70]} |\n")
        (sd / "web_analysis_report.md").write_text("".join(rep), encoding="utf-8")
        allt = [f"# All page texts — {APP_NAME} session {self._started}\n"]
        for p in self.pages:
            f = sd / p["folder"] / "page.md"
            if f.exists():
                allt.append(f"\n\n{'=' * 80}\n<!-- snapshot {p['seq']:02d} · tab {p['tab']} · {p['folder']} -->\n\n")
                allt.append(f.read_text(encoding="utf-8"))
        (sd / "ALL_PAGES_TEXT.md").write_text("".join(allt), encoding="utf-8")
        zp = self.out_dir / f"{sd.name}.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
            for fp in sd.rglob("*"):
                if fp.is_file():
                    zf.write(fp, fp.relative_to(self.out_dir))
        self._log(f"✅ Raport + ZIP: {zp}", "ok")
        self._prog(100, "✅ Complet")
