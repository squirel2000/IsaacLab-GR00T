import numpy as np
from openarm_agent.diag.diagnostics import project, serial, PickTrace


def test_project_visibility():
    cap = {'left_K': np.array([[100, 0, 50], [0, 100, 40], [0, 0, 1]]),
           'left_pos_w': np.zeros(3), 'left_quat_w_ros': np.array([1, 0, 0, 0]),
           'left_rgb': np.zeros((80, 100, 3), dtype=np.uint8)}
    assert project([0, 0, 1], cap)['uv'] == [50, 40]
    assert project([0, 0, 1], cap)['inside']
    assert not project([0, 0, -1], cap)['inside']
    assert not project([2, 0, 1], cap)['inside']


def test_inactive_trace_never_reads_backend(tmp_path):
    trace = PickTrace(tmp_path, None, None)
    trace.begin(3400, None)
    trace.sample()
    assert list(tmp_path.iterdir()) == []
    assert serial(np.array([1, 2])) == [1, 2]


def test_raw_dump_does_not_change_estimation(monkeypatch):
    from openarm_agent.perception.live import LivePerception
    from openarm_agent.diag import diagnostics as diagnostics

    cap = {'left_rgb': np.zeros((8, 8, 3), dtype=np.uint8),
           'left_depth': np.ones((8, 8), dtype=float),
           'left_K': np.array([[100., 0, 4], [0, 100, 4], [0, 0, 1]]),
           'left_pos_w': np.zeros(3), 'right_pos_w': np.array([.12, 0, 0]),
           'left_quat_w_ros': np.array([1., 0, 0, 0]),
           'gt_mug_pos_w': np.zeros(3), 'gt_mug_quat_w': np.array([1., 0, 0, 0])}

    class Backend:
        def capture_perception(self):
            return cap

    class Sam:
        def segment(self, rgb, prompt):
            return np.ones((8, 8), dtype=bool), {'found': True, 'score': .8}

    saved = []
    monkeypatch.setattr(diagnostics, 'dump_perception', lambda *args: saved.append(args))
    normal = LivePerception(Backend(), Sam())
    debug = LivePerception(Backend(), Sam(), debug_perception='unused')
    debug.debug_context = {'seed': 3400}
    rows, _ = normal.raw(('mug',))
    debug_rows, _ = debug.raw(('mug',))
    assert rows == debug_rows
    assert len(saved) == 1
    detail = saved[0][4][0]
    assert detail['points_before'] == 64
    assert detail['points_after'] == detail['estimate']['n_points']
    assert normal.calls == debug.calls == 1


def test_offline_tools_require_gt_opt_in(monkeypatch, tmp_path):
    import importlib
    import pytest

    for name in ['sam3_sweep', 'analyze', 'report']:
        module = importlib.import_module('openarm_agent.diag.' + name)
        monkeypatch.setattr('sys.argv', [name, str(tmp_path / 'does-not-exist')])
        with pytest.raises(SystemExit) as exc:
            module.main()
        assert exc.value.code == 2
