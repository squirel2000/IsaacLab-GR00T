# vla-trainbot — runbook

Trains VLA models (GR00T N1.5/N1.6/N1.7, starVLA, DM0.5) into deployable checkpoints. The
harness is a resumable state machine: `GPU_WAIT → TRAINING → EVAL → DOWNLOADING →
LOCAL_EVAL → REPORTING → DONE`, driving a remote H100 (Pegasus) for training and running
the full closed-loop eval locally on this box (asus-4090 — there is no separate deploy hop
since the orchestrator already runs here).

## Prerequisites

```bash
pip install -r agents/vla-trainbot/requirements.txt
cp agents/vla-trainbot/harness/config/config.example.yaml \
   agents/vla-trainbot/harness/config/config.yaml          # edit hosts/paths/passwords (gitignored)
```

## Launch

```bash
python agents/vla-trainbot/trainbot.py run          # resume (or start) the full pipeline
python agents/vla-trainbot/trainbot.py run --reset  # wipe state, start from IDLE
python agents/vla-trainbot/trainbot.py status       # inspect state offline (touches nothing)
python agents/vla-trainbot/trainbot.py stop         # terminate the detached remote training
python agents/vla-trainbot/trainbot.py dashboard    # live web UI at http://localhost:8770
python agents/vla-trainbot/trainbot.py finetune …   # low-level manual tool (run_finetune.py)
```

Manual (non-automated) finetune commands live in each engine repo (e.g.
`engines/vla/Isaac-GR00T_n1d7/examples/finetune.sh`, `engines/vla/Isaac-GR00T/scripts/gr00t_finetune.py`);
data collection is launched by [`./data_generation.sh`](data_generation.sh) (IsaacLab
mimic flow; dataset metadata via
`engines/sim/IsaacLab/scripts/gr00t_script/utils/generate_dataset_meta.py`).

## Outputs

- Checkpoints → `artifacts/checkpoints/gr00t/<run>/` (data plane, shared)
- Run state / logs / reports → `var/` (gitignored): `var/pipeline_state.json`,
  `var/logs/metrics.jsonl`, `var/report_<ts>.html`

## Tests

```bash
python3 -m unittest discover -s agents/vla-trainbot/tests   # 110 CPU-only tests
```

## Troubleshooting

- `run/status` exits silently with code 1 → `harness/config/config.yaml` is missing
  (copy the example first).
- **Full reference (stages, commands, config fields, known pitfalls, ablation log):
  [harness/RUNBOOK.md](harness/RUNBOOK.md)** — this is the canonical, maintained doc;
  update it in place rather than creating a parallel one.
- The remote H100 needs `agents/evalbot/harness` + IsaacLab/`env_isaaclab` deployed for the
  remote EVAL smoke stage — not yet done on this branch, so `eval.enabled: false` by
  default (LOCAL_EVAL, which runs on asus-4090, is unaffected).

## Handoffs

Verified checkpoints go to **evalbot** (local closed-loop validation) and **agentbot**
(`vla.checkpoints` registry / `stack.gr00t_checkpoint`).
