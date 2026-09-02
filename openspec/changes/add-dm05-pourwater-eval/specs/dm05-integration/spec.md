# dm05-integration

## ADDED Requirements

### Requirement: OpenDM is a tracked engine with a workspace key

The repository SHALL track OpenDM at `engines/vla/opendm`, pinned to a recorded commit, and SHALL expose it through `workspace.yaml` and `paths.env` like every other engine. No script may hardcode the path.

It SHALL be tracked as a gitlink (index mode `160000`) with **no** `.gitmodules` entry, matching how this repo tracks its other engines. Introducing a `.gitmodules` entry for one engine alone would make the tree inconsistent.

#### Scenario: Path resolves through the workspace root marker

- **WHEN** a script sources `paths.env` from anywhere inside the workspace
- **THEN** `WS_OPENDM` resolves to the absolute path of `engines/vla/opendm`
- **AND** `workspace.yaml` contains an `opendm:` key whose value is the repo-relative path

#### Scenario: Engine is pinned and the pin is recorded

- **WHEN** the engine directory is inspected
- **THEN** `git -C engines/vla/opendm rev-parse HEAD` reports the commit named in `agents/dm05-trainbot/README.md`
- **AND** the entry appears in the index with mode `160000`, matching the other engines

### Requirement: The weights licence is verified before any derivative is trained

OpenDM's code is Apache-2.0. The licence governing the *weights* is a separate question, established from a primary source on 2026-09-02: the Hugging Face model card declares `license: gemma`. Gemma's terms permit commercial use but attach a Prohibited Use Policy whose restrictions pass through to derivatives, so anything fine-tuned from DM0.5 inherits them.

#### Scenario: Licence is recorded from a primary source

- **WHEN** the charter is written
- **THEN** it records that the weights are Gemma-licensed, cites `https://huggingface.co/Dexmal/DM05`, and states that the Prohibited Use Policy passes through to any checkpoint trained from them
- **AND** it distinguishes that from the OpenDM code's Apache-2.0 licence, so the two are not conflated
- **AND** derivatives stay under `artifacts/checkpoints/dm05/`, never under `artifacts/checkpoints/gr00t/`

### Requirement: The pour-water dataset converts to OpenDM JSONL without extracting frames

OpenDM reads episodes as JSON Lines, one file per episode, one JSON object per frame. The converter SHALL emit that format from the existing LeRobot v2 dataset, referencing the existing MP4 streams rather than decoding them to still images, so the on-disk size does not multiply.

#### Scenario: Conversion preserves every frame and references video

- **WHEN** `OpenArm_O6_PourWater_Sim_Dataset_0519` is converted
- **THEN** the output contains 1000 `.jsonl` files whose line counts sum to 989,990
- **AND** each frame carries `images_1`, `images_2`, `images_3` as `{"type": "video", "url": ..., "frame_idx": N}` pointing at `camera_head`, `camera_wrist_L`, `camera_wrist_R` in that order
- **AND** each frame carries a 26-element `state` array and a `prompt` string
- **AND** the converted tree adds less than 1 GB on top of the source dataset

#### Scenario: State ordering matches the registered descriptor

- **WHEN** the converted `state` array is compared against `meta/modality.json`
- **THEN** indices 0:7 are `left_arm`, 7:14 are `right_arm`, 14:20 are `left_hand`, 20:26 are `right_hand`
- **AND** the registered `state_desc` declares 26 `RobotStateDesc.JOINT` entries in the same order
- **AND** `output_action_dim` is 26, within OpenDM's fixed 32-dim padded action space

### Requirement: DM0.5 is served to IsaacLab through a policy adapter

DM0.5 exposes `POST /v1/infer` over HTTP, whereas GR00T and RLDX-1 use ZeroMQ. The repository SHALL provide an adapter that presents the same `get_action(obs)` interface the rollout loop already depends on, registered in the existing factory rather than added as a parallel harness.

#### Scenario: The factory dispatches the new backend

- **WHEN** `build_policy_client` is called with `policy="dm05"`
- **THEN** it returns an object exposing `get_action(obs)` and `reset()`
- **AND** dispatch for `gr00t`, `starvla` and `rldx` is unchanged
- **AND** an unknown policy still raises the existing `ValueError`

#### Scenario: Camera ordering matches the served image prompts

- **WHEN** the adapter builds a request from a rollout observation carrying `head`, `wrist_L` and `wrist_R`
- **THEN** `observation.images` has contiguous 1-based string keys `"1"`, `"2"`, `"3"`
- **AND** they correspond in order to the service's `--inference-config.image-prompts` values `Head`, `Left wrist`, `Right wrist`
- **AND** a mismatch between the number of cameras the rollout supplies and the number of image prompts the service was configured with raises on the first observation, rather than silently mis-pairing views on every frame

#### Scenario: Action chunks unpack to the rollout loop's flat format

- **WHEN** the service returns `{"actions": [[...26 floats...], ...], "metadata": {"latency_ms": ...}}`
- **THEN** the adapter returns the flat action dict the rollout loop consumes, split as `left_arm` 7, `right_arm` 7, `left_hand` 6, `right_hand` 6
- **AND** the reported `latency_ms` is recorded per step alongside the harness's own measured inference time

### Requirement: History is served, and the served configuration is recorded

DM0.5's headline capability is long visual context, accepted through `observation.history_images` only when the service was started with `--data-config.is-history`. Serving without it would measure a different model, so the run SHALL enable history and SHALL record the configuration in the run manifest.

#### Scenario: History is enabled and its size is captured

- **WHEN** the DM0.5 policy server is launched for an evaluation run
- **THEN** the command includes `--data-config.is-history`
- **AND** the configured maximum history frame count appears in the run manifest for that run
- **AND** frames are ordered oldest to newest in each request

### Requirement: Pegasus tooling has a documented Linux path

`agents/tools/common/pegasus.py` validates TLS through `truststore` against the Windows certificate store, and `agents/tools/common/wifi_switch.py` uses `netsh` and PowerShell. Both assume the Windows box. Running this change from `asus-4090` SHALL have a documented, working path.

#### Scenario: TLS verification works or its bypass is explicit

- **WHEN** `pegasus.connect()` is called from Linux
- **THEN** either the ASUS internal CA is present in the Linux trust store and verification succeeds
- **OR** the call is made with an explicit `insecure` argument, and the reason is recorded in `agents/dm05-trainbot/README.md`

#### Scenario: The network prerequisite is stated where it is needed

- **WHEN** a reader opens `agents/dm05-trainbot/README.md`
- **THEN** it states that Pegasus is reached through `~/bin/oa-proxy`, which opens a SOCKS5 listener on `127.0.0.1:1080` by tunnelling to `gallop-lab-server`
- **AND** it states that the PAC file at `~/.config/oa-server-proxy/` is a routing rule served by `oa-pac.service`, not the tunnel itself
- **AND** it gives the Linux command for switching networks (`nmcli`), noting that `wifi_switch.py` is Windows-only
