"""Unit tests for the Pegasus SOCKS5 tunnel preflight check."""
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))

import pegasus_preflight as pf


class EnsurePegasusTunnelTests(unittest.TestCase):
    def test_raises_when_socks5_port_closed(self):
        with mock.patch.object(socket.socket, "connect", side_effect=ConnectionRefusedError):
            with self.assertRaises(SystemExit) as ctx:
                pf.ensure_pegasus_tunnel({"pegasus": {"socks5_host": "127.0.0.1", "socks5_port": 1080}})
        self.assertIn("oa-proxy", str(ctx.exception))

    def test_passes_when_socks5_port_open(self):
        with mock.patch.object(socket.socket, "connect", return_value=None):
            with mock.patch.dict(os.environ, {"ALL_PROXY": "socks5h://127.0.0.1:1080"}):
                pf.ensure_pegasus_tunnel({"pegasus": {"socks5_host": "127.0.0.1", "socks5_port": 1080}})
        # no exception raised = pass
