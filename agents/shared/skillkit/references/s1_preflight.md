# S1 preflight

Generate with `skillkit.py preflight-init <task_dir> [--out PATH] [--force]`.
The schema is `skillkit/s1_preflight@1`: task id, source file hashes in
generated_from, draft/ready/passed status, and eight ordered lifecycle checks.
Each check has an id, title, learned_from, inputs, method, pass_if, result and status.
Inputs with values cite a repository-relative file and dotted/indexed key path in
from. Original src, conf and ev are preserved where present; null metadata means
the source did not supply it. The summed timeout is derived from the cited phases.
Gaps have null v, need and ask. Human answers use src human and evidence.
Suggested thresholds have low confidence and cite the missing lifecycle threshold.
Confirm them before running the checks. Every generated result is empty and status
todo. Record v, evidence and run, and mark pass, fail or n/a (with reason).
Write the measurement report to var/runs/<task>/s1_preflight/report.md.
Check with `skillkit.py check-preflight <file> [--json]`. Returns 0 for a complete
gate, 3 for outstanding work, and 1 for malformed documents.

Camera channels may declare an optional sensor manifest field
`embodiment_cameras: [camera_id]`, using the exact ids in the embodiment card.
A channel without this binding has required binding, intrinsics and extrinsic
questions. Unlinked embodiment camera rows are carried as context while any
binding is unknown. Answer the binding with a list of camera ids, then answer the
channel's calibration questions for each bound camera. The readiness gate names
the selected cameras in outstanding calibration questions. If all bindings are
known at generation time, only cameras outside those bindings are marked n/a.

When S0 changes later, `check-preflight` names the checks whose inputs are outdated and does not return 0.
`preflight-init <task_dir> --refresh` updates them. Confirmed thresholds stay. A human answer stays until S0
states a value that is not a suggestion; the command and the Studio proposal list every replaced answer. A check whose
inputs, method or threshold changed loses its recorded result and must run again. The limits of camera consistency, reset distribution, time scale and
visibility must contain a number.
