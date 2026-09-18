# RoboDojo OpenDM/DM_05 Official Checkpoint — Multi-Task Confirmation

**Checkpoint used:** RoboDojo's own official reference `DM_05` checkpoint
(`TalentBoy/mm-robodojo`, `base_model: Dexmal/DM05`), manually fetched from
`hf://datasets/RoboDojo-Benchmark/RoboDojo/ckpt/RoboDojo/DM_05/RoboDojo-sim-arx_x5-ee-0/checkpoint-mm-robodojo`
and wired into `XPolicyLab/policy/OpenDM/deploy.yml` via the `model_path` key — the same mechanism
already used for this repo's own `DM05` checkpoint, just pointed at a different directory. `bf16: true`
(from the earlier bf16-fix task) was kept, since this is the same fp32-on-disk DM0.5 architecture and
the VRAM math is unchanged.

**Naming-mismatch workaround:** `download_ckpt.sh`'s automatic path (`bash scripts/RoboDojo/
download_ckpt.sh huggingface DM05`) does not work for this repo — its `POLICY_NAME_MAP` expects a local
adapter directory named `DM_05`, but this repo's adapter is `OpenDM` (normalized names `"dm05"` vs
`"opendm"` don't match; confirmed by reading the script's own `resolve_local_policy()` logic and by
`git ls-tree` on the remote repo, not just asserted). Worked around by manually extending the existing
sparse LFS clone (`.cache/robodojo_ckpt_huggingface_repo`, already present from the GR00T_N17 official
checkpoint task) with `git sparse-checkout add ckpt/RoboDojo/DM_05` + `git lfs pull
--include="ckpt/RoboDojo/DM_05/**"`, then pointing `deploy.yml`'s `model_path` directly at the result —
bypassing the script's name-resolution entirely, without creating any new `policy/DM_05` adapter
directory or touching adapter code. No `git add`/`git commit` anywhere, including inside `.cache/`
(confirmed gitignored).

**A real naming curiosity found along the way:** the remote checkpoint's directory is named
`RoboDojo-sim-arx_x5-ee-0` (end-effector action space, single seed) — there is no joint-space `DM_05`
variant available at all. But `OpenDM/model.py` hardcodes `action_type` to `joint`-only
(`raise ValueError` otherwise) and always emits joint/gripper state descriptors regardless of the
config value, so there was no way to honor the checkpoint's own `-ee-` label even if desired.
Mechanically this was fine — the checkpoint's own `norm_stats.json` action arrays are exactly 14-dim,
matching the adapter's hardcoded requirement — and empirically the checkpoint not only ran cleanly but
**succeeded** on `stack_bowls`. Flagged as a semantic curiosity worth a closer look for competence
numbers specifically, not a pipeline defect.

**Tasks run** (one episode each, `--eval-num 1`), `stack_bowls` (required) plus the same 3 tasks
GR00T_N17's Task 5-redux used, for a like-for-like comparison across policy families:

| Task | Dimension | Wall-clock | `eval_time` | `success_rate` | `score` |
| --- | --- | ---: | ---: | ---: | ---: |
| `stack_bowls` | generalization | 148s | 1 | **1.0** | **100.0** |
| `swap_blocks` | memory | 181s | 1 | 0.0 | 0.0 |
| `deposit_coin` | precision | 132s | 1 | 0.0 | 0.0 |
| `general_pickup` | open | 128s | 1 | 0.0 | 0.0 |

**Result: all 4 tasks completed cleanly** — real `_result.json` for each (`eval_time: 1`, no crash, no
hang), with `stack_bowls` actually succeeding outright (`success_rate: 1.0`, 3 `*_success.mp4` camera
videos) rather than merely producing a non-crashing failed episode. GPU was confirmed idle
(≤248 MiB / 24564 MiB, ≤6% util) before every launch, and each run's own VRAM/utilization trajectory
matched the known-healthy "loading + real compute" signature (non-trivial, sustained utilization),
distinct from the maxed-VRAM/~0-1%-util hang signature this session diagnosed twice earlier for OpenDM
under fp32. This confirms the RoboDojo+XPolicyLab pipeline is sound end-to-end for the `OpenDM`
adapter with its own official reference checkpoint, across 4 different tasks spanning 4 of the 5
capability dimensions.

The ~23.3GB `git lfs pull` took ~5 hours wall-clock (vs GR00T_N17's ~2h10m for a similar size), driven
by external network throughput variability (confirmed via `/proc/<pid>/io` byte counters and an
`ESTAB` TCP socket — continuously progressing, not stalled) rather than anything in this repo.

Full command pattern used for each (only `--task` changed):

```bash
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/OpenDM \
  --task <TASK> --ckpt DM05_official --action-type joint \
  --policy-env opendm-xpl --eval-env RoboDojo --eval-num 1
```

Full task report:
`.superpowers/sdd/2026-09-15-robodojo-xpolicylab-eval/task-extra-opendm-official-ckpt-report.md`
