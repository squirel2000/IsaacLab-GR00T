import ast
import json
import math
import os
import re
import subprocess
from pathlib import Path
from .packing_setup import PackingSetup, ROBOT_CONFIG, isaaclab_file, val, label, shape
from ..adapter import InvalidDocument


def usd(adapter,path):
    options=adapter.config.get("usd",{})
    command=options.get("command") if isinstance(options,dict) else None
    if not isinstance(command,list) or not command or not all(isinstance(x,str) for x in command):
        return None,"packing.usd.command is not configured"
    try:
        stat=path.stat()
        key=(str(path),stat.st_size,stat.st_mtime_ns)
        cache=getattr(adapter,"_usd_cache",{})
        adapter._usd_cache=cache
        if key not in cache:
            result=subprocess.run([*command,str(Path(__file__).with_name("usd_values.py")),str(path)],
                                  env={**os.environ,**options.get("env",{})},capture_output=True,text=True,
                                  timeout=options.get("timeout",10),check=True)
            data=json.loads(result.stdout)
            if not isinstance(data,dict) or not isinstance(data.get("extent"),list) or len(data["extent"])!=3:
                raise ValueError("Invalid extent")
            if not all(type(x) in (float,int) and math.isfinite(x) and x>=0 for x in data["extent"]):
                raise ValueError("Invalid extent")
            for k in ("mass","density","tet_volume"):
                x=data[k]
                if x is not None and not (type(x) in (int,float) and math.isfinite(x) and x>=0):
                    raise ValueError("Invalid "+k)
            cache[key]=data
        return cache[key],None
    except (OSError,ValueError,TypeError,KeyError,AssertionError,subprocess.SubprocessError) as exc:
        return None,str(exc) or "Invalid USD measurements"


def values(adapter,task):
    setup=PackingSetup(adapter,task)
    scene=setup.scene
    try:
        objects=setup.card["task"]["objects"]
        dr=setup.card["dr"]
        items=dr["items"]
        fixed_items=dr["not_randomized"]
    except (KeyError,TypeError) as exc:
        raise InvalidDocument(str(setup.files["task_card.yaml"]),"task.objects / dr",str(exc)) from exc
    if "isaaclab" not in adapter.ws.paths:
        from ..adapter import NotSupported
        raise NotSupported("Simulator paths unavailable")
    rows=[]
    def dimensions(text):
        if isinstance(text,list):
            return text
        if isinstance(text,str):
            match=re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)",text)
            return [float(n) for n in match.groups()] if match else None
        return None
    def place(file):
        if not file:
            return "studio config: scene"
        root=adapter.ws.root
        return str(file.relative_to(root) if file.is_relative_to(root) else file)
    def row(id,en,zh,path,card,value,unit,file,note="",reason=None,real=None):
        compare=card
        if isinstance(value,list) and isinstance(card,str):
            compare=dimensions(card)
        # The card keeps four digits; a value it already holds is the same value.
        rounded=[float(format(v,".4g")) for v in value] if isinstance(value,list) else float(format(value,".4g")) if type(value) in (int,float) else value
        state="could_not_read" if reason else "empty" if card is None else "same" if compare in (value,rounded) else "differs"
        rows.append(dict(id=id,label=label(en,zh),path=path,card=card,simulator=value,unit=unit,
                         source=place(file),note=reason or note,real=real,state=state,card_path=path,
                         measure=label("Measure on the real robot","在實機上量測")))
    if not isinstance(objects,list) or not isinstance(items,list) or not isinstance(fixed_items,list):
        raise InvalidDocument(str(setup.files["task_card.yaml"]),"task.objects / dr","Expected lists")
    if not all(isinstance(o,dict) for o in objects) or not all(isinstance(i,dict) and isinstance(i.get("param"),str) and "range" in i for i in items) or not all(isinstance(v,str) for v in fixed_items):
        raise InvalidDocument(str(setup.files["task_card.yaml"]),"task.objects / dr","Invalid object or randomization entry")
    if len(objects)<2:
        return dict(groups=[])
    obj,tray=objects[:2]
    asset=None
    reason=None
    kinematic=None
    try:
        tree=ast.parse(setup.scene_file.read_text())
        plate_fn=next((n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_plate_part"),None)
        if plate_fn:
            kinematic=next((ast.literal_eval(k.value) for n in ast.walk(plate_fn) if isinstance(n,ast.Call)
                            for k in n.keywords if k.arg=="kinematic_enabled"),None)
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="ObjectTableSceneCfg")
        call=next(n.value for n in cls.body if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call)
                  and isinstance(n.value.func,ast.Name) and n.value.func.id=="_pouch")
        asset=adapter.ws.resolve("isaaclab")/"local_models/soft_objects"/ast.literal_eval(call.args[1])
        data,reason=usd(adapter,asset)
    except (OSError,AttributeError,ValueError,StopIteration,SyntaxError,KeyError,TypeError,IndexError) as exc:
        data,reason=None,str(exc)
    mass=None
    if data:
        mass=data["mass"]
        if mass is None and data["density"] is not None and data["tet_volume"] is not None:
            mass=data["density"]*data["tet_volume"]
        if mass is not None and not math.isfinite(mass):
            mass=None
    row("size","Object size","物件尺寸",["task","objects",0,"size_mm"],val(obj.get("size_mm")),
        [round(x*1000,3) for x in data["extent"]] if data else None,"mm",asset or setup.scene_file,reason=reason,real=val(obj.get("size_mm_real")))
    row("mass","Object mass","物件質量",["task","objects",0,"mass_kg"],val(obj.get("mass_kg")),mass,"kg",asset or setup.scene_file,reason=reason or ("No mass or density and volume" if mass is None else None),real=val(obj.get("mass_kg_real")))
    robot=setup.scene_file.parent/ROBOT_CONFIG if setup.scene_file else None
    range_file=robot if robot and robot.is_file() else setup.scene_file
    for id,en,zh,index,key in [("start","Start region","起始區",0,"randomize_pouches"),("position","Tray position range","托盤位置範圍",1,"randomize_plate")]:
        bounds=scene.get(key)
        item=next((x for x in items if ("pouch planar" if index==0 else "tray pose") in x["param"]),None)
        value=", ".join(f"{axis} {pair[0]} … {pair[1]} {'rad' if axis in ('yaw','pitch','roll') else 'm'}" for axis,pair in bounds.items()) if bounds else None
        row(id,en,zh,None,item["range"] if item else "fixed" if index else None,value,"",range_file,reason=None if bounds else "Missing "+key)
        rows[-1]["dr"]=dict(param="tray pose" if index else "pouch planar placement on the table",
                            dist="uniform",perturbs_pose=True,
                            remove_not_randomized_prefix="tray pose" if index else None)
        if item:
            rows[-1]["card_path"]=["dr","items",items.index(item),"range"]
        elif index:
            fixed=next((i for i,v in enumerate(fixed_items) if v.startswith("tray pose")),None)
            if fixed is not None:
                rows[-1]["card_path"]=["dr","not_randomized",fixed]
    size=scene.get("PLATE_SIZE"); height=scene.get("PLATE_HEIGHT")
    row("tray_size","Tray size","托盤尺寸",["task","objects",1,"size_mm"],val(tray.get("size_mm")),
        [size*1000,size*1000,height*1000] if size is not None and height is not None else None,"mm",setup.scene_file,reason="Missing tray dimensions" if size is None or height is None else None,real=val(tray.get("size_mm_real")))
    row("tray_mass","Tray mass","托盤質量",["task","objects",1,"mass_kg"],val(tray.get("mass_kg")),None,"kg",setup.scene_file, note="Kinematic: contact cannot move the tray" if kinematic is True else "",reason=None if kinematic is True else "Could not read kinematic tray mass",real=val(tray.get("mass_kg_real")))
    if kinematic is True:
        rows[-1]["state"]="no_effect"
        rows[-1]["simulator_text"]=label("No effect","無作用")
    file=isaaclab_file(adapter,"robot")
    try:
        tree=ast.parse(file.read_text())
        actuators=[v for n in ast.walk(tree) if isinstance(n,ast.Dict)
                   for k,v in zip(n.keys,n.values) if isinstance(k,ast.Constant) and k.value=="linkerhand_o6"]
        limits=[ast.literal_eval(k.value) for n in actuators if isinstance(n,ast.Call)
                for k in n.keywords if k.arg=="effort_limit_sim"]
        effort=max(limits)
        if type(effort) not in (float,int) or not math.isfinite(effort):
            raise ValueError("Invalid effort limit")
        error=None
    except (OSError,ValueError,SyntaxError,TypeError) as exc:
        effort,error=None,str(exc)
    row("effort","Finger joint effort limit","手指關節出力上限",None,None,effort,"N·m",file,"Solver setting",error)
    guides={
        "size":label("Measure with a ruler","用尺量"),"tray_size":label("Measure with a ruler","用尺量"),
        "mass":label("Weigh it","用秤量"),"start":label("Measure the start region","量測起始區"),
        "position":label("Measure position range","量測位置範圍"),"tray_mass":label("Weigh it and check whether contact moves it","秤重並確認碰撞是否移動托盤"),
        "effort":label("Measure physical grip force separately","另行量測實機握力")}
    def readable(value,unit):
        if value is None:
            return None
        if unit=="kg" and isinstance(value,(int,float)):
            text=f"{value*1000:.4g} g"
        elif isinstance(value,list):
            text=" × ".join(format(v,".4g") for v in value)+" "+unit
        else:
            text=str(value)+(" "+unit if isinstance(value,(int,float)) else "")
        return label(text,"固定" if value=="fixed" else text)
    for r in rows:
        r["real_parts"]=3 if r["id"] in ("size","tray_size") else 1
        r["measure"]=guides[r["id"]]
        if r["unit"]=="kg":
            r["entry"]=dict(unit="g",scale=.001)
        for key in ("card","simulator","real"):
            if key+"_text" not in r:
                r[key+"_text"]=readable(r[key],r["unit"])
        if r["id"] in ("start","position"):
            bounds=scene.get("randomize_pouches" if r["id"]=="start" else "randomize_plate")
            if bounds:
                parts=[]
                for axis,(lo,hi) in bounds.items():
                    angular=axis in ("yaw","pitch","roll")
                    factor=1 if angular else 1000
                    parts.append(f"{axis} {lo*factor:.4g} … {hi*factor:.4g} {'rad' if angular else 'mm'}")
                text=", ".join(parts)
                r["simulator_text"]=label(text,text)
        r["accept"]=r["simulator"] is not None and r["id"]!="effort"
        r["measurable"]=bool(r["path"] and r["unit"])
        if r["id"]=="effort" and r["state"]!="could_not_read":
            r["state"]="info"
        note=r["note"]
        r["note"]=label(note,{"Solver setting":"求解器設定","Kinematic: contact cannot move the tray":"運動學物件：接觸不會移動托盤","packing.usd.command is not configured":"未設定 packing.usd.command"}.get(note,"無法讀取："+note if r["state"]=="could_not_read" else note))
    outlines=[]
    for id,tone in (("tray_size","phase4"),("size","phase2")):
        r=next(r for r in rows if r["id"]==id)
        for field in ("simulator","card"):
            dims=dimensions(r[field])
            if dims and len(dims)>=2:
                w,h=dims[:2]
                title=label(r["label"]["en"]+f" {w:.4g} × {h:.4g} mm",r["label"]["zh"]+f" {w:.4g} × {h:.4g} mm")
                outline=dict(shape("rect",tone,[(-w/2000,-h/2000),(w/2000,h/2000)],title),dashed=field=="card",tint=0 if field=="card" else .15)
                if field=="simulator":
                    outline.update(anchor=(-w/2000,h/2000),dy=-7)
                elif r["state"]!="same":
                    outline.update(anchor=(w/2000,-h/2000),align="end",dy=17,label=label("Card "+title["en"],"卡片："+title["zh"]))
                outlines.append(outline)
    drawing=setup.drawing("size-comparison",label("Size comparison","尺寸比較"),outlines,
                          ["x","y"],
                          label("Dashed outline: card; solid outline: simulator","虛線：卡片；實線：模擬"),
                          [dict(file=str(f),path="$") for f in (asset,setup.scene_file,setup.files["task_card.yaml"]) if f],scale_bar=.05) if outlines else None
    if drawing:
        points=[p for outline in outlines for p in outline["points"]]
        drawing["bounds"]=[[-max(abs(p[i]) for p in points)*1.15,max(abs(p[i]) for p in points)*1.15] for i in range(2)]
    return dict(groups=[dict(label=label("Objects and environment","物件與環境"),rows=rows)],drawing=drawing)
