import copy
import json
import ast
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates.skill_s3ctl_analyze import analyze_pair, main
from hdmi_gates.skill_s3ctl_queue import engine_init_error, preflight


def pair():
    baseline = Rotation.from_euler('x', 25, degrees=True)
    def episode(control):
        rows = []
        for i, step in enumerate((0, 24, 48)):
            drift = Rotation.from_euler('x', .3 * i / 2, degrees=True)
            change = Rotation.from_euler('y', (0 if control else .1) * i / 2, degrees=True)
            rot = baseline * change * drift
            rows.append(dict(step=step, time_s=step / 120,
                             truth_inhand_rotvec_deg=rot.as_rotvec(degrees=True),
                             truth_inhand_offset_mm=[0, 0, (.4 + (0 if control else .2)) * i / 2],
                             truth_min_tip_depth_mm=-4, truth_force_N=0,
                             Fw_left=[0, 0, 0 if control or i != 1 else 3], Fw_right=[0, 0, 0],
                             phase='skill_control_hold' if control else 'skill_withdraw_residual_hold'))
        return dict(seed=42, trace=rows, verdict={}, residual_out_hold_s=.4,
                    terminal_trace_rows=2, control_hold=control, outcome='control_hold' if control else 'seated')
    return episode(False), episode(True)


def test_so3_pair_and_gates():
    ins, ctl = pair()
    result = analyze_pair(ins, ctl)
    assert result['pair_valid'] and result['gate_pass']
    assert result['control_subtracted_rotation_deg'] == pytest.approx(.05)
    assert result['control_subtracted_post_withdraw_rotation_deg'] == pytest.approx(.1)
    assert result['control_subtracted_post_withdraw_axial_mm'] == pytest.approx(.2)
    assert result['control_residual']['residual_inhand_rot_out_deg'] == pytest.approx(.3)
    assert not result['insertion_raw_residual_pass']  # raw angle subtraction would be wrong
    bad = copy.deepcopy(ins)
    bad['trace'][-1]['truth_force_N'] = 1
    invalid = analyze_pair(bad, ctl)
    assert not invalid['pair_valid'] and invalid['gate_pass'] is None
    bad = copy.deepcopy(ins)
    bad['trace'][1]['truth_inhand_rotvec_deg'] = [0, 1, 0]
    assert analyze_pair(bad, ctl)['rotation_pass'] is False
    ctl['trace'][1]['truth_min_tip_depth_mm'] = 0
    invalid = analyze_pair(ins, ctl)
    assert not invalid['pair_valid'] and invalid['gate_pass'] is None
    assert 'clearance' in invalid['control_validation_error']


def test_synthetic_copied_directory(tmp_path, monkeypatch):
    (tmp_path / 'manifest.json').write_text(json.dumps(dict(episodes=[dict(episode_id='synthetic', seed=42)])))
    for arm, episode in zip(('insertion', 'control'), pair()):
        out = tmp_path / 'data' / arm / 'synthetic'
        out.mkdir(parents=True)
        episode['collection_complete'] = True
        np.save(out / 'g2b_synthetic.npy', np.array([episode], dtype=object))
        (out / 'results.json').write_text(json.dumps([dict(status='ok', episodes=[dict(outcome=episode['outcome'])])] ))
    monkeypatch.setattr('sys.argv', ['analyze', str(tmp_path)])
    main()
    report = json.loads((tmp_path / 'analysis_s3ctl.json').read_text())
    assert report['summary']['gate_passes'] == 1
    assert report['summary']['control_subtracted_rotation_deg']['p90'] == pytest.approx(.05)
    assert (tmp_path / 'analysis_s3ctl.csv').read_text().count('\n') == 2


def test_launcher_startup_failure_and_occupied_card(tmp_path, monkeypatch):
    (tmp_path / 'run.log').write_text('RuntimeError: Engine::init() failed')
    assert engine_init_error(tmp_path)
    (tmp_path / 'g2b_partial.npy').touch()
    assert not engine_init_error(tmp_path)
    monkeypatch.setattr('subprocess.check_output', lambda *a, **k: '12345\n')
    with pytest.raises(RuntimeError, match='occupied'):
        preflight('GPU-synthetic')


@pytest.mark.parametrize('hold,withdraw,barrier', [(False, True, False), (True, True, False), (False, False, True)])
def test_readout_diagnostic_argument_validation(monkeypatch, hold, withdraw, barrier):
    tree = ast.parse(Path('hdmi_gates/hdmi_lab.py').read_text())
    block = next(n for n in tree.body if isinstance(n, ast.If)
                 and ast.unparse(n.test) == 'args.skill_readout_bundle is not None')
    class Parser:
        def error(self, message):
            raise ValueError(message)
    args = types.SimpleNamespace(skill=True, skill_insert_mode='compliant', skill_oracle='face',
        skill_control_hold=hold, skill_withdraw_residual=withdraw, skill_barrier_floor=barrier,
        skill_readout_bundle=Path('synthetic.joblib'), skill_readout_targets='T3,T4', skill_t1_probe_bundle=None)
    monkeypatch.setitem(sys.modules, 'skill_s3_readout', types.SimpleNamespace(LiveReadout=lambda *a, **k: object()))
    def validate():
        exec(compile(ast.Module(body=[block], type_ignores=[]), '<validation>', 'exec'),
             dict(args=args, parser=Parser(), CALLER_CWD=Path.cwd()))
    if barrier:
        with pytest.raises(ValueError, match='barrier'):
            validate()
    else:
        validate()
        assert args.skill_log_markers
