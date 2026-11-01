"""Aggregate tactilebot results into a markdown table plus the Gate A1 decision."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import episodes as E
import paths
import stats as S


def collect(results_dir: Path) -> dict:
    out: dict = {}
    for cond_dir in sorted(Path(results_dir).glob("*/*/*")):
        task, variant, cond = cond_dir.parts[-3:]
        if (cond_dir / "NA.txt").exists():
            out[(task, variant, cond)] = (cond_dir / "NA.txt").read_text().strip()
        elif (cond_dir / "episodes.jsonl").exists():
            succ, valid, _err = E.EpisodeStore(cond_dir / "episodes.jsonl").counts()
            out[(task, variant, cond)] = S.Rate(succ, valid)
    return out


def complete_only(rates: dict, target: int) -> dict:
    """Only finished combos (n >= target episodes) may feed the gate."""
    return {k: v for k, v in rates.items() if isinstance(v, S.Rate) and v.n >= target and v.n > 0}


def resolve_out(out: Path | None, exps: list[str], force: bool, var_dir: Path) -> Path:
    """Default is var/summary_<exps>.md (generated, safe to overwrite). An explicit --out that already
    exists is refused unless --force: the hand-written Gate report lives under var/reports/."""
    if out is None:
        return Path(var_dir) / f"summary_{'_'.join(exps)}.md"
    if Path(out).exists() and not force:
        raise FileExistsError(f"{out} already exists; pass --force to overwrite it")
    return Path(out)


def load_target(exp_name: str) -> int:
    import yaml
    cfg = Path(__file__).parent / "configs" / f"{exp_name}.yaml"
    return int(yaml.safe_load(cfg.read_text())["episodes"])


def render_markdown(title: str, rates: dict, gate: S.GateResult | None, target: int | None = None) -> str:
    lines = [f"# {title}", "", "| task | variant | condition | success | rate | 95% CI |",
             "|---|---|---|---|---|---|"]
    for (task, variant, cond), r in sorted(rates.items()):
        if isinstance(r, S.Rate):
            lo, hi = r.ci
            note = f" (incomplete {r.n}/{target})" if target and r.n < target else ""
            lines.append(f"| {task} | {variant} | {cond} | {r.success}/{r.n} | {r.p:.1%} | {lo:.1%}–{hi:.1%}{note} |")
        else:
            lines.append(f"| {task} | {variant} | {cond} | N/A | — | {r} |")
    if gate:
        lines += ["", f"## Gate A1: **{gate.decision}**", ""] + [f"- {x}" for x in gate.reasons]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", action="append", required=True)
    ap.add_argument("--gate-variant", default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    args = ap.parse_args()
    root = paths.resolve("tactilebot") / "var/results"
    rates: dict = {}
    numeric: dict = {}
    for name in args.exp:
        found = collect(root / name)
        for key in found.keys() & rates.keys():
            print(f"warning: {key} appears in more than one experiment; using {name}")
        rates |= found
        numeric |= complete_only(found, load_target(name))
    gate = S.gate_a1(numeric, args.gate_variant) if args.gate_variant else None
    md = render_markdown(f"Tactile Phase A results ({', '.join(args.exp)})", rates, gate,
                         target=min(load_target(n) for n in args.exp))
    out = resolve_out(args.out, args.exp, args.force, paths.resolve("tactilebot") / "var")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)


if __name__ == "__main__":
    main()
