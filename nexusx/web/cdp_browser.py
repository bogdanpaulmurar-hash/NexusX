# -*- coding: utf-8 -*-
"""
Real Chrome / Edge with a local DevTools port, so the Web Recorder can attach to tabs
that are already open (and logged in) instead of driving a separate automation browser.

Chrome (since v136) refuses remote debugging on the user's *default* profile, so NexusX
starts the browser with its own persistent profile (~/.nexusx/browser_<name>): log in
there once and the session is kept. A browser that the user started with
``--remote-debugging-port`` is detected too. The port listens on 127.0.0.1 only.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from ..paths import APP_DIR

DEFAULT_PORTS = {"Chrome": 9222, "Edge": 9223}
SCAN_PORTS = range(9222, 9230)


def profile_dir(browser: str) -> Path:
    return APP_DIR / f"browser_{browser.lower()}"


def find_browser_exe(browser: str) -> Optional[Path]:
    env = os.environ
    roots = [env.get("PROGRAMFILES", r"C:\Program Files"), env.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
             env.get("LOCALAPPDATA", "")]
    rel = (r"Google\Chrome\Application\chrome.exe",) if browser == "Chrome" else (r"Microsoft\Edge\Application\msedge.exe",)
    for root in roots:
        for r in rel:
            if root:
                p = Path(root) / r
                if p.is_file():
                    return p
    return None


def _get_json(url: str, timeout: float = 1.0):
    req = urllib.request.Request(url, headers={"User-Agent": "NexusX"})
    # local DevTools endpoint only — never through a proxy
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:  # noqa: S310 (127.0.0.1 only)
        return json.loads(r.read().decode("utf-8", "replace"))


def port_info(port: int, timeout: float = 0.6) -> Optional[Dict]:
    """``/json/version`` of a DevTools endpoint on 127.0.0.1, or None."""
    try:
        data = _get_json(f"http://127.0.0.1:{port}/json/version", timeout)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def list_tabs(ports: Sequence[int] = SCAN_PORTS) -> List[Dict]:
    """All normal page tabs of every reachable DevTools browser: id, title, url, port, browser."""
    tabs: List[Dict] = []
    for port in ports:
        info = port_info(port)
        if not info:
            continue
        name = (info.get("Browser") or "").split("/")[0] or "Browser"
        try:
            items = _get_json(f"http://127.0.0.1:{port}/json/list", 1.5)
        except Exception:
            continue
        for it in items or []:
            if it.get("type") != "page":
                continue
            url = it.get("url", "")
            if url.startswith(("devtools://", "chrome-extension://", "edge-extension://")):
                continue
            tabs.append({"id": it.get("id", ""), "title": it.get("title", ""), "url": url, "port": port, "browser": name})
    return tabs


def launch(browser: str, port: Optional[int] = None, urls: Sequence[str] = (), wait_sec: float = 20.0) -> int:
    """Start (or reuse) the NexusX browser with a DevTools port; return the port.

    Raises RuntimeError with a readable reason if the browser is missing or the port never opens
    (for example when remote debugging is disabled by policy)."""
    port = port or DEFAULT_PORTS.get(browser, 9222)
    if port_info(port):
        return port
    exe = find_browser_exe(browser)
    if not exe:
        raise RuntimeError(f"{browser} nu a fost gasit pe acest PC.")
    prof = profile_dir(browser)
    prof.mkdir(parents=True, exist_ok=True)
    args = [str(exe), f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", *[u for u in urls if u]]
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(args, close_fds=True, creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    end = time.time() + wait_sec
    while time.time() < end:
        if port_info(port):
            return port
        time.sleep(0.4)
    raise RuntimeError(f"{browser} a pornit, dar portul de depanare {port} nu raspunde. "
                       "Posibil ca remote debugging sa fie dezactivat prin politica sau ca un alt "
                       f"{browser} sa foloseasca deja profilul {prof}.")
