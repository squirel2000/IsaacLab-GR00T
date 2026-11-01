"""Write var/reports/ovt_property_gate_<exps>_<date>.md from the sweep results (numbers only; the prose stays within the data)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from datetime import date

import collect_ovt
from episodes import EpisodeStore
import ovt
import ovt_gate
import paths
import stats as S
import summarize

VARIANTS = ("vision_only", "tactile", "univtac")
DECISION_TASKS = ("ovt_weight_classify", "ovt_roughness_classify")


def _table(rates: dict, task: str, target: int) -> list[str]:
    lines = ["| 變體 | 成功／總數 | 成功率 | 95% CI |", "|---|---|---|---|"]
    for v in VARIANTS:
        r = rates.get((task, v, "C0"))
        if isinstance(r, S.Rate) and r.n:
            lo, hi = r.ci
            mark = f" 未完成 {r.n}/{target}" if r.n < target else ""
            lines.append(f"| {v} | {r.success}/{r.n}{mark} | {r.p:.0%} | {lo:.0%}–{hi:.0%} |")
        else:
            lines.append(f"| {v} | 尚無結果 | – | – |")
    return lines


def _label_field(task: str) -> str | None:
    return ovt.OVT_TASKS.get(task.removeprefix("ovt_"))


def build_report(rates: dict, exp_name: str, tasks: list[str], today: str,
                 label_counts: dict[str, dict[str, int]] | None = None,
                 target: int | dict[str, int] = 100,
                 label_rates: dict | None = None) -> str:
    tasks = [t for t in tasks if _label_field(t)]
    out = [f"# OpenViTac 性質辨識任務結果（{exp_name}，{today}）", "",
           "平台：UniVTAC-isaac45（Isaac Sim 4.5），ACT；95% 區間為 Wilson 區間；"
           "標示「未完成」的組合未達目標 episode 數，不進入判定。",
           "注意：vision_only 的 ACT 仍接收 8 維關節狀態（qpos），因此是「視覺＋本體感覺」而非純視覺；"
           "重（密度 1e4）與輕（1e2）方塊可能透過關節追蹤的差異洩漏標籤。", ""]
    for task in tasks:
        tgt = target[task] if isinstance(target, dict) else target
        out += [f"## {task}（每組目標 {tgt} 個評估 episode）", ""] + _table(rates, task, tgt) + [""]
        if label_counts is not None and task in label_counts:
            counts = label_counts[task]
            if counts:
                out += ["收集的示範標籤分布：" + "、".join(f"{k}: {v}" for k, v in sorted(counts.items())), ""]
                field = _label_field(task)
                warn = collect_ovt.minority_warning(counts, expected=collect_ovt.EXPECTED_CLASSES.get(field))
                if warn:
                    out += [f"> 警告：{warn}", ""]
            else:
                out += ["標籤分布：無 metadata", ""]
        if label_rates is not None:
            out += _label_section(label_rates, task)
        if task in DECISION_TASKS:
            full = summarize.complete_only(rates, tgt)
            sub = {v: full[(task, v, "C0")] for v in VARIANTS if (task, v, "C0") in full}
            g = ovt_gate.property_gate(sub)
            reasons = list(g.reasons)
            partial = [v for v in VARIANTS if v not in sub and isinstance(rates.get((task, v, "C0")), S.Rate)
                       and rates[(task, v, "C0")].n]
            decision = g.decision
            if partial:
                if decision in ("necessary", "no_evidence"):
                    decision = "uncertain"
                reasons += [f"{v} 未完成（{rates[(task, v, 'C0')].n}/{tgt}），未納入判定" for v in partial]
            out += ["### 判定", "", f"- 結果：**{decision}**"] + [f"- {x}" for x in reasons] + [""]
        else:
            out += ["僅報告數字，不套用判定。", ""]
    return "\n".join(out)


def _label_section(label_rates: dict, task: str) -> list[str]:
    lines = ["### 依標籤分開的成功率", "", "| 變體 | 標籤 | 成功／總數 | 成功率 |", "|---|---|---|---|"]
    for v in VARIANTS:
        per = label_rates.get((task, v))
        if not per:
            lines.append(f"| {v} | 無逐標籤資料 | – | – |")
            continue
        for lab, (s, n) in sorted(per.items()):
            lines.append(f"| {v} | {lab} | {s}/{n} | {s / n:.0%} |")
    return lines + [""]


def label_success(episodes: Path, uroot: Path, exp: str, task: str, variant: str, field: str,
                  cond: str = "C0") -> dict[str, tuple[int, int]] | None:
    """Per-label (successes, n) for one combo. UniVTAC's eval writes
    eval_result/<robot>/<task>/<exp>_<task>_<variant>_<cond>/<timestamp>/metadata.json keyed by seed with the
    label field (self.metadata[field], see weight_classify.py) and 'result' (_base_task.clean_cache).
    Layout confirmed from earlier experiments' lift_can/insert_hole trees; the ovt label key itself is taken from
    the task code (no ovt eval had been run when this was written). Error episodes are excluded."""
    files = sorted((uroot / "eval_result").glob(f"*/{task}/{exp}_{task}_{variant}_{cond}/*/metadata.json"))
    meta: dict = {}
    for f in files:
        try:
            meta.update(json.loads(f.read_text()))
        except (OSError, ValueError):
            continue
    if not meta:
        return None
    out: dict[str, list[int]] = {}
    for seed, ep in EpisodeStore(episodes).load().items():
        if ep.status == "error":
            continue
        lab = (meta.get(str(seed)) or {}).get(field)
        if lab is None:
            continue
        c = out.setdefault(str(lab), [0, 0])
        c[0] += ep.status == "success"
        c[1] += 1
    return {k: (v[0], v[1]) for k, v in out.items()} or None


def load_task_config(exp: str) -> str:
    """Demo directory name for this experiment (same yaml summarize.load_target reads); 'demo' if unset."""
    import yaml
    cfg = Path(summarize.__file__).parent / "configs" / f"{exp}.yaml"
    try:
        return str(yaml.safe_load(cfg.read_text()).get("task_config", "demo"))
    except FileNotFoundError:
        return "demo"


def write_report(out: Path, text: str, force: bool) -> Path:
    try:
        out = summarize.resolve_out(out, [], force, out.parent)
    except FileExistsError as e:
        raise SystemExit(str(e))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    return out


def merge_rates(per_exp: dict[str, dict]) -> tuple[dict, dict[str, int]]:
    """Merge per-experiment rates; a duplicate (task, variant, cond) key across experiments is an error."""
    rates: dict = {}
    target: dict[str, int] = {}
    for exp, r in per_exp.items():
        dup = sorted(set(rates) & set(r))
        if dup:
            raise SystemExit(f"duplicate result keys across --exp ({exp}): {dup}")
        rates.update(r)
        for k in r:
            target.setdefault(k[0], summarize.load_target(exp))
    return rates, target


def generate(exps: list[str], force: bool, tb_root: Path, repo_root: Path, uroot: Path) -> Path:
    per_exp = {e: summarize.collect(tb_root / "var/results" / e) for e in exps}
    rates, target = merge_rates(per_exp)
    task_exp = {k[0]: e for e, r in per_exp.items() for k in r}
    tasks = sorted(t for t in target if _label_field(t))
    counts = {t: collect_ovt.demo_label_counts(uroot / "data" / t / load_task_config(task_exp[t]), _label_field(t))
              for t in tasks}
    label_rates = {}
    for t in tasks:
        for v in VARIANTS:
            ep = tb_root / "var/results" / task_exp[t] / t / v / "C0" / "episodes.jsonl"
            label_rates[(t, v)] = label_success(ep, uroot, task_exp[t], t, v, _label_field(t))
    today = date.today().isoformat()
    out = repo_root / "var/reports" / f"ovt_property_gate_{'+'.join(exps)}_{today.replace('-', '')}.md"
    text = build_report(rates, "+".join(exps), tasks, today, counts, target=target, label_rates=label_rates)
    return write_report(out, text, force)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", action="append", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    print(generate(args.exp, args.force, paths.resolve("tactilebot"), paths.repo_root(),
                   paths.resolve("univtac45")))


if __name__ == "__main__":
    main()
