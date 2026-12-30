# curation: checks for robot demonstrations

Decides for every episode whether it may be used for training. CPU only, not tied to one robot or task.
Same layout as the first version (`galloprawdataprocessing`), so it can take its place in the cloud platform.

| Path | Role |
|---|---|
| `run.py` | Command line: one session in, one `qa.json` per episode out |
| `pipeline.py` | Runs the enabled checks on one episode and turns the findings into a verdict |
| `checks/<category>/*.py` | 22 checks in `episode_integrity`, `video_quality`, `motion_quality`. `base.py` is the parent class, `registry.py` finds them by name |
| `mcap_utils.py` | MCAP, videos and `manifest.json` to the one record every check reads (`episode.py`) |
| `signals.py` | Numbers per video frame and per joint |
| `objects.py` | Pictures of the moved object, compared with accepted episodes of each task. The only part with a model (`models/dinov2_small.onnx`, 88 MB, not in git) |
| `baseline.py` | Normal range of each group: same source, robot and task; same camera setup for pictures |
| `policy.py` | Findings to PASS, WARN, REJECT_CANDIDATE or REJECT_HARD |
| `reports.py` | `validated/qa/<episode>.<folder>.<time>.qa.json` |

## Files that control the criteria

| `configs/` | What it controls |
|---|---|
| `check_process.yaml` | Which checks run |
| `thresholds.yaml` | Every number a check compares with |
| `policy.yaml` | Verdict of each finding, and what the platform does with each verdict |
| `scenarios.yaml` | Cameras and limbs each kind of recording uses |
| `objects.npz` | What the object of each task looks like, from accepted whole episodes (no DAgger segments). Made by `offline.cli objects`, never edited by hand |
| `baseline.json` | Normal ranges and reference pictures. Made by `offline.cli scan`, never edited by hand |

A wrong name or value stops the run and names the file and the field.

## Add a check

1. Add a class with `@register_check("<category>")` under `checks/<category>/`. Give it `name`, `codes` and `keys`.
2. Put its numbers in `thresholds.yaml`, its findings in `policy.yaml`, its name in `check_process.yaml`.
3. Add a good and a bad case to `tests/test_curation.py`.

What each check measures, and why each limit is where it is: `openspec/changes/add-data-curation/design.md`.
