"""Summarize selected ForceHarness attempts and their agent bridge records."""
import argparse
import json
from pathlib import Path

from .hdmimon.data import build_summary, read_jsonl


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def summarize(root):
    episodes = {path.parent for path in root.rglob("selected_attempt.json")}
    episodes.update(path.parent for path in root.rglob("agent") if path.is_dir())
    rows = []
    for episode in sorted(episodes):
        if ".incomplete" in episode.relative_to(root).parts:
            continue
        agent = episode / "agent"
        manifests = sorted(episode.glob("attempt*/launch.json"))
        if (episode / "selected_attempt.json").exists():
            selected = json_file(episode / "selected_attempt.json")
            attempt = episode / f"attempt{selected['attempt']}"
        elif (episode / "results.json").exists():
            attempt = episode
        else:
            attempt = manifests[-1].parent if manifests else episode / "attempt1"

        metrics = build_summary(root, attempt, with_series=False) if attempt.is_dir() else {}
        if (agent / "calls.jsonl").is_file():
            sequence = [f"{row['call']['name']}/{row['report']['termination']}"
                        for row in read_jsonl(agent / "calls.jsonl")]
        else:
            sequence = [f"{row['name']}/{row['termination']}" for row in metrics.get("calls", [])]
        done = json_file(agent / "DONE") if (agent / "DONE").exists() else {}
        decisions = read_jsonl(agent / "decisions.jsonl") if (agent / "decisions.jsonl").exists() else []
        mode = episode / "mode"
        rc_path = episode / "launcher.rc"
        rc = int(rc_path.read_text()) if rc_path.exists() else metrics.get("returncode")
        rows.append(dict(
            episode=episode.relative_to(root).as_posix(),
            mode=mode.read_text().strip() if mode.exists() else ("l0" if "l0check" in episode.parts else "off"),
            attempt=attempt.relative_to(episode).as_posix(), launcher_rc=rc,
            outcome=metrics.get("outcome") or done.get("termination"),
            truth_seated=metrics.get("truth_seated"), truth_depth_mm=metrics.get("truth_depth_mm"),
            truth_peak_in_hole_n=metrics.get("in_hole_peak_n"),
            contact_s=metrics.get("contact_s"), r13_deg=metrics.get("r13_deg"),
            r13_source=metrics.get("r13_source"), bridge_termination=done.get("termination"),
            decisions=done.get("decisions", len(decisions)),
            uncached_tokens=done.get("uncached_tokens", sum(row.get("uncached_tokens", row.get("tokens", 0))
                                                          for row in decisions)),
            total_tokens=done.get("total_tokens", sum(row.get("total_tokens", row.get("tokens", 0))
                                                      for row in decisions)),
            timeouts=sum(row["response_status"] == "agent_timeout" for row in decisions),
            attempt_timeouts=sum(attempt["timed_out"] for row in decisions for attempt in row.get("attempts", [])),
            call_sequence=sequence,
        ))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = summarize(args.root.resolve())
    if not rows:
        parser.error("no recorded episodes")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = [
        "# ForceHarness episode summary", "",
        "| Episode | Mode | Outcome | RC | Contact s | R13 ° | Truth seated | Truth depth mm | Truth peak in-hole N | Decisions | Uncached / total tokens | Decision / attempt timeouts |",
        "|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        fields = ("episode", "mode", "outcome", "launcher_rc", "contact_s", "r13_deg",
                  "truth_seated", "truth_depth_mm", "truth_peak_in_hole_n", "decisions")
        values = [str(row[key]) if row[key] is not None else "—" for key in fields]
        values += [f"{row['uncached_tokens']:,} / {row['total_tokens']:,}",
                   f"{row['timeouts']} / {row['attempt_timeouts']}"]
        lines.append("| " + " | ".join(values) + " |")
    lines += ["", "## Call sequences", ""]
    for row in rows:
        sequence = " → ".join(row["call_sequence"]) or "—"
        if row["bridge_termination"] and row["bridge_termination"] != "seated":
            sequence += f" · {row['bridge_termination']}"
        lines.append(f"- {row['episode']} — {sequence}")
    (args.output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
