"""Finger-pad collision filter for N replicated worlds, CPU only: runtime/multiworld.py adds the pad pairs to the
Newton builder (MODEL_INIT); they must equal what Newton's USD importer makes of the task's own prestartup filter
(events.filter_rigid_body_collisions, which authors physics:filteredPairs and is left unchanged).

Reproduces the multi-world failure first: with replicated physics the builder exists before the prestartup event,
so the USD-only filter leaves the builder without any pad pair.
"""
import ast
import types

import pytest

pxr = pytest.importorskip("pxr")
newton = pytest.importorskip("newton")
from pxr import Gf, Usd, UsdGeom, UsdPhysics  # noqa: E402

from openarm_agent.runtime import multiworld  # noqa: E402
from openarm_agent.runtime.multiworld import add_pad_pairs, env_roots, filtered_shape_pairs  # noqa: E402
from openarm_agent.runtime.sim_layout import packing_scene_dir  # noqa: E402

EVENTS = packing_scene_dir() / "mdp/events.py"
PADS = ["FingerPadIndex", "FingerPadThumb"]


def _load(name):
    """Exec the named top-level function of the task's events.py without importing Isaac Lab; None if it has none."""
    tree = ast.parse(EVENTS.read_text())
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    if not keep:
        return None
    ns = {"torch": types.SimpleNamespace(Tensor=object), "ManagerBasedEnv": object}
    exec(compile("from __future__ import annotations\n" + "\n\n".join(ast.unparse(n) for n in keep), str(EVENTS), "exec"), ns)
    return ns[name]


usd_filter = _load("filter_rigid_body_collisions")  # the task's own (USD) filter
needs_usd_filter = pytest.mark.skipif(usd_filter is None, reason="the task of our Isaac Lab 3.1 checkout (abcca013) "
                                      "filters its pads in the Newton builder, there is no USD filter to compare with")


def _box(stage, path, pos, rigid=True, kinematic=False):
    cube = UsdGeom.Cube.Define(stage, path)
    cube.CreateSizeAttr(0.02)
    UsdGeom.XformCommonAPI(cube).SetTranslate(Gf.Vec3d(*pos))
    UsdPhysics.CollisionAPI.Apply(cube.GetPrim())
    if rigid:
        body = UsdPhysics.RigidBodyAPI.Apply(cube.GetPrim())
        if kinematic:
            body.CreateKinematicEnabledAttr(True)


def _stage(num_envs):
    """Per env: a two-link rigid stand-in for the robot, two kinematic pads, a kinematic tray slab, a static slab."""
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdPhysics.Scene.Define(stage, "/World/physicsScene")
    for k in range(num_envs):
        root = f"/World/envs/env_{k}"
        UsdGeom.Xform.Define(stage, root).AddTranslateOp().Set(Gf.Vec3d(3.0 * k, 0, 0))
        UsdGeom.Xform.Define(stage, f"{root}/Robot")
        _box(stage, f"{root}/Robot/link_a", (0, 0, 1.0))
        _box(stage, f"{root}/Robot/link_b", (0, 0.1, 1.0))
        for i, pad in enumerate(PADS):
            _box(stage, f"{root}/{pad}", (0.2 + 0.05 * i, 0, 1.5), kinematic=True)
        _box(stage, f"{root}/PlateFloor", (0.3, 0, 0.8), kinematic=True)
        _box(stage, f"{root}/TableTopCollider", (0.3, 0, 0.7), rigid=False)
    return stage


def _env(stage, num_envs):
    return types.SimpleNamespace(num_envs=num_envs, scene=types.SimpleNamespace(stage=stage))


def _import(stage):
    builder = newton.ModelBuilder()
    builder.add_usd(stage)
    return builder


def _pad_pairs(builder, pairs):
    """Pairs that touch a pad shape (the importer may add unrelated pairs of its own)."""
    pad_bodies = {b for b, label in enumerate(builder.body_label) if label.rsplit("/", 1)[-1] in PADS}
    pad_shapes = {s for s, b in enumerate(builder.shape_body) if b in pad_bodies}
    return {p for p in pairs if p[0] in pad_shapes or p[1] in pad_shapes}


@needs_usd_filter
@pytest.mark.parametrize("num_envs", [1, 2])
def test_usd_path_matches_importer(num_envs):
    """replicate_physics=False (the task's filter, unchanged): the importer's pad pairs == filtered_shape_pairs."""
    stage = _stage(num_envs)
    usd_filter(_env(stage, num_envs), None, PADS)
    builder = _import(stage)
    expected = filtered_shape_pairs(builder.body_label, builder.shape_body, env_roots(num_envs), PADS)
    # per env: 2 pads x (2 links + 1 tray slab) + 1 pad-pad pair; the static slab is not a body
    assert len(expected) == 7 * num_envs
    assert _pad_pairs(builder, set(builder.shape_collision_filter_pairs)) == expected


@needs_usd_filter
def test_usd_filter_is_lost_when_builder_exists_first():
    """The multi-world failure on paper: builder built before prestartup -> USD edits never reach it."""
    stage = _stage(2)
    builder = _import(stage)  # replicate path: builder already exists at prestartup
    usd_filter(_env(stage, 2), None, PADS)
    assert _pad_pairs(builder, set(builder.shape_collision_filter_pairs)) == set()


@needs_usd_filter
def test_builder_path_equals_usd_path():
    """replicate_physics=True: pairs added on the existing builder == what the importer gives on the USD path."""
    ref_stage = _stage(2)
    usd_filter(_env(ref_stage, 2), None, PADS)
    ref = _import(ref_stage)
    ref_pairs = _pad_pairs(ref, set(ref.shape_collision_filter_pairs))

    builder = _import(_stage(2))
    assert builder.body_label == ref.body_label and list(builder.shape_body) == list(ref.shape_body)
    assert add_pad_pairs(builder, env_roots(2), PADS) == 14
    got = _pad_pairs(builder, set(builder.shape_collision_filter_pairs))
    assert got == ref_pairs and len(got) == 14
    assert add_pad_pairs(builder, env_roots(2), PADS) == 0  # idempotent


def test_hook_adds_pairs_on_model_init():
    builder = _import(_stage(2))
    hook = multiworld.PadFilterHook(2, PADS)
    with pytest.raises(RuntimeError, match="never ran"):
        hook.check_fired()
    hook._add(builder)
    hook.check_fired()
    assert hook.added == 14


def test_no_cross_env_pairs():
    stage = _stage(2)
    builder = _import(stage)
    pairs = filtered_shape_pairs(builder.body_label, builder.shape_body, env_roots(2), PADS)
    env_of = {s: builder.body_label[b].split("/")[3] for s, b in enumerate(builder.shape_body) if b >= 0}
    assert pairs and all(env_of[a] == env_of[b] for a, b in pairs)


def test_replicated_cfg_swaps_terms():
    term = lambda name, mode="reset", **params: types.SimpleNamespace(  # noqa: E731
        func=types.SimpleNamespace(__name__=name), mode=mode, params=params)
    events = types.SimpleNamespace(
        reset_all=term("reset_scene_to_default"), background_color_randomizer=term("randomize_visual_color"),
        filter_finger_pads=term("filter_rigid_body_collisions", "prestartup", prim_names=PADS),
        randomize_pouches=term("randomize_pouch_poses"))
    cfg = types.SimpleNamespace(events=events, scene=types.SimpleNamespace(num_envs=1, replicate_physics=False))
    info = multiworld.replicated_cfg(cfg, 4)
    assert cfg.scene.num_envs == 4 and cfg.scene.replicate_physics is True
    assert events.filter_finger_pads is None and events.background_color_randomizer is None
    assert events.reset_all is not None and events.randomize_pouches is not None
    assert info["pad_prim_names"] == PADS and info["dropped_visual_dr"] == ["background_color_randomizer"]


def test_replicated_cfg_keeps_visual_color_when_given():
    term = lambda name, mode="reset", **params: types.SimpleNamespace(  # noqa: E731
        func=types.SimpleNamespace(__name__=name), mode=mode, params=params)
    events = types.SimpleNamespace(
        background_color_randomizer=term("randomize_visual_color"),
        light_randomizer=term("randomize_lights"),
        tex=term("randomize_visual_texture_material"),
        filter_finger_pads=term("filter_rigid_body_collisions", "prestartup", prim_names=PADS))
    cfg = types.SimpleNamespace(events=events, scene=types.SimpleNamespace(num_envs=1, replicate_physics=False))
    marker = object()
    info = multiworld.replicated_cfg(cfg, 2, visual_color=marker, light=multiworld.shared_light)
    assert events.background_color_randomizer.func is marker and events.tex is None
    assert events.light_randomizer.func is multiworld.shared_light
    assert info["replicated_visual_color"] == ["background_color_randomizer", "light_randomizer"]
    assert info["dropped_visual_dr"] == ["tex"]


# ------------------------------------------------------------------ Isaac Lab 3.1: the task sets its worlds up itself
def _per_env_cfg(pad_filter="require_finger_pad_filter", keep=True, gravity=False):
    ns = types.SimpleNamespace
    pads = {f"finger_pad_{n.lower()}": ("link", (0, 0, 0), (0, 0, 0)) for n in ("Index", "Thumb")}
    scene = {name: ns(prim_path="{ENV_REGEX_NS}/FingerPad" + name.rsplit("_", 1)[-1].capitalize()) for name in pads}
    term = ns(func=object(), inner=ns(__name__=pad_filter), mode="prestartup", params={})  # wrapped, as asus_lab's terms
    return ns(events=ns(filter_finger_pads=term, color=(color := object())), scene=ns(num_envs=1, **scene),
              actions=ns(arm_action_cfg=ns(enable_gravity_compensation=gravity),
                         finger_pad_tracking=ns(pads=pads, keep_solver_history=keep))), color


def test_per_env_worlds_cfg_leaves_the_task_as_it_is():
    cfg, color = _per_env_cfg()
    term = cfg.events.filter_finger_pads
    info = multiworld.per_env_worlds_cfg(cfg, 4)
    assert cfg.scene.num_envs == 4 and info["pad_prim_names"] == PADS
    assert cfg.events.filter_finger_pads is term and cfg.events.color is color


@pytest.mark.parametrize("change, names", [
    ({"pad_filter": "filter_rigid_body_collisions"}, "filter_finger_pads"), ({"keep": False}, "keep_solver_history"),
    ({"gravity": True}, "enable_gravity_compensation")])
def test_per_env_worlds_cfg_refuses_an_older_task(change, names):
    with pytest.raises(ValueError, match=names):
        multiworld.per_env_worlds_cfg(_per_env_cfg(**change)[0], 1)


def test_the_task_filter_equals_ours():
    """asus_lab filters its pads while Newton builds the model; pad_check compares with the pairs of the 3.0 set-up."""
    env_py = packing_scene_dir() / "env.py"
    if not env_py.is_file():
        pytest.skip("this checkout's task has no builder filter (Isaac Lab 3.0)")
    tree = ast.parse(env_py.read_text())
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "filter_finger_pad_collisions")
    ns = {"ShapeFlags": newton.ShapeFlags}
    exec(compile("from __future__ import annotations\n" + ast.unparse(func), str(env_py), "exec"), ns)
    builder = _import(_stage(1))
    world = int(builder.shape_world[next(s for s, b in enumerate(builder.shape_body) if b >= 0)])
    ours = filtered_shape_pairs(builder.body_label, builder.shape_body, env_roots(1), PADS)
    assert ns["filter_finger_pad_collisions"](builder, world, PADS) == len(ours) == 7
    assert _pad_pairs(builder, set(builder.shape_collision_filter_pairs)) == ours
