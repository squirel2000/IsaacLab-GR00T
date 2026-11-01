import math

import numpy as np
import perturb as P


def test_conditions_defined():
    assert set(P.CONDITIONS) == {"C0", "C1", "C2", "C3", "C4"}
    assert P.CONDITIONS["C0"] == {}


def test_occlude_zeroes_box_only():
    img = np.full((10, 20, 3), 255, np.uint8)
    out = P.occlude(img, (0.0, 0.5, 0.0, 0.5))
    assert out[:5, :10].max() == 0 and out[5:, :].min() == 255 and out[:, 10:].min() == 255
    assert img.min() == 255  # input untouched


def test_degrade_keeps_shape_and_blocks():
    img = np.arange(16, dtype=np.uint8).reshape(4, 4, 1)
    out = P.degrade(img, 2)
    assert out.shape == img.shape
    assert out[0, 0, 0] == out[1, 1, 0] == img[0, 0, 0]


def test_latency_buffer_delays_one_step():
    buf = P.LatencyBuffer(1)
    assert buf.push("a") == "a"   # first frame has no history: repeat it
    assert buf.push("b") == "a"
    assert buf.push("c") == "b"
    buf.reset()
    assert buf.push("d") == "d"


def test_widen_noise_scalar_and_range():
    vec, euler = P.widen_noise([0.02, [0.0, 0.01], 0.0], [0.0, 0.0, 0.1],
                               [0.004, 0.004, 0.0], [0.0, 0.0, math.radians(5)])
    assert vec[0] == 0.024 and vec[1] == [-0.004, 0.014] and vec[2] == 0.0
    assert abs(euler[2] - (0.1 + math.radians(5))) < 1e-12


def test_unsupported_condition_reported_na():
    ok, why = P.condition_support("C3", "insert_hole")
    assert ok is False and "clearance" in why
    assert P.condition_support("C1", "lift_can") == (True, "")


def test_reset_scoped_noise_only_widens_inside_reset():
    seen = []

    class Base:
        def create_noise(self, vec=[0.0, 0.0, 0.0], euler=[0.0, 0.0, 0.0]):
            seen.append((list(vec), list(euler)))

    class Task(Base):
        def _reset_actors(self):
            self.create_noise([0.02, 0.0, 0.0])

        def pre_move(self):
            self.create_noise([0.001, 0.0, 0.0])

    P.install_reset_scoped_noise(Base, Task, [0.004, 0.004, 0.0], [0.0, 0.0, 0.1])
    t = Task()
    t._reset_actors()
    t.pre_move()
    assert seen[0] == ([0.024, 0.004, 0.0], [0.0, 0.0, 0.1])
    assert seen[1] == ([0.001, 0.0, 0.0], [0.0, 0.0, 0.0])


def test_reset_scoped_noise_logs_each_widened_placement(capsys):
    class Base:
        def create_noise(self, vec=[0.0, 0.0, 0.0], euler=[0.0, 0.0, 0.0]):
            return None

    class Task(Base):
        def _reset_actors(self):
            self.create_noise([0.02, 0.0, 0.0])

        def pre_move(self):
            self.create_noise([0.001, 0.0, 0.0])

    P.install_reset_scoped_noise(Base, Task, [0.004, 0.004, 0.0], [0.0, 0.0, 0.1])
    t = Task()
    t._reset_actors()
    t.pre_move()
    t._reset_actors()
    out = capsys.readouterr().out
    assert out.count("[TactileBot] C2 widened placement noise") == 2   # only the two placements
