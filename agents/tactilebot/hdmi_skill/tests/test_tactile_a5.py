"""CPU checks for the v5.1 A5 port and its collection gate."""
import pickle
import random
from types import SimpleNamespace as NS

import h5py
import numpy as np
import pytest
import torch

from hdmi_skill import __main__ as cli
from hdmi_skill.collect.noise import Noise
from hdmi_skill.collect.tactile_gate import check
from hdmi_skill.record.capture import Capture, validate
from hdmi_skill.record.encode import imprint_stats
from hdmi_skill.record.tactile_a5 import OpticalCopy, RecorderTactile, depth_image


class TaximTorch:
    def __init__(self, **kwargs):
        self.calls = 0

    def render_direct(self, height_mm):
        self.calls += 1
        return (200 + height_mm[:, None] * 50).clamp(0, 255).expand(-1, 3, -1, -1)


class Optical:
    def optical_simulation(self):
        height_mm = self.sensor._data.output["height_map"]
        self.tactile_rgb_img[:] = self._taxim.render_direct(height_mm).movedim(1, 3)
        return self.tactile_rgb_img


class Marker:
    def draw_markers(self, marker_uv, img_w, img_h):
        mask = torch.full((img_h, img_w), 255.)
        x, y = np.rint(marker_uv[0]).astype(int)
        mask[y, x] = 0
        return mask + torch.rand_like(mask) * 0


class Sensor:
    @property
    def data(self):
        pytest.fail("lazy sensor getter accessed")

    def update(self, *args, **kwargs):
        pytest.fail("native sensor updated")

    @staticmethod
    def _as_uint8_rgb(image):
        return image.round().clamp(0, 255).to(torch.uint8)

    def _update_marker_rgb(self):
        out = self._data.output
        mask = self.marker_motion_simulator.draw_markers(out["marker_motion"][0, 1].cpu().numpy(), 9, 9)
        out["marker_rgb"][:] = (out["tactile_rgb"] * mask[..., None] / 255).round().to(torch.uint8)


class GelModel:
    def transform_world_to_camera_frame(self, vertices):
        self.gelpad_obj.constraint.aim_positions[:] = 3  # recorder copy only
        return vertices.clone()

    def gen_marker_uv(self, points):
        return points[:, :2] / points[:, 2:] * .05 + 4


def make_pad():
    vertices = np.array([[-1., -1., .014], [1., -1., .014], [1., 1., .014], [-1., 1., .014]])
    constraint = NS(attachment_offsets=np.zeros((3, 3)), aim_positions=np.zeros((3, 3)))
    model = GelModel()
    model.gelpad_obj = NS(constraint=constraint)
    model.reference_surface_vertices_camera = torch.tensor(vertices)
    model.vertices_on_surface = np.arange(4)
    model.faces_on_surfaces = np.array([[0, 1, 2], [0, 2, 3]])
    model.marker_surf_idx = np.array([[0, 1, 2], [0, 2, 3]])
    model.marker_weight = np.full((2, 3), 1 / 3)
    model.camera_intrinsic = np.eye(3)
    sensor = Sensor()
    sensor.cfg = NS(sensor_camera_cfg=NS(clipping_range=(.008, .1)), gelpad_dimensions=NS(height=.003))
    sensor._timestamp_last_update = torch.tensor([1.])
    sensor._data = NS(output={"marker_rgb": torch.ones((1, 9, 9, 3), dtype=torch.uint8)})
    optical = Optical()
    optical.cfg = NS(calib_folder_path="unused", taxim_parameters={})
    optical._taxim = TaximTorch()
    optical._device = "cpu"
    optical.tactile_rgb_img = torch.zeros((1, 9, 9, 3))
    sensor.optical_simulator = optical
    marker = Marker()
    marker.cfg, marker._device, marker.marker_motion_sim = NS(), "cpu", model
    sensor.marker_motion_simulator = marker
    return NS(sensor=sensor, _gel_geometry=lambda: NS(positions=lambda: NS(view=lambda: vertices))), vertices


def rng_snapshot():
    return pickle.dumps((random.getstate(), np.random.get_state(), torch.get_rng_state().numpy()))


def test_rest_relative_optics_show_deformation_without_touching_sensor_or_rng():
    pad, vertices = make_pad()
    rng = rng_snapshot()
    optics = OpticalCopy(pad.sensor, compare_reference=True)
    rest = optics.sample(pad)
    # This region is still farther than nominal near + gel height after compression.
    vertices[:2, 2] -= .0007
    loaded = optics.sample(pad)
    assert rest["reference_difference_dn"] == [0, 0]
    assert min(loaded["reference_difference_dn"]) > 1
    assert not np.array_equal(rest["rgb_marker"], loaded["rgb_marker"])
    assert rng_snapshot() == rng
    assert pad.sensor.optical_simulator._taxim.calls == 0
    assert not pad.sensor.optical_simulator.tactile_rgb_img.any()
    assert (pad.sensor._data.output["marker_rgb"] == 1).all()
    assert pad.sensor._timestamp_last_update.item() == 1
    assert not pad.sensor.marker_motion_simulator.marker_motion_sim.gelpad_obj.constraint.aim_positions.any()
    assert vertices[0, 2] == pytest.approx(.0133)


def test_depth_raster_perspective_and_background():
    xyz = np.array([[0, 0, 1.], [4, 0, 2.], [0, 4, 2.]])
    depth = depth_image(xyz, [[0, 1, 2]], lambda points: points[:, :2] / points[:, 2:], 4, 4, np.inf)
    assert depth[0, 1] == pytest.approx(4 / 3)
    assert np.isinf(depth[3, 3])


def test_30_hz_holds_samples_and_publishes_both_pads_atomically():
    left, vertices = make_pad()
    right, _ = make_pad()
    task = NS(_tactile_manager=NS(tactiles={"left_tactile": left, "right_tactile": right}))
    recorder = RecorderTactile()
    for tick in range(1, 14):
        recorder.sample(task, tick, 1 / 120)
        assert recorder.source_tick == 1 + 4 * ((tick - 1) // 4)
    images = recorder.images
    vertices[0, 2] -= .0004

    def broken(pad):
        raise ValueError("bad geometry")

    recorder.copies["right"].sample = broken
    with pytest.raises(ValueError, match="bad geometry"):
        recorder.sample(task, 17, 1 / 120)
    assert recorder.images is images and recorder.source_tick == 13


def collect_capture(path, *, constant=False, contact=True):
    config = {"camera_brightness_gain": [1., 1.], "camera_rgb_sigma_dn": 1., "tactile_rgb_sigma_dn": 4.}
    capture = Capture(path, Noise(2100000000, config, True, stream=8002))
    left, left_vertices = make_pad()
    right, right_vertices = make_pad()
    camera = NS(_data=NS(output={"rgb": np.zeros((1, 9, 9, 3), dtype=np.uint8)}),
                _timestamp_last_update=np.array([0.]))
    task = NS(_tactile_manager=NS(tactiles={"left_tactile": left, "right_tactile": right}),
              _camera_manager=NS(cameras={"head": camera, "wrist": camera}))
    data = NS(joint_pos=np.zeros((1, 9)), joint_pos_target=np.zeros((1, 9)))
    robot = NS(_arm_ids=np.arange(7), _gripper_ids=np.arange(7, 9), robot=NS(data=data))
    backend = NS(task=task, robot=robot, dt=1 / 120, p=np.zeros(3), R=np.eye(3))
    for tick in range(2, 26, 2):
        if not constant:
            left_vertices[:2, 2] = right_vertices[:2, 2] = .014 - tick * .00004
        capture.capture(backend, dict(tick=tick, phase="fh_insert" if contact else "fh_unload",
                                      hand_world_m_wxyz=np.zeros(7), tared_wrench=np.zeros(6),
                                      pad_wrench_tared_world_N_Nm=np.zeros((2, 6))))
    capture.finish()
    validate(path)


def test_collect_hdf5_holds_jpeg_and_deduplicates_clean_source_ticks(tmp_path):
    path = tmp_path / "episode.hdf5"
    collect_capture(path)
    with h5py.File(path, "r") as file:
        assert file.attrs["tactile_hz"] == 30
        for side in ("left", "right"):
            pad = file[f"tactile/{side}_tactile"]
            assert pad["source_tick"][:4].tolist() == [2, 2, 6, 6]
            assert pad["age_ticks"][:4].tolist() == [0, 2, 0, 2]
            np.testing.assert_allclose(pad["age_s"][:4], np.array([0, 2, 0, 2]) / 120)
            np.testing.assert_allclose(pad["source_time_s"][:4], np.array([2, 2, 6, 6]) / 120)
            np.testing.assert_array_equal(pad["rgb_marker"][0], pad["rgb_marker"][1])
    gate = check(path)
    assert gate["passed"]
    for stats in gate["sides"].values():
        assert stats["distinct"] == stats["total"] == 6
        assert stats["max_age_s"] == pytest.approx(2 / 120)


@pytest.mark.parametrize("failure", ["duplicate", "no_contact", "stale", "wrong_source_time"])
def test_gate_fails_closed(tmp_path, failure):
    path = tmp_path / "episode.hdf5"
    collect_capture(path, constant=failure == "duplicate", contact=failure != "no_contact")
    with h5py.File(path, "r+") as file:
        pad = file["tactile/right_tactile"]
        if failure == "stale":
            pad["source_tick"][-2:] = 16
            pad["source_time_s"][-2:] = 16 / 120
            pad["age_ticks"][-2:] = [6, 8]
            pad["age_s"][-2:] = np.array([6, 8]) / 120
        if failure == "wrong_source_time":
            pad["source_time_s"][-1] = 0.
    result = check(path)
    assert result["passed"] is False
    if failure == "duplicate":
        assert [pad["distinct"] for pad in result["sides"].values()] == [1, 1]
    if failure in ("stale", "wrong_source_time"):
        assert result["sides"]["left"]["passed"] is True
        assert result["sides"]["right"]["age_pass"] is False


def test_collect_returns_nonzero_and_journals_invalid_episode(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "RUNS", tmp_path)
    monkeypatch.setattr(cli.pins, "check", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda *a, **kw: "revision")

    def invoke(attempt, command, log):
        result = attempt / "episode/results.json"
        result.parent.mkdir()
        cli.write(result, [{"outcome": "seated", "truth_seated": True}])
        collect_capture(attempt / "dataset/hdf5/1.hdf5", constant=True)
        return 0

    monkeypatch.setattr(cli, "invoke", invoke)
    assert cli.main(["collect", "--episodes", "1", "--out", "gate"]) == 1
    row = cli.read(tmp_path / "gate/episodes.jsonl")
    assert row["tactile_fresh"] is False and row["finished"] is False
    assert row["tactile_freshness"]["sides"]["left"]["distinct"] == 1
    assert row["seated"] is True


def test_imprint_gate_rejects_marker_only_changes_and_requires_both_pads():
    differences = np.full((4, 2, 2), 2.)
    assert imprint_stats(differences)["passed"]
    differences[:2, 1, 1] = 0.
    assert imprint_stats(differences)["passed"] is False
