from __future__ import annotations

from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("episode_integrity")
class CameraFiles(BaseCheck):
    name = "camera_files"
    label, plain = "影片齊全", "宣告的每支相機都有影片，幀數和關節資料一致"
    codes = ("camera.missing", "camera.undeclared", "camera.frame_count")
    keys = {"video_frame_diff": ("容許差幾幀", "≤", "幀")}

    def find(self, ep, m):
        out = [Finding("camera.missing", f"camera:{c}", "declared in the dataset, no video file")
               for c in ep.declared_cameras if c not in ep.videos and ep.used("cameras", c)]
        out += [Finding("camera.undeclared", f"camera:{c}", "video on disk, not declared in the dataset")
                for c in ep.videos if c not in ep.declared_cameras and ep.used("cameras", c)]
        for c in ep.videos:
            if ep.used("cameras", c) and abs(ep.camera(c).frames - len(ep.t)) > self.th("video_frame_diff"):
                out.append(Finding("camera.frame_count", f"camera:{c}", f"{ep.camera(c).frames} video frames for {len(ep.t)} state frames"))
        return out
