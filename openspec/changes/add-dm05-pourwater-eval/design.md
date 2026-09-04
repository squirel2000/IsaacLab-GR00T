# Design

## Context

Dexmal released DM0.5 as OpenDM (Apache-2.0 code) with checkpoints on Hugging Face, but **no technical paper** — only a blog post, the repo, and its `docs/`. Every architectural claim below is sourced from the repo's own code or documentation, never from secondary reporting; where the blog and the model card disagree (parameter count: "4B VLM + 680M action expert" vs a "6B" model card), the disagreement is recorded rather than resolved.

Three facts from reading `opendm/` shape this design:

- `PadAction(32)` terminates the transform pipeline in all four training entry points (`dm05_libero.py`, `dm05_robotwin2.py`, `dm05_vla_arena.py`, `exp/dm05_exp.py`). The action space is internally fixed at 32 dims; `output_action_dim` masks it (`action_mask[..., :output_action_dim] = 1.0`). Our 26 dims fit without touching the architecture.
- `RobotStateDesc` has exactly three tags — `JOINT`, `EEF`, `GRIPPER` — and all seven registered robots use a single 1-D `GRIPPER`. A 6-DoF LinkerHand can only be encoded as six `JOINT` dims: syntactically valid, semantically wrong, and outside the pretraining distribution.
- Inference validates that `output_action_dim` equals the normalization-statistics dimension and errors otherwise. **There is therefore no zero-shot path**: the 14-dim base checkpoint cannot be pointed at a 26-dim robot without fine-tuning. Any "just try it and see" probe is infrastructure validation only.

The evaluation target changed during design. Can-sorting was the obvious choice — it is where every GR00T baseline lives — until the existing eval logs were read: `n17_lr5e5_300k` is 100/100 with zero truncations. Pour-water replaces it, and confirming pour-water is *also* not saturated became Phase 0.

## Goals / Non-Goals

**Goals**

- Answer one question: on our robot, our data, our task, does DM0.5 beat GR00T N1.7 — and if not, is the gap attributable to the dexterous-hand pretraining gap?
- Make the answer trustworthy: symmetric tuning method, symmetric camera count, stated statistical power, and a metric that survives saturation.
- Fail cheaply. Each phase ends at a gate that can kill the change before the next phase's cost is incurred.
- Leave the integration reproducible in-repo, so the result is not a number in a chat log.

**Non-Goals**

- Reproducing any published DM0.5 benchmark figure. See the proposal's out-of-scope list.
- Shipping DM0.5 in a product. This is a research comparison; productisation is a separate decision that depends on this outcome.
- Beating DM0.5's reported numbers, or explaining them. We measure our task only.
- Building the grouped MLP action projector. It is the documented fallback, not part of the measured configuration.

## Decisions

### 1. Pour-water with randomization built up front

Can-sorting is disqualified by measurement, not by preference: 100/100 with zero truncations gives the incumbent a Wilson interval of [96.3%, 100%], against which a challenger must fall below ~90% to register as different at n=100. Pour-water is contact-rich, narrow-tolerance, and carries three cameras natively, so it is the best base task we already own — but it saturates in simulation too, so the shipped configuration is not the arena.

The task already randomizes bottle and mug placement within roughly ±5 cm, mug yaw over a quarter turn, and bottle colour over two channels; that is evidently not enough. A **randomized tier** widens each of those, opens mug yaw to a full turn, frees the third colour channel, and adds the `randomize_lights` term that exists in the project's own `mdp/events.py` but is unused by this task. The clean tier stays registered and is reported alongside, mirroring RoboTwin 2.0's clean/randomized split.

The gate is no longer "is it saturated" but "is it in a usable band": the N1.7 baseline should land roughly between 40% and 85% on the randomized tier. Above 95% there is no headroom to measure into; below 40% a difference cannot be attributed to the model rather than to noise.

### 2. Three cameras on both sides, which costs a new baseline

Every existing N1.7 baseline is `pov_list: [head]`. DM0.5's base checkpoint expects three images and its context-abstraction layer is built to fuse multiple views over time. Running DM0.5 at three cameras against a one-camera N1.7 would confound camera count with model identity; running both at one camera would deliberately disable the thing DM0.5 is claimed to be good at. Both sides get three cameras, and the N1.7 baseline is retrained accordingly. The cost is one extra training run; the alternative is an uninterpretable result.

### 3. Symmetric where controllable; staged where it isn't -- N1.7 has no LoRA today

Two corrections to how this decision was originally framed, both found mid-execution and worth recording so the reasoning survives.

**First, "the existing N1.7 baselines are all full fine-tunes" was itself imprecise.** `vla-trainbot`'s `n1d7` profile trains with the launcher's own defaults -- `tune_llm=False`, `tune_visual=False`, `tune_projector=True`, `tune_diffusion_model=True` -- which freezes the 3B backbone and visual encoder and only unfreezes the projector and diffusion action head. Every prior can-sorting baseline used exactly this. That is N1.7's *default partial tune*, not a literal full fine-tune of the whole model; the RLDX-1 change's own framing carried the same imprecision.

**Second, and more consequential: N1.7 has no LoRA to compare against, as of this codebase's current `develop`.** Investigated by reading git history directly (no checkout): base LoRA PEFT (`153ee6f`, March 2025) targeted the original N1 model via `scripts/gr00t_finetune.py` + `gr00t/utils/peft.py`; both files were deleted when N1.6's release rewrote the finetune architecture to today's `gr00t/experiment/launch_finetune.py` / `FinetuneConfig` (zero LoRA fields). A colleague revived the old LoRA script on `feature/model_visual_interpretation` (2026-05-04, 124 commits behind `develop`), but it hard-imports `GR00T_N1_5`, a class that does not exist on `develop` -- N1.7 lives in a separate module tree (`gr00t/model/gr00t_n1d7/`). Not directly usable. The RLDX-1 change hit this identical wall and resolved it by matching step budget instead of tuning mechanism, explicitly recording the resulting confound rather than hiding it -- the same resolution applies here, staged in two phases:

**Phase 1 (interim).** DM0.5 LoRA vs N1.7's default partial tune, same data, same three cameras, a matched step budget. The report states plainly that this cannot separate "N1.7's tuning method adapts differently than DM0.5's LoRA" from "the two models differ architecturally" -- an acknowledged limitation, not a hidden one.

**Phase 2 (once ported).** `get_lora_model()`'s core logic (`peft.LoraConfig` + `get_peft_model`, targeting Linear layers named `q_proj`/`v_proj`/`k_proj` inside `action_head`-adjacent submodules) is architecture-agnostic in principle -- N1.7 does have a same-named `action_head` submodule (`Gr00tN1d7ActionHead`), though its internal projection-layer naming was not confirmed at that depth. Porting means wiring that logic into the current `launch_finetune.py` / `FinetuneConfig` path, not reusing the old N1.5-bound script. Once smoke-tested locally and run on Pegasus, its numbers are reported *alongside* Phase 1's, not as a replacement -- the delta between "N1.7 default tune" and "N1.7 LoRA" becomes visible in its own right.

In both phases, an existing full/default fine-tune may be reported alongside as an upper-bound reference, never as the comparison arm.

A third asymmetry belongs in this list alongside tuning method (above) and camera count (decision 2): the two arms run at different open-loop horizons. `gr00t_infer_agent.py` executes every action of a returned chunk before taking the next observation (`for action in actions_seqs: # Step every predicted action`). The GR00T tensor is `(16, 1, 28)` -- 16 actions -- while DM0.5 is configured at `chunk_size: 50`. At the task's 30 Hz control rate that is roughly 0.5 s open-loop for GR00T against roughly 1.7 s for DM0.5: DM0.5 would commit to 3x as much unobserved future before its next observation. This is a confound the measurement must either equalise (matching chunk sizes, at the cost of not exercising DM0.5's actual configured horizon) or report plainly alongside the results, not one this change resolves outright.

### 4. Two metrics, because one of them is saturation-proof

Final success rate is reported, but **training steps to reach 90% success** is the primary signal. It measures what the change actually asks — how much the pretraining is worth on this embodiment — and it keeps working even if both models converge to the same ceiling, which is precisely the failure mode that killed can-sorting. Both are computed from the episode logs, never from video filenames (the RLDX-1 change established that rule after getting it wrong).

### 5. 200 episodes per arm, stated with its power

At n=100 the harness resolves only 15–20 pp differences (α=.05, power=.80): baseline 90% needs ≥15.0 pp, 80% needs 17.9 pp, 70% needs 19.3 pp. Detecting 10 pp requires 199 per arm, 5 pp requires 435, 2 pp requires 769. This change fixes 200 and states plainly that differences under 10 pp are **not resolvable** by it. The default `target: 100` in `eval_config.yaml` stays as-is for other work and is overridden in this change's config.

### 6. DM0.5 is served through an HTTP adapter, not a new harness

GR00T and RLDX-1 speak ZeroMQ; DM0.5 serves `POST /v1/infer` with base64 images keyed by contiguous 1-based strings mapping in order to `--inference-config.image-prompts`. `policy_client_factory.py` already isolates transport behind `get_action(obs)` and its own error message directs new backends there. The adapter converts the rollout loop's camera dict into `{"1": ..., "2": ..., "3": ...}` in the order `Head`, `Left wrist`, `Right wrist`, and unpacks `{"actions": [[...]], "metadata": {"latency_ms": ...}}` back into the flat action dict the loop expects.

### 7. History is enabled at serve time, because it is the thing being tested

`observation.history_images` is only accepted when the service was started with `--data-config.is-history`; the Default backend allows up to 32 frames with `--inference-config.max-history-images 32` plus `--trainer-config.model-max-length 2048` (Fast backend caps at 5). DM0.5's headline claim is 60-second context. Serving it without history would test a model we are not interested in. History is on, its frame count is recorded in the run manifest, and the N1.7 arm is noted as having no equivalent facility — that asymmetry is a property of the models, not of the protocol.

**Open tension, recorded rather than resolved here.** `--data-config.is-history` only reaches the inference runtime (`_initialize_inference_runtime()` in `dm05_exp.py`) — the SFT training pipeline (`DM05DataConfig.build_dataset()`) constructs `ChatTokenization` with no `is_history` argument at all, and the converter (`convert_lerobot_to_jsonl.py`) emits no `history_images` field, so the LoRA is always trained without history regardless of this setting. Serving with history therefore appends a `"History images: "` segment plus soft tokens the fine-tune has never seen. The argument above — that serving without history tests a model we are not interested in — still holds; the symmetric risk is that serving *with* history presents a prompt shape the fine-tune never saw either, which could suppress performance for a reason that has nothing to do with the model's dexterous-hand transfer. Both are plausible failure modes and neither is free. This change does not resolve which one dominates: Phase 2's gate (section 8.4) decides it on the loss curves and rollout evidence, and whichever setting Phase 3 actually serves under is recorded in the run manifest either way, so the comparison stays auditable regardless of the outcome.

### 8. Dataset conversion references video, it does not extract frames

OpenDM accepts `{"type": "video", "url": "...", "frame_idx": N}` per image field. The pour-water dataset is 1000 episodes / 989,990 frames / 6.7 GB with three MP4 streams per episode; extracting frames to JPEG would multiply that by roughly the codec's inter-frame ratio — the same 4× that separates RoboDojo's 120 GB LeRobot package from its 523 GB per-frame HDF5. Conversion emits JSONL that points at the existing MP4s.

### 9. Checkpoints live under `artifacts/checkpoints/dm05/`

Not under `artifacts/checkpoints/gr00t/`. The RLDX-1 change needed this separation for a licence reason that does **not** apply here — OpenDM's code is Apache-2.0 — but the path convention still earns its place: it keeps a third-party model's derivatives identifiable, and the licence status of the *weights* (as distinct from the code) is a Phase-1 verification task rather than an assumption.

## Risks / Trade-offs

- **The dexterous-hand gap may dominate.** Dexora measured a gripper-pretrained π0 at 26.7% against GR00T N1's 51.7% under identical fine-tuning. If DM0.5 inherits that, Phase 2's gate fires and the change stops. Mitigated by staging: the gate costs 4–6 days, not the full pipeline. The extrapolation is weak in our favour — Dexora used 12-DoF hands and in-hand manipulation (twisting caps, using pens), while pour-water is grasp-transport-place, closer to gripper usage.
- **Pour-water may also be saturated.** Phase 0 exists to find out before anything is built on it. If it is, the fallback is randomization (object pose, lighting, distractors), following RoboTwin 2.0's clean/randomized split.
- **The tunnel's jump host is a single point of failure with a known crash.** `~/bin/oa-proxy` tunnels through `gallop-lab-server`, which was down for 43 hours over 2026-08-31/09-02. The cause is recorded: the `mt7925e` Wi-Fi driver hung (`driver own failed` x20, then `chip reset failed`) and took the kernel down with a page fault. That host is dual-homed — wired to corpnet on 172.21.18.66/23, Wi-Fi to our lab LAN on 192.168.32.165/24 — and we can only reach the Wi-Fi side, so a driver crash removes the only route. `172.21.18.66` is not routable from `asus-4090`, so there is no bypass today. Mitigated by making every transfer resumable and every training run detached; the real fix is a wired link from that host to the 192.168.32.0/24 segment.
- **The Pegasus client stack does not work on Linux as shipped.** Two independent gaps, both measured: TLS validates against the Windows certificate store, so `connect()` needs the ASUS CA imported or `insecure=True`; and `_open_ws()` passes no proxy arguments to `websocket-client`, so every `run()` / `sh()` fails behind the tunnel. The second is a code fix, not documentation. No existing local environment has the full dependency set either — `websocket-client` needs `python-socks`, which is a different package from `PySocks`.
- **The Pegasus toolchain assumes Windows.** `pegasus.py` validates TLS via `truststore` against the Windows certificate store; `wifi_switch.py` is netsh/PowerShell-only. From `asus-4090` the TLS path needs either the ASUS CA imported into the Linux trust store or an explicit `--insecure`, and the network switch is `nmcli`, not netsh. Recorded as a task, not discovered mid-run.
- **Renderer mismatch between hosts.** The RLDX-1 spike found that Pegasus's H100 cannot denoise ray-traced output (`DLSS-RR is not supported ... NVIDIA H100 PCIe`), so frames rendered there differ from the 4090's. If training data was generated on the 4090, evaluating on Pegasus introduces a visual domain shift that would confound the comparison. Evaluation therefore runs on the 4090; only training runs on Pegasus.
- **24 GB may not fit three cameras plus a 6B policy server.** The RLDX-1 spike measured IsaacSim alone at 8.2 GB with three cameras at 480×640, leaving ~15.8 GB for the policy server on the 4090 — RLDX-1 needed ~15 GB, giving under 1 GB of headroom. DM0.5 at ~6B bf16 is roughly 12 GB of weights before activations. Peak VRAM is measured per component in Phase 1 before the comparison is committed to the 4090.

## Migration Plan

Nothing to migrate; both capabilities are new and no existing behaviour changes. The one shared file touched is `policy_client_factory.py`, which gains a branch — existing `gr00t` / `starvla` / `rldx` dispatch is unaffected, and its unit coverage is extended rather than modified.

Rollback is deleting `agents/dm05-trainbot/`, the `dm05` branch in the factory and `run_eval.py`, the two config JSONs, and the `opendm` entries in `workspace.yaml` / `paths.env`.

## Open Questions

- ~~What licence governs the DM0.5 weights?~~ **Answered 2026-09-02: the weights are under the Gemma licence** (`license: gemma` in the Hugging Face model card metadata; the repo carries no `LICENSE` file). The OpenDM *code* is separately Apache-2.0. Two consequences. First, Gemma's terms are not an open-source licence: commercial use is permitted, but a Prohibited Use Policy applies and its restrictions **pass through to derivatives**, so anything fine-tuned from DM0.5 inherits them — the charter must say so. This is a lighter constraint than RLDX-1's non-commercial weights, but it is still a constraint, and it is why `artifacts/checkpoints/dm05/` stays separate. Second, the licence is direct evidence from the vendor that the backbone is Gemma-derived, which secondary reporting had claimed and this report had declined to accept without a primary source.
- **Is `control_mode` required for a 26-dim SFT checkpoint?** OpenDM says `control_mode` and `speed` must be supplied explicitly for the `Dexmal/DM05` base checkpoint, and for SFT checkpoints "only when the training data included them". Our converted data will not include them; the adapter sends `speed` at the documented default and omits `control_mode`, and Phase 1's smoke test confirms the service accepts that.
- **How many history frames help?** The API allows 5 by default and 32 with the Default backend. More frames cost context length and latency. Phase 3 records the configured count; tuning it is follow-up work, not part of the measured comparison.
