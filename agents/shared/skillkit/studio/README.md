# Skill Studio

Local UI and MCP tools for inspecting stage artifacts, checking documents and reviewing edits.
The adapter defines stages, documents, checks, results and run controls.

## Run

From this directory in env_isaaclab:

```sh
python -m studio adapters
python -m studio serve --adapter packing --port 8765
python -m studio serve --adapter toybench
python -m studio mcp --adapter packing
```

Open http://127.0.0.1:8765 in a browser. For a full S0 to S8 walk-through see [RUNBOOK.md](RUNBOOK.md) (Traditional Chinese). Packing reads skillkit files and registry evidence.
Toybench is a six-task fixture with simulated episode progress. It needs no simulator.

```text
Browser --> FastAPI ----+
                        +--> StudioService --> Adapter --> Files / runs
MCP client --> stdio ---+          |
                                   +--> Proposal store / audit
```

The server accepts loopback hosts only. The HTML carries a startup token required
on every mutating request. Documents must be declared by the adapter and resolve
inside the workspace. Field proposals replace a scalar source span and check the
parsed result. Human approval through HTTP checks the base hash and atomically
replaces the document. MCP tools can inspect and propose edits. Applied proposals
have an audit entry. Checks and files remain the source of truth.

## Configuration

Pass `--config config.example.yaml` or another YAML file. Paths are workspace-relative.
Set STUDIO_REPO_ROOT to override workspace discovery and STUDIO_STATE_DIR to override
the default state directory under skillkit/var/studio. The state directory contains
proposal JSON files and audit.jsonl. Use a separate state directory per workspace
and adapter configuration.

The prompt provider is disabled by default. Example, verify flags with claude --help:

```yaml
prompt:
  command:
    - python
    - -c
    - >-
      import pathlib, subprocess, sys;
      subprocess.run(["claude", "-p", "--mcp-config", sys.argv[2],
      "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__studio__*"],
      input=pathlib.Path(sys.argv[1]).read_text(), text=True, check=True)
    - "{prompt_file}"
    - "{mcp_config}"
  timeout: 300
```

The provider is a trusted local command. It receives a prompt file and MCP config.
The wrapper above supplies the prompt content on stdin. The provider must run
with only the Studio MCP tools allowed. Disable Bash, network access tools,
file-write tools and all other agent tools. Verify that the CLI enforces this
restriction before enabling the provider. The HTTP token is available to local
clients through the HTML, so an unrestricted provider could bypass approval.
Studio cannot enforce the provider's tool permissions. The provider command itself
runs with the permissions of the local user. The Studio service returns proposals
for review.

See [ADAPTERS.md](ADAPTERS.md) for the contract and benchmark mapping.

## Studio v2

Overview shows task lifecycle states, results and live runs where supported. Lifecycle
shows the adapter's stage rail, intake readiness, documents, evidence and results.
The proposal drawer previews edits and checks before approval. Runs are visible for
live adapters. Theme (dark by default) and language (English or Traditional Chinese)
persist locally, with query overrides `?theme=light` and `?lang=zh`.

Adapters supply readiness reports with required and confirm items through
`GET /api/tasks/{tid}/readiness` and MCP `get_readiness`. Intake continuation is disabled
while the report has outstanding items or the structural check fails. See ADAPTERS.md.

### Episodes

The Episodes navigation item appears when the selected task has episodes. Select an
episode, filter by outcome or search, then scrub the timeline. Left/Right step
one frame and Space toggles playback. The signal table uses the same playhead
as the cameras and plots. Signal samples are downsampled with a reported stride.

The Packing adapter reads LeRobot v2 parquet state/action and camera MP4 files
from the collection dataset. The optional episodes.task_id setting identifies the
card that owns the dataset (default: openarm-o6-pack-m2-pouch). Run JSON supplies recorded graph events. Fine
steps are heuristic estimates using thumb displacement and wrist height from
the run trace, with the rule included in each segment. Without the trace or
for non-pinch flows, the timeline shows only recorded graph-event ticks. The toy adapter uses annotated fixtures.

### Episode video playback

Studio probes camera files with ffprobe. Browser-compatible MP4 and WebM
files are served directly. Other codecs are converted on demand to VP9
WebM with a keyframe every 15 frames for timeline scrubbing. The first
request may display Preparing video while conversion runs. Concurrent
requests reuse the same conversion, and subsequent requests use the
cached file in `<state_dir>/media-cache/`, keyed by source path, size and
modification time. Source datasets are read-only.

Set `media.ffmpeg` and `media.ffprobe` in the Studio configuration to
override the executable paths (defaults are `ffmpeg` and `ffprobe` on PATH).
The ffmpeg build needs the libvpx-vp9 encoder for conversion.

Media conversion is limited to 300 seconds and probing to 10 seconds by default.
Override these limits in seconds with `media.ffmpeg_timeout` and
`media.ffprobe_timeout`. The media cache can grow to approximately 10 GB for
900 episodes with three 33-second cameras at 1 Mb/s. It retains old entries
when source files change. The media-cache directory can safely be deleted
while Studio is stopped and will be recreated on demand.

S1 preflight uses stage readiness. Generate a draft from S0 and commons,
review the pending proposal, and approve it before the file is written.

When S0 or the commons change afterwards, S1 marks the affected checks as
outdated and is no longer passed. **Update inputs** proposes the new input
values, resets those checks and keeps the other recorded results. **Record
result** writes the status, value, evidence and run of a check in one proposal.
A numeric limit has to contain a number before S1 can pass.

Answering an open question of the task card moves it, with the answer, from
`open_questions` to `answered_questions`.

A person signs off S2 to S6 on the stage page. The sign-off needs a name and at
least one evidence file in the repository, and opens once all earlier stages
pass. Studio stores the SHA-256 of each file: when a file changes or disappears,
the stage waits for a new sign-off. When an earlier stage reopens, the later
sign-offs are kept but the stages are locked until it passes again. A sign-off
can be withdrawn. The log is `signoffs.jsonl` in the Studio state directory, so
it stays on this machine. MCP has no sign-off tool; agents only see the result.

`packing.stage_evidence.<stage>` lists workspace-relative globs; matching files
are linked in the state section of the stage.

The search box opens a task, a stage (`S4`, `Preflight`) or the stage that holds
a file name.

Stage analysis is available via the lifecycle view and
`GET /api/tasks/{tid}/stages/{stage}/analysis`. Packing reads the registry,
graph, optional round data and CPU checks. Configure paths per task under
`packing.analysis` (see config.example.yaml).

The bundled rules in `studio/adapters/packing_checks.yaml` record provenance and
confidence. Suggested thresholds need confirmation before a pass verdict.
The `checks` option accepts a directory or a list of directories. For a custom
check, set `check_specs.<check-id>` to a workspace-relative JSON rule file
containing `metric`, `unit`, `threshold`, `direction`, `sample_set`,
`designs`, `failed_seeds` and optionally `failure_frames` (seed to image path).
Failure frames may reside inside a configured checks directory. Configure
recorded node aliases with `recorded_names`.

### Comments

Open the stage comment drawer to leave a comment or direction anchored to the
selected item. Directions are checked for amounts, coordinates and simulator
values. Comments are persisted in the Studio state directory.

A Claude session connected to Studio MCP can call `list_comments`,
`reply_comment` with an optional proposal ID, and `resolve_comment`.
For a Codex fix round, the Orchestrator can turn a thread into a
`triage --add` finding. The human applies proposals through Studio.

S0 and S1 offer Drawings and Fill in. Setup drawings read the task card,
sensor manifest, embodiment, environment, preflight card, scene config and
collected episode files at request time. Scene constants and reset ranges
are interpreted using AST literals and arithmetic. Missing data are indicated
in the drawings. Recorded simulator starts and frames are labelled as such.
The drawings do not confer readiness or preflight success.

### Annotate a simulated demonstration

Open S0, choose **Annotate the demo**, select an episode and adjust the phase
and step boundaries. Describe each phase, choose its measurable condition and
confirm it after reviewing the successful-episode checks. Write a task card
proposal and apply it from Proposals to unlock annotation-dependent S1 generation.
The initial draft comes from signals. The optional prompt provider (`prompt.command`
with the existing prompt and MCP config placeholders) can suggest changes but
confirmation is a human action.

Objects and environment shows the simulator quantities with source files beside
the card and real-robot measurements. Configure the optional USD interpreter
under `packing.usd.command` and `packing.usd.env` to read USD assets. The
interpreter must provide pxr. The Studio Python environment does not need pxr.
