"""Stdlib HTTP server for hdmimon: Live / Records / Compare / Episode pages and small JSON APIs.

GET only; it reads the skill tree and writes only its summary cache. Binds 127.0.0.1 unless --host is given.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

from . import __version__, pages
from .data import (DEFAULT_CACHE_DIR, DEFAULT_SKILL_ROOT, SummaryCache, batch_stats, is_episode_dir, list_batches,
                   resolve_episode)
from .exporter import build_record
from .live import live_state

REFRESH_S = 5


class App:
    def __init__(self, root: Path, pattern: str = "fh_*", cache_dir: Optional[Path] = DEFAULT_CACHE_DIR,
                 refresh_s: int = REFRESH_S):
        self.root = Path(root).resolve()
        self.pattern = pattern
        self.cache = SummaryCache(self.root, cache_dir)
        self.refresh_s = refresh_s
        self._rec_lock = threading.Lock()

    def batches(self) -> List[str]:
        return list_batches(self.root, self.pattern)

    def records(self, batches: Optional[List[str]] = None) -> List[dict]:
        with self._rec_lock:
            return self.cache.records(batches if batches is not None else self.batches())

    def footer(self) -> str:
        return (f"資料根目錄 {self.root} · batch glob {self.pattern} · 摘要快取 {self.cache.cache_dir} "
                f"(hit {self.cache.hits} / miss {self.cache.misses})")

    # ---- pages
    def live_html(self) -> str:
        st = live_state(self.root, self.batches())
        latest = None
        for r in st["recent"]:
            if r.get("id"):
                ep = resolve_episode(self.root, r["id"])
                if ep is not None:
                    latest = self.cache.get(ep)
                    break
        return pages.page("hdmimon · Live", "live", pages.live_body(st, latest, self.refresh_s),
                          refresh=self.refresh_s, footer=self.footer())

    def records_html(self, q: dict) -> str:
        sel = (q.get("batch") or [""])[0]
        controls = (q.get("controls") or [""])[0] == "1"
        text = (q.get("q") or [""])[0].strip().lower()
        batches = self.batches()
        rows = self.records([sel] if sel in batches else None)
        if not controls:
            rows = [r for r in rows if r.get("kind") != "control"]
        if text:
            rows = [r for r in rows if text in f"{r.get('outcome')} {r.get('condition')} {r.get('batch')}".lower()]
        return pages.page("hdmimon · Records", "records", pages.records_body(rows, batches, sel, controls, text),
                          footer=self.footer())

    def compare_html(self, q: dict) -> str:
        batches = self.batches()
        a = (q.get("a") or ["fh_f2_formal"])[0]
        b = (q.get("b") or ["fh_f2_r7_batch"])[0]
        a = a if a in batches else (batches[0] if batches else "")
        b = b if b in batches else (batches[-1] if batches else "")
        ra, rb = self.records([a]) if a else [], self.records([b]) if b else []
        body = pages.compare_body(batches, a, b, batch_stats(ra), batch_stats(rb), ra, rb)
        return pages.page("hdmimon · Compare", "compare", body, footer=self.footer())

    def episode(self, ep_id: str) -> Optional[dict]:
        ep = resolve_episode(self.root, ep_id)
        if ep is None or not is_episode_dir(ep) or ep_id.split("/")[0] not in self.batches():
            return None
        return self.cache.get(ep)

    def episode_html(self, ep_id: str) -> Optional[str]:
        s = self.episode(ep_id)
        if s is None:
            return None
        refresh = self.refresh_s if s.get("status") == "running" else None
        return pages.page(f"hdmimon · {ep_id}", "", pages.episode_body(s), refresh=refresh, footer=self.footer())


class Handler(BaseHTTPRequestHandler):
    server_version = f"hdmimon/{__version__}"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):  # quiet; errors still go to stderr via _error
        pass

    def _send(self, status: int, body: str, ctype: str = "text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, obj, status=200):
        try:
            body = pages.json_dumps(obj)
        except ValueError:
            body = json.dumps(obj, ensure_ascii=False, default=str)
        self._send(status, body, "application/json; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        route = url.path.rstrip("/") or "/"
        try:
            if route in ("/", "/index.html"):
                self.send_response(302)
                self.send_header("Location", "/live")
                self.end_headers()
                return
            if route == "/live":
                return self._send(200, self.app.live_html())
            if route == "/records":
                return self._send(200, self.app.records_html(q))
            if route == "/compare":
                return self._send(200, self.app.compare_html(q))
            if route == "/episode":
                html = self.app.episode_html((q.get("id") or [""])[0])
                return self._send(200, html) if html else self._send(404, "episode not found", "text/plain")
            if route == "/api/live":
                return self._json(live_state(self.app.root, self.app.batches()))
            if route == "/api/episodes":
                return self._json(self.app.records())
            if route == "/api/episode":
                s = self.app.episode((q.get("id") or [""])[0])
                return self._json(s) if s else self._json({"error": "not found"}, 404)
            if route == "/api/fhmon":
                s = self.app.episode((q.get("id") or [""])[0])
                return self._json(build_record(s)) if s else self._json({"error": "not found"}, 404)
            if route == "/api/compare":
                a, b = (q.get("a") or [""])[0], (q.get("b") or [""])[0]
                return self._json({x: batch_stats(self.app.records([x])) for x in (a, b) if x in self.app.batches()})
            if route == "/healthz":
                return self._send(200, "ok", "text/plain")
            return self._send(404, "not found", "text/plain")
        except BrokenPipeError:
            return
        except Exception as exc:  # show the error instead of a dropped connection
            print(f"hdmimon: {route}: {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                self._send(500, f"internal error: {type(exc).__name__}: {exc}", "text/plain; charset=utf-8")
            except Exception:
                pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, app: App, host: str, port: int):
        self.app = app
        super().__init__((host, port), Handler)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hdmimon", description="HDMI ForceHarness monitor (read-only, stdlib server)")
    ap.add_argument("--root", type=Path, default=DEFAULT_SKILL_ROOT, help="skill tree with <batch>/... episodes")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (0.0.0.0 for LAN; default loopback)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--batch", default="fh_*", help="batch folder glob under --root (default fh_*)")
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR, help="npz summary cache (keyed by mtime)")
    ap.add_argument("--no-cache", action="store_true", help="do not write the disk cache")
    ap.add_argument("--refresh", type=int, default=REFRESH_S, help="Live page auto-refresh seconds")
    ap.add_argument("--warm", action="store_true", help="build all summaries before serving")
    a = ap.parse_args(argv)
    app = App(a.root, a.batch, None if a.no_cache else a.cache_dir, a.refresh)
    if a.warm:
        t = time.time()
        n = len(app.records())
        print(f"warmed {n} episode summaries in {time.time() - t:.1f} s", flush=True)
    srv = Server(app, a.host, a.port)
    shown = "127.0.0.1" if a.host in ("127.0.0.1", "localhost", "::1") else a.host
    print(f"hdmimon {__version__}  root={app.root}  batches={len(app.batches())}", flush=True)
    print(f"  open http://{shown}:{srv.server_address[1]}/  (Live / Records / Compare)", flush=True)
    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print("  note: listening beyond loopback (read-only pages, no auth)", flush=True)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0
