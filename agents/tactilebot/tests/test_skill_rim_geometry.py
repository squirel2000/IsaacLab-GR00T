"""CAD swept-height regression, entirely CPU, with an independent dense check."""
import json,sys
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'hdmi_gates'))
from skill_rim_probe import trajectory_clearance,tilt_clearance_height


def cad():
    d=json.loads((ROOT/'hdmi_gates/hdmi_plug_envelope.json').read_text())
    return np.asarray(d['face_vertices_mm'])-d['pivot_mm']


def sequence(height,contact=.59610538665):
    # Old/new use the same prepare -> tilt -> touch -> dither -> return path;
    # only the free-air rotation height changes. Touch is intentionally in-band.
    tilted_contact=tilt_clearance_height(cad(),[1,0,0],margin_mm=0.)
    states=[(0,contact,'prepare',False),(0,height,'lift',False),
            (10,height,'tilt',True),(10,tilted_contact,'touch',False),
            (10,tilted_contact,'dither+',False),(10,tilted_contact,'dither-',False),
            (10,height,'return_lift',False),(0,height,'untilt',True),
            (0,contact,'descend',False)]
    return [dict(angle_deg=a,height_mm=h,phase=p,free_air=f)for a,h,p,f in states]


def test_old_cad_trajectory_reenters_barrier_near_four_degrees():
    v=cad();height=.5-v[:,2].min()+.47
    def gap(angle):
        return trajectory_clearance(v,[1,0,0],[dict(angle_deg=0,height_mm=height,phase='start'),dict(angle_deg=angle,height_mm=height,phase='tilt',free_air=True)])['min_height_mm']
    lo,hi=0.,10.
    for _ in range(45):
        mid=(lo+hi)/2
        if gap(mid)>.5:lo=mid
        else:hi=mid
    assert 3.5<hi<4.0
    assert gap(4.2)<.5
    assert trajectory_clearance(v,[1,0,0],sequence(height))['free_air_min_height_mm']<0
    print(f'OLD barrier onset={hi:.6f} deg; gap@4.2={gap(4.2):.6f} mm; gap@10={gap(10):.6f} mm')


def test_new_clearance_covers_both_free_air_rotations_and_all_phases():
    v=cad();height=tilt_clearance_height(v,[1,0,0])
    result=trajectory_clearance(v,[1,0,0],sequence(height))
    assert result['free_air_min_height_mm']>=.5+.2
    assert result['free_air_min_height_mm']==pytest.approx(1.)
    assert len(result['segments'])==8
    assert result['min_height_mm']==pytest.approx(.5)  # touch is intentionally in the barrier band
    print(f'NEW pivot clearance={height:.6f} mm; rotation gap={result["free_air_min_height_mm"]:.6f} mm')


def test_sweep_includes_interior_extrema_and_linear_height_change():
    v=np.array([[0.,-7.,-.1],[1.,3.,.2]])
    for h0,h1 in [(0,0),(1,-1)]:
        path=[dict(angle_deg=-120,height_mm=h0,phase='start'),dict(angle_deg=120,height_mm=h1,phase='rotate',free_air=True)]
        actual=trajectory_clearance(v,[1,0,0],path)['min_height_mm']
        t=np.linspace(-2*np.pi/3,2*np.pi/3,20001)
        expected=(v[:,1,None]*np.sin(t)+v[:,2,None]*np.cos(t)+np.linspace(h0,h1,len(t))).min()
        assert actual==pytest.approx(expected,abs=1e-7)


def test_geometry_rejects_invalid_input():
    with pytest.raises(ValueError):trajectory_clearance([], [1,0,0],sequence(1))
    with pytest.raises(ValueError):trajectory_clearance(cad(),[0,0,0],sequence(1))
