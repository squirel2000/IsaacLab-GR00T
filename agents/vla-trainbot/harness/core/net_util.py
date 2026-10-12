"""Network reachability helpers for the pipeline runner.

Ping is cross-platform: Windows uses
``-n <count> -w <ms>``, POSIX uses ``-c <count> -W <sec>``.
"""
from __future__ import annotations

import subprocess
import sys
from pipeline_logging import get_logger
from pipeline_retry import retry

log = get_logger("network")

_IS_WINDOWS = sys.platform.startswith("win")


def _ping_args(host: str, count: int, timeout_ms: int) -> list[str]:
    """Build the platform-correct ping command (pure; unit-tested)."""
    if _IS_WINDOWS:
        return ["ping", "-n", str(count), "-w", str(timeout_ms), host]
    secs = max(1, round(timeout_ms / 1000))
    return ["ping", "-c", str(count), "-W", str(secs), host]


def ping(host: str, count: int = 1, timeout_ms: int = 1000) -> bool:
    """Return True if ``host`` answers a ping within the timeout."""
    try:
        r = subprocess.run(_ping_args(host, count, timeout_ms),
                           capture_output=True, text=True)
        return r.returncode == 0
    except Exception as e:                       # noqa: BLE001
        log.warning("ping %s errored: %s", host, e)
        return False


def wait_for_host(host: str, timeout_sec: int = 60, interval: int = 3) -> bool:
    """Poll ``host`` until it answers a ping or ``timeout_sec`` elapses."""
    attempts = max(1, (timeout_sec + interval - 1) // interval + 1)

    def probe():
        if not ping(host):
            raise ConnectionError(f"{host} did not answer ping")
        return True

    try:
        retry(probe, attempts=attempts, interval=interval, label=f"ping {host}")
    except RuntimeError:
        return False
    else:
        log.info("%s is reachable.", host)
        return True


def ensure_reachable(config: dict) -> bool:
    """Ensure the internet is reachable for the Pegasus stages.

    A single one-second ping can fail from ordinary latency variance, so a failed initial
    probe is retried before the pipeline reports the network unavailable.
    """
    ip = str(config["wifi"]["internet_check_ip"])
    if ping(ip):
        return True                              # already online — don't disturb Wi-Fi
    log.info("Ping %s failed once; retrying before concluding offline.", ip)
    return wait_for_host(ip, timeout_sec=15, interval=3)
