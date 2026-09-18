# OpenDM/DM05 RoboDojo Wiring Summary (Task 6)

**Checkpoint:** `engines/vla/opendm/checkpoints/DM05` (Dexmal's original pretrained release, not fine-tuned). Referenced by path via `deploy.yml`'s `model_path` — no copy.

**Result: WIRING CONFIRMED, EVAL BLOCKED BY GPU VRAM CONTENTION (environment/hardware issue, not an OpenDM/model.py architecture bug).**

- `OpenDM/model.py`'s observation encoding is **not hardcoded** the way `GR00T_N17/model.py` was (Task 4's blocker). It derives camera/state keys from a small `_CAMERA_CANDIDATES` map (`images_1/2/3` -> tuples including `cam_head`/`cam_left_wrist`/`cam_right_wrist`) and from shared `XPolicyLab/utils/process_data.py` helpers for robot state — both of which match RoboDojo's real observation schema exactly (confirmed against `XPolicyLab/utils/debug_env_client.py`'s `get_obs()` fixture). This is a structurally different, more portable adapter than GR00T_N17.
- `--action-type` needed to be passed explicitly as `joint` on the eval command (harness CLI default is `ee`; OpenDM only supports `joint` and raises a clean `ValueError` otherwise). This is a CLI-argument fix, not a file change.
- Two smoke-eval attempts (with `--action-type joint`) both reproduced an identical hang: Isaac Sim's Kit renderer hit `VkResult: ERROR_OUT_OF_DEVICE_MEMORY` ~11 seconds into boot, cascaded into CUDA `illegalAddress` errors and a raytracing-pipeline failure, then deadlocked permanently (Kit's own watchdog looped "Hang detected" every ~2 minutes indefinitely; no `_result.json` was ever written).
- Root cause, diagnosed via `nvidia-smi` during the hang: the OpenDM policy server alone held **22.7 GB** of the RTX 4090's 24.5 GB VRAM (`bf16: false` in `deploy.yml`, i.e. fp32 weights) while sharing GPU 0 with Isaac Sim's own renderer (`--policy-gpu 0 --env-gpu 0`), leaving only ~1.8 GB headroom — consistent with the Vulkan allocation failure observed.
- This is **task-agnostic** (a fixed per-checkpoint VRAM footprint vs. shared-GPU headroom problem, unrelated to `stack_bowls` specifically), so Step 5's additional 2-3 tasks were **not attempted** — they would reproduce the identical hang and burn further GPU time without new information, per this task's own escalation guidance.
- A plausible, deploy.yml-only fix (`bf16: true`, roughly halving the policy server's VRAM footprint) was identified but **not applied** — out of this task's authorized scope (only `model_path`/`norm_stats_path` were pre-authorized edits), and set aside per an explicit mid-task instruction not to expand scope further after the second reproduced hang. Flagged here as a concrete next step for a follow-up task.

See `.superpowers/sdd/2026-09-15-robodojo-xpolicylab-eval/task-6-report.md` for full diagnostic detail (log excerpts, PIDs, nvidia-smi snapshots, kit log lines).

---

## Raw `robodojo.sh summarize` output (no completed evals; included for consistency with Task 4/5's report format)



Progress † marks incomplete evaluation (126 = 42 tasks × 3 seeds). Cells show `mean ±std` across seeds; scores reflect completed cells only. Policies are sorted by overall Avg SR.

| Policy | Progress | Generalization SR (%) | Generalization Score | Precision SR (%) | Precision Score | Long-Horizon SR (%) | Long-Horizon Score | Memory SR (%) | Memory Score | Open SR (%) | Open Score | Avg SR (%) | Avg Score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |

## Generalization: Standard vs Random (25 episodes each)

Each cell shows `mean ±std` across seeds, averaged over the 12 Generalization tasks with completed data for that half. Δ = Random − Standard (mean SR). Sorted by Standard SR.

| Policy | Standard SR (%) | Standard Score | Random SR (%) | Random Score | Δ SR | Δ Score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |

### Per-task Standard vs Random

Additional view only: each of the 12 Generalization tasks is listed as the 25-episode standard split and its `_random` sibling. Columns match the per-policy all-task tables. Existing merged 50-episode scores are unchanged.

## GR00T_N17

| Task | Seed 0 SR (%) | Seed 0 Score | Seed 1 SR (%) | Seed 1 Score | Seed 2 SR (%) | Seed 2 Score | Avg SR (%) | Avg Score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| <nobr>align_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>arrange_largest_number</nobr> |  |  |  |  |  |  |  |  |
| <nobr>build_tower</nobr> |  |  |  |  |  |  |  |  |
| <nobr>classify_objects</nobr> |  |  |  |  |  |  |  |  |
| <nobr>classify_objects_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>cover_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>deposit_coin</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fasten_screws</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fill_egg_holder</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fill_pen_holder</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fold_clothes</nobr> |  |  |  |  |  |  |  |  |
| <nobr>general_pickup</nobr> |  |  |  |  |  |  |  |  |
| <nobr>hang_mugs</nobr> |  |  |  |  |  |  |  |  |
| <nobr>imitate_sorting_sequence</nobr> |  |  |  |  |  |  |  |  |
| <nobr>insert_key</nobr> |  |  |  |  |  |  |  |  |
| <nobr>insert_tubes</nobr> |  |  |  |  |  |  |  |  |
| <nobr>make_kong</nobr> |  |  |  |  |  |  |  |  |
| <nobr>make_toast</nobr> |  |  |  |  |  |  |  |  |
| <nobr>match_and_pick_from_conveyor</nobr> |  |  |  |  |  |  |  |  |
| <nobr>organize_table</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pack_objects_into_box</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pick_from_conveyor_by_image</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_Xylophone</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_stacking_toy</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_tic_tac_toe</nobr> |  |  |  |  |  |  |  |  |
| <nobr>plug_in_charger</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_balls_into_vase</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_liquid_into_cup</nobr> |  |  |  |  |  |  |  |  |
| <nobr>press_by_number</nobr> |  |  |  |  |  |  |  |  |
| <nobr>push_T</nobr> |  |  |  |  |  |  |  |  |
| <nobr>put_bottles_into_dustbin</nobr> |  |  |  |  |  |  |  |  |
| <nobr>solve_equation</nobr> |  |  |  |  |  |  |  |  |
| <nobr>sort_nesting_dolls_by_size</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_blocks_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_bowls</nobr> |  |  |  |  |  |  |  |  |
| <nobr>store_laptop_and_headphones</nobr> |  |  |  |  |  |  |  |  |
| <nobr>store_tools_in_toolbox</nobr> |  |  |  |  |  |  |  |  |
| <nobr>swap_T</nobr> |  |  |  |  |  |  |  |  |
| <nobr>swap_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>sweep_blocks</nobr> |  |  |  |  |  |  |  |  |
| **Avg (per seed)** |  |  |  |  |  |  |  |  |

## demo_policy

| Task | Seed 0 SR (%) | Seed 0 Score | Seed 1 SR (%) | Seed 1 Score | Seed 2 SR (%) | Seed 2 Score | Avg SR (%) | Avg Score |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| <nobr>align_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>arrange_largest_number</nobr> |  |  |  |  |  |  |  |  |
| <nobr>build_tower</nobr> |  |  |  |  |  |  |  |  |
| <nobr>classify_objects</nobr> |  |  |  |  |  |  |  |  |
| <nobr>classify_objects_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>cover_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>deposit_coin</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fasten_screws</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fill_egg_holder</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fill_pen_holder</nobr> |  |  |  |  |  |  |  |  |
| <nobr>fold_clothes</nobr> |  |  |  |  |  |  |  |  |
| <nobr>general_pickup</nobr> |  |  |  |  |  |  |  |  |
| <nobr>hang_mugs</nobr> |  |  |  |  |  |  |  |  |
| <nobr>imitate_sorting_sequence</nobr> |  |  |  |  |  |  |  |  |
| <nobr>insert_key</nobr> |  |  |  |  |  |  |  |  |
| <nobr>insert_tubes</nobr> |  |  |  |  |  |  |  |  |
| <nobr>make_kong</nobr> |  |  |  |  |  |  |  |  |
| <nobr>make_toast</nobr> |  |  |  |  |  |  |  |  |
| <nobr>match_and_pick_from_conveyor</nobr> |  |  |  |  |  |  |  |  |
| <nobr>organize_table</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pack_objects_into_box</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pick_from_conveyor_by_image</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_Xylophone</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_stacking_toy</nobr> |  |  |  |  |  |  |  |  |
| <nobr>play_tic_tac_toe</nobr> |  |  |  |  |  |  |  |  |
| <nobr>plug_in_charger</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_balls_into_vase</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>pour_liquid_into_cup</nobr> |  |  |  |  |  |  |  |  |
| <nobr>press_by_number</nobr> |  |  |  |  |  |  |  |  |
| <nobr>push_T</nobr> |  |  |  |  |  |  |  |  |
| <nobr>put_bottles_into_dustbin</nobr> |  |  |  |  |  |  |  |  |
| <nobr>solve_equation</nobr> |  |  |  |  |  |  |  |  |
| <nobr>sort_nesting_dolls_by_size</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_blocks_by_language</nobr> |  |  |  |  |  |  |  |  |
| <nobr>stack_bowls</nobr> |  |  |  |  |  |  |  |  |
| <nobr>store_laptop_and_headphones</nobr> |  |  |  |  |  |  |  |  |
| <nobr>store_tools_in_toolbox</nobr> |  |  |  |  |  |  |  |  |
| <nobr>swap_T</nobr> |  |  |  |  |  |  |  |  |
| <nobr>swap_blocks</nobr> |  |  |  |  |  |  |  |  |
| <nobr>sweep_blocks</nobr> |  |  |  |  |  |  |  |  |
| **Avg (per seed)** |  |  |  |  |  |  |  |  |

