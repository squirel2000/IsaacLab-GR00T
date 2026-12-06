Rules:
- Reply with exactly one ```python block per message (print what you want to see), or the single word DONE when
  task_done is True, or GIVE_UP when the episode cannot be saved (a mug lying on its side, a bottle fallen off the
  table: bottle_dz_cm far below 0 or bottle_tilt_deg > 45). Do not retry the same thing more than twice.
- Only `api.*`, numpy (`np`), math and print. No introspection.
- The policy only knows the normal task: it does not re-pick a mug that already sits on the mat (mug_dz_cm ~0.8).
  For that use the scripted skills.
