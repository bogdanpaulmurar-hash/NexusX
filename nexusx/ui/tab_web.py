# -*- coding: utf-8 -*-
"""Tab: 🌐 Web Recorder — live engine (real Chrome/Edge over CDP, multi-tab) + classic Selenium engine."""
from __future__ import annotations

import datetime
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from ..paths import default_desktop
from ..web import cdp_browser
from ..web.live_recorder import LiveRecorder
from ..web.recorder import EXTRACT_KEYS, EXTRACT_LABELS, WebRecorder
from .widgets import install_paste, make_scrollable, open_path

CHECK, UNCHECK = "☑", "☐"


class WebTab:
    def __init__(self, app, frame):
        self.app, self.ui, self.T = app, app.ui, app.T
        self.url = tk.StringVar(value="https://")  # first link (kept for older callers)
        self.engine = tk.StringVar(value="live")
        self.browser = tk.StringVar(value="Chrome")
        self.headless = tk.BooleanVar(value=False)
        self.out = tk.StringVar(value=str(default_desktop() / "NexusX_WebCapture"))
        self.delay = tk.StringVar(value="0.5")
        self.mode = tk.StringVar(value="full")
        self.mask = tk.BooleanVar(value=True)
        self.include_new = tk.BooleanVar(value=True)
        self.reload_sel = tk.BooleanVar(value=True)
        self.opts = {k: tk.BooleanVar(value=(k != "ws")) for k in EXTRACT_KEYS}
        self.recorder = None
        self.last_session: Optional[Path] = None
        self.prog = tk.DoubleVar(value=0)
        self.tabs_data: Dict[str, Dict] = {}
        self.checked: set = set()
        self._build(frame)

    # ── layout ──
    def _build(self, frame) -> None:
        ui, T = self.ui, self.T
        top = make_scrollable(frame, T)
        uf = ui.lframe(top, "Linkuri & Browser")
        uf.pack(fill="x", padx=12, pady=(10, 4))
        uf.columnconfigure(1, weight=1)
        ui.label(uf, "Linkuri:\n(unul pe linie)").grid(row=0, column=0, sticky="nw", padx=8, pady=4)
        self.urls_txt = tk.Text(uf, height=3, bg=T["BG3"], fg=T["TEXT1"], insertbackground=T["TEXT1"], relief="flat",
                                font=("Segoe UI", 9), wrap="none", undo=True)
        self.urls_txt.grid(row=0, column=1, columnspan=4, sticky="ew", padx=4, pady=4)
        self.urls_txt.insert("1.0", "https://")
        install_paste(self.urls_txt)
        ui.label(uf, "Motor:").grid(row=1, column=0, sticky="w", padx=8, pady=4)
        ef = tk.Frame(uf, bg=T["BG2"])
        ef.grid(row=1, column=1, columnspan=4, sticky="w")
        ui.radio(ef, "🧭 Browser real (Chrome/Edge, toate filele, sesiune pastrata) — recomandat", self.engine, "live",
                 command=self._engine_changed, bold=True).pack(side="left", padx=6)
        ui.radio(ef, "🤖 Selenium (clasic, o fila)", self.engine, "selenium", command=self._engine_changed).pack(side="left", padx=6)
        ui.label(uf, "Browser:").grid(row=2, column=0, sticky="w", padx=8, pady=4)
        bf = tk.Frame(uf, bg=T["BG2"])
        bf.grid(row=2, column=1, columnspan=4, sticky="w")
        for b in ("Chrome", "Edge", "Firefox"):
            ui.radio(bf, b, self.browser, b).pack(side="left", padx=6)
        self.chk_headless = ui.chk(bf, "Headless", self.headless, "Doar Selenium")
        self.chk_headless.pack(side="left", padx=14)
        ui.chk(bf, "🔒 Mascheaza secretele", self.mask,
               "Cookie-uri, tokenuri din storage, coduri OAuth din URL-uri si chei din raspunsurile API nu se salveaza in clar"
               ).pack(side="left", padx=6)
        ui.label(uf, "Output dir:").grid(row=3, column=0, sticky="w", padx=8, pady=4)
        ui.entry(uf, self.out, width=64).grid(row=3, column=1, sticky="ew", padx=4)
        ui.btn(uf, "📂", lambda: self.out.set(filedialog.askdirectory() or self.out.get()), padx=8).grid(row=3, column=2, padx=4)

        # open tabs of the real browser
        self.tabs_frame = ui.lframe(top, "File deschise in browser (motorul Browser real)")
        self.tabs_frame.pack(fill="x", padx=12, pady=4)
        tb = tk.Frame(self.tabs_frame, bg=T["BG2"])
        tb.pack(fill="x", padx=8, pady=(6, 2))
        ui.btn(tb, "🚀 Porneste browserul NexusX", self.launch_browser, fg=T["GREEN"]).pack(side="left", padx=4)
        ui.btn(tb, "🔍 Detecteaza filele deschise", self.detect_tabs, fg=T["ACCENT"]).pack(side="left", padx=4)
        ui.btn(tb, "☑ Toate", lambda: self._check_all(True), padx=8).pack(side="left", padx=4)
        ui.btn(tb, "☐ Niciuna", lambda: self._check_all(False), padx=8).pack(side="left", padx=4)
        ui.chk(tb, "Include filele noi deschise in timpul inregistrarii", self.include_new,
               "Tab-urile deschise de click-uri, popup-uri sau Ctrl+T sunt documentate automat").pack(side="left", padx=10)
        ui.chk(tb, "Reincarca filele alese la START", self.reload_sel,
               "Necesar ca sa se captureze request-urile si raspunsurile API ale paginii").pack(side="left", padx=6)
        self.tabs_tree = ui.tree(self.tabs_frame, [("sel", "✔", 40, "center"), ("browser", "BROWSER", 110, "w"),
                                                   ("title", "TITLU", 300, "w"), ("url", "URL", 520, "w")],
                                 height=6, selectmode="browse")
        self.tabs_tree.bind("<ButtonRelease-1>", self._toggle_row)
        self.tabs_tree.bind("<space>", self._toggle_row)
        ui.label(self.tabs_frame,
                 "Chrome nu permite atasarea la profilul tau obisnuit. NexusX porneste Chrome/Edge cu profil propriu "
                 "(te loghezi o data, ramai logat); browserele pornite de tine cu --remote-debugging-port=9222…9229 "
                 "sunt detectate si ele. Portul asculta doar local (127.0.0.1); inchide browserul cand termini.",
                 fg=T["TEXT3"], font=("Segoe UI", 8), wraplength=1000, justify="left").pack(anchor="w", padx=10, pady=(0, 6))

        wm = ui.lframe(top, "Mod Inregistrare")
        wm.pack(fill="x", padx=12, pady=4)
        r = tk.Frame(wm, bg=T["BG2"])
        r.pack(fill="x", padx=8, pady=6)
        for val, lbl in (("full", "● Full Scan (toate extractiile)"), ("custom", "○ Custom Scan (alege ce se extrage)")):
            ui.radio(r, lbl, self.mode, val, command=self._toggle, bold=val == "full").pack(side="left", padx=18)
        self.anchor = tk.Frame(top, bg=T["BG2"])
        self.anchor.pack(fill="x")
        self.custom = ui.lframe(self.anchor, "Optiuni Extractie Custom", fg=T["YELLOW"])
        g = tk.Frame(self.custom, bg=T["BG2"])
        g.pack(fill="x", padx=8, pady=6)
        for i, (key, text, tip) in enumerate(EXTRACT_LABELS):
            ui.chk(g, text, self.opts[key], tip).grid(row=i // 5, column=i % 5, sticky="w", padx=8, pady=2)
        dr = tk.Frame(self.custom, bg=T["BG2"])
        dr.pack(fill="x", padx=8, pady=(0, 6))
        ui.label(dr, "Delay intre citiri (sec, Selenium):").pack(side="left", padx=8)
        ui.entry(dr, self.delay, width=6).pack(side="left")

        cf = ui.lframe(top, "Controale Inregistrare")
        cf.pack(fill="x", padx=12, pady=4)
        c = tk.Frame(cf, bg=T["BG2"])
        c.pack(fill="x", padx=8, pady=8)
        self.b_start = ui.btn(c, "▶ START Inregistrare", self.start, fg=T["GREEN"])
        self.b_start.pack(side="left", padx=4)
        self.b_pause = ui.btn(c, "⏸ PAUZA", self.pause, fg=T["YELLOW"])
        self.b_pause.pack(side="left", padx=4)
        self.b_snap = ui.btn(c, "📸 Snapshot acum", self.snapshot_now, fg=T["ACCENT"])
        self.b_snap.pack(side="left", padx=4)
        self.b_stop = ui.btn(c, "⏹ STOP & Salveaza", self.stop, fg=T["RED"])
        self.b_stop.pack(side="left", padx=4)
        self.b_links = ui.btn(c, "🔗 Linkurile capturate → Link Checker", self.links_to_checker, fg=T["ORANGE"])
        self.b_links.pack(side="left", padx=12)
        ui.btn(c, "📦 Instaleaza dependinte", self.install, fg=T["PURPLE"]).pack(side="right", padx=4)
        for b in (self.b_pause, self.b_snap, self.b_stop, self.b_links):
            b.configure(state="disabled")
        self.state_var = tk.StringVar(value="⚫ Oprit")
        tk.Label(cf, textvariable=self.state_var, bg=T["BG2"], fg=T["TEXT3"]).pack(anchor="w", padx=12, pady=(0, 6))
        lr = tk.Frame(top, bg=T["BG2"])
        lr.pack(fill="x", padx=12)
        ui.label(lr, "Ultima sesiune:").pack(side="left", padx=8)
        self.last_lbl = ui.label(lr, "—", fg=T["TEXT3"], font=("Segoe UI", 8))
        self.last_lbl.pack(side="left", padx=4)
        self.b_open = ui.btn(lr, "📂 Deschide sesiunea", lambda: open_path(self.last_session) if self.last_session else None, padx=8, pady=3)
        self.b_open.pack(side="left", padx=4)
        self.b_open.configure(state="disabled")
        self.b_report = ui.btn(lr, "📄 Raportul", self._open_report, padx=8, pady=3)
        self.b_report.pack(side="left", padx=4)
        self.b_report.configure(state="disabled")
        pf = tk.Frame(top, bg=T["BG3"])
        pf.pack(fill="x", padx=12, pady=(4, 0))
        ui.label(pf, "📊 Progres captare:", fg=T["ACCENT"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=10, pady=4)
        self.prog_lbl = ui.label(pf, "", fg=T["TEXT3"], font=("Segoe UI", 8, "italic"))
        self.prog_lbl.pack(side="left")
        ttk.Progressbar(pf, variable=self.prog, maximum=100, length=320).pack(side="right", padx=10, pady=4)
        tl = ui.lframe(top, "Timeline Interactiuni")
        tl.pack(fill="both", expand=True, padx=12, pady=4)
        self.timeline = ui.tree(tl, [("time", "TIME", 70, "w"), ("tab", "TAB", 40, "center"), ("type", "TYPE", 100, "w"),
                                     ("element", "ELEMENT", 180, "w"), ("value", "VALUE", 260, "w"), ("url", "URL", 380, "w")],
                                height=8, selectmode="browse")
        lf = ui.lframe(top, "Log Web Recorder")
        lf.pack(fill="both", expand=True, padx=12, pady=(4, 10))
        fr, self.log_txt = ui.scrolled_text(lf, height=7)
        fr.pack(fill="both", expand=True, padx=4, pady=4)

    def _toggle(self) -> None:
        if self.mode.get() == "custom":
            self.custom.pack(fill="x", padx=12, pady=4)
        else:
            self.custom.pack_forget()

    def _engine_changed(self) -> None:
        live = self.engine.get() == "live"
        if live and self.browser.get() == "Firefox":
            self.browser.set("Chrome")
        try:
            self.chk_headless.configure(state="disabled" if live else "normal")
        except tk.TclError:
            pass

    # ── helpers ──
    def _urls(self) -> List[str]:
        raw = self.urls_txt.get("1.0", "end")
        urls = []
        for line in raw.replace(" ", "\n").replace("\t", "\n").splitlines():
            u = line.strip()
            if u and u.lower() not in ("https://", "http://"):
                urls.append(u)
        self.url.set(urls[0] if urls else "https://")
        return list(dict.fromkeys(urls))

    def log(self, msg: str, tag: str = "info") -> None:
        self.log_txt.configure(state="normal")
        self.log_txt.insert("end", f"[{datetime.datetime.now():%H:%M:%S}] {msg}\n", tag)
        self.log_txt.see("end")
        self.log_txt.configure(state="disabled")
        self.app.log(f"[WR] {msg}", "error" if tag == "error" else "info")

    def _opts(self) -> Dict[str, bool]:
        if self.mode.get() == "full":
            return {k: k not in ("ws",) for k in EXTRACT_KEYS}
        return {k: v.get() for k, v in self.opts.items()}

    # ── open tabs list ──
    def launch_browser(self) -> None:
        b = self.browser.get()
        if b == "Firefox":
            messagebox.showinfo("Browser real", "Atasarea functioneaza doar cu Chrome sau Edge.")
            return
        self.log(f"Pornesc {b} cu port de depanare local…")

        def work():
            try:
                port = cdp_browser.launch(b)
                self.app.call(self.log, f"{b} pregatit pe portul {port}. Logheaza-te si deschide paginile, apoi 'Detecteaza'.", "ok")
                self.app.call(self.detect_tabs)
            except Exception as e:  # noqa: BLE001
                self.app.call(self.log, str(e), "error")
                self.app.call(messagebox.showerror, "Browser real", str(e))
        threading.Thread(target=work, daemon=True).start()

    def detect_tabs(self) -> None:
        def work():
            tabs = cdp_browser.list_tabs()
            self.app.call(self._fill_tabs, tabs)
        threading.Thread(target=work, daemon=True).start()

    def _fill_tabs(self, tabs: List[Dict]) -> None:
        keep = {self.tabs_data[i]["id"] for i in self.checked if i in self.tabs_data}
        self.tabs_tree.delete(*self.tabs_tree.get_children())
        self.tabs_data, self.checked = {}, set()
        for t in tabs:
            iid = f"{t['port']}:{t['id']}"
            mark = CHECK if t["id"] in keep else UNCHECK
            self.tabs_tree.insert("", "end", iid=iid, values=(mark, f"{t['browser']} :{t['port']}", t["title"][:120], t["url"][:300]))
            self.tabs_data[iid] = t
            if t["id"] in keep:
                self.checked.add(iid)
        if tabs:
            self.log(f"{len(tabs)} file detectate. Bifeaza ce vrei sa inregistrezi.", "ok")
        else:
            self.log("Nicio fila detectata. Porneste browserul NexusX (sau un Chrome/Edge cu --remote-debugging-port).", "warn")

    def _toggle_row(self, e=None) -> None:
        iid = self.tabs_tree.focus()
        if not iid or iid not in self.tabs_data:
            return
        if e is not None and getattr(e, "x", None) is not None and self.tabs_tree.identify_region(e.x, e.y) == "heading":
            return
        on = iid not in self.checked
        (self.checked.add if on else self.checked.discard)(iid)
        self.tabs_tree.set(iid, "sel", CHECK if on else UNCHECK)

    def _check_all(self, on: bool) -> None:
        for iid in self.tabs_data:
            (self.checked.add if on else self.checked.discard)(iid)
            self.tabs_tree.set(iid, "sel", CHECK if on else UNCHECK)

    # ── recording ──
    def _callbacks(self) -> Dict:
        return dict(on_log=lambda m, t="info": self.app.call(self.log, m, t),
                    on_event=lambda ev: self.app.call(self._event, ev),
                    on_progress=lambda p, l: self.app.call(self._progress, p, l),
                    on_done=lambda sd: self.app.call(self._done, sd))

    def start(self) -> None:
        if self.recorder and self.recorder.running:
            return
        urls = self._urls()
        self.timeline.delete(*self.timeline.get_children())
        if self.engine.get() == "live":
            self._start_live(urls)
            return
        if not urls:
            messagebox.showerror("Eroare", "Introdu un URL valid!")
            return
        try:
            delay = float(self.delay.get().replace(",", "."))
        except ValueError:
            delay = 0.5
        if len(urls) > 1:
            self.log("Selenium inregistreaza doar primul link; pentru mai multe foloseste Browser real.", "warn")
        self.recorder = WebRecorder(urls[0], self.browser.get(), self.headless.get(), Path(self.out.get()), self._opts(),
                                    delay, self.mask.get(), **self._callbacks())
        self.recorder.start()
        self._running_ui()

    def _start_live(self, urls: List[str]) -> None:
        b = self.browser.get()
        if b == "Firefox":
            messagebox.showerror("Browser real", "Motorul Browser real functioneaza cu Chrome sau Edge.")
            return
        selected = [self.tabs_data[i] for i in self.checked if i in self.tabs_data]
        if not urls and not selected:
            messagebox.showerror("Eroare", "Introdu cel putin un link sau bifeaza file din lista 'File deschise'.")
            return
        ports = list(dict.fromkeys(t["port"] for t in selected))
        port = ports[0] if ports else cdp_browser.DEFAULT_PORTS.get(b, 9222)
        if len(ports) > 1:
            self.log(f"Filele bifate sunt in browsere diferite; inregistrez doar portul {port}.", "warn")
            selected = [t for t in selected if t["port"] == port]
        tab_ids = [t["id"] for t in selected]
        label = selected[0]["browser"] if selected else b
        # Tk variables may only be read on the Tk thread
        out_dir, opts = Path(self.out.get()), self._opts()
        include_new, reload_sel, mask = self.include_new.get(), self.reload_sel.get(), self.mask.get()
        self.b_start.configure(state="disabled")
        self.state_var.set("⏳ Conectare la browser…")

        def work():
            try:
                if not cdp_browser.port_info(port):
                    self.app.call(self.log, f"Pornesc {b} (port {port})…")
                    cdp_browser.launch(b, port)
            except Exception as e:  # noqa: BLE001
                self.app.call(self.log, str(e), "error")
                self.app.call(messagebox.showerror, "Browser real", str(e))
                self.app.call(self._done, None)
                return
            rec = LiveRecorder(port, out_dir, opts, urls=urls, tab_ids=tab_ids,
                               include_new_tabs=include_new, reload_selected=reload_sel,
                               mask_secrets=mask, browser_label=label, **self._callbacks())
            self.recorder = rec
            rec.start()
            self.app.call(self._running_ui)
        threading.Thread(target=work, daemon=True).start()

    def _running_ui(self) -> None:
        self.b_start.configure(state="disabled")
        self.b_pause.configure(state="normal")
        self.b_stop.configure(state="normal")
        self.b_snap.configure(state="normal" if isinstance(self.recorder, LiveRecorder) else "disabled")
        self.state_var.set("🟢 Inregistrare activa… navigheaza liber (si in file noi), apoi STOP & Salveaza")

    def pause(self) -> None:
        if not self.recorder:
            return
        paused = self.recorder.toggle_pause()
        self.b_pause.configure(text="▶ CONTINUA" if paused else "⏸ PAUZA")
        self.state_var.set("🟡 Pauza…" if paused else "🟢 Inregistrare activa…")

    def snapshot_now(self) -> None:
        if isinstance(self.recorder, LiveRecorder) and self.recorder.running:
            self.recorder.snapshot_now()
            self.log("Snapshot cerut pentru toate filele urmarite.")

    def stop(self) -> None:
        if self.recorder:
            self.recorder.stop()
        self.b_stop.configure(state="disabled")
        self.b_snap.configure(state="disabled")
        self.b_pause.configure(state="disabled", text="⏸ PAUZA")
        self.state_var.set("💾 Salvare artefacte…")

    def _event(self, ev: dict) -> None:
        self.timeline.insert("", "end", values=(ev.get("time", ""), ev.get("tab", ""), ev.get("type", ""), ev.get("element", ""),
                                                str(ev.get("value", ""))[:120], str(ev.get("url", ""))[:200]))
        self.timeline.yview_moveto(1)

    def _progress(self, pct: float, label: str) -> None:
        self.prog.set(pct)
        self.prog_lbl.configure(text=label)

    def _done(self, session_dir: Optional[Path]) -> None:
        self.b_start.configure(state="normal")
        self.b_pause.configure(state="disabled")
        self.b_snap.configure(state="disabled")
        self.b_stop.configure(state="disabled")
        self.state_var.set("⚫ Oprit")
        if session_dir:
            self.last_session = session_dir
            self.last_lbl.configure(text=str(session_dir), fg=self.T["GREEN"])
            self.b_open.configure(state="normal")
            self.b_report.configure(state="normal")
            self.app.last_outputs = [p for p in session_dir.parent.glob(f"{session_dir.name}.zip")]
            if self.recorder and self.recorder.links:
                self.b_links.configure(state="normal")
            self.app.notify("Web Recorder", f"Sesiune salvata: {session_dir.name}")

    def _open_report(self) -> None:
        if self.last_session:
            open_path(self.last_session / "web_analysis_report.md")

    def links_to_checker(self) -> None:
        if not self.recorder or not self.recorder.links:
            return
        urls = list(dict.fromkeys(l.get("href", "") for l in self.recorder.links if l.get("href", "").startswith("http")))
        self.app.tab_links.add_urls(urls, f"Web Recorder: {(self.recorder.url or '')[:60]}")

    def install(self) -> None:
        self.app.tab_settings.install_deps(["selenium", "webdriver-manager", "playwright"])
