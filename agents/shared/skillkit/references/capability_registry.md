# Capability registry: choosing base libraries by measurement

"Base library" here means everything a skill calls but does not own: perception models (SAM3, FoundationPose,
stereo depth), kinematics and planning (Pink IK, cuRobo), math (rotation conversions), and external skill libraries
(RoboSkillHub / ORS). Their code lives in `engines/`; our adapters live in the agent package (for example
`openarm_agent/perception/`). What they can do for a given object and sensor lives in the capability registry.

## Why not choose by description

Tool descriptions are unreliable selectors: retrieval of the right tool tops out at nDCG@10 ≈ 34 on ToolRet, and
rewording a description alone can raise a tool's selection rate more than tenfold. Leaderboards are not accuracy
specs either: BOP counts a pose correct within 5–50 % of the object diameter, while our tolerances are mm.

## Layout (`agents/shared/commons/capability/`)

```
catalog/<library>.yaml        team-written model card: inputs, outputs, licence, VRAM, needs CAD?, symmetric
                              objects?, known failure modes (normalised wording; never copy vendor superlatives)
benches/<bench>/              bake-off owned by the harness: data list, scoring script (agents read only)
measurements/<id>.json        one record per measurement (schema below)
index.json                    generated lookup: key -> latest measurement id and verdict
```

Record:

```json
{"id": "meas-0007", "date": "2026-11-20", "library": "sam3", "version": "<commit>",
 "key": {"object": "mug_black", "sensor": "zed2i.rgb_left", "calibration": "cal_sim640", "view": "head",
         "lighting": "lab_dr", "condition": "hand_occlusion", "metric": "detect_score"},
 "result": {"p95": null, "rate": null, "flip_rate": null, "vram_gb": null, "n": 8},
 "verdict": "fail", "notes": "prompt 'black mug' < 0.2 under occlusion; 'black cup' rescued 6/8",
 "evidence": "var/runs/..."}
```

## Procedure

1. From the Task Card, derive each node's error budget (p95 mm / deg, insertion axis and lateral separately), flip
   rate, rate and VRAM.
2. Hard filters from the catalog: licence, sensor type, CAD needed, latency, VRAM, symmetric objects.
3. Look up `index.json`. A hit with the same key and version is reused; cite its id.
4. Miss → run the bench (simulator truth with DR on lighting, material, hand occlusion; plus a few real frames with
   ground truth from a fixture, multi-view ICP or markers). Score against the task threshold, then confirm by
   closed-loop success.
5. Escalate one level only when the budget is not met: generic → patched generic (multi-view best confidence,
   prompt fallback, size test, memory) → task-specific model (keypoints + PnP, per-part detector on synthetic data)
   → contact / tactile refinement (which must pass the noise replay itself).
6. Never overwrite a measured verdict; a new version or condition is a new record.
