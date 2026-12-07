# hdmimon — HDMI ForceHarness monitor

A read-only web monitor for the HDMI ForceHarness sim episodes. It follows ForceHarness **fhmon**
(MIT, vendored in `third_party/forceharness_fhmon/`): the server uses only the Python standard library
plus numpy for the `.npz` traces, draws inline SVG with no CDN, and never writes inside episode folders.
It has three pages, Live, Records and Compare, plus an Episode page. Each episode is shown with the four
HDMI panels.

## Launch (one line, run from the tactilebot root)

```bash
conda run --no-capture-output -n env_gr00t python -m hdmi_gates.hdmimon --port 8765
```

Open <http://127.0.0.1:8765/>. Options: `--root DIR` (default `var/hdmi_gates/skill`), `--batch 'fh_*'`
(batch folder glob), `--host 0.0.0.0` (LAN, read-only pages with no authentication), `--refresh 5`
(Live auto-refresh, in seconds), `--warm` (build every summary before serving), `--no-cache`.
If port 8765 is taken, use another one, for example `--port 8766`. On 2026-11-25 another process on
this workstation was already listening on 8765.

From another computer, either forward the port with `ssh -L 8765:127.0.0.1:8765 <workstation>` and
open `http://127.0.0.1:8765/` locally, or start with `--host 0.0.0.0` and open
`http://<workstation-ip>:8765/` from the LAN.

Export to fhmon's layout (episode.json + action_NN.json) under `var/hdmi_gates/monitor/exports/`:

```bash
conda run -n env_gr00t python -m hdmi_gates.hdmimon export        # --force to rewrite, --batch 'fh_f2_*'
```

## Pages

| Page | What it shows |
|---|---|
| **Live** (`/live`) | Refreshes every 5 s. It finds the newest running episode from each batch's `chain.log` (a `launch` with no `finished`, and `chain.log` or `run.log` touched in the last 10 min). It shows the sim step and sim time (step × 1/120 s) from the tail of `run.log`, the simulator wall time, the batch progress, a step-vs-wall sparkline and the latest `[vision_entry]` events, with an estimate of the current node. Below that are all panels for the most recently finished episode. |
| **Records** (`/records`) | All episodes in the `fh_*` batches, with columns batch, condition, outcome, truth seated, truth depth, rim peak, in-hole peak, contact time, R13 own rotation, unload / withdraw result and layer. You can filter by batch and by text, and include the free-air replays. |
| **Compare** (`/compare?a=fh_f2_formal&b=fh_f2_r7_batch`) | Summary statistics for two batches side by side: seated count, outcomes, median/max peaks with cap violations, median contact time, R13 median/max with pass counts, and unload/withdraw counts. Also an R13-vs-contact-time scatter with the 0.2°, 11 s and creep lines, and a per-condition table. |
| **Episode** (`/episode?id=<batch>/<cond>/attemptN`) | Metric tiles and panels (a)–(d). Links to `/api/fhmon` (the fhmon `episode.json`) and `/api/episode` (the summary JSON). |

JSON APIs: `/api/live`, `/api/episodes`, `/api/episode?id=`, `/api/fhmon?id=`, `/api/compare?a=&b=`.

## HDMI panels

- **(a) Node/phase lane.** Each FH phase is placed in one of the node rows N0–N7. `observation_*` and
  `observe_hold` go to N0 (vision). `align_above`, `approach` and `pre_descent_hold` go to N1.
  `vertical_entry` goes to N3, `insert` to N4/N5, `unload` to N6 and `withdraw` to N7. N2 (in-hand pose
  check) has no phase yet. Under the lanes, a call row places each primitive call on the timeline.
- **(b) Per-call source tag.** Calls from `vision.json`, written by the fixed `vision_entry` program,
  are tagged *code skill · L0*. Rows from the tool runner's JSONL (`hdmi_gates/fh_agent_runner.py`;
  any `*.jsonl` in the attempt folder or in `vision_entry_s1/`) are tagged *agent · L2*. A row can
  override this with `"source": "skill" | "recovery" | "agent"`.
- **(c) Escalation layer.** Shows L0 / L1 / L2 / L3 with call counts and the current (highest) layer.
  `retry_lift` and `free_air_retry` are counted as the L0 skill's built-in retries. No admitted L1
  recovery library exists yet.
- **(d) In-hand rotation, R13 (user, 2026-11-25).** R13 is the episode's own SO(3) change of
  `plug_in_hand` from the tick before first socket contact to the last `fh_unload` tick. First contact
  is the first tick at or after `motion_start_tick` with `socket_primitive_peak_N > 0`. Contact time is
  (last unload tick − first contact tick) × `dt_s`. The chart plots rotation against time since first
  contact, with the 0.2° line, the 11 s target, the unload end and the ~0.018°/s sim grasp-creep
  reference. Below it are the tared force traces (axial Fz, lateral |Fxy|, moment |M| in N·mm) with the
  ±3 N / ±5 N cap lines and phase bands.

Batches without `diagnostic.npz` (for example `fh_f2_formal`) use a **proxy** taken from `rotation.npz` +
`motion.json`. Its contact flag turns on at the start of `vertical_entry`, not at socket contact, so
R13 and contact time come out too high. On `fh_f2_r7_smoke/o0.5_d0_t0` the proxy gives 0.317° / 19.2 s
against the true 0.268° / 16.5 s. Proxy values are marked "≈" and there is no force panel for them.
Missing files are reported in the page notes.

## Data and cache

Data is read from `<root>/<batch>/<condition>[/control]/attemptN/`:
- `results.json`, `launch.json` and `run.log`;
- `vision_entry_s1/{vision.json, motion.json, rotation.npz, diagnostic.npz}`;
- the tool-runner JSONL, when present;
- `<batch>/chain.log`.

Summaries are cached in memory and under `var/hdmi_gates/monitor/cache/`. The cache key is each source
file's (mtime_ns, size), so a rewritten npz is re-read automatically. Tests: `tests/test_hdmimon.py`.
