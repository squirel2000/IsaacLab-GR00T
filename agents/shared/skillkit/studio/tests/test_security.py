import unittest
import subprocess
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from studio.http_app import create_app
from support import service

class Security(unittest.TestCase):
    def test_token(self):
        c=TestClient(create_app(service(self,"toybench"),"secret",Path("web")),base_url="http://127.0.0.1")
        for route in ["/tasks/t/documents/d/check","/tasks/t/documents/d/proposals","/tasks/t/documents/d/prompt","/proposals/p/apply","/proposals/p/reject","/tasks/t/runs","/runs/r/stop"]:
            with self.subTest(route=route): self.assertEqual(c.post("/api"+route,json={}).status_code,403)
    def test_host(self):
        r=subprocess.run([sys.executable,"-m","studio","serve","--host","0.0.0.0"],capture_output=True)
        self.assertNotEqual(r.returncode,0)
        self.assertIn(b"loopback",r.stderr)

    def test_host_header(self):
        c = TestClient(create_app(service(self, "toybench"), "secret", Path("web")),
                       base_url="http://127.0.0.1")
        response = c.get("/", headers={"Host": "evil.example"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("secret", response.text)
        for host in ("127.0.0.1:8765", "localhost", "[::1]:8765"):
            with self.subTest(host=host):
                response = c.get("/", headers={"Host": host})
                self.assertEqual(response.status_code, 200)
                self.assertIn('content="secret"', response.text)
