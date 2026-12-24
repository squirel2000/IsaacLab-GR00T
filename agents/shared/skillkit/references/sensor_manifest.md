# Sensor Manifest and fidelity

The Manifest lists, per channel, what the real robot can measure and how faithfully the simulator reproduces it.
It exists because "the simulator has a force channel" was taken to mean "the robot can use force": HDMI's F input
was the ideal gel-spring wrench (no real GelSight measures it) and T was ideal marker coordinates. Both survived two
formal releases before anyone checked.

## Fidelity is not quantization

Fidelity answers one question: if the skill makes a decision from this simulated signal, will the same decision
come out on the robot? It covers measurability, noise, latency, update rate, range, resolution and calibration
coverage. Quantization (resolution) is only one of those.

| Level | Example | Deploy decisions | Admission |
|---|---|---|---|
| F0 not measurable on the robot | object GT pose, contact flags, gel-spring wrench | no | no; grader / diagnosis only |
| F1 measurable, simulated ideal | wrist F/T with no noise model; marker field calibrated only for normal force | no | no; add a noise model |
| F2 measured noise, latency, rate injected | ZED 2i RGB-D with calibrated intrinsics; F/T σ 0.1 N | yes | yes, after noise replay |
| F3 F2 plus sim-to-real gap checked on real data | camera pose error measured on real frames | yes | yes |

## Writing a row

- `native`: the raw output (e.g. "tactile RGB 320x240 @ 30 Hz").
- `derived`: each quantity computed from it, with the pipeline, valid range and measured p95 error (link the
  capability measurement). Only listed derived quantities may be used.
- `noise`: sigma, latency, rate and where they came from (datasheet or measured). F2 requires a source.
- `not_measurable`: quantities the task might want that no channel gives (liquid level, contact force at the
  fingertip, connector seat depth). Listing them early turns a late surprise into a SensorRequest on day 0.

## Noise replay (S7)

Replay recorded decisions with the measured noise, latency and rate of each F2 channel and count how many decisions
survive. HDMI: entry decision 41–43 % with wrist F/T σ 0.1 N, 24 % at GF220 grade, seat 4–5 %, unload ≤ 0.6 %. At
σ 0.5 N, 72 % of the 3 N cap triggers were false. A row that says "wrist F/T on the robot σ ≥ 0.1 N; gel-spring
wrench not measurable; marker field calibrated for normal force only" would have exposed this before admission.

Real camera channels require model (vendor and model) and depth ({has: bool, range_m: [min, max]}). Null denotes an unknown declaration. Non-camera channels may omit both.
