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


# ------------------------------------------------------------------ Isaac Lab 3.1: one Newton world per env
def _term(name, mode="reset", **params):
    return types.SimpleNamespace(func=types.SimpleNamespace(__name__=name), mode=mode, params=params)


def _per_env_cfg(**events):
    events.setdefault("filter_finger_pads", _term("filter_rigid_body_collisions", "prestartup", prim_names=PADS))
    return types.SimpleNamespace(
        events=types.SimpleNamespace(**events), scene=types.SimpleNamespace(num_envs=1, replicate_physics=False),
        actions=types.SimpleNamespace(arm_action_cfg=types.SimpleNamespace(enable_gravity_compensation=True)))


@pytest.mark.parametrize("num_envs", [1, 2])
def test_prestartup_term_adds_the_pairs_to_the_builder(num_envs):
    """3.1 has the builder before prestartup, with one env too: the replaced term fills it, the task's own cannot."""
    cfg = _per_env_cfg()
    _info, hook = multiworld.per_env_worlds_cfg(cfg, num_envs)
    builder = _import(_stage(num_envs))
    env = types.SimpleNamespace(sim=types.SimpleNamespace(backend_manager=types.SimpleNamespace(builder=builder)))
    with pytest.raises(RuntimeError, match="never ran"):
        hook.check_fired()
    term = cfg.events.filter_finger_pads
    multiworld.event_func(term)(env, None, **term.params)
    hook.check_fired()
    assert hook.added == 7 * num_envs
    assert _pad_pairs(builder, set(builder.shape_collision_filter_pairs)) == filtered_shape_pairs(
        builder.body_label, builder.shape_body, env_roots(num_envs), PADS)


def test_per_env_worlds_cfg_keeps_the_visual_terms():
    cfg = _per_env_cfg(background_color_randomizer=_term("randomize_visual_color"),
                       light_randomizer=_term("randomize_lights"))
    colour, light = cfg.events.background_color_randomizer.func, cfg.events.light_randomizer.func
    multiworld.per_env_worlds_cfg(cfg, 4)
    assert cfg.events.background_color_randomizer.func is colour and cfg.events.light_randomizer.func is light
    assert cfg.events.filter_finger_pads.mode == "prestartup" and cfg.scene.num_envs == 4
    assert cfg.actions.arm_action_cfg.enable_gravity_compensation is False


def test_deformables_get_the_schema_isaac_lab_31_looks_for():
    """3.1 found "No imported deformable" for the pouch USDs: a bare TetMesh is skipped without the body schema."""
    from pxr import Sdf, UsdShade

    stage = Usd.Stage.CreateInMemory()

    def spawn(prim_path, cfg, translation=None):
        root = UsdGeom.Xform.Define(stage, prim_path).GetPrim()
        UsdGeom.TetMesh.Define(stage, prim_path + "/Slab")
        UsdGeom.Mesh.Define(stage, prim_path + "/SlabVisual")
        material = UsdShade.Material.Define(stage, prim_path + "/Materials/SlabPhysics").GetPrim()
        material.CreateAttribute("newton:kMu", Sdf.ValueTypeNames.Float).Set(5.0e5)
        return root

    DeformableObjectCfg = type("DeformableObjectCfg", (), {})
    pouch = DeformableObjectCfg()
    pouch.spawn = types.SimpleNamespace(func=spawn)
    cfg = _per_env_cfg()
    cfg.scene.tie_bag = pouch
    info, _hook = multiworld.per_env_worlds_cfg(cfg, 1)
    assert info["deformable_schema"] == ["tie_bag"]
    root = pouch.spawn.func("/World/envs/env_0/TieBag", pouch.spawn, translation=(0, 0, 0))
    applied = lambda path: list(stage.GetPrimAtPath(path).GetPrimTypeInfo().GetAppliedAPISchemas())  # noqa: E731
    assert root.GetPath() == "/World/envs/env_0/TieBag" and "PhysicsDeformableBodyAPI" in applied(root.GetPath())
    assert "PhysicsVolumeDeformableSimAPI" in applied("/World/envs/env_0/TieBag/Slab")
    assert applied("/World/envs/env_0/TieBag/SlabVisual") == []
    assert stage.GetPrimAtPath("/World/envs/env_0/TieBag/Materials/SlabPhysics").GetAttribute("newton:kMu").Get() == 5.0e5


def test_per_env_worlds_cfg_needs_the_pad_term():
    cfg = _per_env_cfg(filter_finger_pads=_term("filter_rigid_body_collisions", "reset", prim_names=PADS))
    with pytest.raises(ValueError, match="filter_finger_pads"):
        multiworld.per_env_worlds_cfg(cfg, 1)
