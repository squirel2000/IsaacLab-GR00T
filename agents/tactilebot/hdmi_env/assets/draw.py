"""Small helper that writes simple shapes with materials to a USD file."""
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade
from scipy.spatial import ConvexHull

SOLREF, SOLIMP = [0.001, 1.0], [0.99, 0.999, 0.0001, 0.5, 2.0]  # contact time constant [s] and damping ratio; hardness


def contact(prim, friction: float, dim: int = 3):
    """Collision with the hard contact settings of physics/g0_scene.py."""
    UsdPhysics.CollisionAPI.Apply(prim)
    for key, kind, value in (("condim", Sdf.ValueTypeNames.Int, dim), ("solref", Sdf.ValueTypeNames.DoubleArray, SOLREF),
                             ("solimp", Sdf.ValueTypeNames.DoubleArray, SOLIMP)):
        prim.CreateAttribute(f"mjc:{key}", kind).Set(value)
    path = prim.GetPath().AppendChild("rub")
    look = UsdShade.Material.Define(prim.GetStage(), path)
    rub = UsdPhysics.MaterialAPI.Apply(look.GetPrim())
    rub.CreateStaticFrictionAttr(friction)
    rub.CreateDynamicFrictionAttr(friction)
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(look, materialPurpose="physics")


class Drawing:
    def __init__(self, path: Path, looks: dict, unit: float):
        """looks: name -> (rgb, metallic, roughness) or name -> dict(diffuse=, rough=, normal=) with picture files. unit in m."""
        self.stage = s = Usd.Stage.CreateInMemory()
        self.path, self.unit, self.looks = path, unit, {}
        UsdGeom.SetStageUpAxis(s, "Z")
        UsdGeom.SetStageMetersPerUnit(s, 1.0)
        s.SetDefaultPrim(UsdGeom.Xform.Define(s, "/Root").GetPrim())
        for name, look in looks.items():
            self._look(name, look)

    def _look(self, name, look):
        at, types = f"/Root/Looks/{name}", Sdf.ValueTypeNames
        material, shader = UsdShade.Material.Define(self.stage, at), UsdShade.Shader.Define(self.stage, f"{at}/shader")
        shader.CreateIdAttr("UsdPreviewSurface")
        if isinstance(look, dict):
            st = UsdShade.Shader.Define(self.stage, f"{at}/st")
            st.CreateIdAttr("UsdPrimvarReader_float2")
            st.CreateInput("varname", types.String).Set("st")
            for use, file in look.items():
                t = UsdShade.Shader.Define(self.stage, f"{at}/{use}")
                t.CreateIdAttr("UsdUVTexture")
                t.CreateInput("file", types.Asset).Set(str(file))
                t.CreateInput("sourceColorSpace", types.Token).Set("sRGB" if use == "diffuse" else "raw")
                for wrap in ("wrapS", "wrapT"):
                    t.CreateInput(wrap, types.Token).Set("repeat")
                t.CreateInput("st", types.Float2).ConnectToSource(st.ConnectableAPI(), "result")
                if use == "normal":
                    t.CreateInput("scale", types.Float4).Set(Gf.Vec4f(2, 2, 2, 1))
                    t.CreateInput("bias", types.Float4).Set(Gf.Vec4f(-1, -1, -1, 0))
                key, kind, out = {"diffuse": ("diffuseColor", types.Color3f, "rgb"), "rough": ("roughness", types.Float, "r"),
                                  "normal": ("normal", types.Normal3f, "rgb")}[use]
                t.CreateOutput(out, types.Float if out == "r" else types.Float3)
                shader.CreateInput(key, kind).ConnectToSource(t.ConnectableAPI(), out)
        else:
            rgb, metal, rough = look
            shader.CreateInput("diffuseColor", types.Color3f).Set(Gf.Vec3f(*rgb))
            shader.CreateInput("metallic", types.Float).Set(metal)
            shader.CreateInput("roughness", types.Float).Set(rough)
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        self.looks[name] = material

    def mesh(self, name, look, points, counts, indices, uv=None):
        """uv: one texture position per face corner."""
        m = UsdGeom.Mesh.Define(self.stage, f"/Root/{name}")
        m.CreatePointsAttr([Gf.Vec3f(*map(float, p)) for p in np.asarray(points) * self.unit])
        m.CreateFaceVertexCountsAttr(list(map(int, counts)))
        m.CreateFaceVertexIndicesAttr(list(map(int, indices)))
        m.CreateSubdivisionSchemeAttr("none")
        m.CreateDoubleSidedAttr(True)
        if uv is not None:
            st = UsdGeom.PrimvarsAPI(m).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying)
            st.Set([Gf.Vec2f(*map(float, t)) for t in uv])
        UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(self.looks[look])

    def loft(self, name, look, loops, cap_first=False, cap_last=False, flat_uv=None):
        """Surface through [(outline n x 2, z), ...]. flat_uv: (width, height) of a picture laid flat on x, y."""
        n = len(loops[0][0])
        points = np.concatenate([np.column_stack((o, np.full(n, z))) for o, z in loops])
        i, j = np.arange(n), (np.arange(n) + 1) % n
        faces = [np.stack((k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i), 1).reshape(-1) for k in range(len(loops) - 1)]
        counts = [4] * (n * (len(loops) - 1))
        for on, k in ((cap_first, 0), (cap_last, len(loops) - 1)):
            if on:
                faces.append(np.stack((np.full(n, len(points)), k * n + i, k * n + j), 1).reshape(-1))
                points = np.vstack((points, [*np.mean(loops[k][0], 0), loops[k][1]]))
                counts += [3] * n
        index = np.concatenate(faces)
        self.mesh(name, look, points, counts, index, None if flat_uv is None else points[index, :2] / flat_uv + 0.5)

    def box(self, name, look, size, centre, tile=None):
        """tile: size of one repeat of the picture; without it the box needs no picture."""
        x, y, z = np.array(size) / 2
        c = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z], [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]])
        sides = {(0, 1): [(4, 5, 6, 7), (3, 2, 1, 0)], (0, 2): [(0, 1, 5, 4), (2, 3, 7, 6)], (1, 2): [(1, 2, 6, 5), (3, 0, 4, 7)]}
        index = [i for faces in sides.values() for f in faces for i in f]
        uv = None if tile is None else [c[i][list(ax)[::-1]] / tile for ax, faces in sides.items() for f in faces for i in f]
        self.mesh(name, look, c + centre, [4] * 6, index, uv)

    def tube(self, name, look, line, radius, around=20):
        """Round tube along a line of points."""
        line = np.asarray(line, float)
        ahead = np.gradient(line, axis=0)
        ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
        side, points = np.array([0, 1.0, 0]), []
        for p, t in zip(line, ahead):
            side = side - t * (side @ t)
            side /= np.linalg.norm(side)
            a = np.linspace(0, 2 * np.pi, around, endpoint=False)[:, None]
            points.append(p + radius * (np.cos(a) * side + np.sin(a) * np.cross(t, side)))
        i, j, n = np.arange(around), (np.arange(around) + 1) % around, around
        faces = [np.stack((k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i), 1).reshape(-1) for k in range(len(line) - 1)]
        self.mesh(name, look, np.concatenate(points), [4] * (n * (len(line) - 1)), np.concatenate(faces))

    def body(self, mass: float, centre, inertia):
        """Make the whole drawing one free rigid body. kg, m, kg m2."""
        root = self.stage.GetDefaultPrim()
        UsdPhysics.RigidBodyAPI.Apply(root)
        m = UsdPhysics.MassAPI.Apply(root)
        m.CreateMassAttr(mass)
        m.CreateCenterOfMassAttr(Gf.Vec3f(*centre))
        m.CreateDiagonalInertiaAttr(Gf.Vec3f(*inertia))
        m.CreatePrincipalAxesAttr(Gf.Quatf(1, 0, 0, 0))

    def collider(self, name, points, friction: float):
        """Invisible convex collision shape around these points."""
        p = np.asarray(points, float)
        hull = ConvexHull(p)
        faces = [t if np.dot(np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]]), e[:3]) > 0 else t[::-1] for t, e in zip(hull.simplices, hull.equations)]
        m = UsdGeom.Mesh.Define(self.stage, f"/Root/contact/{name}")
        m.CreatePointsAttr([Gf.Vec3f(*map(float, q)) for q in p * self.unit])
        m.CreateFaceVertexCountsAttr([3] * len(faces))
        m.CreateFaceVertexIndicesAttr([int(i) for f in faces for i in f])
        m.CreateSubdivisionSchemeAttr("none")
        m.CreateVisibilityAttr("invisible")
        contact(m.GetPrim(), friction)
        UsdPhysics.MeshCollisionAPI.Apply(m.GetPrim()).CreateApproximationAttr("convexHull")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stage.GetRootLayer().Export(str(self.path))
