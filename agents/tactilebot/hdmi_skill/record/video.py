"""Video-only sampler, independent of the collection dataset and sensor caches."""
import functools

import cv2
import h5py
import numpy as np

from ..common import ACT, load
from . import CONTACT_PHASES, SIDES
from .capture import IMAGE_KEYS

SAMPLE_HZ = 12
CAMERA_NAMES = ("head", "wrist", "tactile_left", "tactile_right")
SOURCE_KEYS = tuple(key.rsplit("/", 1)[0] + "/source_time_s" for key in IMAGE_KEYS)
ACT_KEYS = ("head", "wrist")


def camera_frames(cameras, dt):
    return tuple(cameras.images[key].copy() for key in ACT_KEYS), [cameras.render_tick * dt] * 2


def tap_source(source, capture):
    """Observe the raw buffers after a successful evaluator query."""
    original = source.observer
    capture.source = source

    def observer(sequence, *args, **kwargs):
        query = original(sequence, *args, **kwargs)

        def tapped():
            result = query()
            if capture.error is None:
                try:
                    capture.latest = camera_frames(source.cameras, float(sequence.b.task.cfg.sim.dt))
                except Exception as error:
                    capture.error = type(error).__name__
            return result

        return tapped

    source.observer = observer


class VideoCapture:
    def __init__(self, path, *, mode):
        self.path = path
        self.mode = mode
        self.source = None
        self.handover = {}
        self.latest = None
        self.cameras = None
        self.tactile = None
        self.imprint = None
        self.file = None
        self.frames = 0
        self.next_tick = 0
        self.error = None

    def scene_setup(self, function):
        @functools.wraps(function)
        def setup(task, *args, **kwargs):
            result = function(task, *args, **kwargs)
            try:
                observer = load("_hdmi_video_observer", ACT / "observer_obsfix.py")
                _, cameras, _, _ = observer.collection_modules()
                self.cameras = cameras.RecorderCameras(task)
            except Exception as error:
                self.error = type(error).__name__
            return result

        return setup

    def install(self):
        from fh_diag_log import DiagnosticLog

        original = DiagnosticLog.capture

        def capture(log, backend, *args, **kwargs):
            result = original(log, backend, *args, **kwargs)
            if self.error is None:
                try:
                    self.sample(backend.task, log.rows[-1], backend.dt)
                except Exception as error:
                    self.error = type(error).__name__
            return result

        DiagnosticLog.capture = capture

    def sample(self, task, row, dt):
        tick = int(row["tick"])
        if tick < self.next_tick:
            return
        native_exit = (self.mode == "act_only" and self.latest is not None
                       and row["phase"] not in CONTACT_PHASES)
        if self.mode is None or self.handover.get("handover_sim_s") is not None or native_exit:
            self.render(task, tick, dt)
        # Rollouts start at the first available policy observation.
        if self.latest is None:
            return
        cameras, camera_times = self.latest
        if self.tactile is None:
            from .tactile_a5 import RecorderTactile

            self.tactile = RecorderTactile(compare_reference=self.mode is None)
        self.tactile.sample(task, tick, dt)
        pads = [self.tactile.images[side] for side in SIDES]
        if self.mode is None and row["phase"] in CONTACT_PHASES:
            self.imprint = [pad["reference_difference_dn"] for pad in pads]
        else:
            self.imprint = None
        images = (*cameras, *(pad["rgb_marker"] for pad in pads))
        times = camera_times + [self.tactile.source_tick * dt] * len(pads)
        self.append(tick * dt, row["phase"], images, times)
        self.next_tick = tick + round(1 / (SAMPLE_HZ * dt))

    def render(self, task, tick, dt):
        # After deploy hands over there are no further ACT queries. Reuse its
        # already-initialized camera products.
        source = self.source if self.mode is not None else self
        sim = task.sim
        setting = "/app/player/playSimulations"
        previous = sim.get_setting(setting)
        try:
            sim.set_setting(setting, False)
            # RecorderCameras.sample updates render meshes at dt=0 and calls
            # SimulationContext.render(), whose Kit update also disables physics.
            source.cameras.sample(task, tick, dt)
        finally:
            sim.set_setting(setting, previous)
        self.latest = camera_frames(source.cameras, dt)

    def append(self, time, phase, images, source_times):
        if self.file is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.file = h5py.File(self.path, "x")
            for key in IMAGE_KEYS:
                self.file.create_dataset(key, shape=(0,), maxshape=(None,),
                                         dtype=h5py.vlen_dtype(np.dtype("uint8")))
            for key in ("time_s", *SOURCE_KEYS):
                self.file.create_dataset(key, shape=(0,), maxshape=(None,), dtype="f8")
            self.file.create_dataset("phase", shape=(0,), maxshape=(None,), dtype="S64")
            if self.mode is None:
                self.file.create_dataset("tactile/imprint_difference_dn", shape=(0, 2, 2),
                                         maxshape=(None, 2, 2), dtype="f8")
        fields = {"time_s": time, "phase": phase.encode()}
        if self.mode is None:
            fields["tactile/imprint_difference_dn"] = (self.imprint if self.imprint is not None
                                                       else np.full((2, 2), np.nan))
        fields.update(zip(SOURCE_KEYS, source_times, strict=True))
        for key, rgb in zip(IMAGE_KEYS, images, strict=True):
            ok, jpeg = cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if not ok:
                raise ValueError("video JPEG encoding failed")
            fields[key] = jpeg
        for key, value in fields.items():
            dataset = self.file[key]
            dataset.resize(self.frames + 1, axis=0)
            dataset[self.frames] = value
        self.frames += 1

    def finish(self):
        try:
            if self.cameras is not None:
                self.cameras.close()
        except Exception as error:
            self.error = type(error).__name__
        finally:
            if self.file is not None:
                with self.file as file:
                    file.attrs.update(complete=self.frames >= 2 and self.error is None,
                                      capture_error=self.error or "")
                self.file = None
