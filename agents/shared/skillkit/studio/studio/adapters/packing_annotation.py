"""Signal-event measurements for collected simulated demonstrations."""
import json
import math
import re

import numpy as np
import yaml

from ..yamledit import safe_load
from ..adapter import InvalidDocument, NotSupported
from ..model import AnnotationSource


def first(mask, start=0):
    hits = np.flatnonzero(mask[start:])
    return int(hits[0]) + start if hits.size else None


def measure(z, episode, table=.596, tray_height=.020, opening=60.5):
    required={"joint_pos":(2,26),"pouch_pose":(2,7),"plate_pose":(2,7),"right_eef_pos":(2,3),
              "hand_body_pos":(3,3),"hand_body_quat":(3,4)}
    for name,(ndim,width) in required.items():
        value=z[name]
        if value.ndim!=ndim or value.shape[-1]!=width or not np.isfinite(value).all():
            raise ValueError(f"{name}: invalid shape or non-finite samples")
    q = z["joint_pos"]
    if not len(q) or any(len(z[k])!=len(q) for k in required):
        raise ValueError("joint_pos: inconsistent frame count")
    n = len(q)
    height = z["pouch_pose"][:, 2]
    close = q[:, 20]
    k = list(z["hand_body_names"]).index("R_index_distal")
    quat = z["hand_body_quat"][:, k]
    u, w = quat[:, :3], quat[:, 3:]
    v = np.tile([0, 0, .038], (n, 1))
    tip = (z["hand_body_pos"][:, k] + v + 2*np.cross(u, np.cross(u, v) + w*v))[:, 2]
    off = np.abs(z["pouch_pose"][:, :2] - z["plate_pose"][:, :2]).max(1) * 1000
    speed = np.r_[0, np.abs(np.diff(q[:, 7:14], axis=0)).max(1)*30]
    if not all(len(a) == n and np.isfinite(a).all() for a in (height, close, tip, off, speed)):
        raise ValueError("invalid signal lengths or non-finite samples")
    events = {e["node"]: e for e in episode["graph_run"]["events"]}
    closed = first(close > .85)
    prior = np.flatnonzero(close[:closed] < .54) if closed is not None else []
    onset = int(prior[-1])+1 if len(prior) else None
    lifted = first(height-height[0] > .02)
    over = first(off < opening, lifted+1) if lifted is not None else None
    falling = first(close < .85, over) if over is not None else None
    opened = first(close < .56, over) if over is not None else None
    home = events.get("home", {}).get("step")
    if type(home) is not int or not 0 <= home < n:
        home = None
    vals = [
        (tip[onset]-table)*1000 if onset is not None else None,
        events.get("hold_check", {}).get("_diag", {}).get("rise_mm"),
        (height[over]-z["plate_pose"][over, 2]-tray_height)*1000 if over is not None else None,
        off[opened] if opened is not None else None,
        speed[home:home+10].max() if home is not None else None,
    ]
    vals = [round(float(x), 2) if x is not None and math.isfinite(x) else None for x in vals]
    near = top = lower = away = None
    if onset is not None:
        xy = z["right_eef_pos"][:, :2]
        near = first(np.linalg.norm(xy-xy[onset], axis=1)<.01)
    if lifted is not None and over is not None and lifted < over:
        top = first(height > height[lifted:over].max()-.005, lifted)
    if over is not None and falling is not None and over < falling:
        hits = np.flatnonzero(height[over:falling] > height[over:falling].max()-.01)
        if hits.size:
            lower = int(hits[-1])+over+1
    if opened is not None:
        h = z["right_eef_pos"][:, 2]
        away = first(h > h[opened:].max()-.01, opened)
    return vals, [0, near, onset, closed, lifted, top, lower, falling, opened, away, home], [
        onset, first(height-height[0]>.005), over, opened], [close, speed, (height-height[0])*1000]


def step_label(action, target):
    """Short bilingual name of a step, or None for an action without one."""
    if action == "lower toward" and target == "tray":
        return bilingual("Lower toward tray", "下降到托盤")
    return bilingual(*STEP_LABELS[action]) if action in STEP_LABELS else None


def bilingual(en, zh):
    return dict(en=en, zh=zh)


CAMERAS = {"head": bilingual("Head camera","頭部相機"), "wrist_R": bilingual("Right wrist","右腕"), "wrist_L": bilingual("Left wrist","左腕")}
STEP_LABELS = {
    "move above": ("Move above pouch","移到袋子上方"), "lower toward": ("Lower to the edge","下降到袋緣"),
    "close on": ("Close on edge","閉合夾住袋緣"), "lift": ("Lift pouch","提起袋子"),
    "carry over": ("Carry over tray","搬到托盤上方"), "raise": ("Raise pouch","抬高袋子"),
    "open and release": ("Open and release","張開並放下"), "move out of camera view of": ("Clear camera view","離開相機視野"),
    "return to rest": ("Return to rest","回到休息位置"),
    "open": ("Open fingers","張開手指"), "retreat": ("Retreat","退回"), "return": ("Return home","回到起點"),
}


METRICS = [
    ("tip", "reach", "Index tip above table", "食指尖距桌面", "mm", "le", 14, "Fingers start closing", "手指開始閉合", ["tip", "height", "指尖"]),
    ("rise", "pinch", "Lift height gained", "提起高度", "mm", "ge", 20, "Hold check", "持握檢查", ["lift", "rise", "提起"]),
    ("clear", "carry", "Clearance above tray rim", "高出托盤壁", "mm", "ge", 40, "Crosses tray opening", "越過托盤開口", ["clear", "rim", "越過", "高過"]),
    ("off", "release", "Centre offset from tray", "距托盤中心", "mm", "le", 60.5, "Fingers open", "手指張開", ["offset", "centre", "center", "中心", "開口"]),
    ("speed", "retreat", "Fastest arm joint speed", "最快手臂關節速度", "rad/s", "le", .2, "Home event, next ten frames", "回位事件後十格", ["speed", "rest", "速度", "回位"]),
]


def source(adapter, task, episode_id=None):
    from .packing_analysis import PackingAnalysis
    analysis = PackingAnalysis(adapter, task)
    root = analysis.path("setup_episodes", adapter.episode_runs if task == adapter.episode_task else None)
    prefix = analysis.options.get("episode_prefix", "0_" if task == adapter.episode_task else None)
    if not root or not prefix:
        raise NotSupported("annotation")
    if not isinstance(prefix,str) or not prefix.replace("_","").replace("-","").isalnum():
        raise InvalidDocument("studio config","episode_prefix","Expected filename prefix")
    try:
        paths = sorted(root.glob(prefix+"*.json"), key=lambda p: int(p.stem[len(prefix):]))
    except ValueError as exc:
        raise InvalidDocument(str(root),"episode filename",str(exc)) from exc
    if not paths:
        raise NotSupported("no demo episodes")
    from .packing_setup import isaaclab_file, read_scene, PHASE_NAMES
    scene_default=isaaclab_file(adapter,"scene") if "isaaclab" in adapter.ws.paths else None
    scene_file=analysis.path("scene",scene_default)
    try:
        scene=read_scene(scene_file) if scene_file and scene_file.is_file() else {}
    except (OSError,SyntaxError,ValueError) as exc:
        raise InvalidDocument(str(scene_file),"scene",str(exc)) from exc
    table=round(scene.get("TABLE_TOP_Z",.596),3)
    tray_height=scene.get("PLATE_HEIGHT",.020)
    opening=scene.get("PLATE_INNER_HALF",.0605)*1000
    if not hasattr(adapter, "_annotation_cache"):
        adapter._annotation_cache = {}
    rows = []
    viewers = {}
    datasets = {}
    json_cache = getattr(adapter,"_annotation_json_cache",{})
    adapter._annotation_json_cache = json_cache
    missing = [str(scene_file)] if scene_file and not scene_file.is_file() else []
    for p in paths:
        npz = p.with_suffix(".npz")
        try:
            stat=p.stat()
            key=(stat.st_size,stat.st_mtime_ns)
            cached_json=json_cache.get(p)
            if cached_json is None or cached_json[0]!=key:
                json_cache[p]=(key,json.loads(p.read_text()))
            ep=json_cache[p][1]
            if type(ep.get("success")) is not bool:
                raise ValueError("success must be boolean")
            if not ep["success"]:
                continue
            index=ep["dataset"]["episode_index"]
            if type(index) is not int or index<0:
                raise ValueError("dataset.episode_index must be a non-negative integer")
            eid = p.stem
            datasets[eid]=ep["dataset"].get("dataset",adapter.dataset.name)
            viewers[eid]=str(index) if datasets[eid]==adapter.dataset.name else None
            if not npz.is_file():
                missing.append(str(npz))
                rows.append((eid, p, [None]*5, None))
                continue
            signature = (table,tray_height,opening,tuple((x.name, x.stat().st_size, x.stat().st_mtime_ns) for x in (p,npz)))
            cached = adapter._annotation_cache.get(p)
            if cached is None or cached[0] != signature:
                with np.load(npz, allow_pickle=False) as z:
                    result = measure(z, ep, table, tray_height, opening)
                adapter._annotation_cache[p] = (signature, result)
            result = adapter._annotation_cache[p][1]
            rows.append((eid, p, result[0], result))
        except (ValueError, TypeError, IndexError, KeyError, OSError) as exc:
            raise InvalidDocument(str(p), "annotation signals", str(exc)) from exc
    if not rows:
        raise NotSupported("no successful demos")
    selected = next((r for r in rows if r[0] == episode_id), None) if episode_id is not None else rows[0]
    if selected is None or selected[3] is None:
        raise InvalidDocument(str(root), "episode", "Unknown or unavailable demo")
    eid, p, _, (_, cuts, anchors, signals) = selected
    n = len(signals[0])
    observed=list(cuts)
    # Missing events remain missing measurements. Provisional editable
    # boundaries are interpolated only for the selected demonstration.
    if n<len(cuts):
        raise InvalidDocument(str(p),"frames","Too few frames for the drafted steps")
    cuts=list(cuts)
    cuts[-1]=cuts[-1] if cuts[-1] is not None else n-1
    for j in range(1,len(cuts)):
        if cuts[j] is None:
            right=next(k for k in range(j+1,len(cuts)) if cuts[k] is not None)
            cuts[j]=round(cuts[j-1]+(cuts[right]-cuts[j-1])/(right-j+1))
        cuts[j]=max(cuts[j-1]+1,min(n-(len(cuts)-j),cuts[j]))
    events=["Episode start","Hand approaches closing location","Finger closure starts","Finger closure exceeds 0.85 rad",
            "Object lifts more than 20 mm","Object is within 5 mm of peak height","Lowering starts",
            "Finger angle falls below 0.85 rad","Finger angle falls below 0.56 rad","Hand retreats upward","Home graph event"]
    event_zh=["示範開始","手接近閉合位置","手指開始閉合","手指閉合超過 0.85 rad",
              "物件提起超過 20 mm","物件距最高點 5 mm 內","開始下降",
              "手指角度低於 0.85 rad","手指角度低於 0.56 rad","手向上退回","回位事件"]
    card_path = adapter._tasks()[task]/"task_card.yaml"
    try:
        card = safe_load(card_path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        raise InvalidDocument(str(card_path), "$", str(exc)) from exc

    def require(value, field, kind):
        if not isinstance(value, kind):
            raise InvalidDocument(str(card_path), field, f"Expected {kind.__name__}")
        return value

    require(card, "$", dict)
    card_phases = require(card.get("phases"), "phases", list)
    if not card_phases:
        raise InvalidDocument(str(card_path), "phases", "Expected phases")
    for i, phase in enumerate(card_phases):
        field = f"phases[{i}]"
        require(phase, field, dict)
        for key in ("id", "intent"):
            require(phase.get(key), field+"."+key, str)
        for key in ("end", "timeout_s"):
            require(phase.get(key, {}), field+"."+key, dict)
        if "ev" in phase.get("end", {}):
            require(phase["end"]["ev"], field+".end.ev", str)
        timeout=phase.get("timeout_s",{}).get("v")
        if timeout is not None and (type(timeout) not in (int,float) or not math.isfinite(timeout) or timeout<=0):
            raise InvalidDocument(str(card_path),field+".timeout_s.v","Expected positive finite number or null")
        for j, step in enumerate(require(phase.get("steps"), field+".steps", list)):
            prefix = f"{field}.steps[{j}]"
            require(step, prefix, dict)
            for key in ("id", "action", "effector", "object"):
                require(step.get(key), prefix+"."+key, str)
            require(step.get("end", {}), prefix+".end", dict)
            if "ev" in step.get("end", {}):
                require(step["end"]["ev"], prefix+".end.ev",str)
        if not phase["steps"]:
            raise InvalidDocument(str(card_path), field+".steps", "Expected steps")
    task_data = require(card.get("task"), "task", dict)
    for i, obj in enumerate(require(task_data.get("objects"), "task.objects", list)):
        require(obj, f"task.objects[{i}]", dict)
        require(obj.get("id"), f"task.objects[{i}].id", str)
    phases = []
    groups = [(0,2),(2,4),(4,7),(7,8),(8,10)]
    card_phases=card["phases"]
    canonical=[m[1] for m in METRICS]
    same_order=[phase["id"] for phase in card_phases]==canonical
    previous=0
    for i,phase in enumerate(card_phases):
        metric_index=next((j for j,id in enumerate(canonical) if phase["id"]==id or phase["id"].startswith(id+"-")),min(i,len(METRICS)-1))
        a,b=groups[metric_index]
        if same_order:
            phase_end=cuts[b]
        else:
            # A confirmed card may contain operator splits/merges. Retain the
            # card's topology and use its recorded boundary as a provisional
            # frame for the newly selected demonstration.
            mark=re.search(r"frame (\d+)",phase.get("end",{}).get("ev",""))
            phase_end=int(mark.group(1)) if mark else round(cuts[-1]*(i+1)/len(card_phases))
        remaining=sum(len(q["steps"]) for q in card_phases[i+1:])
        phase_end=max(previous+len(phase["steps"]),min(n-remaining,phase_end))
        steps=[]
        start=previous
        for j,step in enumerate(phase["steps"]):
            event_index=min(a+j+1,b)
            if same_order and len(phase["steps"])==b-a:
                end=cuts[event_index]
                event=events[event_index] if observed[event_index] is not None else "No signal event detected; provisional boundary"
            else:
                mark=re.search(r"frame (\d+)",step.get("end",{}).get("ev",""))
                end=int(mark.group(1)) if mark else round(start+(phase_end-start)*(j+1)/len(phase["steps"]))
                event="Provisional boundary from task card"
            end=max(previous+1,min(phase_end-(len(phase["steps"])-j-1),end))
            if j==len(phase["steps"])-1:
                end=phase_end
            event_display=bilingual(event,event_zh[event_index] if event==events[event_index] else
                                    "未偵測到事件，暫定邊界" if event.startswith("No signal") else "依卡片暫定邊界")
            short=step_label(step["action"],step["object"])
            steps.append(dict(display_event=event_display,**({"display_label":short} if short else {}),id=step["id"].split(".")[-1],label=step["action"],text=step["action"],
                              effector=step["effector"],action=step["action"],object=step["object"],
                              end=end,event=event))
            previous=end
        metric=METRICS[metric_index]
        phases.append(dict(id=phase["id"],label=phase.get("label",phase["id"].title()),**({"display_label":PHASE_NAMES[phase["id"]]} if phase["id"] in PHASE_NAMES else {}),text=phase["intent"],steps=steps,
                           end=phase_end,event=steps[-1]["event"],condition=dict(metric=metric[0],op=metric[5],limit=metric[6]),
                           confirmed=False,author="signals",source_phase=phase["id"],timeout_s=phase.get("timeout_s",{}).get("v")))
    metrics = [dict(id=k,phase=phase,label=bilingual(en,zh),unit=u,op=op,limit=limit,source=str(p if k=="rise" else p.with_suffix(".npz")),
                    event=bilingual(ev,zhev),keywords=keywords,values=[r[2][i] for r in rows],
                    episode_ids=[r[0] for r in rows]) for i,(k,phase,en,zh,u,op,limit,ev,zhev,keywords) in enumerate(METRICS)]
    durations = {phase: [
        (r[3][1][b]-r[3][1][a])/30
        if r[3] is not None and r[3][1][a] is not None and r[3][1][b] is not None
        and r[3][1][b]>r[3][1][a] else None
        for r in rows] for phase,(a,b) in zip(canonical,groups)}
    media = []
    if viewers[eid] is None:
        missing.append("Dataset: "+datasets[eid])
    if adapter.dataset.is_dir() and viewers[eid] is not None:
        info, _ = adapter._episode_metadata()
        for key, feature in info["features"].items():
            if feature.get("dtype") == "video":
                index=int(viewers[eid])
                declared=adapter.dataset/info["video_path"].format(episode_index=index,episode_chunk=index//info["chunks_size"],video_key=key)
                try:
                    file=adapter.media_path(task,viewers[eid],key)
                except KeyError:
                    missing.append(str(declared))
                    continue
                if not file.is_file():
                    missing.append(str(declared))
                display=key.split(".")[-1]
                media.append(dict(id=key,label=CAMERAS.get(display,display),file=str(declared.relative_to(adapter.ws.root) if declared.is_relative_to(adapter.ws.root) else declared)))
    return AnnotationSource(demo=dict(id=eid, viewer_id=viewers[eid], label=p.stem, files=[str(p),str(p.with_suffix(".npz"))], episodes=[dict(id=r[0],label=r[1].stem,viewer_id=viewers[r[0]]) for r in rows],
                          fps=30,frames=n,media=media,used_for=f"Simulated episode {eid}: confirmed boundaries and conditions"),
                durations=durations,
                signals=[dict(id=k,label=bilingual(en,zh),unit=u,values=v.tolist()) for k,en,zh,u,v in
                         zip(("close","speed","height"),("Index closure","Arm speed","Pouch height"),("食指閉合","手臂速度","袋子高度"),("rad","rad/s","mm"),signals)],
                phases=phases, anchors=[dict(frame=f,name=en,display_name=bilingual(en,zh)) for f,en,zh in zip(anchors,["Close onset","Leaves table","Crosses opening","Released"],["開始閉合","離開桌面","越過托盤開口","已放開"]) if f is not None],
                metrics=metrics,claims=[dict(keywords=["without touching","without contact","no contact","不碰","無接觸","不接觸"],reason=bilingual("No contact record","無接觸紀錄")),
                                       dict(keywords=["grip force","握力"],reason=bilingual("No force record","無力紀錄")),
                                       dict(keywords=["camera can see","camera view","相機看"],reason=bilingual("No visibility metric","無可見度量測")),
                                       dict(keywords=["flat","平放"],reason=bilingual("No surface contact or shape metric","無表面接觸或形狀量測"))],
                objects=[dict(id=x,label=bilingual(x,{"m2_pouch":"袋子","m2_pouch edge":"袋緣","tray":"托盤","none":"無"}.get(x,x))) for x in sorted({s["object"] for ph in phases for s in ph["steps"]}|{x["id"] for x in card["task"]["objects"]})],
                effectors=[dict(id=x,label=bilingual(x,{"R arm":"右手臂","R arm + hand":"右手臂加手","R thumb + index":"右拇指與食指"}.get(x,x))) for x in sorted({s["effector"] for ph in phases for s in ph["steps"]})],
                sources=[str(x) for _,p,_,_ in rows for x in (p,p.with_suffix(".npz"))]+([str(scene_file)] if scene_file and scene_file.is_file() else []),missing=missing).to_dict()
