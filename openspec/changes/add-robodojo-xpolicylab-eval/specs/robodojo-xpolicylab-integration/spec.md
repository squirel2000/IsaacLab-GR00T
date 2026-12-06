# robodojo-xpolicylab-integration

## ADDED Requirements

### Requirement: RoboDojo is a tracked engine with a workspace key

The repository SHALL track RoboDojo at `engines/bench/RoboDojo`, pinned to the commit verified by this proposal's pilot, and SHALL expose it through `workspace.yaml` and `paths.env` like every other engine. No script may hardcode the path.

It SHALL be tracked the same way as the existing engines: as a gitlink (index mode `160000`) with **no** `.gitmodules` entry at this repo's top level. RoboDojo's own submodules (`XPolicyLab/`, `third_party/IsaacLab`, `third_party/curobo`) are owned and tracked by RoboDojo's own `.gitmodules`, not duplicated here.

#### Scenario: Path resolves through the workspace root marker

- **WHEN** a script sources `paths.env` from anywhere inside the workspace
- **THEN** `WS_ROBODOJO` resolves to the absolute path of `engines/bench/RoboDojo`
- **AND** `workspace.yaml` contains a `robodojo:` key whose value is the repo-relative path

#### Scenario: Engine is pinned to the verified commit

- **WHEN** the engine directory is inspected
- **THEN** `git -C engines/bench/RoboDojo rev-parse HEAD` reports `ee67a14`, the commit this proposal's pilot ran against
- **AND** the entry appears in the index with mode `160000`, matching the other engines

#### Scenario: RoboDojo's own submodules are not double-tracked

- **WHEN** this repo's own `.gitmodules` (if any) is inspected
- **THEN** it contains no entry for `XPolicyLab`, `third_party/IsaacLab`, or `third_party/curobo`
- **AND** those directories are populated only via RoboDojo's own submodule init (e.g. `scripts/install.sh`'s `submodules` step)

### Requirement: Every policy adapter runs in its own conda environment, never the simulator's

XPolicyLab's policy-server code requires `websockets>=14` (the `websockets.asyncio` API); Isaac Sim's bundled stack requires `websockets==12.0`. These are mutually incompatible in one environment. The repository's tooling SHALL create a dedicated environment per policy adapter and SHALL NOT install any adapter's package into the simulator's `RoboDojo` conda environment.

#### Scenario: A fresh policy adapter environment has the modern websockets API

- **WHEN** `agents/robodojo-evalbot`'s environment-setup script creates an environment for a given adapter
- **THEN** `python -c "import websockets.asyncio.server"` succeeds in that environment
- **AND** the script fails loudly, before any eval is attempted, if it does not

#### Scenario: The simulator environment keeps the Isaac Sim–compatible websockets pin

- **WHEN** the `RoboDojo` conda environment is inspected after setup
- **THEN** `websockets==12.0` is installed
- **AND** no policy adapter package has been installed into this environment

#### Scenario: Eval invocations always name both environments explicitly

- **WHEN** `agents/robodojo-evalbot`'s eval wrapper invokes `scripts/robodojo.sh eval`
- **THEN** it passes distinct `--policy-env` and `--eval-env` values
- **AND** it never lets both default to the same conda environment

### Requirement: Isaac Sim's EULA prompt never blocks a non-interactive run

Isaac Sim's first launch shows an interactive EULA prompt unless `OMNI_KIT_ACCEPT_EULA=YES` is set in the process environment. A non-interactive eval invocation that hits this prompt fails with an unhelpful EOF error rather than a clear message.

#### Scenario: Every eval entry point exports the acceptance variable itself

- **WHEN** `agents/robodojo-evalbot`'s eval wrapper launches any `scripts/robodojo.sh` subcommand that may boot Isaac Sim
- **THEN** `OMNI_KIT_ACCEPT_EULA=YES` is exported by the wrapper itself
- **AND** this does not depend on the variable having been set in an earlier, unrelated shell session

### Requirement: Existing GR00T/OpenDM checkpoints are reused, never duplicated

A trained checkpoint under `artifacts/checkpoints/gr00t/` SHALL be made available to an XPolicyLab adapter by reference (an explicit `checkpoint_path` in `deploy.yml`, or a symlink), never by copying the weight files.

#### Scenario: A checkpoint is wired by reference

- **WHEN** `XPolicyLab/policy/GR00T_N17/deploy.yml`'s `checkpoint_path` is set to a path under `artifacts/checkpoints/gr00t/`
- **THEN** the adapter loads that checkpoint directly at eval time
- **AND** no copy of the checkpoint's weight files exists under `engines/bench/RoboDojo`
