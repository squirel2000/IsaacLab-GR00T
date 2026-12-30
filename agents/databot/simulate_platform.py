#!/usr/bin/env python3
"""Upload a recorded session to the real platform code on this machine, and show what it does with every episode.

    python simulate_platform.py --platform <checkout of data_collection_platform> --session <folder with manifest.json> --episodes 0,1

The platform's backend is copied to a temporary folder, our component is installed there, and the session goes through the
platform's own API, queue, conversion, flow engine and worker. Database and object store are in memory; the checkout and the
session are only read. Use it to try the checks and the criteria before the platform unit gets them.

Try a fault:       --stuck wrist_R          the camera repeats its first frame
                   --swap head,wrist_R      the two videos are exchanged; needs --setup with a name in configs/baseline.json
Try a declaration: --setup <name>, --scenario human_right_arm, --use '{"cameras": ["head"], "limbs": ["right_*"]}', --source human_retargeted
Try a criterion:   --set light_jump=5       one number of thresholds.yaml; --configs <folder> takes other files
Another robot:     --profile component/examples/gallop_o6_v1.yaml    its joint names and topics, for the platform's converter
Compare:           --original               the platform as it is today, without our checks
Review:            --release "<reason>"     a reviewer releases what was quarantined
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_session(folder: Path, keep: set[int] | None, declared: dict) -> tuple[dict, dict[str, bytes]]:
    man = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    man["episodes"] = [e for e in man["episodes"] if keep is None or e["episode_index"] in keep]
    if not man["episodes"]:
        raise ValueError(f"--episodes: none of them is in {folder}/manifest.json")
    man |= declared
    names = [p.relative_to(folder).as_posix() for p in sorted(folder.glob("raw/*.mcap"))]
    names += [v["path"] for e in man["episodes"] for v in e["videos"].values()]
    return man, {n: (folder / n).read_bytes() for n in names} | {"manifest.json": json.dumps(man, ensure_ascii=False).encode()}


def spoil(man: dict, data: dict[str, bytes], stuck: str | None, swap: str | None, encode) -> None:
    import av
    import io
    for e in man["episodes"]:
        v = e["videos"]
        if stuck:
            with av.open(io.BytesIO(data[v[stuck]["path"]])) as c:
                fps = float(c.streams.video[0].average_rate)
                pics = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
            data[v[stuck]["path"]] = encode((pics[0] for _ in pics), fps)[0]
        if swap:
            a, b = (v[x]["path"] for x in swap.split(","))
            data[a], data[b] = data[b], data[a]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--platform", type=Path, required=True)
    ap.add_argument("--session", type=Path, required=True)
    ap.add_argument("--episodes", help="episode_index values, for example 0,3")
    for x in ("stuck", "swap", "setup", "scenario", "source", "use", "release"):
        ap.add_argument(f"--{x}")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=NUMBER")
    ap.add_argument("--configs", type=Path, default=HERE / "curation/configs", help="another folder with check_process.yaml and thresholds.yaml")
    ap.add_argument("--profile", type=Path, help="conversion profile of a robot the platform does not know yet")
    ap.add_argument("--original", action="store_true")
    ap.add_argument("--out", type=Path, default=HERE / "var/simulated")
    a = ap.parse_args(argv)
    declared = {k: v for k, v in (("camera_setup", a.setup), ("scenario", a.scenario), ("source", a.source), ("use", json.loads(a.use) if a.use else None)) if v}
    keep = {int(x) for x in a.episodes.split(",")} if a.episodes else None
    with tempfile.TemporaryDirectory(prefix="platform_") as tmp:
        root = Path(tmp)
        for d in ("backend", "contracts"):
            shutil.copytree(a.platform / d, root / d, ignore=shutil.ignore_patterns("__pycache__", ".venv", "node_modules"))
        if a.profile:
            shutil.copy(a.profile, root / "contracts/conversion-profiles")
        if not a.original:
            sys.path.insert(0, str(HERE))
            from component.install import install
            install(root)
        sys.path[:0] = [str(root / "backend"), str(root / "backend/src")]
        man, data = load_session(a.session, keep, declared)
        return run(a, man, data)


def run(a, man: dict, data: dict[str, bytes]) -> int:
    import yaml
    from fastapi.testclient import TestClient
    from tests.conftest import Factory, make_test_settings
    from tests.ingestion.conftest import Env, sha

    from data_platform.core.permissions import Role
    from data_platform.core.storage import MemoryStore
    from data_platform.ingestion.config import IngestionSettings
    from data_platform.ingestion.models import Episode
    from data_platform.main import create_app
    from data_platform.pipeline import engine, media
    from data_platform.pipeline import service as pipeline
    from data_platform.pipeline.auto import ensure_builtin_templates
    from data_platform.pipeline.conversion import service as conversion
    from data_platform.pipeline.models import CleaningResult, ConversionRecord, PipelineRun, StepRun

    if a.stuck or a.swap:
        spoil(man, data, a.stuck, a.swap, media.encode_mp4)
    store = MemoryStore(bucket="test")
    app = create_app(make_test_settings(), store=store, create_tables=True)
    app.state.ingestion_settings = IngestionSettings(_env_file=None, verify_inline=True)
    with TestClient(app) as client:
        db = app.state.sessionmaker()
        f = Factory(app, db, client)
        project = f.project("SIM")
        owner = f.user_in_project(project, Role.PROJECT_OWNER, username="owner")
        uploader = f.user_in_project(project, Role.COLLECTOR, username="uploader")
        env = Env(client, f, app, store, project, uploader, owner, f.headers(uploader), f.headers(owner))
        ensure_builtin_templates(db)                                  # contracts/examples/templates and components/, as the platform does at start
        conversion.load_profiles_from_dir(db)
        db.commit()
        if not a.original:                                            # "create a flow from files", then "set as default", in the platform's page
            url, th = f"/api/data/projects/{project.id}/quality-check/rule-sets", yaml.safe_load((a.configs / "thresholds.yaml").read_text(encoding="utf-8"))
            for x in a.set:
                k, _, v = x.partition("=")
                if k not in th:
                    raise ValueError(f"--set {k}: {a.configs}/thresholds.yaml has no such number")
                th[k] = float(v)
            files = [("files", ("check_process.yaml", (a.configs / "check_process.yaml").read_bytes())),
                     ("files", ("thresholds.yaml", yaml.safe_dump(th).encode()))]
            made = client.post(f"{url}:from-files", files=files, data={"name": "data curation"}, headers=env.owner_headers)
            if made.status_code != 201 or made.json()["skipped"]:
                raise RuntimeError(f"{a.configs}: the platform cannot make a flow from it: {made.text[:500]}")
            made = made.json()
            client.post(f"{url}/{made['rule_set']['id']}:set-default", headers=env.owner_headers).raise_for_status()
            print(f"0 flow        {made['block_count']} checks from {a.configs}, set as default")

        body = {"project_id": project.id, "session_id": man["session_id"], "manifest": man,
                "files": [{"path": p, "size_bytes": len(d), "sha256": sha(d)} for p, d in data.items()]}

        def collect() -> dict:
            r = client.post("/api/data/collect", json=body, headers=env.headers)
            if r.status_code != 200:
                raise RuntimeError(f"POST /api/data/collect: {r.text}")
            return r.json()

        t = time.time()
        print(f"1 upload      {len(data)} files, {sum(map(len, data.values())) / 1e6:.0f} MB, POST /api/data/collect")
        env.upload_parts(collect(), {p: (d, "", None) for p, d in data.items()})
        collect()
        print("2 worker      verify -> convert -> flow")
        env.run_worker()
        db.expire_all()
        worst = 0
        for ep in db.query(Episode).order_by(Episode.external_id):
            if a.release and pipeline.episode_availability(db, ep.id)["state"] == "quarantined":
                r = client.post(f"/api/data/projects/{project.id}/pipeline/episodes/{ep.id}/quarantine/decision",
                                json={"decision": "release", "reason": a.release}, headers=env.owner_headers)
                print(f"  reviewer releases {ep.external_id}: HTTP {r.status_code}")
                env.run_worker()
                db.expire_all()
            print(f"\n{ep.external_id}")
            for c in db.query(ConversionRecord).filter_by(episode_id=ep.id):
                print(f"  convert     {c.status} {c.reason or ''}")
            runs = db.query(PipelineRun).filter_by(episode_id=ep.id).all()
            for run_ in runs:
                name = db.get(engine.PipelineTemplate, run_.template_id).name
                print(f"  flow        {name}: {run_.status}")
                for s in db.query(StepRun).filter_by(run_id=run_.id).order_by(StepRun.created_at):
                    print(f"    step      {s.step_id}: {s.status} {(s.error or s.blocked_reason or '')[:300]}")
            for c in db.query(CleaningResult).filter_by(episode_id=ep.id):
                d = c.details or {}
                print(f"  verdict     {c.component_name} {c.component_version}: {c.decision}\n              {c.reason}")
                extra = d.get("curation") or {}
                print(f"  not trained cameras {extra.get('drop_cameras', '-')}, limbs {extra.get('drop_limbs', '-')}")
                for why in dict.fromkeys((extra.get("skipped") or {}).values()):
                    print(f"  not checked {why}")
                worst = max(worst, ("keep", "quarantine", "exclude").index(c.decision))
            av = pipeline.episode_availability(db, ep.id)
            print(f"  result      {ep.intake_status}, {av['state']}, may be selected for training: {av['selectable']}")
            r = client.get(f"/api/data/projects/{project.id}/uploads/episodes/{ep.id}/quality-report.json", headers=env.owner_headers)
            if r.status_code == 200:
                a.out.mkdir(parents=True, exist_ok=True)
                p = a.out / f"{ep.external_id.replace('/', '_')}.{'original' if a.original else 'curation'}.qa.json"
                p.write_text(json.dumps(r.json(), ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"  report      {p}")
        print(f"\n{time.time() - t:.1f} s")
        db.close()
    return 0 if worst < 2 else 1


if __name__ == "__main__":
    sys.exit(main())
