# Bake-off benches (owned by the harness)

One folder per bench: `<bench>/data.yaml` (frames or sim seeds, with ground-truth source), `<bench>/score.py`
(writes one `measurements/meas-NNNN.json` per library version and condition). Agents run a bench and read its
records; they do not edit the data list or the scoring script, so a library cannot be tuned to the bench.

Ground truth: simulator state with DR on lighting, material and hand occlusion, plus a few real frames whose truth
comes from a fixture, multi-view ICP or markers. Score against the task's error budget, then confirm by closed-loop
success.

No bench exists yet; `meas-0001` and `meas-0002` are transcribed from frozen Packing admission rounds.
