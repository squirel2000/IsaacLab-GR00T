"""Setup figures from task inputs and recorded simulation starts."""
import ast
import json
import math
import operator
import re
import zipfile
from pathlib import Path
import numpy as np
import yaml
from ..yamledit import safe_load
from .packing_analysis import PackingAnalysis, block, label, rows, table
from ..adapter import InvalidDocument, NotSupported


ANGLES = ("roll", "pitch", "yaw")
PLAYGROUND = "source/isaaclab_tasks/isaaclab_tasks/manager_based/manipulation/playground_openarm/"
SCENE_FILES = {  # in asus_isaac, before it
    "scene": ("asus_isaac/src/asus_lab/tasks/packing_scene_0/packing_scene_0_env_cfg.py",
              PLAYGROUND + "dexhand_bimanual/task_scenes/packing_scene_0/packing_scene_0_env_cfg.py"),
    "robot": ("asus_isaac/src/asus_lab/robots/openarm_with_hand.py", PLAYGROUND + "assets/openarm_with_hand.py"),
}
ROBOT_CONFIG = "config/openarm_o6/env_cfg.py"
RANGE_FIELDS = {"plate_range": "randomize_plate", "pouch_range": "randomize_pouches"}


def isaaclab_file(adapter, name):
    """A Packing source file in the Isaac Lab checkout: its tasks live in asus_isaac, or in isaaclab_tasks before f02a8534."""
    root = adapter.ws.resolve("isaaclab")
    new, old = SCENE_FILES[name]
    return next((root / p for p in (new, old) if (root / p).is_file()), root / new)


def read_scene(path):
    """Interpret only literals, constants and arithmetic; never execute scene code. The robot's config beside the scene
    (config/<robot>/env_cfg.py) adds how far the objects move, where the scene leaves that open."""
    constants = {}
    for file in (path, path.parent / ROBOT_CONFIG):
        if file == path or file.is_file():
            read_constants(file, constants)
    return constants


def read_constants(path, constants):
    tree = ast.parse(path.read_text(), filename=str(path))
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
    def literal(node):
        if isinstance(node, ast.Name):
            return constants[node.id]
        if isinstance(node, ast.BinOp):
            left, right = literal(node.left), literal(node.right)
            if not all(type(v) in (int, float) for v in (left, right)):
                raise ValueError("Expected numbers")
            return operations[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return literal(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        if isinstance(node, (ast.Tuple, ast.List)):
            return [literal(n) for n in node.elts]
        if isinstance(node, ast.Dict):
            return {literal(k): literal(v) for k, v in zip(node.keys, node.values)}
        return ast.literal_eval(node)
    def assign(name, value):
        try:
            constants[name] = literal(value)
        except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
            pass
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            assign(node.targets[0].id, node.value)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            assign(node.target.id,node.value)
        if isinstance(node, ast.ClassDef) and node.name == "EventCfg":
            for term in node.body:
                if isinstance(term, ast.Assign) and isinstance(term.value, ast.Call):
                    name = getattr(term.targets[0], "id", "")
                    if name not in ("randomize_plate", "randomize_pouches"):
                        continue
                    for keyword in term.value.keywords:
                        if keyword.arg == "params" and isinstance(keyword.value, ast.Dict):
                            for key, value in zip(keyword.value.keys, keyword.value.values):
                                if isinstance(key, ast.Constant) and key.value in ("position_range", "pose_range"):
                                    assign(name, value)
        if isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, ast.AnnAssign) and method.value is not None and getattr(method.target, "id", "") in RANGE_FIELDS:
                    assign(RANGE_FIELDS[method.target.id], method.value)
                if isinstance(method, ast.FunctionDef) and method.name in ("__post_init__", "build_task"):
                    for statement in method.body:
                        if isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Attribute) and statement.targets[0].attr == "episode_length_s":
                            assign("episode_length_s", statement.value)


def rotation(q):
    q = np.asarray(q, dtype=float)
    if q.shape != (4,) or not np.isfinite(q).all() or not np.linalg.norm(q):
        raise ValueError("Invalid quaternion")
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def camera_geometry(camera):
    intr = camera["intrinsics"]["v"]
    w, h = camera["resolution"]
    fx, fy = intr["fx"], intr["fy"]
    if min(w,h,fx,fy) <= 0:
        raise ValueError("resolution/intrinsics must be positive")
    return tuple(math.degrees(2*math.atan(n/(2*f))) for n,f in ((w,fx),(h,fy)))


def camera_pose(camera):
    pose = camera["extrinsic"]["v"]
    rig = pose["rig_in_world"]
    r = rotation(rig["quat_xyzw"])
    pos = np.asarray(rig["pos_m"]) + r @ pose["pos_m"]
    axes = {"ros_optical": [0,0,1], "opengl": [0,0,-1], "world": [1,0,0]}
    if pose.get("axes") not in axes:
        raise ValueError("could not read extrinsic.v.axes: expected " + ", ".join(axes))
    forward = r @ rotation(pose["quat_xyzw"]) @ axes[pose["axes"]]
    pitch = math.degrees(math.atan2(-forward[2], math.hypot(*forward[:2])))
    return pos, pitch


def val(field):
    return field.get("v") if isinstance(field, dict) else field


def time_value(field, end=False):
    interval = time_range(field)
    if interval:
        return interval[-1 if end else 0]
    match = re.search(r"\b(?:t=|frame \d+, )(\d+(?:\.\d+)?)\s*s\b", (field or {}).get("ev") or "")
    return float(match[1]) if match else None


def time_range(field):
    match = re.search(r"\bt=(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\s*s\b", (field or {}).get("ev") or "")
    return tuple(map(float,match.groups())) if match else None


def compare_range(card, bounds, axis):
    explicit = re.search(rf"\b{re.escape(axis)}\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*(?:\.\.|–|…|to)\s*(-?\d+(?:\.\d+)?)\s*(mm|cm|m|rad|deg)\b",str(card))
    if explicit:
        lo,hi,unit=explicit.groups()
        factors={"mm":.001,"cm":.01,"m":1,"rad":1,"deg":math.pi/180}
        if (axis in ANGLES)!=(unit in ("rad","deg")):
            return "compare by hand"
        lower,upper=float(lo)*factors[unit],float(hi)*factors[unit]
        if lower>upper:
            return "compare by hand"
        if math.isclose(lower,bounds[0]) and math.isclose(upper,bounds[1]):
            return "equal"
        if lower<=bounds[0] and upper>=bounds[1]:
            return "card larger"
        if lower>=bounds[0] and upper<=bounds[1]:
            return "card too small"
        return "different bounds"
    matches = list(re.finditer(r"(?:±|\+-|\+/-)\s*(\d+(?:\.\d+)?)\s*(mm|cm|m|rad|deg)\b", str(card)))
    factors = {"mm": .001, "cm": .01, "m": 1, "rad": 1, "deg": math.pi/180}
    relevant = [m for m in matches if (axis in ANGLES) == (m[2] in ("rad", "deg"))]
    if not relevant:
        return "missing axis" if matches else "compare by hand"
    if len(relevant) != 1:
        return "compare by hand"
    n, unit = float(relevant[0][1]), relevant[0][2]
    width = 2*n*factors[unit]
    actual = bounds[1]-bounds[0]
    return "equal" if math.isclose(width, actual, abs_tol=1e-9) else "card too small" if width < actual else "card larger"


def shape(kind, tone, points, title=None):
    return dict(kind=kind, tone=tone, points=[[float(v) for v in p] for p in points], label=title)


CHECK_ZH = {
    "time_scale":"時間尺度", "dr_coverage":"域隨機化覆蓋", "visibility":"可見性",
    "predicate_liveness":"判定條件有效性", "conventions":"座標慣例",
    "camera_consistency":"相機一致性", "reset_distribution":"重置分布", "physics_vs_spec":"物理與規格",
}


def object_name(name):
    return {"m2_pouch":label("M.2 screw pouch","M.2 螺絲袋"),"m2_pouch edge":label("M.2 screw pouch edge","M.2 螺絲袋邊緣"),"pouch":label("Pouch","袋子"),"plate":label("Tray","托盤"),"tray":label("Tray","托盤")}.get(name,label(name.replace("_"," "),name.replace("_"," ")))


PHASE_NAMES = {"reach":label("Reach","靠近"),"pinch":label("Pinch","捏取"),"carry":label("Carry","搬運"),"release":label("Release","放下"),"retreat":label("Retreat","退回")}


EFFECTORS = {"R arm + hand":"右臂與手","R arm":"右臂","R thumb + index":"右拇指與食指"}
ACTIONS = {"move above":"移到上方","lower toward":"下降接近","close on":"捏住","lift":"提起",
           "raise":"抬高","carry over":"搬到上方","open and release":"張開並放下",
           "move out of camera view of":"移出相機視野","return to rest":"回到休息姿態"}


def phase_name(id):
    return PHASE_NAMES.get(id,id.replace("_"," ").capitalize())


FIELD_ZH = {
    "Time limit (s)":"時間上限（秒）","Demo duration (s)":"示範時間（秒）","End condition":"完成條件",
    "Model":"型號","Simulated lens":"模擬鏡頭","fx (px)":"fx（像素）","Horizontal field (°)":"水平視野（度）",
    "Depth (m)":"深度（公尺）","Real camera":"實機相機",
    "Quantity":"項目","Card":"卡片","Scene or script":"場景或腳本","Verdict":"判定","Phase":"階段",
    "Pouch":"袋子","Tray":"托盤","Camera":"相機","Source":"來源","Extrinsic source":"外參來源",
    "Verified by":"驗證方式","Stack":"平台","Quaternion order":"四元數順序","Item":"項目",
    "Expected / simulator positions":"預期／模擬器位置","Value":"數值","Confidence":"信心",
    "equal":"相同","card too small":"卡片範圍太小","card larger":"卡片範圍較大",
    "missing axis":"缺少軸向","fixed but randomized":"標示固定但場景會隨機化","compare by hand":"人工比對","could not read":"無法讀取",
    "different bounds":"邊界不相同","fixed":"固定","not checked":"未檢查",
    "card differs":"卡片不一致","not listed":"未列",
    "low":"低","med":"中","high":"高","suggested":"建議","measured":"量測","code":"程式",
    "script":"腳本","spec":"規格","human":"人員","embodiment":"機器人卡片",
    "pick pose in the pouch frame":"袋子座標系中的抓取姿態", "pouch planar placement on the table":"袋子桌面起始區",
    "place approach height":"放置接近高度", "head camera pose":"頭部相機姿態", "tray pose (fixed fixture)":"托盤姿態（固定治具）",
    "tray pose":"托盤姿態", "no mapped scene term":"無對應場景參數", "prior":"先驗", "demo_video":"示範影片",
    "zed_left":"頭部左相機", "zed_right":"頭部右相機", "left_wrist":"左腕相機", "right_wrist":"右腕相機",
    "fx":"fx", "Expected":"預期", "Measured spread":"實測分布",
}


def field_label(text):
    cameras={"zed_left":"Head camera (left lens)","zed_right":"Head camera (right lens)","left_wrist":"Left wrist camera","right_wrist":"Right wrist camera"}
    if text in cameras:
        return label(cameras[text],FIELD_ZH[text])
    if isinstance(text,str) and (text.startswith("no data:") or text.startswith("could not read")):
        return localized_note(text)
    return label(text,FIELD_ZH[text]) if text in FIELD_ZH else text


def translated(text):
    return text.get("zh",text.get("en")) if isinstance(text,dict) else text


def localized_note(text):
    return label(text,text.replace("no data:","無資料：").replace("not configured","未設定").replace("could not read","無法讀取").replace("successful episodes","成功回合"))


STREAMS = {"head": label("Head camera", "頭部相機"), "wrist_R": label("Right wrist camera", "右腕相機"), "wrist_L": label("Left wrist camera", "左腕相機")}


def visibility_need(obs):
    """What the card asks of one camera observation, in a table cell."""
    rule = obs.get("visibility")
    if not isinstance(rule, dict):
        return label("Needed", "需要")
    names = {"head_cam": ("head", "頭部"), "wrist_R": ("right wrist", "右腕"), "wrist_L": ("left wrist", "左腕")}
    when = ("At phase start", "階段開始時") if rule.get("when") == "phase_start" else ("Whole phase", "整個階段")
    view = ("partial view", "部分可見") if rule.get("view") == "partial" else ("full view", "完整可見")
    channels = rule.get("any_of")
    cameras = [names.get(c, (c, c)) for c in map(str, channels)] if isinstance(channels, list) else []
    extra = ("; " + " or ".join(c[0] for c in cameras), "；" + "或".join(c[1] for c in cameras) + "相機") if len(cameras) > 1 else ("", "")
    return label(f"{when[0]}, {view[0]}{extra[0]}", f"{when[1]}，{view[1]}{extra[1]}")


def display_value(value):
    if isinstance(value, dict):
        return " · ".join(f"{k.replace('_',' ')}: {display_value(v)}" for k,v in value.items())
    if isinstance(value, list):
        return ", ".join(str(display_value(v)) for v in value)
    return value


class PackingSetup(PackingAnalysis):
    def __init__(self, adapter, task):
        super().__init__(adapter, task)
        default = task == adapter.episode_task
        scene_default = isaaclab_file(adapter, "scene") if default and "isaaclab" in adapter.ws.paths else None
        self.scene_file = self.path("scene", scene_default)
        self.episodes = self.path("setup_episodes", adapter.episode_runs if default else None)
        self.prefix = self.options.get("episode_prefix", "0_" if default else None)
        self.phase_map = self.options.get("phase_nodes", {"reach":"plan","pinch":"hold","carry":"carry","release":"carry","retreat":"home"} if default else {})
        if self.prefix is not None and (not isinstance(self.prefix,str) or not re.fullmatch(r"[\w-]+", self.prefix)):
            raise InvalidDocument("studio config", "episode_prefix", "Expected filename prefix")
        if not isinstance(self.phase_map, dict) or any(not isinstance(k,str) or not isinstance(v,str) or not re.fullmatch(r"[\w-]+",v) for k,v in self.phase_map.items()):
            raise InvalidDocument("studio config", "phase_nodes", "Expected phase to capture-node mapping")
        self.folder = adapter._tasks()[task]
        self.files = {name:self.folder / name for name in ("task_card.yaml","sensor_manifest.yaml","s1_preflight.yaml")}
        self.current_file = self.files["task_card.yaml"]
        self.current_field = "$"
        try:
            self.load_inputs()
        except InvalidDocument:
            raise
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError) as exc:
            raise InvalidDocument(self.source(self.current_file)[0]["file"],self.current_field,str(exc)) from exc

    def load_inputs(self):
        adapter=self.a
        self.card = self.yaml(self.current_file)
        embodiment = self.card.get("task", {}).get("embodiment")
        self.emb_file = self.resolve_path("task.embodiment", embodiment) if embodiment else self.folder / "embodiment.yaml"
        self.emb = self.yaml(self.emb_file)
        self.manifest = self.yaml(self.files["sensor_manifest.yaml"])
        self.env = self.yaml(adapter.env)
        self.validate_setup_inputs()
        self.scene = {}
        if self.scene_file and self.scene_file.is_file():
            try:
                self.scene = read_scene(self.scene_file)
                for field in ("TABLE_X","TABLE_Y","PLATE_POS","TABLE_TOP_Z","PLATE_SIZE","PLATE_HEIGHT","episode_length_s","randomize_pouches","randomize_plate"):
                    if field not in self.scene:
                        continue
                    v = self.scene[field]
                    number = lambda x: type(x) in (int,float) and math.isfinite(x)
                    pair = lambda x: isinstance(x,list) and len(x)==2 and all(number(n) for n in x)
                    valid = pair(v) if field in ("TABLE_X","TABLE_Y","PLATE_POS") else isinstance(v,dict) and all(pair(p) and p[0]<=p[1] for p in v.values()) if field.startswith("randomize") else number(v)
                    if not valid:
                        raise InvalidDocument(self.source(self.scene_file)[0]["file"],field,"Invalid scene value")
            except (SyntaxError, OSError, ValueError, RecursionError) as exc:
                raise InvalidDocument(self.source(self.scene_file)[0]["file"], "$", str(exc)) from exc
        with self.a._episode_lock:
            self.data = self.episode_summary()
        self.current_file=self.files["task_card.yaml"]
        self.phases = self.card.get("phases", [])
        self.media = {}
        self.demo_missing = []
        for i, src in enumerate(self.card.get("demo",{}).get("sources",[])):
            path = src.get("path")
            if path and not path.startswith("same episode") and not (self.root/path).exists():
                self.demo_missing.append((i,path))

    def validate_setup_inputs(self):
        def require(path, field, valid):
            if not valid:
                raise InvalidDocument(self.source(path)[0]["file"],field,"Invalid setup value")
        def finite(v):
            return type(v) in (int,float) and math.isfinite(v)
        def validate_finite(path, value, field="$"):
            if isinstance(value,float):
                require(path,field,math.isfinite(value))
            elif isinstance(value,dict):
                for key,v in value.items():
                    validate_finite(path,v,f"{field}.{key}")
            elif isinstance(value,list):
                for i,v in enumerate(value):
                    validate_finite(path,v,f"{field}[{i}]")
        task_file=self.files["task_card.yaml"]
        for path,data in ((task_file,self.card),(self.emb_file,self.emb),(self.a.env,self.env),(self.files["sensor_manifest.yaml"],self.manifest)):
            validate_finite(path,data)
        demo=self.card.get("demo") or {}
        require(task_file,"demo",isinstance(demo,dict))
        sources=demo.get("sources",[])
        require(task_file,"demo.sources",isinstance(sources,list))
        for i,src in enumerate(sources):
            require(task_file,f"demo.sources[{i}].path",isinstance(src,dict) and (src.get("path") is None or isinstance(src["path"],str)))
        for i,p in enumerate(self.card.get("phases",[])):
            timeout=val(p.get("timeout_s"))
            require(task_file,f"phases[{i}].timeout_s",timeout is None or finite(timeout) and timeout>=0)
        for i,arm in enumerate(self.emb.get("arms",[])):
            limits=arm.get("joint_limits_rad")
            if limits is not None:
                require(self.emb_file,f"arms[{i}].joint_limits_rad",isinstance(limits,list) and len(limits)<=7 and all(isinstance(pair,list) and len(pair)==2 and all(finite(v) for v in pair) and pair[0]<=pair[1] for pair in limits))
        for i,c in enumerate(self.emb.get("cameras",[])):
            if val(c.get("intrinsics")) is not None:
                try:
                    angles=camera_geometry(c)
                    if not all(math.isfinite(v) for v in angles):
                        raise ValueError("Nonfinite field of view")
                except (ValueError, TypeError, KeyError) as exc:
                    raise InvalidDocument(self.source(self.emb_file)[0]["file"],f"cameras[{i}].intrinsics",str(exc)) from exc
            pose=val(c.get("extrinsic"))
            if isinstance(pose,dict) and "rig_in_world" in pose:
                rig=pose["rig_in_world"]
                for name,length in (("pos_m",3),("quat_xyzw",4)):
                    vector=rig.get(name) if isinstance(rig,dict) else None
                    require(self.emb_file,f"cameras[{i}].extrinsic.v.rig_in_world.{name}",isinstance(vector,list) and len(vector)==length and all(finite(v) for v in vector) and (length!=4 or any(vector)))
        axes=val(self.emb.get("conventions",{}).get("hand_axes"))
        if axes is not None:
            require(self.emb_file,"conventions.hand_axes.v",isinstance(axes,dict))
            for side,hand in axes.items():
                if hand is None:
                    continue
                for key in ("finger_dir","palm_normal"):
                    vector=hand.get(key) if isinstance(hand,dict) else None
                    require(self.emb_file,f"conventions.hand_axes.v.{side}.{key}",isinstance(vector,list) and len(vector)==3 and all(finite(v) for v in vector) and any(vector))
        rate=self.emb.get("control",{}).get("policy_rate_hz")
        require(self.emb_file,"control.policy_rate_hz",rate is None or finite(rate) and rate>0)

    def yaml(self, path):
        self.current_file = path
        self.current_field = "$"
        if not path.is_file():
            return {}
        try:
            data = safe_load(path.read_text())
            if not isinstance(data, dict):
                raise ValueError("Expected mapping")
            return data
        except (ValueError, OSError, yaml.YAMLError) as exc:
            raise InvalidDocument(self.source(path)[0]["file"], "$", str(exc)) from exc

    def sources(self, *files):
        return [s for file in files if file for s in self.source(file)]

    def episode_summary(self):
        empty = dict(starts={}, steps=[], joints=None, first=None, count=0)
        if not self.episodes or not self.episodes.is_dir() or not self.prefix:
            return empty
        files = sorted(self.episodes.glob(self.prefix+"*.json"))
        inputs = [p for file in files for p in (file,file.with_suffix(".npz")) if p.is_file()]
        signature = tuple((str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in inputs)
        cached = getattr(self.a,"_setup_cache",{})
        if signature and cached.get(self.task, (None,))[0] == signature:
            return cached[self.task][1]
        for file in files:
            self.current_file = file
            episode = self.read(file)
            if type(episode.get("success")) is not bool:
                raise InvalidDocument(self.source(file)[0]["file"],"success","Expected boolean")
            if not episode["success"]:
                continue
            steps = episode.get("steps")
            if type(steps) is not int or steps < 0:
                raise InvalidDocument(self.source(file)[0]["file"],"steps","Expected non-negative integer")
            empty["steps"].append(steps)
            empty["count"] += 1
            empty["first"] = empty["first"] or file
            starts = episode.get("objects_at_start",{})
            if not isinstance(starts,dict):
                raise InvalidDocument(self.source(file)[0]["file"],"objects_at_start","Expected mapping")
            for obj, pose in starts.items():
                try:
                    a = np.asarray(pose, dtype=float)
                except (ValueError, TypeError) as exc:
                    raise InvalidDocument(self.source(file)[0]["file"],"objects_at_start."+obj,str(exc)) from exc
                if a.shape != (7,) or not np.isfinite(a).all() or not np.linalg.norm(a[3:]):
                    raise InvalidDocument(self.source(file)[0]["file"],"objects_at_start."+obj,"Expected finite pose with nonzero quaternion")
                empty["starts"].setdefault(obj,[]).append(a)
            npz = file.with_suffix(".npz")
            if npz.is_file():
                try:
                    with np.load(npz,allow_pickle=False) as archive:
                        joints = archive["joint_pos"]
                    if joints.ndim != 2 or joints.shape[1] != 26 or not len(joints) or not np.isfinite(joints).all():
                        raise ValueError("Expected finite T x 26 joint positions")
                    limits = np.array([joints[:,:14].min(axis=0), joints[:,:14].max(axis=0)])
                    if empty["joints"] is None:
                        empty["joints"] = limits
                    else:
                        empty["joints"] = np.array([np.minimum(empty["joints"][0],limits[0]),np.maximum(empty["joints"][1],limits[1])])
                except (ValueError, OSError, KeyError, zipfile.BadZipFile, EOFError) as exc:
                    raise InvalidDocument(self.source(npz)[0]["file"],"joint_pos",str(exc)) from exc
        cached[self.task] = (signature, empty)
        self.a._setup_cache = cached
        return empty

    def missing(self, path):
        return "no data: " + (str(path.relative_to(self.root)) if path else "not configured")

    def unread(self, term):
        return f"could not read {term}" if self.scene_file and self.scene_file.is_file() else self.missing(self.scene_file)

    def dr_rows(self):
        self.current_file=self.files["task_card.yaml"]
        self.current_field="dr"
        result = []
        dr = self.card.get("dr",{})
        mapping = {"pouch planar placement on the table":"randomize_pouches","tray pose (fixed fixture)":"randomize_plate","tray pose":"randomize_plate"}
        for i, item in enumerate(dr.get("items",[])):
            name = item["param"]
            term = mapping.get(name)
            bounds = self.scene.get(term)
            path = f"dr.items[{i}].range"
            if not bounds:
                result.append([name,item.get("range"),self.unread(term) if term else "no mapped scene term","could not read" if term else "compare by hand",path])
            else:
                for axis, pair in bounds.items():
                    result.append([name+" · "+axis,item["range"],f"{pair[0]} … {pair[1]} {'rad' if axis in ANGLES else 'm'}",compare_range(item["range"],pair,axis),path])
        for i, name in enumerate(dr.get("not_randomized",[])):
            term = mapping.get(name)
            if term and not self.scene.get(term):
                result.append([name,"fixed",self.unread(term),"could not read",f"dr.not_randomized[{i}]"])
            elif term:
                for axis,pair in self.scene[term].items():
                    result.append([name+" · "+axis,"fixed",f"{pair[0]} … {pair[1]} m","fixed but randomized" if pair[0]!=pair[1] else "equal",f"dr.not_randomized[{i}]"])
        return result

    def joint_rows(self):
        self.current_file=self.emb_file
        self.current_field="arms"
        result = []
        used = self.data["joints"]
        effectors = [step.get("effector","") for phase in self.phases for step in phase.get("steps",[])]
        for arm in self.emb.get("arms",[]):
            side = arm["side"]
            offset = 0 if side=="left" else 7
            for i, pair in enumerate(arm.get("joint_limits_rad") or []):
                lo,hi = map(math.degrees,pair)
                u,v = map(math.degrees,used[:,offset+i]) if used is not None else (None,None)
                near = [] if u is None else [name for name, delta in (("lower",u-lo),("upper",hi-v)) if abs(delta)<=.5]
                group = side + (" · used by task" if any(e.startswith(side[0].upper()+" ") for e in effectors) else " · no task steps")
                result.append(dict(group=group,group_label=label(side.capitalize()+(" arm, does the task" if any(e.startswith(side[0].upper()+" ") for e in effectors) else " arm, not used by the task"),("左手臂" if side=="left" else "右手臂")+("，執行任務" if any(e.startswith(side[0].upper()+" ") for e in effectors) else "，任務未使用")),label=f"j{i+1}",lower=lo,upper=hi,used_lower=u,used_upper=v,near=near))
        return result

    def drawing(self,id,title,shapes,axes,note,source,unit="m",scale_bar=.1,**fields):
        points = [p for s in shapes for p in s["points"]]
        bounds = [[min([p[i] for p in points]+[0])-.05,max([p[i] for p in points]+[.1])+.05] for i in range(2)]
        return block(id,"drawing",title,source,**{**dict(unit=unit,axes=axes,bounds=bounds,shapes=shapes,scale_bar=scale_bar,note=note,compact=True),**fields})

    def dr_groups(self):
        """One entry per card field, with the differences the code computed."""
        grouped = {}
        for name,card,scene,verdict,path in self.dr_rows():
            grouped.setdefault(path,[]).append((name,card,scene,verdict))
        result = []
        for path,entries in grouped.items():
            fixed = path.startswith("dr.not_randomized")
            card = label("fixed","固定") if fixed else label(str(entries[0][1]).replace("+-","±"),str(entries[0][1]).replace("+-","±").replace(" around the demo spot","（以示範位置為中心）"))
            item = dict(path=path,name=entries[0][0].split(" · ")[0],card=card,fixed=fixed,parts=[])
            planar = {}
            for name,_,scene,verdict in entries:
                axis = name.split(" · ")[-1] if " · " in name else ""
                if not axis:
                    item["parts"].append(dict(axis="",scene=field_label(scene),verdict=verdict))
                    continue
                lo,hi = map(float,scene.rsplit(" ",1)[0].split(" … "))
                if axis in ("x","y"):
                    planar.setdefault(verdict,[]).append((axis,lo*1000,hi*1000))
                else:
                    unit,factor = ("rad",1) if axis in ANGLES else ("mm",1000)
                    text = f"±{hi*factor:g} {unit}" if math.isclose(lo,-hi) else f"{lo*factor:g} … {hi*factor:g} {unit}"
                    item["parts"].append(dict(axis=axis,scene=text,verdict=verdict))
            for verdict,axes in planar.items():
                names = ", ".join(axis for axis,_,_ in axes)
                if all(math.isclose(lo,-hi) for _,lo,hi in axes):
                    text = ", ".join(f"{axis} ±{hi:g}" for axis,_,hi in axes)+" mm"
                else:
                    text = " × ".join(f"{hi-lo:g}" for _,lo,hi in axes)+" mm"
                item["parts"].insert(0,dict(axis=names,scene=text,verdict=verdict))
            item["manual"] = all(part["verdict"]=="compare by hand" for part in item["parts"])
            item["differs"] = any(part["verdict"] not in ("equal","compare by hand","could not read") for part in item["parts"])
            item["unread"] = any(part["verdict"]=="could not read" for part in item["parts"])
            result.append(item)
        return result

    def drawings(self):
        self.current_file=self.emb_file
        self.current_field="cameras"
        scene = self.scene
        src = self.sources(self.scene_file,self.emb_file,self.episodes)
        def text(item,title,at,align="start",dx=0,dy=0,detail=None,**style):
            return dict(item,label=title,anchor=[float(v) for v in at],align=align,dx=dx,dy=dy,**({"detail":detail} if detail else {}),**style)
        missing = [f"could not read {k}" for k in ("TABLE_X","TABLE_Y","TABLE_TOP_Z","PLATE_POS","PLATE_SIZE","PLATE_HEIGHT","randomize_pouches","randomize_plate") if k not in scene]
        top=[]; side=[]
        table_top=scene.get("TABLE_TOP_Z",0.)
        if "TABLE_X" in scene and "TABLE_Y" in scene:
            x,y=scene["TABLE_X"],scene["TABLE_Y"]
            top.append(dict(shape("rect","neutral",[(x[0],y[0]),(x[1],y[1])]),weight=1))
        for obj, poses in self.data["starts"].items():
            top.append(dict(shape("points","phase4" if obj=="plate" else "phase2",[p[:2] for p in poses]),hint=object_name(obj)))
        region=scene.get("randomize_pouches",{})
        if "x" in region and "y" in region:
            (x0,x1),(y0,y1)=region["x"],region["y"]
            size=f"{(x1-x0)*1000:g} × {(y1-y0)*1000:g} mm"
            top.append(text(dict(shape("rect","phase2",[(x0,y0),(x1,y1)]),tint=0,dashed=True,weight=1.5),label("Pouch starts: "+size,"袋子起始區："+size),((x0+x1)/2,y0),"middle",dy=18))
        if all(k in scene for k in ("PLATE_POS","PLATE_SIZE")):
            x,y=scene["PLATE_POS"]; half=scene["PLATE_SIZE"]/2
            move=[(axis,pair) for axis,pair in scene.get("randomize_plate",{}).items() if axis in ("x","y")]
            moved=" / ".join(f"±{pair[1]*1000:g}" if math.isclose(pair[0],-pair[1]) else f"{pair[0]*1000:g}…{pair[1]*1000:g}" for _,pair in move)
            title=label(f"Tray {2*half*1000:g} mm"+(f", moved {moved} mm" if moved else ""),f"托盤 {2*half*1000:g} mm"+(f"，移動 {moved} mm" if moved else ""))
            top.append(text(dict(shape("rect","phase4",[(x-half,y-half),(x+half,y+half)]),tint=0,weight=2),title,(x,y+half),"middle",dy=-9))
        top.append(text(dict(shape("marker","neutral",[(0,0)]),ring="filled"),label("Robot","機器人"),(0,0),"middle",dy=30,quiet=True))
        camera=next((c for c in self.emb.get("cameras",[]) if c["id"]=="zed_left"),None)
        camera_note=self.missing(self.emb_file)
        if camera and val(camera.get("extrinsic")) and val(camera.get("intrinsics")):
            try:
                p,pitch=camera_pose(camera)
            except (TypeError,ValueError,KeyError) as exc:
                raise InvalidDocument(self.source(self.emb_file)[0]["file"],"cameras.zed_left.extrinsic",str(exc)) from exc
            hf,vf=camera_geometry(camera)
            top.append(text(dict(shape("marker","accent",[p[:2]]),facing="right"),label("Head camera","頭部相機"),p[:2],"middle",dx=-6,dy=-14))
            far=1.15
            def ray(angle):
                """Follow a ray to the table plane or to the edge of the drawing."""
                slope=math.tan(math.radians(angle))
                if 0<angle<90 and p[0]+(p[2]-table_top)/slope<far:
                    return p[0]+(p[2]-table_top)/slope,table_top
                if angle>=90:
                    return p[0]-(p[2]-table_top)/math.tan(math.radians(180-angle)) if angle>90 else p[0],table_top
                return far,p[2]-(far-p[0])*slope
            upper,lower,centre=ray(pitch-vf/2),ray(pitch+vf/2),ray(pitch)
            cone=[(p[0],p[2]),lower]
            if upper[1]>table_top: cone.append((far,table_top))
            cone.append(upper)
            side.append(dict(shape("polygon","accent",cone),tint=.13,stroke=False))
            side.extend(dict(shape("line","accent",[(p[0],p[2]),end]),weight=1) for end in (upper,lower))
            side.append(dict(shape("line","accent",[(p[0],p[2]),centre]),dashed=True,weight=1.5))
            side.append(dict(shape("rect","neutral",[(-.05,0),(.05,p[2]-.07)]),radius=.02,weight=1.25,hint=label("Robot column","機器人立柱")))
            at=.62
            edge=p[2]-(at-p[0])*math.tan(math.radians(pitch-vf/2))
            side.append(text(shape("label","neutral",[(at,edge)]),label(f"Pitch {pitch:.0f}° down",f"俯角 {pitch:.0f}°"),(at,edge),dx=6,dy=-26,detail=label(f"Field {hf:.1f}° × {vf:.1f}°",f"視野 {hf:.1f}° × {vf:.1f}°"),quiet=True))
            side.append(text(shape("marker","accent",[(p[0],p[2])]),label(f"Left lens, {p[2]:.3f} m high",f"左鏡頭，高 {p[2]:.3f} m"),(p[0],p[2]),dx=14,dy=-10,strong=True))
            distances=[np.linalg.norm(start[:3]-p) for start in self.data["starts"].get("pouch",[])]
            if distances:
                span=f"{min(distances):.2f}–{max(distances):.2f} m"
                side.append(text(shape("label","neutral",[(.2,table_top*.55)]),label("Camera to pouch","相機到袋子"),(.2,table_top*.55),detail=span,strong="detail",quiet=True))
            camera_note="" if distances else self.missing(self.episodes)
        if "TABLE_X" in scene and "TABLE_TOP_Z" in scene:
            x=scene["TABLE_X"]
            side.extend(dict(shape("line","neutral",[(leg,0),(leg,table_top-.025)]),weight=4) for leg in (x[0]+.04,x[1]-.04))
            side.append(text(dict(shape("rect","neutral",[(x[0],table_top-.025),(x[1],table_top)]),tint=1,weight=.5),label(f"Table top {table_top:.3f} m",f"桌面 {table_top:.3f} m"),(x[1],table_top),dx=12,dy=22,quiet=True))
            if all(k in scene for k in ("PLATE_POS","PLATE_SIZE","PLATE_HEIGHT")):
                centre_x=scene["PLATE_POS"][0]; half=scene["PLATE_SIZE"]/2
                side.append(dict(shape("rect","phase4",[(centre_x-half,table_top),(centre_x+half,table_top+scene["PLATE_HEIGHT"])]),tint=1,weight=.5,hint=label("Tray","托盤")))
        side.append(dict(shape("line","neutral",[(-.2,0),(1.2,0)]),weight=2,hint=label("Floor","地面")))
        scene_note=self.missing(self.scene_file) if not self.scene_file or not self.scene_file.is_file() else " · ".join(missing)
        episode_note="" if self.data["count"] else self.missing(self.episodes)
        def note(*parts):
            text=" · ".join(dict.fromkeys(filter(None,parts)))
            return localized_note(text) if text else ""
        # Seconds-to-read rule: keep every plotted point in view, then a margin for labels.
        bounds=[[-.14,.62],[-.40,.28]]
        for item in top:
            if item["kind"]=="rect" and item["tone"]=="neutral": continue
            for point in item["points"]:
                for axis in range(2):
                    bounds[axis][0]=min(bounds[axis][0],point[axis]-.04)
                    bounds[axis][1]=max(bounds[axis][1],point[axis]+.04)
        count=self.data["count"]
        plan=self.drawing("workspace",label("Workspace from above","工作區俯視"),top,["x","y"],note(episode_note,scene_note),src,bounds=bounds,
            subtitle=label(f"simulator positions at the start of {count} successful episodes",f"{count} 個成功回合的模擬器起始位置") if count else "")
        lens=max([a["points"][0][1] for a in side if a["kind"]=="marker"],default=1.2)
        elevation=self.drawing("side",label("Head camera from the side","頭部相機側視"),side,["x","z"],note(camera_note,scene_note),src,bounds=[[-.2,1.2],[-.02,lens+.1]],scale_bar=None,height=452,
            subtitle=label("simulated pose and field from the card","模擬位姿與視野，取自卡片"))
        return [plan,elevation]

    def frame(self,node,last=False,middle=False):
        first=self.data["first"]
        if first and node:
            folder=first.with_name(first.stem+"_cam")
            files=sorted(folder.glob("*_"+node+".npz"))
            return files[-1 if last else len(files)//2 if middle else 0] if files else None

    def media_card(self,id,title,path,values,lines=(),caption="",overlay=None):
        if path:
            self.media[id]=path
        return dict(title=title,overlay=overlay if path else None,media_id=id if path else None,media_kind="video_still" if isinstance(path,tuple) else "image",tag=label("Simulation","模擬"),caption=caption if path else label("No frame","無影格"),rows=[dict(label=field_label(k),value=v) for k,v in values.items()],lines=list(lines),state="available" if path else "no_data")

    def phase_times(self,index):
        phase=self.phases[index]
        a,b=time_value(phase.get("start")),time_value(phase.get("end"),end=True)
        if a is not None and b is not None and a>b:
            raise InvalidDocument(self.source(self.files["task_card.yaml"])[0]["file"],f"phases[{index}].end",f"Ends at {b:g} s, before its start at {a:g} s")
        return a,b

    def media_files(self,cards):
        """The files behind the images of some cards, and the outlines drawn on them."""
        files=[self.media[c["media_id"]] for c in cards if c["media_id"]]
        return [f[0] if isinstance(f,tuple) else f for f in files]+([self.overlays.file] if any(c["overlay"] for c in cards) else [])

    def visibility_cards(self):
        """The same moments the visibility check measures, with the covered part dashed."""
        cards=[]
        for entry,media in self.overlays.visibility(self.data["first"].stem) if self.data["first"] else ():
            phase=phase_name(entry["phase"]); camera=STREAMS[entry["camera"]]
            when=("at the start","開始時") if entry["when"]=="phase_start" else ("halfway","途中")
            cards.append(self.media_card(f"visibility-{entry['phase']}-{entry['camera']}",label(f"{phase['en']}, {when[0]}",f"{phase['zh']}{when[1]}"),media,{},caption=camera,overlay=entry["overlay"]))
        return cards

    def flow_cards(self):
        self.current_file=self.files["task_card.yaml"]
        self.current_field="phases"
        cards=[]
        for index,phase in enumerate(self.phases):
            a,b=self.phase_times(index)
            values={"Time limit (s)":val(phase.get("timeout_s"))}
            if a is not None and b is not None:
                values["Demo duration (s)"]=round(b-a,3)
            values["End condition"]=val(phase.get("post"))
            lines=[]
            for step in phase.get("steps",[]):
                effector,action=step["effector"],step["action"]
                obj=object_name(step["object"]) if step.get("object") not in (None,"none") else label("","")
                lines.append(label(f"{effector} {action} {obj['en']}".strip(),
                                   f"{EFFECTORS.get(effector,effector)} {ACTIONS.get(action,action)} {obj['zh']}".strip()))
            node=self.phase_map.get(phase["id"])
            shared=[p["id"] for p in self.phases if node and self.phase_map.get(p["id"])==node]
            drawn=self.overlays.phase(self.data["first"].stem,phase["id"]) if self.data["first"] else None
            path,camera,overlay=drawn or (self.frame(node,last=len(shared)>1 and shared[-1]==phase["id"],middle=len(shared)>1 and shared[0]==phase["id"]),None,None)
            cards.append(self.media_card("phase-"+phase["id"],phase_name(phase["id"]),path,values,lines,overlay=overlay))
            if camera: cards[-1]["tag"]=label("Simulation, "+STREAMS[camera]["en"].lower(),"模擬，"+STREAMS[camera]["zh"])
            elif path: cards[-1]["tag"]=label("Simulation "+path.stem,"模擬 "+path.stem)
            cards[-1]["timing"]=label(", ".join(([f"demo {values['Demo duration (s)']:g} s"] if "Demo duration (s)" in values else [])+([f"limit {values['Time limit (s)']} s"] if values["Time limit (s)"] is not None else ["no limit yet"])),
                                      "，".join(([f"示範 {values['Demo duration (s)']:g} 秒"] if "Demo duration (s)" in values else [])+([f"上限 {values['Time limit (s)']} 秒"] if values["Time limit (s)"] is not None else ["尚無上限"])))
            cards[-1]["rows"]= [dict(label=label("Done when","完成條件"),value=values["End condition"])]
            cards[-1]["tone"]=f"phase{index%5+1}"
        return block("phases","media_cards",label("Task flow","任務流程"),self.sources(self.files["task_card.yaml"],self.episodes,*self.media_files(cards)),cards=cards,layout="flow",subtitle=label("frames from the first simulated episode, "+self.data["first"].stem,"畫面取自第一個模擬回合 "+self.data["first"].stem) if self.data["first"] else "",note=localized_note(self.missing(self.episodes)) if not self.data["count"] else "")

    def wrist_frame(self, camera):
        first = self.data["first"]
        if first is None:
            return None, self.missing(self.episodes)
        episode = self.read(first)
        dataset = episode.get("dataset") or {}
        if not isinstance(dataset,dict):
            raise InvalidDocument(self.source(first)[0]["file"],"dataset","Expected mapping")
        index=dataset.get("episode_index")
        if index is not None and (type(index) is not int or index<0):
            raise InvalidDocument(self.source(first)[0]["file"],"dataset.episode_index","Expected non-negative integer")
        info_path = self.a.dataset / "meta/info.json"
        if not info_path.is_file():
            return None, self.missing(info_path)
        info = self.read(info_path)
        video_key = {"left_wrist":"observation.images.wrist_L","right_wrist":"observation.images.wrist_R"}.get(camera)
        if index is None or not video_key:
            return None, label("No frame: dataset episode index or camera missing","無影格：缺少資料集回合索引或相機")
        for key,valid in (("video_path",isinstance(info.get("video_path"),str)),("chunks_size",type(info.get("chunks_size")) is int and info["chunks_size"]>0)):
            if not valid:
                raise InvalidDocument(self.source(info_path)[0]["file"],key,"Invalid dataset metadata")
        resolved = self.a._dataset_path(info,index,"video_path",video_key=video_key)
        path = self.a.dataset / resolved.relative_to(self.a.dataset.resolve())
        if not path.is_file():
            return None, self.missing(path)
        return (path,0.0), ""

    def camera_cards(self):
        cards=[]
        self.current_file=self.emb_file
        self.current_field="cameras"
        cams={c["id"]:c for c in self.emb.get("cameras",[])}
        self.current_file=self.files["sensor_manifest.yaml"]
        self.current_field="channels"
        for channel in self.manifest.get("channels",[]):
            for cid in channel.get("embodiment_cameras",[]):
                self.current_file=self.emb_file
                self.current_field="cameras"
                c=cams.get(cid,{})
                intr=val(c.get("intrinsics")) or {}
                hf=camera_geometry(c)[0] if intr else None
                depth=channel.get("depth") or {}
                depth_range=depth.get("range_m")
                real=c.get("real")
                pending=isinstance(real,str) and real.startswith("pending")
                values={"Model":channel.get("model"),"Simulated lens":field_label(cid),"fx (px)":intr.get("fx"),"Horizontal field (°)":round(hf,2) if hf is not None else None,"Depth (m)":"–".join(map(str,depth_range))+" m" if depth_range else None,"Real camera":label("Confirm on the robot","在實機確認") if pending or channel.get("status")=="proposed" else real}
                path, note = (self.frame("plan"), "") if cid=="zed_left" else self.wrist_frame(cid)
                titles={"zed_left":label("Head camera","頭部相機"),"right_wrist":label("Right wrist camera","右腕相機"),"left_wrist":label("Left wrist camera","左腕相機")}
                card = self.media_card("camera-"+cid,titles.get(cid,field_label(cid)),path,values)
                if pending:
                    card["rows"][-1]["detail"]=real
                    card["pending"]=True
                if note:
                    card["caption"] = localized_note(note) if isinstance(note,str) else note
                cards.append(card)
        return block("cameras","media_cards",label("Cameras","相機"),self.sources(self.files["sensor_manifest.yaml"],self.emb_file,self.episodes,self.a.dataset if self.data["count"] else None,*self.media_files(cards)),cards=cards,subtitle=label("simulation images; calibrate again on the robot","模擬影像；實機需重新校正"))

    def time_figure(self,predicate=False):
        lanes=[]
        def lane(name,segments=(),points=(),markers=(),note=""):
            lanes.append(dict(label=name,segments=list(segments),points=list(points),markers=list(markers),note=note))
        demo=[]; limits=[]; total=0
        for i,p in enumerate(self.phases):
            a,b=self.phase_times(i)
            tone=f"phase{i%5+1}"
            if a is not None and b is not None:
                seg=dict(start=a,end=b,label=phase_name(p["id"]),tone=tone)
                demo.append(seg)
                if predicate: lane(phase_name(p["id"]),[dict(seg,condition=val(p.get("post")))])
            elif predicate:
                start_range=time_range(p.get("start"))
                markers=[dict(time=t,label=label("Start evidence interval","起始證據區間"),tone=tone) for t in start_range] if start_range else []
                if b is not None:
                    markers.append(dict(time=b,label=val(p.get("post")),tone=tone))
                lane(phase_name(p["id"]),markers=markers)
            n=val(p.get("timeout_s"))
            if n is not None:
                limits.append(dict(start=total,end=total+n,label=phase_name(p["id"]),tone=tone));total+=n
        length=self.scene.get("episode_length_s",val(self.env.get("episode_length_s")))
        rate=self.emb.get("control",{}).get("policy_rate_hz")
        durations=[n/rate for n in self.data["steps"]] if rate else []
        if not predicate:
            lane(label("Demo","示範"),demo,note=f"{demo[-1]['end']:g} s" if demo else "");lane(label("Phase limits","階段上限"),limits,note=label(f"sum {total:g} s",f"合計 {total:g} s"))
            lane(label("Measured","實測"),[ ],[dict(time=n,label=f"{n:.2f} s",tone="warning" if length is not None and n>length else "neutral") for n in durations])
        end=max([1, total if not predicate else 0, length or 0 if not predicate else 0,*[s["end"] for s in demo],*(durations if not predicate else []),*[p["time"] for lane in lanes for p in lane["markers"]]])
        refs=[dict(time=length,label=label("Episode length","回合長度"))] if length and not predicate else []
        en=[f"Phase limits sum {total:g} s"]; zh=[f"階段上限合計 {total:g} s"]
        warning=False
        if length is not None:
            margin=length-total
            if margin<0:
                en[0]+=f", {-margin:g} s over the {length:g} s episode"; zh[0]+=f"，超出回合長度 {length:g} s 共 {-margin:g} s"
            else:
                en[0]+=f", margin {margin:g} s before the {length:g} s episode ends"; zh[0]+=f"，距回合長度 {length:g} s 還有 {margin:g} s"
            late=[n for n in durations if n>length]
            if durations:
                en.append(f"{len(late)} / {len(durations)} episodes ran longer"+(f", up to {max(late):.1f} s" if late else ""))
                zh.append(f"{len(durations)} 個回合中有 {len(late)} 個超過"+(f"，最長 {max(late):.1f} s" if late else ""))
            warning=bool(late) or margin<0
        if not durations: en.append(self.missing(self.episodes)); zh.append(translated(localized_note(self.missing(self.episodes))))
        readout=label("; ".join(en),"；".join(zh))
        if predicate:
            paths=", ".join(p for _,p in self.demo_missing)
            readout=label("Demonstration file not found: "+paths,"找不到示範影片："+paths) if paths else label("Times come from the evidence in the task card.","時間取自任務卡的證據。")
        return block("predicate" if predicate else "time","timeline",label("Demo and conditions","示範與條件") if predicate else label("Time scale","時間尺度"),self.sources(self.files["task_card.yaml"]) if predicate else self.sources(self.files["task_card.yaml"],self.emb_file,self.a.env,self.scene_file,self.episodes),unit="s",end=end,lanes=lanes,reference_lines=refs,deadlines=predicate),readout,warning

    def s0(self):
        source=self.sources(self.files["task_card.yaml"],self.scene_file,self.emb_file,self.episodes)
        findings=[]
        def finding(title,message,path,manual=False,severe=False):
            findings.append(dict(title=title,text=message,status="open",tag=path,author="not_recorded",media_ids=[],source=source,manual=manual,severe=severe))
        for i,path in self.demo_missing:
            finding(label("The demonstration file is missing","示範檔不在這台機器上"),label(f"Demonstration file not found: {path}. Add the file or update the path.",f"找不到示範影片：{path}。請補上檔案或修改路徑。"),f"demo.sources[{i}].path")
        for i,src in enumerate((self.card.get("demo") or {}).get("sources") or []):
            if src.get("path") is None:
                finding(label("No demonstration yet","還沒有示範檔"),label("Record one demonstration and enter its file here.","錄一段示範，並在這裡填入檔案路徑。"),f"demo.sources[{i}].path")
        titles={"pouch planar placement on the table":label("Pouch start range differs from the scene","卡片的袋子起始範圍與場景不同"),
                "tray pose (fixed fixture)":label("The tray moves, the card says it is fixed","托盤會移動，卡片卻寫固定")}
        for item in self.dr_groups():
            if not item["manual"] and not item["differs"] and not item["unread"]: continue
            en=[]; zh=[]
            for part in item["parts"]:
                omitted=part["verdict"]=="missing axis"
                axis=part["axis"]+" " if part["axis"] and not str(translated(part["scene"])).startswith(part["axis"][0]) else ""
                scene_text=part["scene"] if isinstance(part["scene"],dict) else label(part["scene"],part["scene"])
                en.append(axis+scene_text["en"]+(" (not in the card)" if omitted else ""))
                zh.append(axis+scene_text["zh"]+("（卡片沒寫）" if omitted else ""))
            card=item["card"]
            message=label(f"Card: {card['en']}. Scene: {', '.join(en)}."+(" Update the card to match the scene." if item["differs"] else ""),
                          f"卡片：{card['zh']}。場景：{'、'.join(zh)}。"+("請依場景更新卡片。" if item["differs"] else ""))
            finding(titles.get(item["name"],field_label(item["name"])) if item["differs"] else field_label(item["name"]),message,item["path"],manual=not item["differs"])
        joints=self.joint_rows()
        for arm_index,arm in enumerate(self.emb.get("arms",[])):
            near=[]; beyond=[]
            for row in joints:
                if not row["group"].startswith(arm["side"]) or row["used_lower"] is None:
                    continue
                excess=max(row["lower"]-row["used_lower"],row["used_upper"]-row["upper"])
                if excess>=.5: beyond.append(row["label"])
                elif row["near"] or excess>0: near.append(row["label"])
            if near or beyond:
                side=arm["side"]
                en=[]; zh=[]
                if near:
                    en.append(f"{', '.join(near)} reach within 0.5° of the joint limits in successful episodes.")
                    zh.append(f"{'、'.join(near)} 在成功回合中達到極限（差距小於或等於 0.5°）。")
                if beyond:
                    en.append(f"{', '.join(beyond)} exceed the joint limits by at least 0.5°.")
                    zh.append(f"{'、'.join(beyond)} 超出極限至少 0.5°。")
                finding(label(f"{side.capitalize()} arm reaches its joint limits",("左" if side=="left" else "右")+f"手臂有 {len(near)+len(beyond)} 個關節碰到極限"),label(" ".join(en)+" Check reach before adding poses.","".join(zh)+"增加新姿勢前先檢查可達性。"),f"arms[{arm_index}].joint_limits_rad",severe=bool(beyond))
        findings.sort(key=lambda item:item["manual"])
        if not findings: finding(label("No differences found","未發現差異"),"","")
        return [block("findings","items",label("Check these first","先看這幾項"),source,items=findings,setup_findings=True,subtitle=label("differences between the cards and the files they describe","卡片與實際檔案不一致之處")),
                *self.drawings(),block("limits","ranges",label("Joint limits and the range used","關節極限與實際使用範圍"),self.sources(self.emb_file,self.episodes,self.files["task_card.yaml"]),unit="°",rows=sorted(joints,key=lambda r:"no task steps" in r["group"]),
                    subtitle=label(f"band: range over {self.data['count']} successful episodes; amber: within 0.5° of a limit",f"色帶：{self.data['count']} 個成功回合的範圍；琥珀色：離極限不到 0.5°") if self.data["joints"] is not None else "",
                    note=localized_note(self.missing(self.episodes)+" (*.npz joint_pos)") if self.data["joints"] is None else ""),
                self.camera_cards(),self.flow_cards()]

    def s1(self):
        preflight=self.files["s1_preflight.yaml"]
        if not preflight.is_file(): raise NotSupported("S1")
        data=self.yaml(preflight)
        checks=data.get("checks")
        def require(field,valid):
            if not valid:
                raise InvalidDocument(self.source(preflight)[0]["file"],field,"Invalid preflight drawing input")
        require("checks",isinstance(checks,list))
        ids=set()
        for i,check in enumerate(checks):
            field=f"checks[{i}]"
            require(field,isinstance(check,dict))
            for key in ("id","title","method","learned_from"):
                require(field+"."+key,isinstance(check.get(key),str) and bool(check[key]))
            require(field+".id",check["id"] not in ids)
            ids.add(check["id"])
            require(field+".status",check.get("status") in ("todo","pass","fail","n/a"))
            require(field+".result",isinstance(check.get("result"),dict) and "v" in check["result"])
            require(field+".pass_if",isinstance(check.get("pass_if"),dict) and "v" in check["pass_if"])
            require(field+".inputs",isinstance(check.get("inputs"),list) and all(isinstance(x,dict) and "name" in x and "v" in x for x in check["inputs"]))
        result=[]
        for check in data["checks"]:
            id=check["id"]; figures=[]; readout=""; subtitle=""; warning=False
            self.current_file,self.current_field={"conventions":(self.emb_file,"conventions"),"camera_consistency":(self.emb_file,"cameras"),"reset_distribution":(self.emb_file,"hands"),"physics_vs_spec":(self.files["task_card.yaml"],"task.objects"),"visibility":(self.files["task_card.yaml"],"phases"),"time_scale":(self.files["task_card.yaml"],"phases"),"predicate_liveness":(self.files["task_card.yaml"],"phases")}.get(id,(preflight,"checks"))
            sources={"dr_coverage":(self.files["task_card.yaml"],self.scene_file),"visibility":(self.files["task_card.yaml"],),"camera_consistency":(self.emb_file,),"conventions":(self.emb_file,),"reset_distribution":(preflight,self.emb_file,self.scene_file,self.episodes),"physics_vs_spec":(self.files["task_card.yaml"],self.emb_file)}
            figure_source=self.sources(*sources.get(id,(preflight,)))
            def tb(columns,values):
                result=table(id+"-figure",label(check["title"],CHECK_ZH.get(id,check["title"])),figure_source,[field_label(c) for c in columns],values)
                for row in result["rows"]:
                    row["warning_cells"]=[i for i,v in enumerate(row["values"]) if isinstance(v,dict) and v.get("en") in ("low","card too small","missing axis","fixed but randomized","card larger","different bounds","not checked","not listed","could not read")]
                return result
            if id in ("time_scale","predicate_liveness"):
                figure,readout,warning=self.time_figure(id=="predicate_liveness");figures=[figure]
                if id=="predicate_liveness":
                    warning=bool(self.demo_missing)
                    subtitle=label("when each phase condition must hold on the demo timeline","各階段條件在示範時間軸上的位置")
                else:
                    subtitle=label("episode length against the phase limits and the measured episodes","回合長度對比階段上限與實測回合")
            elif id=="dr_coverage":
                groups=self.dr_groups()
                lines=[]
                for item in groups:
                    for part in item["parts"]:
                        suffix=" · "+part["axis"] if part["axis"] else ""
                        name=field_label(item["name"])
                        name=name if isinstance(name,dict) else label(name,name)
                        lines.append([label(name["en"]+suffix,name["zh"]+suffix),field_label("not listed") if part["verdict"]=="missing axis" else item["card"],part["scene"],field_label(part["verdict"])])
                figures=[tb(["Quantity","Card","Scene or script","Verdict"],lines)]
                difference_count=sum(item["differs"] for item in groups)
                manual_count=sum(item["manual"] for item in groups)
                unread_count=sum(item["unread"] for item in groups)
                warning=bool(difference_count or unread_count)
                subtitle=label("what the card says against what the scene samples","卡片寫的範圍對比場景實際抽樣")
                readout=label(f"{difference_count} card values differ from the scene. Correct them before this check runs. Compare {manual_count} more by hand.",f"{difference_count} 項卡片值與場景不同，執行前請先修正；另有 {manual_count} 項需人工比對。") if difference_count else label(f"No computed difference. Compare {manual_count} values by hand.",f"沒有計算出差異；{manual_count} 項需人工比對。")
                if unread_count:
                    why=localized_note(self.unread("randomize_pouches / randomize_plate"))
                    readout=label(f"{unread_count} card values could not be compared with the scene ({why['en']}).",f"{unread_count} 項卡片值無法與場景比對（{why['zh']}）。")
            elif id=="visibility":
                signals={"Pouch":"head_cam.pouch_pose","Tray":"head_cam.tray_pose"}
                frame=self.frame(self.phase_map.get("carry"),last=True)
                cards=self.visibility_cards()
                figures=[tb(["Phase",*signals],[[phase_name(p["id"]),*[next((visibility_need(o) for o in p.get("required_obs",[]) if o["signal"]==s),"—") for s in signals.values()]] for p in self.phases]),
                         block("visibility-frames","media_cards",label("What the cameras see","相機看到的畫面"),self.sources(self.files["task_card.yaml"],self.episodes,*self.media_files(cards)),cards=cards,
                               note=label("Solid: visible. Dashed: covered. Pixels are counted in this frame only.","實線是看得到的範圍，虛線是被擋住的部分。像素只計算這一格畫面。")) if cards else
                         block("carry-frame","media_cards",label("Carry frame","搬運影格"),self.sources(self.files["task_card.yaml"],self.episodes,frame),cards=[self.media_card("carry-frame",phase_name("carry"),frame,{},caption=label(f"Last carry capture: {frame.stem}",f"末次搬運擷取：{frame.stem}") if frame else "")])]
                subtitle=label("which phase needs which object in view; the head camera unless another is named","哪個階段需要看到哪個物件；未註明時用頭部相機")
                measured=check["result"]["v"] not in (None,"",[],{})
                readout=label("Required observations from the task card; "+("the recorded result covers the occlusion in each phase." if measured else "phase occlusion has yet to be measured."),
                              "依任務卡列出必要觀測；"+("各階段遮擋已量測，見記錄的結果。" if measured else "各階段遮擋仍待量測。"))
            elif id=="camera_consistency":
                figures=[tb(["Camera","fx","Source","Extrinsic source","Verified by"],[[field_label(c["id"]),(val(c.get("intrinsics")) or {}).get("fx"),field_label(c.get("intrinsics",{}).get("src")),field_label(c.get("extrinsic",{}).get("src")),c.get("verified_by") or field_label("not checked")] for c in self.emb.get("cameras",[])])]
                subtitle=label("values to compare with a render","要與渲染結果比對的值")
                warning=any(not c.get("verified_by") for c in self.emb.get("cameras",[]))
                readout=label("Compare card calibration with a render; unverified poses are marked not checked.","將卡片校正值與渲染對照；未驗證的位姿標為未檢查。")
            elif id=="conventions":
                conventions=self.emb.get("conventions",{})
                axes=val(conventions.get("hand_axes")) or {}
                figures=[tb(["Stack","Quaternion order"],list(conventions.get("quaternion_order",{}).items()))]
                shapes=[]; unmeasured=[]; measured=[]
                for side, hand in axes.items():
                    if not hand: unmeasured.append(side);continue
                    shapes.extend(self.hand_shapes(hand,len(measured)*3.6)); measured.append(side)
                hands={"left":"左手","right":"右手"}
                subtitle=label(", ".join(f"{side} hand" for side in measured)+", measured","、".join(hands[side] for side in measured)+"，已量測") if measured else ""
                order=conventions.get("quaternion_order",{})
                readout=label("Quaternion order differs between stacks: convert at every boundary. "+" ".join(f"{side.capitalize()} hand axes are not measured." for side in unmeasured),"各平台的四元數順序不同，跨平台時必須轉換。"+"".join(hands[side]+"座標軸尚未量測。" for side in unmeasured)) if len(set(map(str,order.values())))>1 else label(" ".join(f"{side.capitalize()} hand axes are not measured." for side in unmeasured),"".join(hands[side]+"座標軸尚未量測。" for side in unmeasured))
                if shapes: figures.append(self.drawing("hand-axes",label("Measured hand axes","已量測手部軸"),shapes,["index","finger"],"",figure_source,unit="",scale_bar=None,bounds=[[-1.8,1.8+3.6*(len(measured)-1)],[-.62,1.72]],height=270))
            elif id=="reset_distribution":
                values=[]
                for hand in self.emb.get("hands",[]):
                    if hand.get("side")=="right":
                        rest=re.search(r"thumb_cmc_yaw rest is (\d+(?:\.\d+)?) rad",hand.get("note", ""))
                        values.append([label("Right thumb rest","右拇指靜止值"),rest[1]+" rad" if rest else None,None])
                def spread(samples,unit):
                    mean=float(np.mean(samples)); width=max(samples)-min(samples)
                    return label(f"{mean:.2f} {unit}; same in all {len(samples)} episodes",f"{mean:.2f} {unit}；{len(samples)} 回合皆相同") if math.isclose(width,0,abs_tol=1e-8) else label(f"Mean {mean:.2f} {unit}, spread {width:.2f} {unit}",f"平均 {mean:.2f} {unit}，分布跨度 {width:.2f} {unit}")
                starts=self.data["starts"]
                objects={"m2_pouch":"pouch","tray":"plate"}
                names=dict.fromkeys([objects.get(obj["id"],obj["id"]) for obj in self.card.get("task",{}).get("objects",[])]+list(starts))
                for obj in names:
                    poses=starts.get(obj,[])
                    heights=[(p[2]-self.scene["TABLE_TOP_Z"])*1000 for p in poses] if "TABLE_TOP_Z" in self.scene else []
                    tilts=[math.degrees(math.acos(np.clip(rotation(p[3:])[2,2],-1,1))) for p in poses]
                    name=object_name(obj); name,zh=name["en"],name["zh"]
                    scene_read=self.scene_file and self.scene_file.is_file()
                    missing=localized_note(self.missing(self.episodes) if not poses else "could not read TABLE_TOP_Z" if scene_read else self.missing(self.scene_file))
                    values.extend([[label(name+" height above table",zh+"距桌面高度"),None,spread(heights,"mm") if heights else missing],[label(name+" tilt",zh+"傾斜角"),None,spread(tilts,"°") if tilts else missing]])
                figures=[tb(["Item","Expected","Measured spread"],values)]
                subtitle=label("state right after reset","重置後的狀態")
                readout=label("Simulator positions from successful episodes.","來自成功回合的模擬器位置。") if self.data["count"] else localized_note(self.missing(self.episodes))
            elif id=="physics_vs_spec":
                values=[]
                for obj in self.card.get("task",{}).get("objects",[]):
                    for key in ("size_mm","mass_kg"):
                        field=obj.get(key,{})
                        name=object_name(obj["id"]); name,zh=name["en"],name["zh"]
                        values.append([label(name+" "+("size (mm)" if key=="size_mm" else "mass (kg)"),zh+("尺寸 (mm)" if key=="size_mm" else "質量 (kg)")),val(field),field_label(field.get("src")),field_label(field.get("conf"))])
                for hand in self.emb.get("hands",[]): values.append([label(hand["side"]+" grip force (N)",("左" if hand["side"]=="left" else "右")+"手握力 (N)"),hand.get("grip_force_max_n"),field_label("embodiment"),None])
                figures=[tb(["Item","Value","Source","Confidence"],values)]
                subtitle=label("object values and their sources","物件數值與來源")
                warning=any(isinstance(v[3],dict) and v[3].get("en")=="low" for v in values)
                readout=label("Values marked low confidence need confirmation against physical measurements.","低信心數值須與實際量測確認。")
            recorded=check["result"]["v"]
            has_result=recorded is not None and recorded not in ("",[],{})
            state="n/a" if check["status"]=="n/a" else {"pass":"passed","fail":"failed"}.get(check["status"],"not_run") if has_result else "not_run"
            result.append(block(id,"check",label(check["title"],CHECK_ZH.get(id,check["title"])),self.sources(preflight),check_id=id,state=state,readout=dict(text=readout,tone="warning" if warning else "info"),subtitle=subtitle,compact=id in ("camera_consistency","reset_distribution","physics_vs_spec","conventions"),method=check["method"],pass_if=val(check["pass_if"]),threshold_to_confirm=check["pass_if"].get("src")=="suggested",learned_from=check["learned_from"]))
            result.extend(dict(f,group=id) for f in figures)
        # Wide figures first, then pairs of related half-width cards.
        order=["time_scale","dr_coverage","visibility","predicate_liveness","conventions","camera_consistency","reset_distribution","physics_vs_spec"]
        return sorted(result,key=lambda b:order.index(b.get("group",b.get("check_id"))) if b.get("group",b.get("check_id")) in order else len(order))

    def hand_shapes(self,hand,offset):
        """Hand seen along its palm normal: fingers up, index side as measured."""
        finger=np.asarray(hand["finger_dir"],dtype=float); normal=np.asarray(hand["palm_normal"],dtype=float)
        right=np.cross(finger,normal)
        def name(vector):
            return " ".join(("+" if n>0 else "−")+axis for axis,n in zip("xyz",vector) if abs(n)>1e-6)
        index=re.match(r"([+-])([xyz])\b",hand.get("index_side","") or "")
        vector=np.zeros(3)
        if index: vector["xyz".index(index[2])]=1 if index[1]=="+" else -1
        mirror=-1 if index and vector@right<0 else 1
        def at(u,v): return (offset+mirror*u,v)
        def box(u0,u1,v0,v1,radius): return dict(shape("rect","neutral",[at(u0,v0),at(u1,v1)]),radius=radius,weight=1.5,opaque=True)
        def curve(a,b,c): return [((1-t)**2*a[0]+2*t*(1-t)*b[0]+t*t*c[0],(1-t)**2*a[1]+2*t*(1-t)*b[1]+t*t*c[1]) for t in np.linspace(0,1,9)]
        thumb=[(.36,-.02),*curve((.42,.06),(.78,.14),(.86,.50)),*curve((.86,.50),(.70,.58),(.62,.42)),*curve((.62,.42),(.56,.28),(.36,.26))]
        shapes=[dict(shape("polygon","neutral",[at(*p) for p in thumb]),weight=1.5,opaque=True)]
        shapes += [box(-.40+n*.21,-.23+n*.21,.40,top,.08) for n,top in enumerate((1.14,1.28,1.34,1.22))]
        shapes.append(box(-.42,.42,-.24,.64,.16))
        shapes.append(dict(shape("line","phase1",[(offset,0),(offset,1.54)],label(name(finger)+" fingers",name(finger)+" 手指方向")),weight=3,arrow=True,anchor=[offset,1.54],dx=12,dy=2,align="start"))
        if index:
            shapes.append(dict(shape("line","pass",[(offset,0),at(1.28,0)],label(name(vector)+" index side",name(vector)+" 食指側")),weight=3,arrow=True,anchor=list(at(1.28,0)),dy=24,align="middle"))
        shapes.append(dict(shape("marker","fail",[(offset,0)],label(name(normal)+" out of the palm, toward you",name(normal)+" 掌心朝外，指向你")),ring="open",ring_size=9,anchor=[offset,-.24],dx=-14,dy=24,align="middle"))
        return shapes

    def analysis(self,stage,item):
        if item is not None: raise KeyError(item)
        try:
            blocks=self.s0() if stage=="S0" else self.s1()
            view=self.view(stage,label("Setup drawings","設定圖表"),[],None,blocks)
            view.to_dict()
            return view
        except (TypeError, KeyError, ValueError, IndexError, AttributeError, OSError) as exc:
            raise InvalidDocument(self.source(self.current_file)[0]["file"],self.current_field,str(exc)) from exc
