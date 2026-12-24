"""Offline rehearsal, diagnosis and admission evidence."""
import re
import math
from collections import defaultdict
from pathlib import Path
import yaml
from ..yamledit import safe_load
from .packing_analysis import block, label
from ..adapter import InvalidDocument, NotSupported

NOT_RUN = label("Not run", "未執行")
NOT_WRITTEN = label("Not written yet", "尚未撰寫")


DISPLAY = {
    "pick_tolerance": label("Pick tolerance sweep", "抓取容差掃描"),
    "pouch_rounds": label("Rehearsal round 1", "演練第 1 回合"),
    "round2": label("Rehearsal round 2", "演練第 2 回合"),
    "no_lift": label("No lift", "未抬起"),
    "drop": label("Dropped", "掉落"),
    "off_tray": label("Outside tray", "托盤外"),
    "other": label("Other failures", "其他失敗"),
    "ok": label("Success", "成功"),
    "dclose": label("Pinch closure", "捏合程度"),
    "droll": label("Hand roll", "手部滾轉"),
    "dyaw": label("Hand yaw", "手部偏航"),
    "dx": label("Forward X", "前後 X"),
    "dy": label("Sideways Y", "左右 Y"),
    "dz": label("Height Z", "高度 Z"),
    "dpitch": label("Hand pitch", "手部俯仰"),
    "plan": label("Planning decision", "規劃判斷"),
    "hold_check": label("Hold decision", "持握判斷"),
    "tray_gate": label("Tray decision", "托盤判斷"),
    "repick": label("Repick", "重撿"),
    "regrasp": label("Regrasp", "重抓"),
    "pick": label("Pick", "抓取"),
    "carry": label("Carry", "搬運"),
    "place": label("Place", "放置"),
    "relook": label("Relook", "重新觀察"),
    "lost": label("Lost", "找不到"),
    "missed": label("Missed", "未抓到"),
    "dropped": label("Dropped", "掉落"),
}

def display_name(key):
    if key in DISPLAY:
        return DISPLAY[key]
    if ":" in key:
        node, outcome = key.split(":", 1)
        a, b = display_name(node), display_name(outcome)
        return label(f"{a['en']} · {b['en']}", f"{a['zh']} · {b['zh']}")
    return label(key.replace("_", " "), key.replace("_", " "))


def missing(id, title):
    return block(id, "text", title, [], status="not_run", text="")


def notes(a):
    path = Path(__file__).with_name("packing_notes.yaml")
    filename = "agents/shared/skillkit/studio/studio/adapters/" + path.name
    try:
        data = safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        raise InvalidDocument(filename, "$", str(exc)) from exc
    for key in ("directions", "signatures"):
        if not isinstance(data, dict) or not isinstance(data.get(key), list):
            raise InvalidDocument(filename, key, "Expected list")
        for i, entry in enumerate(data[key]):
            fields = ("src", "title", "text", "status") if key == "directions" else ("src", "title", "seeds", "round", "task")
            for field in fields:
                if not isinstance(entry, dict) or not entry.get(field):
                    raise InvalidDocument(filename, f"{key}[{i}].{field}", "Required field")
                value = entry[field]
                if field in ("src", "round", "status"):
                    valid = isinstance(value, str)
                elif field in ("seeds", "task"):
                    valid = isinstance(value, list) and all(type(v) is int for v in value)
                else:
                    valid = isinstance(value, dict) and all(isinstance(value.get(lang), str) for lang in ("en", "zh"))
                if not valid:
                    raise InvalidDocument(filename, f"{key}[{i}].{field}", "Invalid field")
            if key == "signatures" and len(entry["seeds"]) != len(entry["task"]):
                raise InvalidDocument(filename, f"{key}[{i}].task", "Expected task for each seed")
    plan = a.agent / "docs/milestones/packing/PLAN.md"
    return data, plan


def rounds(a):
    if not a.round:
        return []
    configured=a.options.get("rounds")
    paths=[a.resolve_path("rounds", p) for p in configured] if configured is not None else [a.round, *sorted(a.round.parent.glob("round*/analysis.json"))]
    return [p for p in dict.fromkeys(paths) if p.is_file()]


def admission_folder(a, evidence):
    configured = a.options.get("admission_runs", {})
    if evidence.get("run") in configured:
        return a.resolve_path("admission_runs", configured[evidence["run"]])
    report = evidence.get("report")
    if not isinstance(report, str):
        return None
    folder = (a.root / report).parent
    return folder if folder.is_relative_to(a.root) and ".." not in folder.relative_to(a.root).parts else None


def late_folders(a):
    """Folders whose recorded frames S6 and S7 may show."""
    folders = [p.parent for p in rounds(a)]
    if a.a.registry.is_file():
        folders += [admission_folder(a, e) for n in a.read(a.a.registry)["nodes"] for e in n.get("evidence", []) if e.get("split") == "admission"]
    return tuple(dict.fromkeys(f for f in folders if f and f != a.root))


def read_episodes(a, file, default_task=None):
    data=a.read(file)
    episodes=data.get("episodes")
    def invalid(field):
        raise InvalidDocument(a.source(file)[0]["file"],field,"Invalid episode field")
    if not isinstance(episodes,list):
        invalid("episodes")
    for index, ep in enumerate(episodes):
        if not isinstance(ep,dict):
            invalid(f"episodes[{index}]")
        if "task" not in ep and default_task is not None:
            ep["task"]=default_task
        for key,kind in (("task",int),("seed",int),("kind",str),("success",bool),("steps",int),("path",list),("wrong_decisions",list)):
            if type(ep.get(key)) is not kind:
                invalid(f"episodes[{index}].{key}")
        if any(not isinstance(p,str) or not re.fullmatch(r"[\w.-]+:[\w.-]+",p) for p in ep["path"]):
            invalid(f"episodes[{index}].path")
        if any(not isinstance(w,str) or not w.split() for w in ep["wrong_decisions"]):
            invalid(f"episodes[{index}].wrong_decisions")
    return episodes


def selector(a, paths, item):
    items = [dict(id=str(i), label=display_name(p.parent.name), raw_id=p.parent.name, group="", status="", note="") for i, p in enumerate(paths)]
    selected = a.select(items, item) if items else None
    return items, selected


def rehearse(a, item):
    title = label("Exploration and recovery", "探索與復原")
    sweep = a.path("sweep", a.agent / "var/runs/packing/m2_sim_prior/pick_tolerance/analysis.json" if a.round else None)
    paths = ([sweep] if sweep and sweep.is_file() else []) + rounds(a)
    items, selected = selector(a, paths, item)
    blocks = []
    if sweep and sweep.is_file() and paths[int(selected)] == sweep:
        d = a.read(sweep)
        source = a.source(sweep)
        finite = {k:v for k,v in d["axes"].items() if all(isinstance(v[f], (int,float)) and math.isfinite(v[f]) for f in ("rank_biserial","p"))}
        unavailable = [dict(label=display_name(k),raw_id=k,value=label("No data","無資料")) for k in d["axes"] if k not in finite]
        if unavailable:
            blocks.append(block("missing_axes","kv",label("Unavailable axes","無資料的軸"),source,rows=unavailable))
        blocks += [block("sweep", "kv", label("Sweep results", "掃描結果"), source,
                         rows=[dict(label=label("Success","成功"),value=f"{d['success']}/{d['n']}"), *[dict(label=display_name(k),raw_id=k,value=len(v)) for k,v in d["classes"].items()]], tiles=True),
                   block("axes", "axes", label("Tolerance axes", "容差軸"), source,
                         rows=[dict(label=display_name(k), raw_id=k, effect=v["rank_biserial"], p=v["p"], terciles=v["success_by_tercile"],
                                    significant=v["p"] < .05) for k,v in sorted(finite.items(), key=lambda kv: -abs(kv[1]["rank_biserial"]))])]
    elif not sweep or not sweep.is_file():
        blocks.append(missing("sweep", label("Tolerance sweep", "容差掃描")))
    round_file = paths[int(selected)] if selected is not None and paths[int(selected)] != sweep else None
    if round_file and round_file.is_file():
        episodes = read_episodes(a,round_file)
        tasks = sorted({e["task"] for e in episodes})
        kinds = sorted({e["kind"] for e in episodes})
        graph = a.read(a.graph) if a.graph and a.graph.is_file() else {"nodes": []}
        recovery = {n["id"] for n in graph["nodes"] if n["op"] == "recover"}
        matrix = []
        for kind in kinds:
            cells = []
            recovered = set()
            for task in tasks:
                group = [e for e in episodes if e["kind"] == kind and e["task"] == task]
                n, k = len(group), sum(e["success"] for e in group)
                cells.append(dict(k=k,n=n,state="not_run" if not n else "ok" if k == n else "bad" if not k else "mid"))
                recovered.update(p.split(":")[0] for e in group if e["success"] for p in e["path"] if p.split(":")[0] in recovery)
            kind_label={"nominal":label("Nominal","正常"),"F1 pick miss":label("Pick miss","抓取失誤"),"F2 drop over the table":label("Drop over table","桌面掉落"),"F3 drop over the tray":label("Drop over tray","托盤上掉落"),"F4 place miss":label("Place miss","放置失誤")}.get(kind,kind)
            matrix.append(dict(label=kind_label,cells=cells,note=", ".join(sorted(recovered))))
        blocks.append(block("recovery","matrix",label("Recovery matrix","復原矩陣"),a.source(round_file),columns=[{0:label("Q-Latch","Q-Latch"),1:label("SATA cable","SATA 線"),2:label("Tie bag","束帶袋")}.get(t,str(t)) for t in tasks],rows=matrix))
        for f in sorted(round_file.parent.glob("faults*.json")):
            faults=a.read(f)
            grouped = defaultdict(list)
            for seed, details in faults.items():
                grouped[str(details.get("source", NOT_WRITTEN["en"]))].append(seed)
            entries=[dict(label=", ".join(seeds),value=description) for description,seeds in grouped.items()]
            blocks.append(block(f.stem,"kv",label("Injected faults","注入故障"),a.source(f),audience="auditor",collapsed=True,rows=entries))
    elif not rounds(a):
        blocks.append(missing("recovery",label("Recovery matrix","復原矩陣")))
    data, plan = notes(a)
    if a.round and not plan.is_file():
        blocks.insert(0,missing("directions",label("Directions found","找到的方向")))
    elif a.round:
        dirs = [dict(title=d["title"],text=d["text"],status=d["status"],tag="",author="not_recorded",media_ids=[],source=a.source(plan,d["src"])) for d in data["directions"]]
        blocks.insert(0,block("directions","items",label("Directions found","找到的方向"),a.source(plan),items=dirs))
    return a.view("S5",title,items,selected,blocks)


def signature(a, ep):
    if not ep["success"]:
        return ep["path"][-1] if ep["path"] else "unknown"
    node = ep["wrong_decisions"][0].split()[0]
    aliases = {"tray": "tray_gate", **{v:k for k,v in a.recorded_names.items()}}
    return aliases.get(node,node)


def frame(a, file, ep, node, id):
    folder = file.parent / "run/episodes" / f"{ep['task']}_{ep['seed']}_cam"
    recorded=a.recorded_names.get(node,{"repick":"replan_outside","regrasp":"replan_missed"}.get(node,node))
    paths=sorted(folder.glob(f"*_{recorded}.npz")) if re.fullmatch(r"[\w.-]+",recorded) else []
    if paths:
        return a.image(paths[-1],id,label("Recorded node frame","錄製節點畫面"))
    paths=sorted(folder.glob("*.npz"))
    return a.image(paths[-1] if paths else None,id,label("Last recorded frame","最後錄製畫面"))


def caption_frame(evidence, file):
    round_name = display_name(file.parent.name)
    camera = label("Left camera", "左相機")
    caption = label("Recorded node frame", "錄製節點畫面") if evidence["caption"]["en"].startswith("Recorded node frame") else label("Last recorded frame", "最後錄製畫面")
    evidence["caption"] = label(*(f"{round_name[lang]} · {camera[lang]} · {caption[lang]}" for lang in ("en", "zh")))


def diagnose(a, item):
    title = label("Failure diagnosis","失敗診斷")
    files = rounds(a)
    if not files:
        return a.empty("S6",title,item,NOT_RUN)
    data, plan = notes(a)
    # Each group is selectable within its round.
    groups = {}
    all_items = []
    for i, file in enumerate(files):
        episodes = read_episodes(a,file)
        grouped = defaultdict(list)
        for ep in episodes:
            if ep["success"] and not ep["wrong_decisions"]:
                continue
            sig = signature(a, ep)
            note_index=next((j for j,n in enumerate(data["signatures"]) if ep["seed"] in n["seeds"] and file.parent.name == n["round"] and ep["task"] == n["task"][n["seeds"].index(ep["seed"])]),None)
            grouped[(sig,note_index)].append(ep)
        for j,((sig,note_index), eps) in enumerate(grouped.items()):
            gid = f"{i}-{j}"
            note = data["signatures"][note_index] if note_index is not None and plan.is_file() else {}
            groups[gid] = (file, sig, eps, note, episodes)
            all_items.append(dict(id=gid,label=note.get("title",display_name(sig)),raw_id=sig,group=file.parent.name,group_label=display_name(file.parent.name),status="",note=", ".join(str(e["seed"]) for e in eps)+f" · {len(eps)}"))
        if not grouped:
            gid = f"{i}-all"
            groups[gid] = (file,"",[],{},episodes)
            all_items.append(dict(id=gid,label=label("No failures","無失敗"),group=file.parent.name,group_label=display_name(file.parent.name),status="",note=""))
    default=next((gid for gid,g in groups.items() if g[0]==a.round),None)
    selected = a.select(all_items,item,default)
    file,sig,eps,note,episodes = groups[selected]
    source = a.source(file,"episodes")
    blocks = [block("stats","kv",label("Round statistics","回合統計"),source,rows=[dict(label=label(en,zh),value=count) for en,zh,count in [
        ("Succeeded","成功",sum(e["success"] for e in episodes)),("Failed","失敗",sum(not e["success"] for e in episodes)),
        ("Recovered wrong decisions","錯誤判斷後復原",sum(bool(e["wrong_decisions"]) and e["success"] for e in episodes)),
        ("Signatures","失敗類型",sum(g[0]==file and bool(g[2]) for g in groups.values()))]],tiles=True),
        block("groups","signatures",label("Failure groups","失敗群組"),source,groups=[
            dict(id=k,title=g[3].get("title",display_name(g[1])),raw_id=g[1],seeds=[dict(seed=e["seed"],success=e["success"]) for e in g[2]],
                 root=g[3].get("root",NOT_WRITTEN),count=len(g[2]),selected=k==selected) for k,g in groups.items() if g[0]==file and g[2]])]
    next_file = files[files.index(file)+1] if files.index(file)+1<len(files) else None
    next_eps = read_episodes(a,next_file) if next_file else []
    for seed_index, ep in enumerate(eps[:6]):
        node = sig.split(":")[0]
        prefix = f"{selected}:{ep['task']}-{ep['seed']}"
        evidence=frame(a,file,ep,node,prefix+":frame")
        seed_title=label(f"Seed {ep['seed']}",f"種子 {ep['seed']}")
        evidence["seed_title"]=seed_title
        caption_frame(evidence,file)
        evidence["diagnosis_group"]=prefix
        evidence["collapsed_seed"]=seed_index>=2
        blocks.append(evidence)
        trace=block(prefix+":trace","trace",str(ep["seed"]),source,
                            entries=[dict(node=p.split(":")[0],outcome=p.split(":")[1],failed=not ep["success"] and i==len(ep["path"])-1) for i,p in enumerate(ep["path"])],steps=ep["steps"])
        audit=block(prefix+":audit","text",label("Recorded wrong decisions","記錄的錯誤判斷"),source,audience="auditor",text="\n".join(ep["wrong_decisions"]))
        nxt = next((e for e in next_eps if (e["task"],e["seed"])==(ep["task"],ep["seed"])),None)
        if nxt:
            next_frame=frame(a,next_file,nxt,node,prefix+":next_frame")
            caption_frame(next_frame,next_file)
            blocks.append(next_frame)
        blocks.extend([trace,audit])
        blocks.append(block(prefix+":judgment","kv",label("Diagnosis","診斷"),source+(a.source(plan,note["src"]) + (a.source(plan,note["fix_src"]) if note.get("fix_src") else []) if note and plan.is_file() else [])+(a.source(next_file) if nxt else []),rows=[dict(label=label(en,zh),value=v) for en,zh,v in [("Root phase","根因階段",note.get("root",NOT_WRITTEN)),("Judgment","判斷",note.get("judgment",NOT_WRITTEN)),("One change","單一修改",note.get("change",NOT_WRITTEN)),("Next round","下一回合",NOT_RUN if nxt is None else label("Success","成功") if nxt["success"] else label("Failure","失敗"))]],tiles=True))
        for b in blocks:
            if b["id"].startswith(prefix+":"):
                b["diagnosis_group"]=prefix
                b["collapsed_seed"]=seed_index>=2
    if len(eps)>6:
        blocks.append(block("remaining","text",label("Other seeds","其他種子"),source,text=", ".join(str(e["seed"]) for e in eps[6:])))
    return a.view("S6",title,all_items,selected,blocks)


def seed_set(seeds):
    if isinstance(seeds,list):
        return set(seeds)
    result=set()
    for value in str(seeds).split(","):
        m=re.fullmatch(r"\s*(\d+)(?:[-–](\d+))?\s*",value)
        if m:
            result.update(range(int(m[1]),int(m[2] or m[1])+1))
    return result


def gate_rate(gate):
    m=re.search(r">=\s*(\d+)\s*/\s*(\d+)",str(gate))
    return int(m[1])/int(m[2]) if m and int(m[2]) and int(m[1])<=int(m[2]) else None


def admit(a,item):
    title=label("Admission evidence","准入證據")
    if not a.a.registry.is_file():
        return a.empty("S7",title,item,NOT_RUN)
    registry=a.read(a.a.registry)
    slots,_=a.a._nodes(a.task)
    graph=a.read(a.graph) if a.graph and a.graph.is_file() else {"nodes":[]}
    components={c for n in graph["nodes"] for c in n.get("component",[])}
    graph_prefix="graph.collect.packing"
    nodes=[n for n in registry["nodes"] if n["slot"] in slots or n["id"] in components or (a.round and n["id"].startswith(graph_prefix))]
    source=a.source(a.a.registry,"nodes.evidence")
    dev=set()
    for n in nodes:
        for e in n.get("evidence",[]):
            # Reruns repeat admission seeds on purpose, after the admission.
            if e.get("split") not in ("admission","rerun"):
                dev.update(seed_set(e.get("seeds")))
    for file in rounds(a):
        dev.update(ep["seed"] for ep in read_episodes(a,file))
        source+=a.source(file,"episodes.seed")
    intervals=[]
    checks=[]
    run_columns=[]
    run_checks=[]
    objects={0:label("Q-Latch","Q-Latch"),1:label("SATA cable bag","SATA 線袋"),2:label("Cable-tie bag","束帶袋")}
    readable={"packing_m3b_admission":label("Q-Latch admission","Q-Latch 准入"), **{name:label(f"Admission round {i}",f"准入第 {i} 回合") for i,name in enumerate(("packing_pouch_admission","packing_pouch_admission_r2","packing_pouch_admission_r3"),1)},
              "packing_v3_admission":label("Head + wrist camera admission","頭部加腕部相機准入"),
              "packing_v3_admission_r2":label("Head + wrist camera admission, round 2 (stopped)","頭部加腕部相機准入第二輪（中止）"),
              "packing_v3_admission_r3":label("Head + wrist camera admission, round 3","頭部加腕部相機准入第三輪")}
    failures=[]
    seen=set()
    def check(title,state,note):
        checks.append(dict(label=title,state=state,note=note))
    for n in sorted(nodes,key=lambda n: not n["id"].startswith(graph_prefix)):
        for e in n.get("evidence",[]):
            if e.get("split")!="admission":
                continue
            name=e["run"]
            if name in seen:
                continue
            seen.add(name)
            k,N=e["pass"],e["n"]
            if not N:
                continue
            if gate_rate(e.get("gate")) is None:
                check(label("Admission replay" if name == "packing_m3b_admission_replay" else name,
                            "准入重播" if name == "packing_m3b_admission_replay" else name),
                      "passed" if e.get("passed") is True else "failed" if e.get("passed") is False else "open",
                      label(f"registry.json: {k}/{N} · {e.get('gate', '')}",
                            f"registry.json: {k}/{N} · " + ("所有准入判斷與規劃位姿均不變" if e.get("gate") == "every admission decision and plan pose unchanged" else e.get("gate", ""))))
                continue
            folder=admission_folder(a,e)
            analysis_file=folder/"analysis.json" if folder else None
            episodes=[]
            if analysis_file and analysis_file.is_file():
                episodes=read_episodes(a,analysis_file,0 if name=="packing_m3b_admission" else None)
                # One run folder may hold several evidences (one per pouch): keep the seeds this one names.
                named=seed_set(e.get("seeds"))
                episodes=[ep for ep in episodes if not named or ep["seed"] in named]
                source+=a.source(analysis_file,"episodes")
            groups = defaultdict(list)
            for ep in episodes:
                groups[ep["task"]].append(ep)
            gate_match = re.search(r">=\s*\d+\s*/\s*(\d+)\s+per (?:pouch|object)", str(e.get("gate")))
            pooled = not groups and gate_match is not None and N > int(gate_match[1])
            if not groups:
                groups[None]=[]
            for object_task, relevant in groups.items():
                object_label=objects.get(object_task if object_task is not None else {"packing_m3b_admission":0,"packing_pouch_admission_r3":2}.get(name),label("Both objects together","兩種物件合計") if pooled else label("Recorded total","記錄合計"))
                run_label=readable.get(name,label(name,name))
                display=label(run_label["en"]+" · "+object_label["en"],run_label["zh"]+" · "+object_label["zh"])
                seeds=seed_set(e["seeds"])
                wrong=e.get("wrong_decisions")
                wrong_source="registry.json"
                if relevant:
                    k,N=sum(ep["success"] for ep in relevant),len(relevant)
                    seeds={ep["seed"] for ep in relevant}
                    wrong=sum(len(ep["wrong_decisions"]) for ep in relevant)
                    wrong_source=str(analysis_file.relative_to(a.root))
                intervals.append(dict(label=display,run_id=name,seeds=sorted(seeds),k=k,n=N,lower=a.a.kit.wilson_lower(k,N),upper=1-a.a.kit.wilson_lower(N-k,N),gate=None if pooled else gate_rate(e.get("gate")),gate_text=e.get("gate")))
                overlap=seeds & dev
                run_columns.append(display)
                run_checks.append([
                    ("failed" if overlap else "passed" if seeds and dev else "open", f"{wrong_source} + registry.json + rehearsal rounds: {len(overlap)} overlap", label(f"{len(overlap)} overlap",f"{len(overlap)} 重疊")),
                    ("open" if wrong is None else "passed" if wrong==0 else "failed", f"{wrong_source}: {wrong}" if wrong is not None else NOT_WRITTEN, label(f"{wrong} wrong",f"{wrong} 錯誤") if wrong is not None else NOT_WRITTEN)
                ])
            for ep in episodes:
                if not ep["success"]:
                    mid=f"{name}:{ep['task']}-{ep['seed']}:frame"
                    evidence=frame(a,analysis_file,ep,signature(a,ep).split(":")[0],mid)
                    evidence["title"]=label(f"Failed seed {ep['seed']}",f"失敗種子 {ep['seed']}")
                    try:
                        matches=[row for row in a.a.list_episodes(a.task,{"text":str(ep["seed"]),"limit":10000}) if row.seed==ep["seed"]]
                    except (NotSupported, InvalidDocument, FileNotFoundError, ValueError):
                        matches=[]
                    if len(matches)==1:
                        evidence["episode_id"]=matches[0].id
                    failures.append(evidence)
            frozen=folder / "frozen.md5" if folder else None
            if frozen and frozen.is_file() and frozen.is_relative_to(a.root):
                source+=a.source(frozen)
            # The manifest names the files as they were then; nothing here compares them.
            frozen_result=("open",str(frozen.relative_to(a.root)), label("Manifest only, not compared","有清單，未核對")) if frozen and frozen.is_file() else ("not_run",NOT_RUN,NOT_RUN)
            meta=folder/"run/run_meta.json" if folder else None
            metadata = a.read(meta) if meta and meta.is_file() else {}
            if metadata:
                source += a.source(meta)
            def structured_check(field, phrase, confirmed):
                if field in metadata:
                    supported = metadata[field] is True
                    evidence = str(meta.relative_to(a.root))
                else:
                    supported = e.get(field) is True
                    evidence = "registry.json"
                if supported:
                    return ("passed", evidence, confirmed)
                prose = e.get("benchmark", "")
                if phrase.lower() in prose.lower():
                    return ("open", f'registry.json: "{prose}"', label("Prose only", "僅文字說明"))
                return ("open", evidence, NOT_WRITTEN)
            dr = structured_check("domain_rand", "DR on", label("On","開啟"))
            deploy = structured_check("deploy_observations_only", "deploy observations only", label("Confirmed","已確認"))
            for column in run_checks[-len(groups):]:
                column.extend([frozen_result, dr, deploy])
    compare=a.path("compare",a.agent/"var/runs/packing/infra_multiworld/graph/n4/compare.json" if a.round else None)
    if compare and compare.is_file():
        summaries=[v["summary"] for v in a.read(compare)["tasks"].values()]
        discordant=sum(len(v["discordant"]) if isinstance(v["discordant"],list) else v["discordant"] for v in summaries)
        source+=a.source(compare)
        check(label("Paired multi-world check","多世界配對檢查"),"failed" if discordant else "passed",f"compare.json: {discordant}")
    else:
        check(label("Paired multi-world check","多世界配對檢查"),"not_run",NOT_RUN)
    for key,name in (("sensor_noise",label("Sensor-noise replay","感測雜訊重播")),("channel_ablation",label("Channel ablation","通道消融")),("paired_regression",label("Paired regression","配對回歸"))):
        evidence=a.path(key,None)
        if evidence and evidence.is_file():
            result=a.read(evidence)
            source+=a.source(evidence)
            passed=result.get("passed")
            check(name,"passed" if passed is True else "failed" if passed is False else "open",str(evidence.relative_to(a.root)))
        else:
            check(name,"not_run",NOT_RUN)
    blocks=[block("intervals","intervals",label("Admission runs","准入回合"),source,rows=intervals)] if intervals else [missing("intervals",label("Admission runs","准入回合"))]
    if run_columns:
        labels=[label("Fresh seeds","新種子"),label("Every decision right","每個判斷正確"),label("Frozen code","程式凍結"),label("Randomization","隨機化"),label("Deploy observations","部署觀測")]
        matrix=[dict(label=title,cells=[dict(k=0,n=0,state=column[i][0],value=column[i][1],display=column[i][2]) for column in run_checks],note="") for i,title in enumerate(labels)]
        blocks.append(block("run_checks","matrix",label("Checks by run and object","各回合與物件檢查"),source,columns=run_columns,rows=matrix,check_matrix=True))
    blocks.append(block("checks","checklist",label("Admission checks","准入檢查"),source,items=checks))
    blocks.extend(failures or [missing("failed",label("Failed seed recordings","失敗種子影像"))])
    return a.view("S7",title,[],None,blocks)
