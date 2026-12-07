"""Load unchanged UniVTAC preprocessing; replace its next-state action proxy locally."""
import importlib.util
import json
import sys
from pathlib import Path
import h5py
import numpy as np
from hdmi_skill.common import ROOT, write

UNIVTAC = ROOT / "engines/sim/UniVTAC"

def load_preprocessor():
    # Load the actual lightweight HDF5Handler by file. Avoid envs/__init__ simulator
    # initialization on CPU; this is module wiring only, no changes to either source.
    import types
    for name in ('envs', 'envs.utils'):
        if name not in sys.modules:
            module = types.ModuleType(name); module.__path__ = []; sys.modules[name] = module
    for name, path in [('envs.utils.data', UNIVTAC/'envs/utils/data.py'),
                       ('s8_univtac_preprocessor', UNIVTAC/'policy/_base_data_preprocessor.py')]:
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
    return mod.BaseDataPreprocessor

def convert(raw_paths, output, downsample_factor=2):
    processor = load_preprocessor()('insert_HDMI', 's8')
    processor.raw_hdf5_path = list(map(Path, raw_paths))
    processor.load_data(['head', 'wrist'], ['left', 'right'], episode_num=len(raw_paths), downsample_factor=downsample_factor)
    # Each observation is post-tick t. Associate the target that next drives the
    # t -> t+2 transition. Stock preprocessing also drops the final observation.
    commanded = []
    errors = []
    for p in raw_paths:
        with h5py.File(p, 'r') as f:
            if not f.attrs.get('complete') or len(f['step'])<2: raise ValueError('incomplete episode')
            q, cmd = f['embodiment/joint'][()], f['action/joint_target'][()]
            if q.shape != cmd.shape or q.shape[1]!=8: raise ValueError('joint shape')
            commanded.append(cmd[1:][::downsample_factor])
            errors.append(float(np.sqrt(np.mean((q[1:]-cmd[1:])**2))))
    processor._data['embodiment/joint_action'] = np.concatenate(commanded)
    processor.export_to_hdf5(output)
    write(Path(output)/'conversion.json', dict(episodes=len(raw_paths), downsample_factor=downsample_factor, aligned_sample_hz=60/downsample_factor, cameras=['cam_head','cam_wrist','tac_left','tac_right'],
          action='next sampled commanded joint target, 7 rad + mean finger m',
          measured_next_state_proxy_rmse_mixed_units=errors,
          limitation='CPU format test only; downsampled command cannot reconstruct intervening 120 Hz interpolation'))
    return processor

def raw_paths(root):
    journal = root / "episodes.jsonl"
    if not journal.is_file():
        return sorted(root.glob("hdf5/*.hdf5"), key=lambda path: int(path.stem))
    with journal.open() as stream:
        rows = map(json.loads, stream)
        return [root / row["capture"] for row in rows if row["finished"]]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path, help="collection run or one attempt's dataset folder")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    paths = raw_paths(args.raw)
    if not paths:
        parser.error("no completed HDF5 files")
    convert(paths, args.out)
