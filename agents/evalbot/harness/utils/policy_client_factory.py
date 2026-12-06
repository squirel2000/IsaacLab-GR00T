"""Policy-client factory for IsaacLab rollout scripts.

The rollout loop should only know that a policy client exposes
``get_action(obs)``.  Backend-specific transport, normalization, and import
details live in adapters selected here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Workspace root that hosts shared datasets / checkpoints — walk up until the
# workspace.yaml root marker (survives directory moves).
# ---------------------------------------------------------------------------
def _find_workspace_root() -> Path:
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if (d / "workspace.yaml").is_file():
            return d
    return here.parents[2]                    # legacy fallback (<harness>/utils -> root)


PROJECT_ROOT = _find_workspace_root()

SCRIPT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_POLICY_CONFIGS = {
    "starvla": SCRIPT_DIR / "configs" / "starvla_openarm_o6.json",
    "gr00t": SCRIPT_DIR / "configs" / "gr00t_n15_openarm_o6.json",
    "rldx": SCRIPT_DIR / "configs" / "rldx1_openarm_o6.json",
    "dm05": SCRIPT_DIR / "configs" / "dm05_openarm_o6.json",
    "fluxvla": SCRIPT_DIR / "configs" / "fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json",
}


def _resolve_path(value: str | os.PathLike[str]) -> Path:
    """Expand env vars / `~` and resolve relative paths against PROJECT_ROOT."""
    path = Path(os.path.expandvars(os.fspath(value))).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def _load_policy_config(policy: str, config_path: str | None) -> dict[str, Any]:
    path = _resolve_path(config_path) if config_path else DEFAULT_POLICY_CONFIGS.get(policy)
    if path is None:
        return {}
    if not path.exists():
        raise FileNotFoundError(f"Policy config not found: {path}")

    if path.suffix.lower() == ".json":
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as e:
            raise ImportError(
                f"Reading YAML policy configs requires PyYAML. Either install it or "
                f"convert {path} to JSON."
            ) from e
        with path.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    raise ValueError(f"Unsupported policy config format: {path}")


def _override(value: Any, fallback: Any) -> Any:
    return fallback if value is None or value == "" else value


def load_policy_config(policy: str, policy_config_path: str | None = None) -> dict[str, Any]:
    """Public wrapper around config resolution, for callers that need the resolved
    policy config outside of building a client — e.g. the run manifest, which records
    settings like history_frames/image_prompts/chunk_size that never appear on the CLI.
    Additive: build_policy_client's own resolution below is untouched.
    """
    return _load_policy_config(str(policy).lower(), policy_config_path)


def build_policy_client(args_cli):
    """Build the selected policy client from generic rollout CLI args."""
    policy = str(args_cli.policy).lower()
    config = _load_policy_config(policy, getattr(args_cli, "policy_config", None))

    if policy == "gr00t":
        from utils.gr00t_client_adapter import Gr00tClientAdapter

        version = config.get("version", args_cli.gr00t_ver)
        host = _override(args_cli.host, config.get("host", "localhost"))
        port = int(_override(args_cli.port, config.get("port", 5555)))
        return Gr00tClientAdapter(version=version, host=host, port=port)

    if policy == "starvla":
        from utils.starvla_client_adapter import StarVLAClientAdapter

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 10093)))
        action_split = [tuple(item) for item in config.get("action_split", [["right_arm", 7], ["right_hand", 6]])]

        return StarVLAClientAdapter(
            host=host,
            port=port,
            stats_path=_resolve_path(config["stats_path"]),
            embodiment_key=config.get("embodiment_key"),
            action_split=action_split,
            starvla_repo=_resolve_path(config["starvla_repo"]),
        )

    if policy == "rldx":
        # RLDX-1 (RLWRLD): Qwen3-VL-8B + MSAT, non-commercial weights, research comparison
        # only. Needs the RLDX-1 checkout importable — see 'client_pythonpath' in the config.
        from utils.rldx_client_adapter import RldxClientAdapter

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 5556)))
        return RldxClientAdapter(
            host=host,
            port=port,
            timeout_ms=int(config.get("timeout_ms", 30000)),
            api_token=config.get("api_token"),
            connect_timeout=float(config.get("connect_timeout", 900.0)),
            session_id=config.get("session_id"),
        )

    if policy == "dm05":
        # Dexmal DM0.5 (OpenDM). HTTP /v1/infer, not ZeroMQ — see the adapter's docstring.
        from utils.dm05_client_adapter import Dm05ClientAdapter

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 7891)))
        return Dm05ClientAdapter(
            host=host,
            port=port,
            image_prompts=config.get("image_prompts", ["Head", "Left wrist", "Right wrist"]),
            action_split=[tuple(x) for x in config.get(
                "action_split", [["left_arm", 7], ["right_arm", 7], ["left_hand", 6], ["right_hand", 6]])],
            robot_type=config.get("robot_type"),
            history_frames=int(config.get("history_frames", 5)),
            timeout_s=float(config.get("timeout_s", 60.0)),
        )

    if policy == "fluxvla":
        # FluxVLA's native ZMQ server (engines/vla/FluxVLA serving) — see the adapter docstring.
        from utils.fluxvla_client_adapter import (DEFAULT_ACTION_SPLIT, DEFAULT_IMG_KEY_MAP,
                                                  FluxVLAClientAdapter)

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 3333)))
        return FluxVLAClientAdapter(
            host=host,
            port=port,
            task_description=config.get("task_description"),
            img_key_map=[tuple(x) for x in config.get("img_key_map", DEFAULT_IMG_KEY_MAP)],
            action_split=[tuple(x) for x in config.get("action_split", DEFAULT_ACTION_SPLIT)],
            timeout_s=float(config.get("timeout_s", 30.0)),
            connect_timeout=float(config.get("connect_timeout", 900.0)),
            execute_steps=config.get("execute_steps"),
        )

    raise ValueError(
        f"Unsupported policy '{args_cli.policy}'. Add an adapter and register it in "
        "utils/policy_client_factory.py."
    )
