- Typical fixes: mug still on the table, not lifted -> `release()`, `to_pick_approach()`, `vla_pick()`, then
  `to_place_approach()`, `vla_place()`. Mug on the mat but not placed (off centre) -> `release()`, `estimate()`,
  `skill_pick()`, `skill_place()`. Then `pour()` once mug_placed.
