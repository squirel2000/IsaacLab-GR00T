"""The supplied robot with springy gel pads on the operating hand. Writes a small USD that refers to the flattened robot copy.

In the supplied model each gel is glued to its finger. Here it becomes a stiff pad on six springs (values from sensors/gel.py), so that
the plug is held by friction and can move a little, as in the soft gel. All other collision shapes of the robot are switched off, except
one box per finger tip that can hit the socket.
"""
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics
from scipy.spatial.transform import Rotation

from hdmi_env.assets.draw import contact
from hdmi_env.config.load import load

PAD = (0.2, 2e-5)  # kg, kg m2: with 0.05 kg about one step in 30000 comes out wrong and the plug jumps (physics/gel_grip.py)
THICK = 0.004  # m
TIP = ((-0.011, 0.011), (-0.019, -0.001), (0.120, 0.1655))  # m, finger tip box: across, behind the gel surface, along the finger
OUTWARD = (1, -1)
AXES = ("x", "y", "z")
SPRINGS = ("v", "normal", "u", "tilt_u", "twist", "tilt_v")  # along and about x, y, z of the gripper base


def _box(stage, path, low, high, friction, dim):
    cube = UsdGeom.Cube.Define(stage, path)
    cube.CreateSizeAttr(1.0)
    cube.CreateExtentAttr([Gf.Vec3f(-0.5), Gf.Vec3f(0.5)])
    cube.AddTranslateOp().Set(Gf.Vec3d(*map(float, np.add(low, high) / 2)))
    cube.AddScaleOp().Set(Gf.Vec3f(*map(float, np.subtract(high, low))))
    cube.CreateVisibilityAttr("invisible")
    contact(cube.GetPrim(), friction, dim)


def hand(robot: Path, side: str, springs: dict, centre: float, path: Path) -> Path:
    """springs in N/mm and N mm/rad as from Gel.springs(); centre = height of the middle of the contact in the gripper base frame, m."""
    g, c = load("gf220"), load("connector")
    path.unlink(missing_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, "Z")
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = stage.DefinePrim("/robot", "Xform")
    stage.SetDefaultPrim(root)
    root.GetReferences().AddReference(str(robot))
    for p in Usd.PrimRange(root):
        if p.IsInstance():
            p.SetInstanceable(False)
    for p in Usd.PrimRange(root):
        if p.HasAPI(UsdPhysics.CollisionAPI):
            UsdPhysics.CollisionAPI(p).CreateCollisionEnabledAttr(False)
    long, wide = (s / 1e3 for s in g["size"])
    middle = g["tip_edge"] / 1e3 - long / 2
    for i, n in enumerate(OUTWARD, 1):
        finger, gel = (stage.GetPrimAtPath(f"/robot/{side}_gripper_{k}{i}") for k in ("finger", "gel"))
        glue = stage.GetPrimAtPath(f"/robot/joints/{side}_gripper_gel{i}_fixed")
        q = UsdPhysics.Joint(glue).GetLocalRot0Attr().Get()
        turn = Rotation.from_quat([*q.GetImaginary(), q.GetReal()])  # gel frame in the finger frame
        glue.SetActive(False)
        m = UsdPhysics.MassAPI(gel)
        m.CreateMassAttr(PAD[0])
        m.CreateDiagonalInertiaAttr(Gf.Vec3f(PAD[1]))
        back = turn.inv()
        m.CreateCenterOfMassAttr(Gf.Vec3f(*map(float, back.apply((0, 0, centre - middle)))))
        j = UsdPhysics.Joint.Define(stage, f"/robot/joints/{side}_gel{i}")
        j.CreateBody0Rel().SetTargets([finger.GetPath()])
        j.CreateBody1Rel().SetTargets([gel.GetPath()])
        j.CreateLocalPos0Attr(Gf.Vec3f(0, 0, centre))
        j.CreateLocalRot0Attr(Gf.Quatf(1, 0, 0, 0))
        j.CreateLocalPos1Attr(Gf.Vec3f(*map(float, back.apply((0, 0, centre - middle)))))
        x, y, z, w = back.as_quat()
        j.CreateLocalRot1Attr(Gf.Quatf(float(w), float(x), float(y), float(z)))
        for kind, share, mass in (("trans", SPRINGS[:3], PAD[0]), ("rot", SPRINGS[3:], PAD[1])):
            for a, name in zip(AXES, share):
                k = springs[name] * (1e3 if kind == "trans" else 1e-3)  # N/m, N m/rad
                d = 1.4 * (k * mass) ** 0.5
                per = 1.0 if kind == "trans" else np.pi / 180  # USD counts turns in degrees
                free = UsdPhysics.LimitAPI.Apply(j.GetPrim(), f"{kind}{a.upper()}")  # the importer leaves out an axis without limits
                free.CreateLowAttr(-0.01 if kind == "trans" else -30.0)
                free.CreateHighAttr(0.01 if kind == "trans" else 30.0)
                drive = UsdPhysics.DriveAPI.Apply(j.GetPrim(), f"{kind}{a.upper()}")
                drive.CreateTypeAttr("force")
                drive.CreateStiffnessAttr(float(k * per))
                drive.CreateDampingAttr(float(d * per))
                drive.CreateTargetPositionAttr(0.0)
        half = np.array([wide / 2, THICK / 2, long / 2])
        mid = np.array([0, -n * THICK / 2, 0])
        size = np.abs(back.apply(half))
        _box(stage, f"{gel.GetPath()}/pad", back.apply(mid) - size, back.apply(mid) + size, c["gel_friction"], 4)
        low, high = np.array(TIP).T
        if n < 0:
            low[1], high[1] = -high[1], -low[1]
        _box(stage, f"{finger.GetPath()}/tip", low, high, c["wall_friction"], 3)
    stage.GetRootLayer().Save()
    return path
