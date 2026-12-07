"""Run the frozen B4 and ACT-only per-episode programs in place."""
import ast
from contextlib import ExitStack
from pathlib import Path
import sys
from unittest.mock import patch

from hdmi_skill.common import ACT, B4, DR, checked_source, digest, read
from hdmi_skill.pins import POLICY, registry


def run(row, out, mode, capture):
    sys.path[:0] = [str(B4), str(ACT)]
    import adapter_b4
    from bootstrap_b4 import verify
    from common_b4 import ARM, VARIANT

    nodes, _ = registry()
    artifact = nodes[POLICY]["artifact"]
    checkpoint = ACT.parents[2] / artifact["checkpoint"]
    hashes = {Path(name).name: sha for name, sha in artifact["files"].items()}
    legacy_dr = ACT.parent / "collect/dr_config.json"
    if digest(DR) != digest(legacy_dr):
        raise ValueError("S8 DR spec differs")
    request = dict(arm=ARM if mode == "deploy" else "ACT-V-delta", variant=VARIANT,
                   row=row, checkpoint=str(checkpoint), checkpoint_hashes=hashes,
                   exploratory=True, post_hoc=True, observation_path="observer_obsfix",
                   dr_sha256=digest(legacy_dr), device="cuda:0")
    entries = verify()

    def with_capture(base):
        class Recorded(base):
            video_capture = capture

            def install(self):
                super().install()
                if capture is not None:
                    capture.install()

            def close(self, complete):
                try:
                    if capture is not None:
                        capture.finish()
                finally:
                    super().close(complete)

        return Recorded

    out.mkdir()
    if mode == "deploy":
        from blackbox_v2 import BlackBoxV2
        from runner_b4 import original

        scope = original()
        transport = scope["run_hybrid_b"]
        native_runtime = adapter_b4.runtime_type

        def recorded(sequence, predict, observe, gripper, runner, telemetry, **kwargs):
            if capture is not None:
                capture.handover = telemetry
            with BlackBoxV2(out.parent).wrap(sequence.b, telemetry):
                return transport(sequence, predict, observe, gripper, runner, telemetry, **kwargs)

        entry_tree = adapter_b4.entry_tree
        with ExitStack() as stack:
            stack.enter_context(patch.dict(scope, {"run_hybrid_b": recorded}))
            stack.enter_context(patch.object(
                adapter_b4, "runtime_type", lambda base: with_capture(native_runtime(base))))
            if capture is not None:
                stack.enter_context(patch.object(
                    adapter_b4, "entry_tree", lambda: recording_tree(entry_tree(), adapter_b4.replace)))
            adapter_b4.execute(request, out, entries)
    else:
        path = ACT / "entry_delta.py"
        tree = act_only_tree(path, adapter_b4.replace)
        if capture is not None:
            tree = recording_tree(tree, adapter_b4.replace)
        module = checked_source("hdmi_act_only", path, tree,
                                entry_check=lambda value: entry_check(value, request),
                                check_out=lambda value: entry_check(value, out),
                                verified_entries=lambda: entries, capture_runtime=with_capture)
        module.run(request, out)


def recording_tree(tree, replace):
    create = "source = load_obsfix().create_source(out, row, json.loads(dr.read_text()))"
    replace(tree, create, create + """
from hdmi_skill.record.video import tap_source
tap_source(source, runtime.video_capture)
""")
    return ast.fix_missing_locations(tree)


def entry_check(value, expected):
    if value != expected:
        raise ValueError("unexpected ACT-only request or output")


def act_only_tree(path, replace):
    """Bind the archived evaluator to an independent dev row and v5.1 importer."""
    tree = ast.parse(path.read_bytes())
    replace(tree, "from prepare_delta_eval import verify_request", "verify_request = entry_check")
    replace(tree, """if not any(out.is_relative_to(HERE/p) for p in ('runs_delta','runs_smoke_delta_obsfix')):
        raise ValueError('delta output must be inside act/runs_delta')""", "check_out(out)")
    run_function, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run"]
    first = next(i for i, node in enumerate(run_function.body)
                 if ast.unparse(node) == "smoke = out.is_relative_to(HERE / 'runs_smoke_delta_obsfix')")
    last = next(i for i, node in enumerate(run_function.body)
                if isinstance(node, ast.FunctionDef) and node.name == "file_hash")
    if [type(node) for node in run_function.body[first:last]] != [ast.Assign, ast.If, ast.Assign, ast.If, ast.If]:
        raise ValueError("unexpected ACT-only reservation block")
    del run_function.body[first:last]
    replace(tree, "from bootstrap import SNAP,PIN,verify,configure,check_loaded",
            "from bootstrap_b4 import SNAP, PIN, configure, check_loaded\nverify = verified_entries")
    replace(tree, "from runtime import Runtime", "from runtime import Runtime\nRuntime = capture_runtime(Runtime)")
    # The B4 saved scorer accepts valid no-claim/no-R13 episodes as task failures.
    replace(tree, "from score_saved import score", "from score_b4 import score")
    return ast.fix_missing_locations(tree)
