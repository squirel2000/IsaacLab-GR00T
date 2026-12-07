"""Count HDMI simulators outside the run.sh reservations."""
from pathlib import Path

legacy = {
    b"run_snapshot.py", b"sim_entry.py", b"worker_b4.py", b"hdmi_lab.py",
    b"eval_one_b2.py", b"eval_one_delta.py", b"eval_one_delta_ext.py",
    b"eval_one_obsfix.py", b"worker_b2.py", b"worker_b3.py", b"worker_rh.py",
    b"evaluate_delta.py", b"evaluate_delta_ext.py", b"native_runner.py",
}
count = 0
for process in Path("/proc").iterdir():
    if not process.name.isdecimal():
        continue
    try:
        args = (process / "cmdline").read_bytes().split(b"\0")
        if not args or not Path(args[0].decode(errors="replace")).name.startswith("python"):
            continue
        # Match executable arguments. Ignore shells that have a command as text.
        direct = b"_worker" in args and any(
            arg.endswith(b"/hdmi_skill/tools/launch.py") for arg in args
        )
        historic = False
        for arg in args[1:]:
            if arg.rsplit(b"/", 1)[-1] in legacy:
                if b"tactilebot" in arg or b"hdmi_gates" in arg:
                    historic = True
                    break
                cwd = (process / "cwd").readlink()
                if "tactilebot" in cwd.parts or "hdmi_gates" in cwd.parts:
                    historic = True
                    break
        if direct or historic:
            try:
                env = (process / "environ").read_bytes().split(b"\0")
            except PermissionError:
                env = ()
            count += b"HDMI_SKILL_GUARDED=1" not in env
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        continue
print(count)
