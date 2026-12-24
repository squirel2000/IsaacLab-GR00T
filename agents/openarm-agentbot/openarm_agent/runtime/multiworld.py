"""Packing with N worlds in one process (Isaac Lab 3.0 and 3.1 / Newton), set up from the agent side: the IsaacLab tree
is not modified.

Physics on 3.0 (replicated_cfg, PadFilterHook, pad_check)
    replicate_physics=True clones one Newton world per env (replicate_physics=False builds one flat world, so a
    per-env reset is impossible). The clone builds the Newton builder while the scene is created, before any
    prestartup event, and Isaac Lab refuses prestartup terms under replication, so the task's finger-pad filter
    (a prestartup term that authors USD physics:filteredPairs) cannot run. replicated_cfg() removes that term and
    PadFilterHook adds the same shape pairs to the builder in a MODEL_INIT callback (dispatched before the model is
    finalized). filtered_shape_pairs() reproduces the USD importer's expansion of those relationships; pad_check()
    compares the finalized model with it, world by world.
    The visual randomizers refuse replicated physics; randomize_visual_color is kept through
    replicated_visual_color() (same term, check bypassed; it recolours every env at any reset), texture randomizers
    are dropped. shared_light() replaces randomize_lights: one DistantLight per env lit every world N times over.
    keep_kinematic_pose_history() restores the one-world rule for VBD's kinematic proxies (pads, tray): without it the
    per-step pad writes rebaseline their pose history in every replicated world and no pinch lifts a pouch.

Physics on 3.1 (one_world_per_env, per_env_worlds_cfg)
    Every env is a Newton world of its own, one env too (InteractiveSceneCfg.replicate_physics is ignored), and the
    Newton builder is built while the scene is created, each asset from its own prim. The task's prestartup filter
    therefore never reaches the model, not even with one env. Prestartup terms are allowed, so per_env_worlds_cfg()
    keeps the term and lets it add the pairs to the builder; the colour randomizer needs no replacement.
    Isaac Lab 3.1 imports a deformable only when its prim carries a deformable-body API schema. The pouch USDs are bare
    TetMeshes (3.0 took them), so per_env_worlds_cfg() has the spawner add the schema (deformable_spawner).
    3.1 lights each world by its own light, so shared_light() is for 3.0 only. The kinematic-history problem is still
    there on Newton 1.9: without keep_kinematic_pose_history() 0 of 8 nominal Q-Latch episodes lifted the bag (12-24).

Execution (Lockstep, EnvSlot)
    Every env runs the ordinary single-env episode code (RoboAPI, PackingGraph, traces) in its own greenlet against
    an EnvSlot, which has IsaacSimBackend's interface for env ``index``: ``obs`` holds that env's rows only (shape
    [1, ...], so the existing ``[0]`` reads work) and ``step(action)`` parks the greenlet. When every running slot
    has parked an action, the master steps the env once with the stacked actions (finished slots hold their last
    action) and resumes them in index order. Everything runs on the main thread, so camera reads, SAM3 calls and
    planning need no locking; a SAM3 call or a plan simply pauses all worlds (no simulated time passes).
    Each slot keeps its own random streams (random, NumPy, torch CPU / CUDA): they are swapped in while the slot
    runs and saved when it parks, so a slot's reset layout, idle noise and DR draws follow its episode seed as in a
    one-env run. The env's own steps draw from whatever stream is current at the master.
"""

from __future__ import annotations

import glob
import os
import random
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from openarm_agent.runtime.sim_layout import event_func, set_event_func

VISUAL_DR = ("randomize_visual_color", "randomize_visual_texture_material")
PAD_TERM = "filter_finger_pads"


# ------------------------------------------------------------------ physics set-up
def filtered_shape_pairs(body_label, shape_body, env_roots: list[str], prim_names: list[str]) -> set[tuple[int, int]]:
    """Shape pairs Newton's USD importer creates from the task's pad filter (physics:filteredPairs of each named
    prim against every other rigid body of its env).

    Per env root: every shape of a named body against every shape of each other body under that root (other named
    bodies included). A rigid-body endpoint expands to all of its shapes, as in the importer; static shapes
    (``shape_body == -1``) are not rigid bodies and stay unfiltered. Returns ``(a, b)`` with ``a < b``.
    """
    shapes_of: dict[int, list[int]] = {}
    for shape, body in enumerate(int(b) for b in shape_body):
        if body >= 0:
            shapes_of.setdefault(body, []).append(shape)
    pairs: set[tuple[int, int]] = set()
    for root in env_roots:
        prefix = root.rstrip("/") + "/"
        named_paths = {prefix + name for name in prim_names}
        named = [b for b, label in enumerate(body_label) if label in named_paths]
        others = [b for b, label in enumerate(body_label) if label.startswith(prefix) and b not in named]
        for i, a in enumerate(named):
            for b in others + named[i + 1:]:
                for sa in shapes_of.get(a, []):
                    for sb in shapes_of.get(b, []):
                        if sa != sb:
                            pairs.add((sa, sb) if sa < sb else (sb, sa))
    return pairs


def one_world_per_env() -> bool:
    """Isaac Lab 3.1 (the solver configs hang on a NewtonBackend there; 3.0 has a manager class per solver)."""
    import isaaclab_newton.physics as physics

    return hasattr(physics, "NewtonBackend")


def newton_model(env):
    """The finalized Newton model of the running env."""
    if one_world_per_env():
        return env.sim.backend_manager.backend.model
    from isaaclab_newton.physics.newton_manager import NewtonManager

    return NewtonManager._model


def env_roots(num_envs: int) -> list[str]:
    return [f"/World/envs/env_{k}" for k in range(num_envs)]


def add_pad_pairs(builder, roots: list[str], prim_names: list[str]) -> int:
    """Add the missing pad pairs to a Newton ModelBuilder; returns how many were added (0 on a second call)."""
    pairs = filtered_shape_pairs(builder.body_label, builder.shape_body, roots, prim_names)
    existing = {tuple(p) for p in builder.shape_collision_filter_pairs}
    missing = sorted(pairs - existing)
    for a, b in missing:
        builder.add_shape_collision_filter_pair(a, b)
    return len(missing)


def replicated_visual_color():
    """Isaac Lab's randomize_visual_color, usable with replicated physics.

    The term refuses ``replicate_physics=True`` only through a blanket check in ``__init__``; the Replicator path it
    takes (one OmniPBR material created and bound per matching visual prim, i.e. one per env) does not depend on
    physics replication. This subclass hides the flag from that check and changes nothing else. Like the original,
    every call recolours all envs (it ignores env_ids): in a lockstep run another env's reset changes this env's
    background mid-episode, always within the configured range. Without it the background stays the asset's white,
    which no admission run ever saw (12-14: SAM3 lost the tray on seed 9004, found it on the admitted colours).
    """
    from isaaclab.envs.mdp.events import randomize_visual_color

    class randomize_visual_color_replicated(randomize_visual_color):
        def __init__(self, cfg, env):
            scene_cfg = env.cfg.scene
            flag = scene_cfg.replicate_physics
            scene_cfg.replicate_physics = False
            try:
                super().__init__(cfg, env)
            finally:
                scene_cfg.replicate_physics = flag

    return randomize_visual_color_replicated


def shared_light(env, env_ids, intensity_range=(1000.0, 3000.0), color_range=((0.75, 0.75, 0.75), (0.75, 0.75, 0.75))):
    """randomize_lights for replicated worlds: one lit light for all worlds.

    The scene spawns one DistantLight per env ({ENV_REGEX_NS}/Light). A distant light is infinite, so with N envs every
    world is lit by N lights and the images are over-exposed (12-14: table brightness median 221 with 4 envs vs 154
    in the one-env admission; SAM3 lost the tray on 3 of 12 seeds). This term draws exactly as the task's
    randomize_lights does (same torch calls, so a seed's random stream is unchanged), applies the last draw to env 0's
    light and keeps every other env's light at intensity 0: each world is lit by one light in the configured range.
    Like the background colour, the shared light changes for all worlds whenever any env resets.
    """
    import torch
    from pxr import Gf, UsdLux

    import isaaclab.sim as sim_utils

    device = env.device
    env_ids = env_ids.to(device)
    num = env_ids.shape[0]
    intensities = torch.rand(num, device=device) * (intensity_range[1] - intensity_range[0]) + intensity_range[0]
    low, high = torch.tensor(color_range[0], device=device), torch.tensor(color_range[1], device=device)
    colors = torch.rand(num, 3, device=device) * (high - low) + low
    stage = sim_utils.get_current_stage()
    for k in range(env.num_envs):
        prim = stage.GetPrimAtPath(f"/World/envs/env_{k}/Light")
        if not prim or not prim.IsValid():
            continue
        light = UsdLux.DistantLight(prim) if prim.IsA(UsdLux.DistantLight) else UsdLux.LightAPI(prim)
        intensity = light.GetIntensityAttr() or light.CreateIntensityAttr()
        if k == 0 and num:
            intensity.Set(float(intensities[-1].item()))
            color = light.GetColorAttr() or light.CreateColorAttr()
            color.Set(Gf.Vec3f(*colors[-1].tolist()))
        else:
            intensity.Set(0.0)


def replicated_cfg(env_cfg, num_envs: int, pad_term: str = PAD_TERM, visual_color=None, light=None) -> dict:
    """Switch a Packing env cfg to N replicated worlds: replicate_physics=True, the prestartup pad filter removed
    (PadFilterHook takes over). randomize_visual_color terms get ``visual_color`` (replicated_visual_color()) as
    their function when given, else they are dropped; other visual randomizers are dropped. Returns the changes."""
    term = getattr(env_cfg.events, pad_term, None)
    if term is None or term.mode != "prestartup":
        raise ValueError(f"env cfg has no prestartup event term {pad_term!r}")
    prim_names = list(term.params["prim_names"])
    env_cfg.scene.num_envs = int(num_envs)
    env_cfg.scene.replicate_physics = True
    setattr(env_cfg.events, pad_term, None)
    dropped, swapped = [], []
    for name, t in list(vars(env_cfg.events).items()):
        func_name = getattr(event_func(t), "__name__", "")
        if func_name == "randomize_visual_color" and visual_color is not None:
            set_event_func(t, visual_color)
            swapped.append(name)
        elif func_name == "randomize_lights" and light is not None:
            set_event_func(t, light)
            swapped.append(name)
        elif func_name in VISUAL_DR:
            setattr(env_cfg.events, name, None)
            dropped.append(name)
    return {"num_envs": int(num_envs), "replicate_physics": True, "pad_prim_names": prim_names,
            "removed_terms": [pad_term], "dropped_visual_dr": dropped, "replicated_visual_color": swapped}


def deformable_spawner(spawn):
    """The asset's spawn function, plus Newton's deformable-body schema on what it spawned (the token Isaac Lab 3.1
    itself applies, NewtonManager.setup_deformable_body); its meshes and materials stay as authored."""
    def spawn_deformable(prim_path, cfg, *args, **kwargs):
        from pxr import Usd

        prim = spawn(prim_path, cfg, *args, **kwargs)
        for p in Usd.PrimRange(prim):
            if p.GetTypeName() == "TetMesh":
                p.AddAppliedSchema("PhysicsVolumeDeformableSimAPI")
        prim.AddAppliedSchema("PhysicsDeformableBodyAPI")
        return prim

    return spawn_deformable


def per_env_worlds_cfg(env_cfg, num_envs: int, pad_term: str = PAD_TERM) -> tuple[dict, "PadFilterHook"]:
    """Isaac Lab 3.1: make the task's pad filter act on the Newton builder. Returns the changes and the hook that tells
    whether the filter ran. The task's own light and colour randomizers stay: 3.1 lights each world by its own light
    (shared_light there leaves every world but the first dark)."""
    term = getattr(env_cfg.events, pad_term, None)
    if term is None or term.mode != "prestartup":
        raise ValueError(f"env cfg has no prestartup event term {pad_term!r}")
    hook = PadFilterHook(num_envs, list(term.params["prim_names"]))
    set_event_func(term, hook.prestartup_term())
    env_cfg.scene.num_envs = int(num_envs)
    # 3.0 zeroes this term on a fixed base, 3.1 applies it: off keeps the arm lag the skills were measured with
    env_cfg.actions.arm_action_cfg.enable_gravity_compensation = False
    deformables = [name for name, asset in vars(env_cfg.scene).items() if type(asset).__name__ == "DeformableObjectCfg"]
    for name in deformables:
        spawn = getattr(env_cfg.scene, name).spawn
        spawn.func = deformable_spawner(spawn.func)
    return {"num_envs": int(num_envs), "one_world_per_env": True, "pad_prim_names": hook.prim_names,
            "builder_pad_filter": pad_term, "arm_gravity_compensation": False, "deformable_schema": deformables}, hook


class PadFilterHook:
    """Adds the pad pairs to the Newton builder: a MODEL_INIT callback on 3.0 (register before the env is made), the
    function of the task's prestartup term on 3.1."""

    ORDER = -1000  # before the assets' own MODEL_INIT callbacks: the builder as the prestartup event would see it

    def __init__(self, num_envs: int, prim_names: list[str]):
        self.roots = env_roots(num_envs)
        self.prim_names = list(prim_names)
        self.added: int | None = None
        self.handle = None

    def register(self):
        from isaaclab.physics.physics_manager import PhysicsEvent
        from isaaclab_newton.physics.newton_manager import NewtonManager

        self.handle = NewtonManager.register_callback(self, PhysicsEvent.MODEL_INIT, order=self.ORDER,
                                                      name="agentbot_pad_filter", wrap_weak_ref=False)
        return self

    def __call__(self, _payload=None):
        from isaaclab_newton.physics.newton_manager import NewtonManager

        builder = NewtonManager._builder
        if builder is None:
            raise RuntimeError("MODEL_INIT without a Newton builder: the pad filter cannot be added")
        self._add(builder)

    def prestartup_term(self):
        def filter_pads_in_builder(env, env_ids, prim_names):
            self._add(env.sim.backend_manager.builder)

        return filter_pads_in_builder

    def _add(self, builder):
        self.added = add_pad_pairs(builder, self.roots, self.prim_names)

    def check_fired(self):
        if self.added is None:
            raise RuntimeError("the pad filter never ran: pads would collide with hand / tray")


def pad_check(model, num_envs: int, prim_names: list[str]) -> dict:
    """Finalized model vs filtered_shape_pairs, per world, over collision-enabled shapes. ok = every world has the
    expected (non-empty) colliding pad pairs and no others; identical label sets across worlds."""
    import newton

    body_label = list(model.body_label)
    shape_body = model.shape_body.numpy().tolist()
    have = {tuple(p) for p in model.shape_collision_filter_pairs}
    collide = int(newton.ShapeFlags.COLLIDE_SHAPES)
    flags = model.shape_flags.numpy().tolist()
    labels = list(model.shape_label)
    coll = lambda s: bool(int(flags[s]) & collide)  # noqa: E731
    worlds, label_sets, ok = [], [], True
    for root in env_roots(num_envs):
        exp = filtered_shape_pairs(body_label, shape_body, [root], prim_names)
        pad_shapes = {s for pair in exp for s in pair if body_label[shape_body[s]].rsplit("/", 1)[-1] in prim_names}
        got = {p for p in have if p[0] in pad_shapes or p[1] in pad_shapes}
        exp_c = {p for p in exp if coll(p[0]) and coll(p[1])}
        got_c = {p for p in got if coll(p[0]) and coll(p[1])}
        worlds.append({"expected_colliding": len(exp_c), "present_colliding": len(exp_c & got_c),
                       "extra_colliding": len(got_c - exp_c)})
        label_sets.append(sorted(tuple(sorted((labels[a].replace(root + "/", ""), labels[b].replace(root + "/", ""))))
                                 for a, b in got_c))
        ok &= bool(exp_c) and exp_c == got_c
    same = all(s == label_sets[0] for s in label_sets)
    return {"ok": bool(ok and same), "same_labels_all_worlds": same, "worlds": worlds}


def keep_kinematic_pose_history():
    """Keep VBD's pose history of kinematic bodies across per-world resets (class patch, idempotent).

    Isaac Lab marks a world for a solver reset whenever an asset in it is written (RigidObject root-pose writes call
    invalidate_fk), and NewtonManager passes that world mask to ``solver.reset`` before every physics step. VBD answers
    a world reset by rebaselining the pose history (``body_q_prev = body_q``) of every body in the world on the next
    step. Packing writes its kinematic finger pads every physics step (FingerPadTrackingAction), so with replicated
    worlds the pads' history was rebaselined every step: VBD saw the pads standing still, friction could not carry the
    pouch, and no pinch ever lifted it (12-14: pouch rise 0 mm vs 49 mm on the same seed in the one-world cfg).
    In the one-world cfg the pads belong to the global world -1, whose slot only the first step or a full reset sets,
    so their history survives the per-step resets. This patch gives a VBD solver whose bodies are all kinematic (the
    Packing soft entry: pads and tray proxies) that same rule in every world: an explicit world mask no longer
    rebaselines them; the first step and a full reset (``world_mask=None``) still do. Every other part of the reset
    (contact cold start, state flags) runs unchanged.
    """
    import warp as wp
    from newton import BodyFlags
    from newton.solvers import SolverVBD

    if getattr(SolverVBD.reset, "_agentbot_kinematic_history", False):
        return
    original = SolverVBD.reset
    kinematic = int(BodyFlags.KINEMATIC)

    def all_kinematic(solver) -> bool:
        cached = getattr(solver, "_agentbot_all_kinematic", None)
        if cached is None:
            flags = solver.model.body_flags
            n = int(solver.model.body_count)
            cached = bool(n) and bool(((np.asarray(flags.numpy())[:n] & kinematic) != 0).all())
            solver._agentbot_all_kinematic = cached
        return cached

    def reset(self, state, world_mask=None, flags=None):
        mask = getattr(self, "_rigid_pose_rebaseline_mask", None)
        if world_mask is None or mask is None or not all_kinematic(self):
            return original(self, state, world_mask=world_mask, flags=flags)
        saved = wp.clone(mask)
        out = original(self, state, world_mask=world_mask, flags=flags)
        local = int(mask.shape[0]) - 1  # per-world slots; the last slot is the global world
        if local > 0:
            wp.copy(mask, saved, count=local)
        return out

    reset._agentbot_kinematic_history = True
    reset.__doc__ = original.__doc__
    SolverVBD.reset = reset


# ------------------------------------------------------------------ greenlets
def import_greenlet():
    """greenlet: installed, else the copy Isaac Sim bundles (omni.services.pip_archive), imported alone."""
    try:
        import greenlet  # noqa: F401
        return greenlet
    except ImportError:
        pass
    import importlib.util

    spec = importlib.util.find_spec("isaacsim")  # located, not imported (importing it bootstraps Kit)
    if spec is None or not spec.submodule_search_locations:
        raise ImportError("greenlet is not installed and isaacsim is not on the path")
    root = Path(list(spec.submodule_search_locations)[0]) / "extscache"
    found = sorted(glob.glob(str(root / "omni.services.pip_archive-*" / "pip_prebundle")))
    for path in found:
        if (Path(path) / "greenlet").is_dir():
            sys.path.insert(0, path)
            try:
                import greenlet  # noqa: F811
            finally:
                sys.path.remove(path)
            return greenlet
    raise ImportError("greenlet is not installed and Isaac Sim's bundled copy was not found")


class RngState:
    """random / NumPy / torch CPU (+ CUDA device) generator states of one slot."""

    def __init__(self, cuda_device: int | None):
        self.cuda_device = cuda_device
        self.state = None

    def save(self):
        import torch

        cuda = torch.cuda.get_rng_state(self.cuda_device) if self.cuda_device is not None else None
        self.state = (random.getstate(), np.random.get_state(), torch.get_rng_state(), cuda)

    def restore(self):
        import torch

        if self.state is None:
            return
        py, npy, cpu, cuda = self.state
        random.setstate(py)
        np.random.set_state(npy)
        torch.set_rng_state(cpu)
        if cuda is not None:
            torch.cuda.set_rng_state(cuda, self.cuda_device)


def slice_obs(obs, index: int, num_envs: int):
    """The obs tree with every per-env leaf cut to rows [index:index+1] (ProxyArray -> its torch tensor)."""
    if isinstance(obs, dict):
        return {k: slice_obs(v, index, num_envs) for k, v in obs.items()}
    leaf = getattr(obs, "torch", obs)
    shape = getattr(leaf, "shape", None)
    if shape is not None and len(shape) >= 1 and shape[0] == num_envs:
        return leaf[index:index + 1]
    return obs


class EnvSlot:
    """IsaacSimBackend's interface for one env of a Lockstep (see the module docstring)."""

    def __init__(self, lock: "Lockstep", index: int):
        self.lock, self.env_index = lock, index
        self.env, self.device = lock.env, lock.device
        self.obs = None
        self.idle_action = None
        self.task_done_fn = lock.task_done_fn
        self.debug_pick_trace = None
        self.recorder = None
        self.observers = []
        self.last_action = None
        self.rng = RngState(lock.cuda_device)
        self.steps = 0

    def reset(self, seed=None):
        """Reset this env only; the others keep running (their worlds do not move)."""
        import torch

        if seed is not None:
            torch.manual_seed(int(seed))
            np.random.seed(int(seed))
        env_ids = torch.tensor([self.env_index], dtype=torch.int32, device=self.env.device)
        obs, _ = self.env.reset(seed=None if seed is None else int(seed), env_ids=env_ids)
        self.lock.obs = obs
        self.lock.refresh_obs()
        self.last_action = None
        return self.obs

    def step(self, action: np.ndarray):
        self.last_action = np.asarray(action, dtype=float)
        self.lock.park(self)
        self.steps += 1
        if self.recorder is not None:
            self.recorder.sample(self.obs)
        for observer in self.observers:
            observer.on_step(self.obs, action)
        if self.debug_pick_trace is not None:
            self.debug_pick_trace.sample(action=action)
        return self.obs

    def subtask_terms(self) -> dict:
        terms = self.env.obs_buf.get("subtask_terms", {}) if hasattr(self.env, "obs_buf") else {}
        return {name: bool(getattr(value, "torch", value)[self.env_index].item()) for name, value in terms.items()}

    def task_done(self) -> bool:
        if self.task_done_fn is None:
            return False
        return bool(self.task_done_fn(self.env)[self.env_index].item())

    def image(self, key: str) -> np.ndarray:
        return self.obs["robot_obs"][key].squeeze(0).cpu().numpy()


class Lockstep:
    """Runs one worker per env in greenlets and steps the env when every running worker has parked an action."""

    def __init__(self, env, device: str, hold_action: np.ndarray, task_done_fn: Callable | None = None):
        import torch

        self.env, self.device = env, device
        self.num_envs = int(env.num_envs)
        self.hold_action = np.asarray(hold_action, dtype=float)
        self.task_done_fn = task_done_fn
        self.cuda_device = torch.device(device).index if str(device).startswith("cuda") else None
        if self.cuda_device is None and str(device).startswith("cuda"):
            self.cuda_device = torch.cuda.current_device()
        self.obs = None
        self.slots = [EnvSlot(self, i) for i in range(self.num_envs)]
        self.env_steps = 0
        self._greenlet = import_greenlet().greenlet
        self._master = None

    def refresh_obs(self):
        for slot in self.slots:
            slot.obs = slice_obs(self.obs, slot.env_index, self.num_envs)

    def park(self, slot: EnvSlot):
        """Called from a worker greenlet: hand control to the master until the env has stepped."""
        slot.rng.save()
        self._master.switch(("step", slot.env_index))
        slot.rng.restore()

    def _actions(self):
        import torch

        rows = [slot.last_action if slot.last_action is not None else self.hold_action for slot in self.slots]
        return torch.tensor(np.stack(rows), dtype=torch.float, device=self.device)

    def run(self, workers: list[Callable[[EnvSlot], None]]):
        """workers[i](slot_i) runs in env i (fewer workers than envs: the rest hold). Returns when all have ended;
        the first worker exception is raised here."""
        if len(workers) > self.num_envs:
            raise ValueError(f"{len(workers)} workers for {self.num_envs} envs")
        self._master = self._greenlet.getcurrent()
        live = {}
        for i, work in enumerate(workers):
            slot = self.slots[i]
            slot.rng.save()  # start from the master's streams; the worker seeds its own at reset
            live[i] = self._greenlet(lambda s=slot, w=work: w(s))
        while live:
            for i in sorted(live):
                g, slot = live[i], self.slots[i]
                slot.rng.restore()
                out = g.switch()
                if g.dead:
                    del live[i]
                elif out != ("step", i):
                    raise RuntimeError(f"worker {i} switched to the master with {out!r}")
            if live:
                obs, _, _, _, _ = self.env.step(self._actions())
                self.obs = obs
                self.env_steps += 1
                self.refresh_obs()
        self._master = None
