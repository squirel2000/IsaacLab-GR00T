"""Outlines of the hand, the pouch and the tray for the images of S0, S1, S2, S6 and S7.

They are written offline by openarm_agent.verify.packing_overlays. Without that file the images are shown plain. An
entry whose image has changed since is ignored.
"""
import json

from ..adapter import InvalidDocument
from ..model import validate_overlay

SCHEMA = "overlays@1"


class Overlays:
    def __init__(self, analysis, file):
        self.a, self.file, self.data = analysis, file, {}
        if file is None or not file.is_file():
            return
        name = analysis.source(file)[0]["file"]
        try:
            self.data = json.loads(file.read_text())
        except (OSError, ValueError) as exc:
            raise InvalidDocument(name, "$", str(exc)) from exc
        if not isinstance(self.data, dict) or self.data.get("schema") != SCHEMA:
            raise InvalidDocument(name, "schema", f"Expected {SCHEMA}")
        for key, kind in (("episode", str), ("phases", dict), ("visibility", list), ("images", dict), ("poses", list)):
            if not isinstance(self.data.get(key), kind):
                raise InvalidDocument(name, key, "Expected text" if kind is str else "Expected mapping" if kind is dict else "Expected list")
        for key in ("phases", "visibility", "images", "poses"):
            entries = self.data[key]
            for index, entry in entries.items() if isinstance(entries, dict) else enumerate(entries):
                needed = {"bytes": int, "overlay": dict} | ({} if key == "images" else {"file": str}) | (
                    {"second": (int, float), "camera": str} if key in ("phases", "visibility") else {})
                for field, kind in needed.items():
                    if not isinstance(entry, dict) or not isinstance(entry.get(field), kind):
                        raise InvalidDocument(name, f"{key}[{index}].{field}", "Missing or wrong type")
                try:
                    validate_overlay(entry["overlay"], f"{key}[{index}].overlay")
                except ValueError as exc:
                    raise InvalidDocument(name, str(exc).removeprefix("Invalid "), "Invalid value") from exc

    def source(self):
        return self.a.source(self.file) if self.data else []

    def path(self, entry):
        """The image an entry was drawn on, or None if it is gone or was replaced."""
        path = self.a.resolve_path("overlays", entry["file"])
        return path if path.is_file() and path.stat().st_size == entry["bytes"] else None

    def image(self, path):
        entry = self.data.get("images", {}).get(self.a.source(path)[0]["file"])
        return entry["overlay"] if entry and path.is_file() and path.stat().st_size == entry["bytes"] else None

    def phase(self, episode, phase):
        """((video, second), camera, overlay) of a phase, if the outlines belong to this episode."""
        entry = self.data.get("phases", {}).get(phase) if self.data.get("episode") == episode else None
        path = self.path(entry) if entry else None
        return ((path, entry["second"]), entry["camera"], entry["overlay"]) if path else None

    def visibility(self, episode):
        """[(entry, (video, second))] for S1."""
        entries = self.data.get("visibility", []) if self.data.get("episode") == episode else []
        return [(e, (p, e["second"])) for e in entries if (p := self.path(e))]

    def poses(self, slot):
        """[(entry, capture)] of perceived against actual poses, for the component that measured them."""
        return [(e, p) for e in self.data.get("poses", []) if e.get("component") == slot and (p := self.path(e))]
