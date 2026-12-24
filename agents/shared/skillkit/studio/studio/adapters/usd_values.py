"""CLI read-only USD measurements, executed in the configured USD environment."""
import json
import sys


def read(path):
    from pxr import Gf, Usd, UsdGeom
    stage=Usd.Stage.Open(path)
    scale=UsdGeom.GetStageMetersPerUnit(stage)
    bounds=UsdGeom.BBoxCache(Usd.TimeCode.Default(),["default","render","proxy"]).ComputeWorldBound(stage.GetPseudoRoot()).ComputeAlignedBox()
    extent=[float(x)*scale for x in bounds.GetSize()]
    density=mass=volume=None
    for prim in stage.Traverse():
        for name in ("physics:density","newton:density","physics:mass","newton:mass"):
            attr=prim.GetAttribute(name)
            if attr and attr.HasAuthoredValueOpinion():
                if name.endswith("density"):
                    density=float(attr.Get())
                else:
                    mass=float(attr.Get())
        points=prim.GetAttribute("points")
        indices=prim.GetAttribute("tetVertexIndices")
        if points and indices and points.Get() and indices.Get():
            vertices=points.Get()
            volume=0.
            transform=UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
            tets=indices.Get()
            if tets and isinstance(tets[0],int):
                tets=[tets[i:i+4] for i in range(0,len(tets),4)]
            for tet in tets:
                a,b,c,d=[transform.Transform(Gf.Vec3d(vertices[i])) for i in tet]
                volume+=abs(Gf.Dot(b-a,Gf.Cross(c-a,d-a)))/6*scale**3
    return dict(extent=extent,tet_volume=volume,density=density,mass=mass)


if __name__=="__main__":
    print(json.dumps(read(sys.argv[1]),allow_nan=False))
