"""CPU G3 readout: train once, serve sensor-only newline JSON on loopback."""
import argparse
import hashlib
import json
import os
import socketserver
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.multioutput import MultiOutputRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

try:
    from . import g2b_analyze as G
    from .g3_policy import MAX_MESSAGE, STATES, VERSION, PORTS, encode
except ImportError:
    import g2b_analyze as G
    from g3_policy import MAX_MESSAGE, STATES, VERSION, PORTS, encode


class Readout:
    def __init__(self, probes, features="tactile", length=32):
        if features not in PORTS or length < 2:
            raise ValueError("Invalid feature set or sequence length")
        if not probes or set(min(p["state"], 2) for p in probes) != {0, 1, 2}:
            raise ValueError("Training needs aligned, tilted and offset probes")
        self.features, self.length = features, length
        X = np.stack([self.summary(p["x"][p["phases"] != "push"]) for p in probes])
        state = np.array([min(p["state"], 2) for p in probes])
        off = np.array([p["offset"] for p in probes])
        sel = state == 2
        norm = np.linalg.norm(off, axis=1)
        target = -off / np.maximum(norm[:, None], 1e-9)
        self.state = self.fit(X, state, True)
        self.mag = self.fit(X[sel], norm[sel])
        self.direction = self.fit(X[sel], target[sel])
        jx, jy = [], []
        for i, p in enumerate(probes):
            if not sel[i]:
                continue
            push = p["x"][p["phases"] == "push"]
            for end in np.unique(np.linspace(1, len(push), min(len(push), 32)).astype(int)) if len(push) else []:
                jx.append(self.summary(push[max(0, end - length):end]))
                jy.append(target[i])
        if not jx:
            raise ValueError("Jam direction needs offset push frames")
        self.jam = self.fit(np.stack(jx), np.array(jy))
        digest = hashlib.sha256()
        for p in probes:
            digest.update(str(p["group"]).encode())
            digest.update(np.asarray(p["x"]).tobytes())
            digest.update(np.asarray([p["state"], *p["offset"]], float).tobytes())
        self.model_version = f"{VERSION}-{features}-L{length}-{digest.hexdigest()[:12]}"

    def summary(self, x):
        if len(x) == 0:
            raise ValueError("No usable sensor history")
        if self.features == "ft":
            x = x[:, 276:]
        return G.summary_features(G.fixed_sequence(x, self.length)[None])[0]

    @staticmethod
    def fit(x, y, classification=False):
        cls = HistGradientBoostingClassifier if classification else HistGradientBoostingRegressor
        estimator = cls(max_iter=80, max_leaf_nodes=15, min_samples_leaf=5, random_state=0)
        if not classification and y.ndim == 2:
            estimator = MultiOutputRegressor(estimator)
        return make_pipeline(StandardScaler(), estimator).fit(x, y)

    def predict(self, request):
        if not isinstance(request, dict):
            raise ValueError("Request must be an object")
        if request.get("version") != VERSION or request.get("features") != self.features:
            raise ValueError("Policy/version mismatch")
        kind = request.get("kind")
        if kind not in ("probe", "jam_direction"):
            raise ValueError("Unknown request kind")
        rows = request["rows"]
        phases = {"push"} if kind == "jam_direction" else G.ACTIVE - {"push"}
        all_x, all_used = G.trace_features(rows)
        selected = np.array([r["phase"] in phases for r in all_used], dtype=bool)
        x, used = all_x[selected], [r for r in all_used if r["phase"] in phases]
        z = self.summary(x[-self.length:] if kind == "jam_direction" else x)[None]
        probs = self.state.predict_proba(z)[0] if kind == "probe" else np.array([0., 0., 1.])
        direction = (self.direction if kind == "probe" else self.jam).predict(z)[0]
        size = float(np.linalg.norm(direction))
        unit = direction / size if size > 1e-8 else np.zeros(2)
        magnitude = float(np.clip(self.mag.predict(z)[0], 0., 4.)) if kind == "probe" else .3
        return {"ok": True, "version": VERSION, "model_version": self.model_version, "features": self.features,
                "state": STATES[int(np.argmax(probs))], "class_probs": dict(zip(STATES, probs.tolist())),
                "offset_mm": (-unit * magnitude).tolist(), "correction_direction": unit.tolist(),
                "direction_valid": size > 1e-8, "n_frames": len(used)}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(30)
        while True:
            line = self.rfile.readline(MAX_MESSAGE + 1)
            if not line:
                return
            try:
                if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                    raise ValueError("Request too large or incomplete")
                response = self.server.readout.predict(json.loads(line))
            except (ValueError, KeyError, TypeError, IndexError) as error:
                response = {"ok": False, "error": str(error), "version": VERSION}
            self.wfile.write(encode(response))
            self.wfile.flush()
            if len(line) > MAX_MESSAGE:
                return


class Server(socketserver.TCPServer):
    def __init__(self, port, readout):
        self.readout = readout
        super().__init__(("127.0.0.1", port), Handler)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, nargs="+", default=[Path(__file__).resolve().parents[1] / "var/hdmi_gates/g2b/full_v2"])
    ap.add_argument("--features", choices=PORTS, default="tactile")
    ap.add_argument("--port", type=int)
    ap.add_argument("--sequence-length", type=int, default=32)
    a = ap.parse_args()
    probes = [p for d in a.data for p in G.load(d)[0]]
    model = Readout(probes, a.features, a.sequence_length)
    with Server(a.port if a.port is not None else PORTS[a.features], model) as server:
        print(f"G3_READY port={server.server_address[1]} pid={os.getpid()} model={model.model_version}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
