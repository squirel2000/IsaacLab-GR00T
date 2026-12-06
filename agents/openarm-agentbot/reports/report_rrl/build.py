"""template.html -> index.html: inline the result videos (data URIs) and the R2 training curve.
Run: /tmp/openarm-p3-venv/bin/python agents/openarm-agentbot/reports/report_rrl/build.py"""
import base64
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT = HERE.parents[1]
MEDIA = HERE.parent / "report/deck/v2/media"
html = (HERE / "template.html").read_text()
curve = [round(json.loads(line)["success_rate"], 3)
         for line in (AGENT / "var/runs/rrl/r2_perceived/iterations.jsonl").read_text().splitlines()]
html = html.replace("{{CURVE}}", json.dumps(curve))
html = re.sub(r"\{\{VID:(\w+)\}\}", lambda m: "data:video/mp4;base64," +
              base64.b64encode((MEDIA / f"{m.group(1)}.mp4").read_bytes()).decode(), html)
(HERE / "index.html").write_text(html)
print(f"index.html {len(html) / 1e6:.2f} MB, {len(curve)} iterations")
