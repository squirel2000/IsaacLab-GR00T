"""Check every episode of one capture session, with the command line of the first version:

    python run.py <raw_0.mcap> <manifest.json> [--scenario human_right_arm] [--episodes 0,3] [--out validated/qa]

Exit code 1 when an episode can never be used, so a collection script can ask for a new recording before the upload.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from .config_utils import CONFIGS, apply_scenario, load_config
from .mcap_utils import Capture, build_episode, declared_fields, read_manifest
from .pipeline import check_episode
from .reports import build_report, write_report


def episodes(cap: Capture, manifest: Path, cfg, scenario: str | None = None, only: set[int] | None = None):
    man, root = read_manifest(manifest), Path(manifest).parent
    for e in man["episodes"]:
        if only and e["episode_index"] not in only:
            continue
        d = declared_fields(man, e["episode_index"], cfg.scenarios)
        files = {c: root / v["path"] for c, v in e["videos"].items()}
        ep = build_episode(cap, {**e, "session_id": man.get("session_id")}, {c: p for c, p in files.items() if p.is_file()}, list(files),
                           uid=f"{man.get('session_id') or root.name}/episode_{e['episode_index']:06d}", setup=d.get("camera_setup"), source=d.get("source"),
                           use=d.get("use"), robot=man.get("robot_type"), mounts=d.get("camera_mounts"))
        apply_scenario(ep.card, cfg.scenarios, scenario or d.get("scenario"))
        yield ep


def unlisted(cap: Capture, man: dict) -> list[str]:
    """Recordings the operator ended (often as a failure) that never reached manifest.json."""
    known = {e.get("episode_uid") for e in man["episodes"]}
    return [f"episode_uid {uid}: ended as {j.get('outcome')!r} in the MCAP, missing from manifest.json"
            for (sid, uid, kind), j in cap.events.items() if kind == "EPISODE_END" and sid == man.get("session_id") and uid not in known]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mcap_path", type=Path)
    ap.add_argument("manifest_path", type=Path)
    ap.add_argument("--scenario", help="a name in configs/scenarios.yaml, for a session that declares nothing itself")
    ap.add_argument("--episodes", help="episode_index list, e.g. 0,3")
    ap.add_argument("--out", type=Path, default=Path("validated/qa"))
    ap.add_argument("--configs", type=Path, default=CONFIGS, help="another configs folder")
    a = ap.parse_args(argv)
    if a.mcap_path.suffix != ".mcap" or not a.mcap_path.is_file():
        raise FileNotFoundError(f"{a.mcap_path}: not an .mcap file")
    cfg, cap, n = load_config(a.configs), Capture(a.mcap_path), Counter()
    for ep in episodes(cap, a.manifest_path, cfg, a.scenario, {int(x) for x in a.episodes.split(",")} if a.episodes else None):
        r = check_episode(ep, cfg)
        p = write_report(build_report(r, cfg, a.mcap_path.as_posix()), a.out, a.manifest_path.resolve().parent.name)
        n[r["decision"]] += 1
        print(f"{r['uid']}  {r['decision']:<10} {r['verdict']:<16} {p}")
        for why in r["reasons"]:
            print(f"    {why}")
        for why in dict.fromkeys(r["skipped"].values()):
            print(f"    not checked: {why}")
    for line in unlisted(cap, read_manifest(a.manifest_path)):
        print(line)
    print(", ".join(f"{k} {v}" for k, v in n.items()))
    return 1 if n["exclude"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
