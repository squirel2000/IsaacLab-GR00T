"""把 `curation/` 的檢查登記成品質檢查元件的內建檢查；流程編輯、門檻、放行與報告都照原本的方式運作。

`curation/` 與 IsaacLab-GR00T `agents/databot/curation/` 是同一份程式：本機驗證過的，就是這裡執行的。要改檢查請改那邊，
再執行 `component/install.py`。這個檔案只做平台與 `curation/` 之間的轉接。
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Callable, Mapping
from typing import Any

from .curation import policy as P
from .curation.checks.base import record
from .curation.checks.registry import get_check_by_name
from .curation.config_utils import apply_scenario, load_config
from .curation.mcap_utils import ACTION, STATE, Capture, build_episode, declared_fields, problems
from .curation.reports import plain

CONFIG = load_config()
RULES = CONFIG.policy["checks"]
NAMES: list[str] = [n for names in CONFIG.process.values() for n in names]
THRESHOLDS: dict[str, float] = dict(CONFIG.thresholds)
NOT_RUN = ("NOT_RUN", None, {})
TOPICS = (STATE, ACTION)  # 只需要這兩個 topic；末端位置沒有也能檢查


def specs(check_spec: Callable[..., Any], param_spec: Callable[..., Any]) -> tuple[Any, ...]:
    """這些檢查的 `CheckSpec`，順序與 `configs/check_process.yaml` 相同。"""
    def fn(name: str) -> Callable[..., Any]:
        return lambda episode, config: episode["curation"].outcome(name, config)

    return tuple(check_spec(c.name, c.category, fn(c.name), global_keys=tuple(c.keys), label=c.label, plain=c.plain,
                            params=tuple(param_spec(k, label, "global", op, unit)
                                         for k, (label, op, unit) in c.keys.items()))
                 for c in map(get_check_by_name, NAMES))


class _Mp4:
    """RAW 的 mp4；第一次有檢查要看畫面時才讀。"""

    def __init__(self, read: Callable[[str], bytes], key: str) -> None:
        self.read, self.key = read, key

    def read_frames(self):
        import cv2

        fd, path = tempfile.mkstemp(suffix=".mp4")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(self.read(self.key))
            cap = cv2.VideoCapture(path)
            while True:
                ok, x = cap.read()
                if not ok:
                    return
                yield x
        finally:
            os.unlink(path)


class Curation:
    """一個 episode 的檢查。每項檢查第一次被問到時才執行，前面的組不通過就不會白算後面的影片。"""

    def __init__(self, data: bytes, inputs: Mapping[str, Any], episode_id: str, read: Callable[[str], bytes],
                 enabled: list[str]) -> None:
        self.enabled = [n for n in enabled if n in NAMES]
        self.done: set[str] = set()
        self.partly: dict[str, list[str]] = {}  # 有執行，但其中一部分條件不足而沒有檢查
        self.cfg = CONFIG
        self.error: str | None = None
        try:
            key = inputs.get("raw_manifest_path")
            manifest = json.loads(read(key)) if key else {}
            index = (inputs.get("session") or {}).get("episode_index")
            self.error = "；".join(problems(manifest, index, CONFIG.scenarios)) or None
            if self.error is None:
                self._build(data, inputs, episode_id, read, manifest, index)
        except Exception:  # noqa: BLE001 - 讀不出來的集由審核員處理，不當成資料不能用
            logging.getLogger(__name__).warning("資料清洗：無法讀取這一集", exc_info=True)
            self.error = "無法從 MCAP 與 manifest.json 讀出這一集，詳見執行紀錄"

    def _build(self, data: bytes, inputs: Mapping[str, Any], episode_id: str, read: Callable[[str], bytes],
               manifest: dict[str, Any], index: int | None) -> None:
        d = declared_fields(manifest, index, CONFIG.scenarios)
        listed = next((list(e.get("videos") or {}) for e in manifest.get("episodes") or []
                       if e.get("episode_index") == index), None)
        videos = {c: _Mp4(read, k) for c, k in (inputs.get("raw_videos") or {}).items()}
        # 從網頁匯入時，平台的 session_id 是資料夾名稱；MCAP 事件裡的是錄製時的 session_id，只有 manifest.json 知道
        session = {**(inputs.get("session") or {}), "session_id": manifest.get("session_id")}
        self.ep = build_episode(Capture(data, "RAW MCAP"), session, videos, listed,
                                uid=str(episode_id), setup=d.get("camera_setup"), source=d.get("source"),
                                use=d.get("use"), mounts=d.get("camera_mounts"))
        apply_scenario(self.ep.card, CONFIG.scenarios, d.get("scenario"))
        self.r = record(self.ep)

    def header(self) -> dict[str, Any]:
        """這一集的長度與任務，給結果摘要用；平台自己只讀得出 OpenArm 的。"""
        if self.error:
            return {}
        t = self.ep.t
        return {"timestamp": t.tolist(), "frames": len(t), "duration_s": round(float(t[-1]), 3),
                "task_index": self.ep.ref["task_index"], "task_text": self.ep.task}

    def _measure(self, name: str) -> None:
        if name in self.done:
            return
        self.done.add(name)
        before = {*self.r["skipped"]}
        check = get_check_by_name(name)(self.cfg)
        check.measure(self.ep, self.r)
        if CONFIG.baseline:
            check.judge_group(self.r, CONFIG.baseline)
        self.partly[name] = [v for k, v in self.r["skipped"].items() if k not in before and k != name]

    def outcome(self, name: str, config: Mapping[str, Any]) -> tuple[str, str | None, dict[str, Any]]:
        """(結果, 狀態, 數值)，格式同其他內建檢查。"""
        if self.error:  # 只由第一項檢查回報一次，整集隔離等人處理
            return (P.NEVER, P.STATUS[P.NEVER], {}) if name == self.enabled[0] else NOT_RUN
        self.cfg = CONFIG.with_thresholds(config)
        for n in self.enabled:  # 會停用手臂的檢查先做：已停用的手臂不再判其他問題
            if any(RULES[c].get("fix") for c in get_check_by_name(n).codes):
                self._measure(n)
        self._measure(name)
        if name in self.r["skipped"]:
            return NOT_RUN
        verdict = P.decide({**self.r, "findings": self._mine(name)}, CONFIG.policy)["verdict"]
        numbers = {k: plain(self.r["metrics"][k]) for k in self.r["measured"][name]}
        return verdict, P.STATUS[verdict], {k: v for k, v in numbers.items() if isinstance(v, int | float)}

    def _mine(self, name: str) -> list[dict[str, str]]:
        def limb(f: dict[str, str]) -> str:
            return f["scope"].removeprefix("limb:")

        dropped = {limb(f) for f in self.r["findings"] if RULES[f["check"]].get("fix")}
        return [f for f in self.r["findings"] if f["check"] in get_check_by_name(name).codes
                and (limb(f) not in dropped or RULES[f["check"]].get("fix"))]

    def notes(self, name: str) -> dict[str, Any]:
        """寫進這項結果的說明；`final` 表示永遠不能用，不等人放行。"""
        if self.error:
            return ({"error": self.error} if name == self.enabled[0]
                    else {"executed": False, "note": "這一集無法讀取，原因見第一項檢查"})
        if name in self.r["skipped"]:
            return {"executed": False, "note": self.r["skipped"][name]}
        mine, gaps = self._mine(name), self.partly.get(name)
        note = {"note": "部分沒有檢查：" + "；".join(dict.fromkeys(gaps))} if gaps else {}
        if not mine:
            return note
        texts = [f"{RULES[f['check']]['zh']}（{f['scope'].partition(':')[2] or '整集'}）：{f['detail']}" for f in mine]
        return {**note, "text": "；".join(texts), "findings": mine,
                "final": any(RULES[f["check"]]["verdict"] == P.NEVER for f in mine)}

    def summary(self) -> dict[str, Any]:
        """給 VALIDATED 與訓練匯出：這一集哪些手臂與鏡頭不能拿去訓練。"""
        if self.error:
            return {"error": self.error, "versions": CONFIG.versions}
        d = P.decide(self.r, CONFIG.policy)
        return {"drop_limbs": d["drop_limbs"], "drop_cameras": d["drop_cameras"],
                "moving_frames": self.r["metrics"].get("moving_frames"), "skipped": self.r["skipped"],
                "card": self.ep.card, "versions": CONFIG.versions}
