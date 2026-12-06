"""Verify the Pegasus SOCKS5 tunnel is up before any pegasus.py call.

Per agents/dm05-trainbot/README.md's verified setup: Pegasus is reached only through
its Jupyter HTTP/WebSocket API, and that traffic itself rides an SSH tunnel opened by
`~/bin/oa-proxy` to `gallop-lab-server`, which listens on 127.0.0.1:1080 as a SOCKS5
proxy. `pegasus.py` reads `ALL_PROXY` from the environment; this module only checks the
listener is actually accepting connections, so a broken tunnel fails with a clear
instruction instead of a confusing requests/urllib3 connection error three layers down.
"""
from __future__ import annotations

import os
import socket


def ensure_pegasus_tunnel(config: dict) -> None:
    """Raise SystemExit with setup instructions if the SOCKS5 listener isn't reachable."""
    pg_cfg = config.get("pegasus") or {}
    host = str(pg_cfg.get("socks5_host", "127.0.0.1"))
    port = int(pg_cfg.get("socks5_port", 1080))
    try:
        with socket.create_connection((host, port), timeout=3):
            pass
    except OSError as e:
        raise SystemExit(
            f"Pegasus SOCKS5 tunnel not reachable at {host}:{port} ({e}).\n"
            f"  Start it first: ~/bin/oa-proxy\n"
            f"  Then export ALL_PROXY=socks5h://{host}:{port} before running this pipeline.\n"
            f"  See agents/dm05-trainbot/README.md's 'Pegasus transport' section for the "
            f"full verified setup (TLS CA bundle, etc.)."
        )
    if not os.environ.get("ALL_PROXY"):
        raise SystemExit(
            f"SOCKS5 tunnel is up at {host}:{port} but ALL_PROXY is not exported.\n"
            f"  export ALL_PROXY=socks5h://{host}:{port}"
        )
