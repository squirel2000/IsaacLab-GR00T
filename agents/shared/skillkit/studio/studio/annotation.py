"""Versioned annotation edits and server-side confirmation checks."""
import copy
import hashlib
import json
import math
import re
from contextlib import contextmanager
import fcntl

from .adapter import InvalidDocument, NotSupported
from .proposals import atomic_write

VAGUE = ("nicely", "properly", "carefully", "good", "放好", "好好", "小心", "適當", "正確")


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def fail(field, reason):
    raise InvalidDocument("annotation", field, reason)


def matches(text, word):
    return bool(re.search(r"\b"+re.escape(word)+r"\b",text,re.I)) if word.isascii() else word in text


def evaluate(phase, source):
    text = phase["text"]
    condition = phase.get("condition") or {}
    metric = next((m for m in source["metrics"] if m["id"] == condition.get("metric")), None)
    vague = [v for v in VAGUE if matches(text,v)]
    uncovered=[]
    for claim in source["claims"]:
        words=[k for k in claim["keywords"] if matches(text,k)]
        if words:
            uncovered.append({lang:", ".join(words)+" · "+reason for lang,reason in claim["reason"].items()})
    failing = []
    if metric and finite(condition.get("limit")):
        limit = condition["limit"]
        failing = [dict(episode=id,value=v) for id,v in zip(metric["episode_ids"],metric["values"])
                   if v is None or (v > limit if metric["op"] == "le" else v < limit)]
    elif metric:
        failing=[dict(episode=id,value=None) for id in metric["episode_ids"]]
    return dict(vague=vague if not phase.get("condition_selected") else [], uncovered=uncovered,
                ignored=ignored_units(text, metric),
                offered=[m["id"] for m in source["metrics"] if m["phase"] == phase.get("source_phase",phase["id"])],
                failing=failing,total=len(metric["values"]) if metric else 0,
                held=len(metric["values"])-len(failing) if metric and finite(condition.get("limit")) else 0)


NUMBER_UNIT = re.compile(r"(-?\d+(?:\.\d+)?)\s*(rad/s|mm|cm|kg|deg|rad|m|g|s|N·m|N|毫米|公分|公尺)(?![a-z])", re.I)
SCALE = {"mm": .001, "cm": .01, "m": 1}


def normalized_unit(unit):
    return {"毫米": "mm", "公分": "cm", "公尺": "m"}.get(unit, unit.lower())


def compatible(unit, target):
    return unit.lower() == target.lower() or unit in SCALE and target in SCALE


def ignored_units(text, metric):
    return [m.group(0) for m in NUMBER_UNIT.finditer(text)
            if metric and not compatible(normalized_unit(m.group(2)), metric["unit"])]


def read_text(phase, source):
    text = phase["text"]
    candidates=[m for m in source["metrics"] if any(matches(text,k) for k in m["keywords"])]
    metric=next((m for m in candidates if m["phase"]==phase.get("source_phase",phase["id"])),candidates[0] if candidates else None)
    if any(matches(text,v) for v in VAGUE):
        phase["condition"] = None
        return
    if metric:
        limit=metric["limit"]
        for match in NUMBER_UNIT.finditer(text):
            value, unit = match.groups()
            unit = normalized_unit(unit)
            if not compatible(unit, metric["unit"]):
                continue
            limit = float(value)
            if unit in SCALE and metric["unit"] in SCALE:
                limit *= SCALE[unit]/SCALE[metric["unit"]]
            break
        phase["condition"]=dict(metric=metric["id"],op=metric["op"],limit=limit)


def validate_display(item, key, path):
    if key in item:
        value = item[key]
        if not isinstance(value, dict) or set(value) != {"en", "zh"} or not all(isinstance(v,str) for v in value.values()):
            fail(path+"."+key, "Expected bilingual text")


def validate(doc, source):
    if not isinstance(doc,dict):
        fail("$","Expected an object")
    if doc.get("episode") != source["demo"]["id"]:
        fail("episode","Unknown episode")
    phases = doc.get("phases")
    if not isinstance(phases,list) or not phases:
        fail("phases","Expected phases")
    ids=set()
    previous=0
    for i,phase in enumerate(phases):
        path=f"phases[{i}]"
        if not isinstance(phase,dict):
            fail(path,"Expected an object")
        unknown=set(phase)-{"id","label","display_label","text","steps","end","event","condition","confirmed","author","source_phase","condition_selected","timeout_s"}
        if unknown:
            fail(path+"."+sorted(unknown)[0],"Unknown phase field")
        validate_display(phase,"display_label",path)
        if "condition_selected" in phase and type(phase["condition_selected"]) is not bool:
            fail(path+".condition_selected","Expected boolean")
        if "source_phase" in phase and not isinstance(phase["source_phase"],str):
            fail(path+".source_phase","Expected source phase id")
        for key in ("id","label","text"):
            if not isinstance(phase.get(key),str) or not phase[key].strip():
                fail(path+"."+key,"Expected text")
        if phase["id"] in ids or not re.fullmatch(r"[\w-]+",phase["id"]):
            fail(path+".id","Invalid or duplicate id")
        ids.add(phase["id"])
        end=phase.get("end")
        if type(end) is not int or not previous < end <= source["demo"]["frames"]:
            fail(path+".end","Expected increasing frame inside demo")
        steps=phase.get("steps")
        if not isinstance(steps,list) or not steps:
            fail(path+".steps","Expected steps")
        stepids=set()
        for j,step in enumerate(steps):
            sp=f"{path}.steps[{j}]"
            if not isinstance(step,dict):
                fail(sp,"Expected an object")
            unknown=set(step)-{"id","label","display_label","display_event","text","effector","action","object","event","end"}
            if unknown:
                fail(sp+"."+sorted(unknown)[0],"Unknown step field")
            validate_display(step,"display_label",sp)
            validate_display(step,"display_event",sp)
            for key in ("id","label","text","effector","action","object","event"):
                if not isinstance(step.get(key),str):
                    fail(sp+"."+key,"Expected text")
            if not re.fullmatch(r"[\w-]+",step["id"]) or step["id"] in stepids:
                fail(sp+".id","Invalid or duplicate id")
            stepids.add(step["id"])
            if type(step.get("end")) is not int or not previous < step["end"] <= end:
                fail(sp+".end","Expected increasing frame inside phase")
            previous=step["end"]
        if previous != end:
            fail(path+".steps","Last step must end at phase boundary")
        timeout=phase.get("timeout_s")
        if timeout is not None and (not finite(timeout) or timeout<=0):
            fail(path+".timeout_s","Expected positive finite time limit")
        condition=phase.get("condition")
        if condition is not None:
            if not isinstance(condition,dict) or set(condition)!={"metric","op","limit"}:
                fail(path+".condition","Expected condition metric, operator and limit")
            metric=next((m for m in source["metrics"] if m["id"]==condition.get("metric")),None)
            if not metric or condition.get("op")!=metric["op"] or (condition.get("limit") is not None and not finite(condition.get("limit"))):
                fail(path+".condition","Expected known metric, operator and finite limit")
    anchors=doc.get("anchors")
    if not isinstance(anchors,list):
        fail("anchors","Expected anchors")
    for anchor in anchors:
        if not isinstance(anchor,dict) or not {"frame","name"} <= set(anchor) <= {"frame","name","display_name"} or type(anchor.get("frame")) is not int or not 0<=anchor["frame"]<source["demo"]["frames"] or not isinstance(anchor.get("name"),str) or not anchor["name"].strip():
            fail("anchors","Expected frame and name")
        validate_display(anchor,"display_name","anchors")
    try:
        json.dumps(doc,allow_nan=False)
    except (ValueError,TypeError):
        fail("$","Invalid JSON or non-finite value")


def validate_source(source):
    """Reject malformed adapter payloads before they enter the state or HTTP layer."""
    if not isinstance(source,dict):
        fail("source","Expected adapter object")
    try:
        demo=source["demo"]
        if type(demo["frames"]) is not int or demo["frames"]<1 or not finite(demo["fps"]) or demo["fps"]<=0:
            fail("demo","Invalid frame count or rate")
        ids=[r["id"] for r in demo["episodes"]]
        if len(set(ids))!=len(ids) or demo["id"] not in ids:
            fail("demo.episodes","Duplicate or unknown episode")
        seen=set()
        for signal in source["signals"]:
            if signal["id"] in seen or len(signal["values"])!=demo["frames"] or not all(finite(v) for v in signal["values"]):
                fail("signals","Invalid signal samples")
            seen.add(signal["id"])
        seen=set()
        for metric in source["metrics"]:
            if (metric["id"] in seen or metric["op"] not in ("le","ge") or not finite(metric["limit"])
                or len(metric["values"])!=len(metric["episode_ids"]) or set(metric["episode_ids"])!=set(ids)
                or len(metric["episode_ids"])!=len(ids) or not all(v is None or finite(v) for v in metric["values"])):
                fail("metrics","Invalid metric values or episode ids")
            seen.add(metric["id"])
        for pid, values in source.get("durations",{}).items():
            if len(values)!=len(ids) or not all(v is None or finite(v) and v>0 for v in values):
                fail("durations."+pid,"Expected aligned positive seconds or null")
        json.dumps(source,allow_nan=False)
    except (KeyError,TypeError,ValueError) as exc:
        fail("source",str(exc))


class Annotations:
    def __init__(self, service):
        self.service=service
        self.directory=service.store.directory/"annotations"
        self.directory.mkdir(exist_ok=True)

    @contextmanager
    def locked(self,task):
        path=self.directory/(hashlib.sha256(task.encode()).hexdigest()+".json")
        with self.service.lock, path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            yield path

    def draft(self,source,version=0):
        phases=copy.deepcopy(source["phases"])
        for phase in phases:
            phase["confirmed"]=False
            phase["author"]="signals"
            phase.pop("condition_selected",None)
            if any(matches(phase["text"],v) for v in VAGUE):
                phase["condition"]=None
        return dict(version=version,episode=source["demo"]["id"],phases=phases,
                    anchors=copy.deepcopy(source["anchors"]),draft_boundaries=[p["end"] for p in source["phases"]],
                    draft_steps=[s["end"] for p in source["phases"] for s in p["steps"]],proposal=None)

    def read_state(self,path):
        try:
            stored=json.loads(path.read_text()) if path.exists() else None
            if stored is not None and (not isinstance(stored,dict) or type(stored.get("version")) is not int or not isinstance(stored.get("episode"),str)
                                       or not isinstance(stored.get("proposal"),(str,type(None))) or not isinstance(stored.get("phases"),list) or not isinstance(stored.get("anchors"),list)):
                raise ValueError("Invalid annotation state")
        except (ValueError,OSError) as exc:
            raise InvalidDocument(str(path),"$",str(exc)) from exc
        return stored

    def current(self,task,path):
        stored=self.read_state(path)
        source=self.service.adapter.annotation_source(task,stored["episode"] if stored else None)
        validate_source(source)
        doc=stored or self.draft(source)
        validate(doc,source)
        return doc,source

    @contextmanager
    def transaction(self,task,episode=None):
        from .service import Conflict
        path=self.directory/(hashlib.sha256(task.encode()).hexdigest()+".json")
        stored=self.read_state(path)
        source=self.service.adapter.annotation_source(task,stored["episode"] if stored else None)
        validate_source(source)
        doc=stored or self.draft(source)
        validate(doc,source)
        replacement=None
        if episode is not None and episode!=doc["episode"]:
            replacement=self.service.adapter.annotation_source(task,episode)
            validate_source(replacement)
        with self.locked(task) as locked_path:
            if self.read_state(locked_path)!=stored:
                raise Conflict("annotation.version: annotation changed elsewhere")
            yield locked_path,doc,source,replacement

    def proposal_status(self,doc):
        try:
            proposal=self.service.store.get(doc["proposal"]) if doc["proposal"] else None
        except (FileNotFoundError,KeyError):
            return None
        if proposal is None or proposal.status=="applied" and self.service.reverted(proposal):
            return None
        return proposal.status

    def view(self,doc,source):
        return {**source,"proposal_status":self.proposal_status(doc),"annotation":doc,"holds":{p["id"]:evaluate(p,source) for p in doc["phases"]}}

    def get(self,task):
        path=self.directory/(hashlib.sha256(task.encode()).hexdigest()+".json")
        doc,source=self.current(task,path)
        return self.view(doc,source)

    def save(self,path,doc):
        atomic_write(path,json.dumps(doc,allow_nan=False,ensure_ascii=False))

    def edit(self,task,body,author="human",suggested_phase=None):
        from .service import Conflict
        if not isinstance(body.get("episode"),str):
            fail("episode","Expected episode id")
        with self.transaction(task,body["episode"]) as (path,old,source,replacement):
            unknown=set(body)-{"version","episode","phases","anchors","draft_boundaries","draft_steps","proposal"}
            if unknown:
                fail(sorted(unknown)[0],"Unknown annotation field")
            if type(body.get("version")) is not int or body["version"]!=old["version"]:
                raise Conflict("annotation.version: annotation changed elsewhere")
            if not isinstance(body.get("episode"),str):
                fail("episode","Expected episode id")
            if body.get("episode")!=old["episode"]:
                source=replacement
                doc=self.draft(source,old["version"]+1)
            else:
                doc={**old,"phases":copy.deepcopy(body.get("phases")),"anchors":copy.deepcopy(body.get("anchors"))}
                validate(doc,source)
                for anchor in doc["anchors"]:
                    if "display_name" in anchor and not any(old_anchor.get("display_name")==anchor["display_name"] and old_anchor["name"]==anchor["name"] for old_anchor in old["anchors"]):
                        anchor.pop("display_name",None)
                previous=0
                oldstarts={}
                for p in old["phases"]:
                    oldstarts[p["id"]]=previous
                    previous=p["end"]
                previous=0
                for p in doc["phases"]:
                    prior=next((q for q in old["phases"] if q["id"]==p["id"]),None)
                    changed=prior is None or p["id"]==suggested_phase or previous!=oldstarts[p["id"]] or any(p.get(k)!=prior.get(k) for k in ("label","text","end","steps","condition","timeout_s"))
                    if author!="ai" and prior and p["text"]!=prior["text"] and p.get("condition")==prior.get("condition") and p.get("condition_selected") is not True:
                        read_text(p,source)
                    if author=="ai" and p["id"]==suggested_phase:
                        p.pop("condition_selected",None)
                        if any(matches(p["text"],v) for v in VAGUE):
                            p["condition"]=None
                    elif prior and p["text"]==prior["text"] and p.get("condition")==prior.get("condition") and prior.get("condition_selected"):
                        p["condition_selected"]=True
                    elif prior and p["text"]!=prior["text"] and p.get("condition_selected") is not True:
                        p.pop("condition_selected",None)
                    if prior:
                        if p["label"]!=prior["label"]:
                            p.pop("display_label",None)
                        for step in p["steps"]:
                            previous_step=next((q for q in prior["steps"] if q["id"]==step["id"]),None)
                            if previous_step:
                                if any(step[k]!=previous_step[k] for k in ("label","action","object","effector","text")):
                                    step.pop("display_label",None)
                                if any(step[k]!=previous_step[k] for k in ("event","end")):
                                    step.pop("display_event",None)
                    if any(matches(p["text"],v) for v in VAGUE) and not p.get("condition_selected"):
                        p["condition"]=None
                    changed=changed or bool(prior and p.get("condition")!=prior.get("condition"))
                    p["confirmed"]=bool(prior and prior["confirmed"] and not changed)
                    p["author"]=author if changed else prior["author"]
                    p["source_phase"]=prior.get("source_phase",prior["id"]) if prior else p.get("source_phase")
                    if not prior and p["source_phase"] not in {q.get("source_phase",q["id"]) for q in [*old["phases"],*source["phases"]]}:
                        fail("phases.source_phase","Unknown source phase")
                    previous=p["end"]
                doc["version"]+=1
                doc["proposal"]=None
            validate(doc,source)
            self.save(path,doc)
            return self.view(doc,source)

    def confirm(self,task,pid,version):
        from .service import Conflict
        with self.transaction(task) as (path,doc,source,_):
            if type(version) is not int or version!=doc["version"]:
                raise Conflict("annotation.version: annotation changed elsewhere")
            phase=next((p for p in doc["phases"] if p["id"]==pid),None)
            if phase is None:
                fail("phase","Unknown phase")
            condition=phase.get("condition")
            if not condition or not finite(condition.get("limit")) or evaluate(phase,source)["vague"]:
                fail("condition","Choose a measurable condition")
            if not finite(phase.get("timeout_s")) or phase["timeout_s"]<=0:
                fail("timeout_s","Choose a positive time limit")
            if not any(all(s[k].strip() for k in ("effector","action","object")) for s in phase["steps"]):
                fail("steps","Describe at least one step")
            if phase["confirmed"]:
                return self.view(doc,source)
            phase["confirmed"]=True
            doc["version"]+=1
            self.save(path,doc)
            return self.view(doc,source)

    def gate(self,task):
        try:
            view=self.get(task)
        except NotSupported:
            return None
        doc=view["annotation"]
        if not all(p["confirmed"] for p in doc["phases"]):
            return dict(code="annotation_confirm",en="Confirm all demo phases",zh="確認所有示範階段")
        if view["proposal_status"]=="applied":
            return None
        return dict(code="annotation_apply",en="Apply the annotation proposal",zh="套用示範標記提案")

    def redraft(self,task,body):
        from .service import Conflict
        with self.transaction(task) as (path,doc,source,_):
            if "version" in body and body["version"]!=doc["version"]:
                raise Conflict("annotation.version: annotation changed elsewhere")
            pid=body.get("phase")
            if pid is None:
                doc=self.draft(source,doc["version"]+1)
            else:
                phase=next((p for p in doc["phases"] if p["id"]==pid),None)
                if phase is None:
                    fail("phase","Unknown phase")
                phase.pop("condition_selected",None)
                read_text(phase,source)
                phase.update(confirmed=False,author="signals")
                doc["version"]+=1
                doc["proposal"]=None
            validate(doc,source)
            self.save(path,doc)
            return self.view(doc,source)

    def suggest(self,task_id,base_version,phase_id,text,steps,metric,limit):
        view=self.get(task_id)
        doc=view["annotation"]
        phase=next((p for p in doc["phases"] if p["id"]==phase_id),None)
        if phase is None:
            fail("phase","Unknown phase")
        m=next((m for m in view["metrics"] if m["id"]==metric),None)
        if m is None:
            fail("metric","Unknown metric")
        phase.update(text=text,steps=steps,condition=dict(metric=metric,op=m["op"],limit=limit))
        doc["version"]=base_version
        return self.edit(task_id,doc,"ai",phase_id)

    def propose(self,task):
        from .service import Conflict
        from .yamledit import card_replace as replace_block, card_add as add_mapping_field, card_sequence
        with self.transaction(task) as (path,doc,source,_):
            if not all(p["confirmed"] for p in doc["phases"]):
                raise Conflict("Confirm all demo phases")
            if doc["proposal"]:
                try:
                    proposal=self.service.get_proposal(doc["proposal"])
                except (KeyError,FileNotFoundError):
                    proposal=None
                if proposal and proposal["status"]=="pending":
                    return proposal
            old=self.service.read_document(task,"task_card")
            card=old["data"]
            original={p["id"]:p for p in card["phases"]}
            updated=[]
            start=0
            start_event="Episode start"
            fps=source["demo"]["fps"]
            def evidence(value,frame,extra="",src="human"):
                return dict(v=value,src=src,conf="high",ev=f"{source['demo']['label']} frame {frame}, {frame/fps:.3f} s"+extra+("; confirmed on the page" if src=="human" else ""))
            for p in doc["phases"]:
                template=original.get(p["id"]) or original.get(p.get("source_phase"))
                if template is None:
                    fail("source_phase","Unknown source phase")
                result=copy.deepcopy(template)
                if p["id"] not in original:
                    for key in ("contact","required_obs","timeout_s","failure_modes","recovery"):
                        if isinstance(result.get(key),dict) and "src" in result[key]:
                            result[key].update(src="suggested",conf="low")
                m=next(m for m in source["metrics"] if m["id"]==p["condition"]["metric"])
                hold=evaluate(p,source)
                condition=f"{m['label']['en']} {'<=' if m['op']=='le' else '>='} {p['condition']['limit']} {m['unit']}"
                extra=f"; {m['event']['en']}; held in {hold['held']} of {hold['total']} episodes"
                labels={e["id"]:e["label"] for e in source["demo"]["episodes"]}
                if hold["failing"]:
                    extra+="; failed condition: "+", ".join(labels[f["episode"]] for f in hold["failing"])
                extra+="".join("; uncovered claim: "+r["en"] for r in hold["uncovered"])
                result.update(id=p["id"],intent=p["text"],start=evidence(start_event,start),
                              end=evidence(p["steps"][-1]["event"],p["end"]),post=evidence(condition,p["end"],extra,"measured"),
                              steps=[dict(id=p["id"]+"."+s["id"],effector=s["effector"],action=s["action"],object=s["object"],
                                          end=evidence(s["event"],s["end"])) for s in p["steps"]])
                limit=template.get("timeout_s") or {}
                if p["timeout_s"] != limit.get("v") or limit.get("src")!="human":
                    samples=duration_samples(p,doc,source)
                    ev=f"slowest of {len(samples)} successful episodes {max(samples):.1f} s" if samples else f"{source['demo']['label']} operator time limit"
                    result["timeout_s"]=dict(v=p["timeout_s"],src="human",conf="high",ev=ev)
                if "label" in template or p["label"] != p["id"].title():
                    result["label"]=p["label"]
                start=p["end"]
                start_event=p["steps"][-1]["event"]
                updated.append(result)
            text=old["text"]
            if list(original)==[p["id"] for p in updated]:
                for i,p in enumerate(updated):
                    for k in ("intent","start","end","post","steps"):
                        text=replace_block(text,["phases",i,k],p[k])
                    if p.get("timeout_s")!=original[p["id"]].get("timeout_s"):
                        text=add_mapping_field(text,["phases",i],"timeout_s",p["timeout_s"])
                    if "label" in p and p["label"]!=original[p["id"]].get("label"):
                        text=add_mapping_field(text,["phases",i],"label",p["label"])
            else:
                text=replace_block(text,["phases"],updated)
            videos=[dict(kind="video",path=m["file"],sha256=None,fps=fps) for m in source["demo"]["media"]]
            if videos:
                text=card_sequence(text,["demo","sources"],videos,lambda item:item.get("kind")!="video")
                text=replace_block(text,["demo","used_for"],source["demo"]["used_for"])
            check=self.service._check(task,"task_card",text)
            if not check["ok"]:
                fail("proposal",str(check["errors"]))
            for pending in self.service.store.list():
                if pending.task==task and pending.annotation_version is not None and pending.status=="pending":
                    pending.status="conflict"
                    self.service.store.save(pending)
            proposal=self.service._propose(task,"task_card",old,text,"human","Confirmed demo annotation",annotation_version=doc["version"])
            doc["proposal"]=proposal["id"]
            self.save(path,doc)
            return proposal


def duration_samples(phase, doc, source):
    pid=phase.get("source_phase",phase["id"])
    original=next((p for p in source["phases"] if p["id"]==pid),None)
    if not original or phase["id"]!=pid:
        return []
    i=doc["phases"].index(phase)
    j=source["phases"].index(original)
    # A phase's cohort is available only if its source phase was not split
    # and the next source phase has not been absorbed by a merge.
    if sum(p.get("source_phase",p["id"])==pid for p in doc["phases"])!=1:
        return []
    if j+1<len(source["phases"]) and not any(p.get("source_phase",p["id"])==source["phases"][j+1]["id"] for p in doc["phases"][i+1:]):
        return []
    return [v for v in source.get("durations",{}).get(pid,[]) if finite(v)]


def valid_real(value, parts):
    if parts>1:
        return isinstance(value,list) and len(value)==parts and all(finite(v) for v in value)
    return finite(value)


def propose_values(service,task,body):
    from .yamledit import card_replace, card_add, card_sequence, get_at
    view=service.adapter.physical_values(task)
    rows={r["id"]:r for group in view["groups"] for r in group["rows"]}
    selected=body.get("rows")
    real=body.get("real",{})
    if not isinstance(selected,list) or not isinstance(real,dict) or not (selected or real):
        fail("rows","Choose value rows")
    old=service.read_document(task,"task_card")
    text=old["text"]
    card=old["data"]
    changed=False
    for id in [*selected,*[key for key in real if key not in selected]]:
        if not isinstance(id,str) or id not in rows:
            fail("rows","Unknown value row")
        row=rows[id]
        path=row["path"]
        if id in selected and row["state"]=="could_not_read":
            fail("rows","Selected value is unavailable")
        if id in selected and path and row["simulator"] is not None:
            parent=get_at(card,path[:-1])
            value=row["simulator"]
            if finite(value):
                value=float(format(value,".4g"))
            if isinstance(value,list):
                value=" x ".join(format(v,".4g") for v in value)
            parent[path[-1]]=dict(v=value,src="script",conf="high",ev=row["source"])
            text=card_add(text,path[:-1],path[-1],parent[path[-1]])
            changed=True
        if id in selected and row.get("dr") and row["simulator"] is not None:
            dr=card["dr"]
            descriptor=row["dr"]
            param=descriptor["param"]
            index=next((i for i,x in enumerate(dr["items"]) if x["param"]==param),None)
            item=None if index is None else dr["items"][index]
            if item is None:
                item=dict(param=param,dist=descriptor["dist"],perturbs_pose=descriptor["perturbs_pose"])
                dr["items"].append(item)
            item.update(range=row["simulator"],src="script",conf="high",ev=row["source"])
            text=card_replace(text,["dr","items",index],item) if index is not None else card_sequence(text,["dr","items"],[item],lambda v:True,last=True)
            prefix=descriptor.get("remove_not_randomized_prefix")
            if prefix:
                text=card_sequence(text,["dr","not_randomized"],[],lambda v:not v.startswith(prefix))
            changed=True
        if id in real:
            rval=real[id]
            if not path or not isinstance(rval,dict) or not valid_real(rval.get("value"),row.get("real_parts",1)) or rval.get("unit")!=row["unit"] or not isinstance(rval.get("evidence"),str) or not rval["evidence"].strip():
                fail("real."+id,"Expected finite value, compatible unit and evidence")
            get_at(card,path[:-1])[path[-1]+"_real"]=dict(v=rval["value"],unit=rval["unit"],src="measured",conf="high",ev=rval["evidence"])
            text=card_add(text,path[:-1],path[-1]+"_real",get_at(card,path[:-1])[path[-1]+"_real"])
            changed=True
    if not changed:
        fail("rows","No writable values selected")
    check=service._check(task,"task_card",text)
    if not check["ok"]:
        fail("proposal",str(check["errors"]))
    return service._propose(task,"task_card",old,text,"human","Simulator values")
