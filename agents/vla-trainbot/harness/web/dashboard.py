#!/usr/bin/env python3
"""Read-only live web dashboard for the automation pipeline.

Serves a single auto-refreshing page that polls ``/api/status`` (built from
``pipeline_state.json`` + ``logs/progress.json`` + ``logs/metrics.jsonl``) and shows the
stage timeline, the active phase's %/rate/ETA, a live loss chart, and run outputs.

    python dashboard.py                 # http://localhost:8770  (and LAN IP for phones)
    python dashboard.py --port 9000 --host 127.0.0.1

Read-only: it never writes pipeline state and never exposes secrets (the config password
is not part of the status payload).
"""
from __future__ import annotations

import argparse
import datetime
import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import gpu_monitor
import pegasus as pg
import pipeline_config as pc
import pipeline_progress as pp
import report_generator as rg
import training_plugin as tplug
from pipeline_state import ORDER
from pipeline_paths import STATE_PATH, METRICS_PATH, CHARTJS_PATH, DASHBOARD_HTML, REPO_ROOT

_MAX_POINTS = 400


# --------------------------------------------------------------------------- #
#  Status assembly (pure — unit-tested)
# --------------------------------------------------------------------------- #
def _downsample(seq: list, limit: int = _MAX_POINTS) -> list:
    if len(seq) <= limit:
        return seq
    k = len(seq) // limit + 1
    return seq[::k] + [seq[-1]]


def _series(metrics: list, key: str) -> dict:
    """{steps, vals, segs} for one metric, keeping only records that have it (downsampled).

    ``segs`` is the per-point resume-segment index (0 = first launch, 1+ = after each
    ``--resume`` relaunch) so the dashboard can color the curve at resume boundaries.
    """
    pts = [(m.get("step"), m[key], m.get("seg", 0)) for m in metrics if m.get(key) is not None]
    return {"steps": _downsample([s for s, _, _ in pts]),
            "vals": _downsample([v for _, v, _ in pts]),
            "segs": _downsample([g for _, _, g in pts])}


def build_status(state_dict: dict, progress: dict, metrics: list,
                 partial_bytes: int | None = None) -> dict:
    """Assemble the JSON the dashboard polls (pure)."""
    data = state_dict.get("data", {})
    stages = state_dict.get("stages", {})
    current = state_dict.get("current", "IDLE")
    stage_list = [{"name": s.value, **stages.get(s.value, {"status": "pending"})}
                  for s in ORDER]
    if current == "DONE":                        # terminal stage has no record of its own
        for s in stage_list:
            if s["name"] == "DONE":
                s["status"] = "done"
    train_loss = _series(metrics, "loss")
    return {
        "current": current,
        "model": state_dict.get("model", state_dict.get("profile")),
        "stages": stage_list,
        "data": data,
        "progress": progress,
        "loss": train_loss,                       # back-compat: training-loss curve
        "series": {                               # per-metric series for the dashboard plots
            "train_loss": train_loss,
            "eval_loss": _series(metrics, "eval_loss"),
            "lr": _series(metrics, "lr"),
            "grad_norm": _series(metrics, "grad_norm"),
        },
        "partial_download_bytes": partial_bytes,
        "updated_at": progress.get("updated_at"),
    }


# --------------------------------------------------------------------------- #
#  Live data gathering
# --------------------------------------------------------------------------- #
_metrics_cache: dict = {"key": None, "data": []}


def _cached_metrics() -> list:
    """Parse metrics.jsonl via report_generator.load_metrics, cached by (mtime, size).

    The dashboard is polled ~every 1.5s by every client; re-parsing the whole (growing)
    file each time is the one cost that scales with run length, so we only re-parse when
    the file actually changes.
    """
    try:
        st = METRICS_PATH.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    if key != _metrics_cache["key"]:
        _metrics_cache["key"] = key
        _metrics_cache["data"] = rg.load_metrics(METRICS_PATH)
    return _metrics_cache["data"]


def _status_payload(config: dict) -> dict:
    state_dict = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}
    progress = pp.read()
    metrics = _cached_metrics()
    # Live partial-download size (works even for an in-flight run that predates progress.json).
    partial = None
    try:
        if state_dict.get("current") == "DOWNLOADING":
            zip_name = state_dict.get("data", {}).get("zip_name")
            if zip_name:
                # Per-model staging dir (matches training_monitor.build_finetune_cfg's own
                # local_dir), NOT the old flat config["local"]["download_dir"] -- that always
                # pointed at .../checkpoints/gr00t/ regardless of which model was actually
                # downloading (found alongside the same bug in training_monitor.py,
                # 2026-09-25). Falls back to the old flat value if plugin resolution fails,
                # matching this function's existing best-effort/no-crash contract.
                model_name = state_dict.get("model")
                try:
                    plugin = tplug.load_plugin(model_name or config["active_model"])
                    p = Path(plugin.checkpoint_output_dir)
                    download_dir = p if p.is_absolute() else REPO_ROOT / p
                except Exception:                  # noqa: BLE001
                    download_dir = Path(config["local"]["download_dir"])
                f = download_dir / zip_name
                if f.exists():
                    partial = f.stat().st_size
    except Exception:                            # noqa: BLE001
        partial = None
    return build_status(state_dict, progress, metrics, partial)


# --------------------------------------------------------------------------- #
#  Pegasus GPU/CPU snapshot (mirrors auto_finetune/webui.py's Server tab query)
# --------------------------------------------------------------------------- #
_HW_QUERY_CMD = (
    "echo ===GPU===; "
    "nvidia-smi --query-gpu=index,uuid,name,utilization.gpu,memory.used,memory.total,temperature.gpu "
    "--format=csv,noheader,nounits; "
    "echo ===APPS===; "
    "nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv,noheader,nounits; "
    "echo ===CPU===; "
    "nproc; cat /proc/loadavg; free -m | awk 'NR==2{print $2, $3}'"
)


def _to_int(s: str) -> int | None:
    try:
        return int(float(s))
    except ValueError:
        return None


def parse_pegasus_hw(text: str) -> dict:
    """Parse ``_HW_QUERY_CMD``'s output into
    ``{gpus: [{index,name,util,mem_used_mb,mem_total_mb,temp_c}],
       apps: [{gpu_index,pid,name,mem_mb}], cpu: {...} | None}`` (pure — unit-tested).

    Compute-app rows only carry the GPU's uuid, not its index, so the GPU section's own
    uuid->index mapping (parsed first) resolves ``apps[i]["gpu_index"]``.
    """
    sections: dict[str, list[str]] = {"GPU": [], "APPS": [], "CPU": []}
    cur = None
    for raw in text.splitlines():
        ln = raw.strip()
        if ln in ("===GPU===", "===APPS===", "===CPU==="):
            cur = ln.strip("=")
            continue
        if cur and ln:
            sections[cur].append(ln)

    uuid_to_index: dict[str, int] = {}
    gpus = []
    for ln in sections["GPU"]:
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) < 7:
            continue
        idx = _to_int(parts[0])
        if idx is None:
            continue
        uuid_to_index[parts[1]] = idx
        gpus.append({"index": idx, "name": parts[2], "util": _to_int(parts[3]),
                     "mem_used_mb": _to_int(parts[4]), "mem_total_mb": _to_int(parts[5]),
                     "temp_c": _to_int(parts[6])})

    apps = []
    for ln in sections["APPS"]:
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) < 4:
            continue
        apps.append({"gpu_index": uuid_to_index.get(parts[0]), "pid": _to_int(parts[1]),
                     "name": parts[2], "mem_mb": _to_int(parts[3])})

    cpu = None
    cl = sections["CPU"]
    if len(cl) >= 3:
        try:
            cores = int(cl[0])
            load1, load5, load15 = (float(x) for x in cl[1].split()[:3])
            mem_total, mem_used = (int(x) for x in cl[2].split()[:2])
            cpu = {"cores": cores, "load1": load1, "load5": load5, "load15": load15,
                   "mem_total_mb": mem_total, "mem_used_mb": mem_used}
        except (ValueError, IndexError):
            cpu = None

    return {"gpus": gpus, "apps": apps, "cpu": cpu}


class _PegasusHwCache:
    """Background-refreshed snapshot of Pegasus GPU/CPU stats.

    A daemon thread refreshes every ``interval`` seconds so HTTP requests never block on
    the network hop (matches this file's own ``_metrics_cache``/never-block philosophy).
    On any failure the session is dropped so the next tick reconnects, and the last error
    is surfaced in the payload instead of going silently stale.

    ``connect_with_retry``/``pg.sh`` use a requests session without a connect/read timeout.
    ``_ITER_TIMEOUT_S`` bounds each refresh so a stuck network call cannot freeze the cache;
    the worker is a daemon and may finish independently.
    """
    _ITER_TIMEOUT_S = 90.0

    def __init__(self, config: dict, interval: float = 5.0, start: bool = True):
        self._config = config
        self._interval = interval
        self._session = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pegasus-hw")
        self.value: dict = {"gpus": [], "apps": [], "cpu": None,
                            "error": "not fetched yet", "updated_at": None}
        if start:
            threading.Thread(target=self._loop, daemon=True).start()

    def _fetch_once(self) -> dict:
        if self._session is None:
            self._session = gpu_monitor.connect_with_retry(self._config)
        out, rc = pg.sh(self._session, _HW_QUERY_CMD, timeout=20)
        if rc != 0:
            raise RuntimeError(f"hw query failed (rc={rc}): {out.strip()[:200]}")
        # Use local time to match pipeline_state.py's `_now()` timestamps.
        return {**parse_pegasus_hw(out), "error": None,
                "updated_at": datetime.datetime.now().isoformat()}

    def _tick(self) -> None:
        """One refresh attempt, bounded by ``_ITER_TIMEOUT_S``. Split out from ``_loop``
        (a bare ``while True``) so tests can drive a single iteration deterministically."""
        try:
            self.value = self._executor.submit(self._fetch_once).result(
                timeout=self._ITER_TIMEOUT_S)
        except FutureTimeoutError:
            # The worker thread is still blocked in the network call and will finish
            # (and update self._session) whenever it eventually does -- but this loop
            # gives up waiting on it so a wedged connection can't freeze the whole cache.
            # Force a fresh session/executor slot for the next tick rather than queuing
            # behind the stuck one.
            self._session = None
            self.value = {**self.value, "error": f"hw query timed out after {self._ITER_TIMEOUT_S:.0f}s"}
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pegasus-hw")
        except Exception as e:                    # noqa: BLE001 - never kill the poll thread
            self._session = None                   # force reconnect next tick
            self.value = {**self.value, "error": str(e)}

    def _loop(self) -> None:
        while True:
            self._tick()
            time.sleep(self._interval)


# --------------------------------------------------------------------------- #
#  HTTP server
# --------------------------------------------------------------------------- #
def make_handler(config: dict):
    hw_cache = _PegasusHwCache(config)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):              # silence per-request console spam
            pass

        def _send(self, body: bytes, ctype: str, cache: bool = False):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if cache:
                self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                if self.path.startswith("/api/status"):
                    payload = json.dumps(_status_payload(config)).encode("utf-8")
                    self._send(payload, "application/json")
                elif self.path.startswith("/api/pegasus_hw"):
                    payload = json.dumps(hw_cache.value).encode("utf-8")
                    self._send(payload, "application/json")
                elif self.path.startswith("/vendor/chart"):
                    self._send(CHARTJS_PATH.read_bytes(), "application/javascript", cache=True)
                elif self.path in ("/", "/index.html"):
                    self._send(DASHBOARD_HTML.read_bytes(), "text/html; charset=utf-8")
                else:
                    self.send_error(404)
            except BrokenPipeError:
                pass
            except Exception as e:               # noqa: BLE001 - never crash the server
                self.send_error(500, str(e))

        def do_POST(self):
            try:
                if self.path.startswith("/api/stop"):
                    import training_monitor as tm
                    from pipeline_state import PipelineState
                    state = PipelineState.load()
                    msg = tm.stop_run(config, state)
                    state.stop(state.current)    # mark state so --status is honest (matches --stop)
                    self._send(json.dumps({"ok": True, "message": msg}).encode("utf-8"),
                               "application/json")
                else:
                    self.send_error(404)
            except Exception as e:               # noqa: BLE001
                self._send(json.dumps({"ok": False, "message": str(e)}).encode("utf-8"),
                           "application/json")

    return Handler


def _lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:                            # noqa: BLE001 - offline (e.g. on LAN)
        return "127.0.0.1"
    finally:
        s.close()


def serve(host: str = "0.0.0.0", port: int = 8770, config_path: str | None = None) -> None:
    """Start the read-only dashboard server (reused by the CLI and trainbot.py)."""
    config = pc.load_config(config_path)
    httpd = ThreadingHTTPServer((host, port), make_handler(config))
    print(f"Dashboard:  http://localhost:{port}")
    if host == "0.0.0.0":
        print(f"On LAN/phone:  http://{_lan_ip()}:{port}")
    print("Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0", help="bind host (default 0.0.0.0 for LAN)")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--config", help="path to config.yaml")
    args = ap.parse_args()
    serve(args.host, args.port, args.config)


if __name__ == "__main__":
    main()
