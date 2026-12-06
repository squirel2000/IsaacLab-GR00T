"""Build the deployed-v3 handoff report (agents/openarm-agentbot/reports/report_deploy/index.html).

    python3 agents/openarm-agentbot/reports/report_deploy/build.py

Registry rows and graph-v3 nodes are read from agents/openarm-agentbot/registry/ so the page never drifts from the files;
the prose, the SVG diagrams and the timeline live in template.html.
"""
import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = HERE.parent / "registry"

# one-line meaning of every registry component (Traditional Chinese); status comes from registry.json
DESC = {
    "perception.sam3.v1": "ZED 2i 雙目＋SAM3 物體姿態（外參修正前）",
    "perception.sam3.v2": "ZED 2i＋SAM3 杯中心、杯口圓、杯墊；外參修正後杯位 p95 0.62 mm",
    "motion.skills.v1": "示範常數＋Pink IK 的技能腳本（到交接點、搬運、收手、倒水）",
    "grasp.mug_base.v1": "開迴路抓杯（固定相對姿態序列）",
    "grasp.mug_r2.v1": "殘差 RL 抓杯 R2（感知觀測）",
    "grasp.mug_base.v2": "開迴路抓杯＋M1 部署檢查器與 R3-F／G 修正",
    "grasp.mug_r2.v2": "殘差 RL 抓杯 R2＋M1 修正；部署用",
    "place.mat_open.v1": "開迴路放置：吃不下 R2 的手中杯姿偏移 12 mm",
    "place.mat_measure.v1": "量測式放置：放後再量杯墊距離，>12 mm 重放",
    "verifier.holding_gt.v0": "持杯判斷（讀模擬真值，僅供對照）",
    "verifier.upright_gt.v0": "直立判斷（讀模擬真值，僅供對照）",
    "verifier.placed_gt.v0": "放好判斷（讀模擬真值，僅供對照）",
    "verifier.holding_g1.v1": "G1 持杯：拇指受阻 ≥ 0.0445 rad＋FK 抬升",
    "verifier.upright_g3.v1": "G3 直立：杯口點擬合成圓，落在圓上 ≥ 0.60",
    "verifier.placed_g5.v1": "G5 放好：杯中心到杯墊 ≤ 13.5 mm 才倒水",
    "verifier.placed_g5.v2": "G5 收緊到 12 mm：46/50 且誤拒，不採用",
    "policy.vla_n17_150k.v1": "GR00T N1.7 150k（FluxVLA :3333），關節空間動作",
    "stop.vla_gt.v0": "VLA 交棒讀真值（僅供對照）",
    "stop.vla_proprio.v1": "VLA 停止規則：拇指受阻×3 後手升 20 mm；放下＝重握×3 後張開×3",
    "pipeline.pour_water.v0": "M1-5 完整流程（含真值，不可部署）",
    "pipeline.pour_water.v1": "M3 可部署流程",
    "pipeline.pour_water.v2": "M4 流程（上方接近＋退回直線）",
    "pipeline.pour_water.v3": "M5 流程（LLM 提案：上方 1 cm）",
    "graph.pour_water.v0": "M1-5 寫成執行圖（2 條真值邊）",
    "graph.pour_water.v1": "可部署執行圖：直線接近",
    "graph.pour_water.v2": "M4：clear_m 0.03＋missed → 直線退回",
    "graph.pour_water.v3": "M5：clear_m 0.01、無退回邊；部署中",
    "motion.approach_clear.v1": "M4 接近路徑：回 idle → 上方 3 cm → 垂直下降；沒到位退回直線",
    "motion.approach_clear.v2": "M5（LLM）接近路徑：上方 1 cm、不需退回",
    "recover.mug_near_mat.v1": "杯在墊旁：重抓、重放（量測式）",
    "recover.mug_on_table.v1": "杯在桌上：第一版，新 seed 不足 90%",
    "recover.mug_near_mat.v2": "杯在墊旁：第二版，未過准入",
    "recover.mug_on_table.v2": "杯在桌上：候選，尚無證據",
    "recover.bottle_knocked.v1": "瓶子倒：安全放棄（abort）",
    "recover.mug_tipped.v1": "杯子倒：安全放棄（abort）",
    "recover.mug_on_table.v3": "杯在桌上：新 seed 25/30，不採用",
    "recover.mug_on_table.v4": "杯在桌上：與 near_mat.v1 同程式＋部署檢查器；新 seed 47–48/50",
    "recover.mug_on_table.v5": "同姿態重抓：無增益，已移除",
    "recover.mug_on_table.v6": "旋轉重抓：從未觸發，已移除",
}
KIND_ZH = {"perception": "感知", "motion": "動作技能", "grasp": "抓取", "place": "放置", "verifier": "檢查器",
           "policy": "VLA 策略", "stop": "VLA 停止規則", "recovery": "復原技能", "graph": "執行圖", "pipeline": "流程組合"}
KIND_ORDER = ["perception", "motion", "grasp", "place", "policy", "stop", "verifier", "recovery", "graph", "pipeline"]
STATUS_ZH = {"admitted": "已准入", "rejected": "退回", "retired": "退役", "candidate": "候選"}
OP_KIND = {"skill_approach": "skill", "set_grasp": "skill", "open_hand": "skill", "run_skills": "skill",
           "vla_segment": "vla", "pour_gate": "gate", "recover": "fail", "end": "end"}


def esc(s):
    return html.escape(str(s), quote=True)


def best_evidence(node):
    ev = [e for e in node.get("evidence", []) if e.get("n")]
    if not ev:
        return "—"
    parts = []
    for e in ev[-2:]:
        seeds = e.get("seeds", "")
        if isinstance(seeds, list) and seeds and all(isinstance(x, int) for x in seeds):
            seeds = f"{min(seeds)}–{max(seeds)}"
        e = {**e, "seeds": seeds}
        parts.append(f'<b>{esc(e.get("pass"))}/{esc(e.get("n"))}</b> <span class="muted">{esc(e.get("seeds", ""))} · {esc(e.get("run", ""))}</span>')
    return "<br>".join(parts)


def registry_table(reg, deployed_bom):
    nodes = reg["nodes"]
    rows = []
    for kind in KIND_ORDER:
        group = [n for n in nodes if n.get("kind") == kind]
        if not group:
            continue
        rows.append(f'<tr class="grp"><th colspan="4">{esc(KIND_ZH.get(kind, kind))}'
                    f'<span class="muted">　{len(group)} 個</span></th></tr>')
        for n in group:
            st = n.get("status", "")
            dep = ' <span class="pill dep">部署 BOM</span>' if n["id"] in deployed_bom else ""
            rows.append(
                f'<tr><td><code>{esc(n["id"])}</code>{dep}</td>'
                f'<td><span class="pill st-{esc(st)}">{esc(STATUS_ZH.get(st, st))}</span></td>'
                f'<td>{esc(DESC.get(n["id"], ""))}</td><td class="num">{best_evidence(n)}</td></tr>')
    return "\n".join(rows)


def graph_table(graph):
    out_edges = {}
    for e in graph["edges"]:
        out_edges.setdefault(e["src"], []).append(e)
    rows = []
    for n in graph["nodes"]:
        k = OP_KIND.get(n["op"], "skill")
        outs = " ".join(
            f'<span class="pill k-{k}">{esc(e["on"])} → {esc(e["dst"])}</span>' for e in out_edges.get(n["id"], []))
        comps = " ".join(f"<code>{esc(c)}</code>" for c in n["component"]) or '<span class="muted">—</span>'
        args = ", ".join(f"{k2}={v}" for k2, v in n["args"].items()) or "—"
        rows.append(f'<tr><td><code>{esc(n["id"])}</code></td><td><code>{esc(n["op"])}</code></td>'
                    f'<td class="small chips">{comps}</td><td class="small"><code>{esc(args)}</code></td><td>{outs or "—"}</td></tr>')
    return "\n".join(rows)


def main():
    reg = json.loads((REG / "registry.json").read_text())
    deployed = json.loads((REG / "DEPLOYED.json").read_text())["pour_water"]
    graph = json.loads((REG / "graph_pour_water_v3.json").read_text())
    bom = {c for n in graph["nodes"] for c in n["component"]} | {e["verifier"] for e in graph["edges"] if e["verifier"]}
    bom |= {"graph.pour_water.v3", "pipeline.pour_water.v3"}
    counts = {}
    for n in reg["nodes"]:
        counts[n["status"]] = counts.get(n["status"], 0) + 1
    tpl = (HERE / "template.html").read_text()
    page = (tpl.replace("{{REGISTRY_ROWS}}", registry_table(reg, bom))
               .replace("{{GRAPH_ROWS}}", graph_table(graph))
               .replace("{{N_NODES}}", str(len(reg["nodes"])))
               .replace("{{N_EDGES}}", str(len(reg["edges"])))
               .replace("{{N_ADMITTED}}", str(counts.get("admitted", 0)))
               .replace("{{N_REJECTED}}", str(counts.get("rejected", 0)))
               .replace("{{N_RETIRED}}", str(counts.get("retired", 0)))
               .replace("{{N_CANDIDATE}}", str(counts.get("candidate", 0)))
               .replace("{{GRAPH_MD5}}", deployed["graph_md5"]))
    missing = [k for k in (n["id"] for n in reg["nodes"]) if k not in DESC]
    assert not missing, f"no description for {missing}"
    assert "{{" not in page, "unfilled placeholder"
    (HERE / "index.html").write_text(page)
    print("wrote", HERE / "index.html", len(page), "bytes")


if __name__ == "__main__":
    main()
