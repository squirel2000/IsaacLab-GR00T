# RoboDojo GR00T_N17 Official Checkpoint — Multi-Task Confirmation (Task 5 redux)

**Checkpoint:** RoboDojo's own official reference `GR00T_N17` checkpoint,
`XPolicyLab/policy/GR00T_N17/checkpoints/RoboDojo-sim-arx_x5-joint-0` (a co-trained multi-task
checkpoint, resolved to `RoboDojo-cotrain-arx_x5-3500-joint-0/checkpoint-60000`) — the same checkpoint
a supplementary task downloaded and confirmed clean on `stack_bowls` (`generalization` dimension).
`deploy.yml` was already correctly wired for it; no edit was made here.

**Purpose:** the original Task 5 ("confirm 2-3 more tasks for GR00T-N1.7") was skipped when Task 4
found this repo's own OpenArm-O6 checkpoint architecturally incompatible with the adapter. This task
redoes Task 5's actual goal — checking the eval path holds up across different task types, not just
`stack_bowls` — using the official checkpoint that is known to load and run.

**Tasks run** (one episode each, `--eval-num 1`), chosen to span 3 capability dimensions distinct from
`stack_bowls`'s own (`generalization`):

| Task | Dimension | Wall-clock | `eval_time` | Result |
| --- | --- | ---: | ---: | --- |
| `swap_blocks` | memory | 168s | 1 | clean, `success: false`, `score: 0.0` |
| `deposit_coin` | precision | 103s | 1 | clean, `success: false`, `score: 0.0` |
| `general_pickup` | open | 100s | 1 | clean, `success: false`, `score: 0.0` |

**Result: all 3 completed cleanly** — real `_result.json` for each (`eval_time: 1`, no crash, no hang),
plus 3 camera videos per task. GPU was confirmed idle (261 MiB / 24564 MiB, 3-4%) before every launch.
None of the tasks failed the policy (all scored 0.0 / did not succeed), but per this session's own
completion bar, score is not the criterion — a real, non-crashing inference episode is. This confirms
the GR00T_N17/XPolicyLab adapter and eval path are robust across at least 4 different tasks spanning 4
of the 5 capability dimensions with this official checkpoint (the architectural crash found in Task 4
was specific to this repo's own OpenArm-O6 checkpoint's mismatched observation-key naming, not a defect
in the pipeline itself).

Full command pattern used for each (only `--task` changed):

```bash
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/GR00T_N17 \
  --task <TASK> --ckpt sim_joint0 --action-type joint \
  --policy-env uv --eval-env RoboDojo --eval-num 1
```

Full diagnostic detail (dimension listing, per-task logs, self-review) is in
`.superpowers/sdd/2026-09-15-robodojo-xpolicylab-eval/task-5-redux-report.md`.

**Note on the raw `summarize` output below:** it shows 0 filled cells for `GR00T_N17` despite these 4
clean runs on disk. This is expected — `summarize` aggregates the standard 25/50-episode-per-seed
benchmark protocol (columns are Seed 0/1/2), not raw presence of any `_result.json`; our 1-episode
smoke runs (with a free-text `--ckpt sim_joint0` label rather than a seed-parseable name) don't
populate that schema. The per-task `_result.json` files listed above are the ground truth for this
task's purpose.

---

## Raw `robodojo.sh summarize` output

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

## OpenDM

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
