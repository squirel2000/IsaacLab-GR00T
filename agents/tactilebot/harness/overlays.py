"""Attach tactilebot pieces to a UniVTAC checkout without editing tracked files."""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

PLUGIN_SRC = Path(__file__).resolve().parents[1] / "univtac_plugin" / "TactileBot"
ENCODER_REL = Path("encoder/checkpoints/resnet18/20251128-125750/best.pth")
CAMERAS = {"head": ["cam_high"], "all": ["cam_high", "cam_wrist"]}


def _symlink(link: Path, target: Path) -> Path:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        if link.resolve() == Path(target).resolve():
            return link
        raise FileExistsError(f"{link} exists and points elsewhere")
    link.symlink_to(Path(target).resolve())
    return link


def camera_type(univtac_root: Path, task: str) -> str:
    settings = json.loads((Path(univtac_root) / "policy/task_settings.json").read_text())
    return settings.get(task, {}).get("camera_type", "head")


def train_config_name(variant: str, cam_type: str, smoke: bool = False) -> str:
    return f"tb_{variant}_{cam_type}" + ("_smoke" if smoke else "")


def write_act_config(univtac_root: Path, variant: str, cam_type: str, smoke: bool = False) -> Path:
    act = Path(univtac_root) / "policy/ACT"
    cfg = yaml.safe_load((act / "train_config.yml").read_text())
    cfg["camera_names"] = list(CAMERAS[cam_type])
    # detr/main.py skips its required-CLI-args parser only when num_epochs is present; the
    # training loop itself runs on num_steps (same value deploy_policy.py passes).
    cfg.setdefault("num_epochs", 1)
    if variant == "vision_only":
        cfg.update(tactile_names=[], lr_tactile_backbone=0.0)
    elif variant == "tactile":
        cfg["tactile_ckpt"] = None
    elif variant == "univtac":
        # UniVTAC resolves tactile_ckpt relative to the training cwd and silently skips a
        # missing file, so pin an absolute path and fail loudly here instead.
        enc = Path(univtac_root) / ENCODER_REL
        if not enc.exists():
            raise FileNotFoundError(f"UniVTAC encoder not found at {enc}; run link_encoder first")
        cfg["tactile_ckpt"] = str(enc.resolve())
    else:
        raise ValueError(variant)
    if smoke:
        cfg.update(num_steps=50, save_freq=50)
    out = act / f"{train_config_name(variant, cam_type, smoke)}.yml"
    out.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return out


def released_train_config_from_log(log_path: Path) -> str:
    """The released checkpoint's own eval log records the train_config it was built with."""
    m = re.search(r'"train_config":\s*"([^"]+)"', Path(log_path).read_text())
    if not m:
        raise ValueError(f"no train_config recorded in {log_path}")
    return m.group(1)


def released_train_config(variant: str, cam_type: str) -> str:
    base = {"univtac": "train_config", "vision_only": "train_config_vision"}[variant]
    return base + ("_all" if cam_type == "all" else "")


def install_released_ckpt(univtac_root: Path, src_dir: Path, task: str, variant: str,
                          task_config: str = "demo", ep_num: int = 50) -> Path:
    log = Path(src_dir) / "log.log"
    name = (released_train_config_from_log(log) if log.exists()
            else released_train_config(variant, camera_type(univtac_root, task)))
    dst = Path(univtac_root) / "policy/ACT/act_ckpt" / f"act-{task}" / f"{task_config}-{ep_num}" / name
    for f in ("policy_last.ckpt", "dataset_stats.pkl"):
        _symlink(dst / f, Path(src_dir) / f)
    return dst


def link_task_settings(univtac_root: Path) -> Path:
    """process_data.py reads policy/ACT/task_settings.json (missing upstream); point it at policy/task_settings.json.
    A generated copy from write_task_settings is replaced, so earlier experiments keep working."""
    link = Path(univtac_root) / "policy/ACT/task_settings.json"
    if link.exists() and not link.is_symlink():
        link.unlink()
    return _symlink(link, Path(univtac_root) / "policy/task_settings.json")


def write_task_settings(univtac_root: Path, camera_by_task: dict[str, str]) -> Path:
    """Generated policy/ACT/task_settings.json = upstream settings + camera_type for extra (e.g. OpenViTac) tasks."""
    root = Path(univtac_root)
    settings = json.loads((root / "policy/task_settings.json").read_text())
    for task, cam in camera_by_task.items():
        if cam not in CAMERAS:
            raise ValueError(f"camera type {cam!r} for {task}; expected one of {sorted(CAMERAS)}")
        settings[task] = {**settings.get(task, {}), "camera_type": cam}
    out = root / "policy/ACT/task_settings.json"
    if out.is_symlink() or out.exists():
        out.unlink()
    out.write_text(json.dumps(settings, indent=4))
    return out


def require_in_place_data(univtac_root: Path, task: str, task_config: str, ep_num: int) -> int:
    """Demos collected by collect_data.py live in data/<task>/<task_config>/hdf5; fail early if fewer than ep_num."""
    found = len(list((Path(univtac_root) / "data" / task / task_config).rglob("*.hdf5")))
    if found < ep_num:
        raise FileNotFoundError(
            f"data/{task}/{task_config} has {found} hdf5 episodes, ep_num={ep_num}; collect more first")
    return found


def link_ckpt_alias(univtac_root: Path, task: str, from_config: str, to_config: str, ep_num: int) -> Path:
    """Expose act_ckpt/act-<task>/<from>-<ep> under the name <to>-<ep> (deploy_policy keys on task_config)."""
    base = Path(univtac_root) / "policy/ACT/act_ckpt" / f"act-{task}"
    return _symlink(base / f"{to_config}-{ep_num}", base / f"{from_config}-{ep_num}")


def link_plugin(univtac_root: Path) -> Path:
    return _symlink(Path(univtac_root) / "policy/TactileBot", PLUGIN_SRC)


def link_raw_data(univtac_root: Path, task: str, task_config: str, hdf5_dir: Path) -> Path:
    return _symlink(Path(univtac_root) / "data" / task / task_config, hdf5_dir)


def link_encoder(univtac_root: Path, encoder_pth: Path) -> Path:
    return _symlink(Path(univtac_root) / ENCODER_REL, encoder_pth)
