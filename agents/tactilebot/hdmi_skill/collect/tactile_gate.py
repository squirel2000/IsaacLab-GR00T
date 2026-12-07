"""Check A5 source clocks and clean RGB uniqueness over insertion phases."""
import h5py
import numpy as np

from ..record import CONTACT_PHASES, SIDES, TACTILE_HZ

PHYSICS_HZ = 120
MAX_AGE_S = 1 / TACTILE_HZ + 1 / PHYSICS_HZ
MIN_DISTINCT = 0.90
EPSILON = 1e-10


def empty_summary():
    return dict(passed=False, contact_phase_rows=dict.fromkeys(CONTACT_PHASES, 0),
                sides={side: dict(distinct=0, total=0, distinct_fraction=0., max_age_s=None,
                                  age_pass=False, passed=False) for side in SIDES})


def check(path):
    sides = {}
    with h5py.File(path, "r") as file:
        step = file["step"][:]
        phase = file["phase"][:].astype("U")
        phase_rows = {name: int(np.count_nonzero(phase == name)) for name in CONTACT_PHASES}
        contact = np.flatnonzero(np.isin(phase, CONTACT_PHASES))
        for side in SIDES:
            pad = file[f"tactile/{side}_tactile"]
            tick, age = pad["source_tick"][:], pad["age_s"][:]
            age_ticks, source_time = pad["age_ticks"][:], pad["source_time_s"][:]
            digest = pad["clean_rgb_sha256"][:]
            if any(values.shape != step.shape for values in (tick, age, age_ticks, source_time, digest, phase)):
                raise ValueError("invalid A5 row alignment")
            clock_ok = bool(
                np.isfinite(age).all() and (age >= 0).all() and (age <= MAX_AGE_S + EPSILON).all()
                and (tick >= 0).all() and np.issubdtype(tick.dtype, np.integer)
                and (np.diff(tick) >= 0).all()
                and np.array_equal(step - tick, age_ticks)
                and np.allclose(age, (step - tick) / PHYSICS_HZ, rtol=0, atol=EPSILON)
                and np.allclose(source_time, tick / PHYSICS_HZ, rtol=0, atol=EPSILON)
                and (np.char.str_len(digest) == 64).all()
                and np.array_equal(digest[1:][tick[1:] == tick[:-1]],
                                   digest[:-1][tick[1:] == tick[:-1]])
            )
            _, first = np.unique(tick[contact], return_index=True)
            distinct = len(set(digest[contact[first]]))
            total = len(first)
            fraction = distinct / total if total else 0.
            finite = age[np.isfinite(age)]
            sides[side] = dict(distinct=distinct, total=total, distinct_fraction=fraction,
                               max_age_s=float(finite.max()) if len(finite) else None,
                               age_pass=clock_ok, passed=clock_ok and fraction >= MIN_DISTINCT)
        passed = bool(file.attrs.get("complete", False)) and all(pad["passed"] for pad in sides.values())
    return dict(passed=passed, contact_phase_rows=phase_rows, sides=sides)
