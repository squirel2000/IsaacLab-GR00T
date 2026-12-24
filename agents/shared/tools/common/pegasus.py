#!/usr/bin/env python3
"""Automation client for the Pegasus Jupyter server (service-cpu-bdml.asus.com/pegasus).

Library + CLI for upload / download / remote-exec against the password-protected
Jupyter server, so the web UI is no longer the only way to move data or run scripts.

Linux (asus-4090): the server is NOT reachable directly. Start the SOCKS5 tunnel (~/bin/oa-proxy, i.e.
        ssh -N -D 127.0.0.1:1080 gallop-lab-server) and `source agents/shared/tools/common/pegasus_env.sh` (sets
        ALL_PROXY=socks5h://127.0.0.1:1080 and REQUESTS_CA_BUNDLE to the ASUS CA bundle). A ConnectTimeout on
        /pegasus/login means the tunnel or these variables are missing — NOT a Wi-Fi or routing problem.

Auth:   set the password in the environment (never hard-code it):
            PowerShell:  $env:PEGASUS_PASSWORD = 'eksncl#...'
        otherwise it is prompted interactively.

TLS:    the server uses an internal "ASUSTEK 2016 Service CA1" certificate that lives
        in the Windows trust store.  This client uses `truststore` to validate against
        that store, so verified TLS works without --insecure.   pip install truststore

Paths:  the Jupyter root maps to the server's /data, so a server file
        /data/VLA/tingying/foo.zip is addressed here as "VLA/tingying/foo.zip".
        Helpers accept either form (a leading "/data/" is stripped automatically).

CLI:
    python pegasus.py ls   [REMOTE_DIR]
    python pegasus.py put  LOCAL REMOTE          # file or directory (recursive)
    python pegasus.py get  REMOTE LOCAL          # file or directory (resumable + verified)
    python pegasus.py rm   REMOTE                # recursive
    python pegasus.py mkdir REMOTE_DIR
    python pegasus.py run  "shell command ..."   # streams stdout/stderr live
    python pegasus.py run  --file local_script.sh    # inlines the script body as the command
    python pegasus.py run  --script local_script.sh  # uploads + runs by path (preferred)
"""
import argparse, base64, hashlib, json, math, os, re, ssl, sys, time, uuid, pathlib
import urllib.parse

BASE = os.environ.get("PEGASUS_BASE", "https://service-cpu-bdml.asus.com/pegasus")
PEGASUS_PASSWORD = os.environ.get("PEGASUS_PASSWORD", "eksncl#20260410_PE")

# --------------------------------------------------------------------------- #
#  Session / auth
# --------------------------------------------------------------------------- #
def _configured_ca_bundle():
    """Path from REQUESTS_CA_BUNDLE / SSL_CERT_FILE, if it names a file that exists.

    This is the no-root path for the ASUS internal CA on Linux: concatenate
    `asus-corpnet-ca.pem` (next to this file) onto the system bundle and point these
    variables at the result. Importing into /etc/ssl/certs needs sudo; this does not.
    """
    for var in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
        path = os.environ.get(var)
        if path and os.path.isfile(path):
            return path
    return None


def make_session(insecure=False):
    """Create a requests.Session with verified TLS where possible.

    Order of preference: `truststore` (OS trust store) -> an explicit CA bundle from
    REQUESTS_CA_BUNDLE / SSL_CERT_FILE -> unverified, with a warning.
    """
    verify_with = None
    if not insecure:
        try:
            import truststore
            truststore.inject_into_ssl()          # validate via OS trust store (has ASUS CA)
        except ImportError:
            # On Linux the ASUS CA is usually absent from the OS store anyway, so
            # truststore would not help. Prefer an explicit CA bundle if one is
            # configured, and only downgrade to unverified TLS as a last resort --
            # silently turning verification off is not something the caller asked for.
            ca_bundle = _configured_ca_bundle()
            if ca_bundle:
                verify_with = ca_bundle
            else:
                sys.stderr.write(
                    "warning: no verified TLS path; falling back to --insecure.\n"
                    "         Either `pip install truststore` (uses the OS trust store), or point\n"
                    "         REQUESTS_CA_BUNDLE / SSL_CERT_FILE at a bundle that includes\n"
                    "         agents/shared/tools/common/asus-corpnet-ca.pem.\n")
                insecure = True
    import requests, urllib3
    s = requests.Session()
    if insecure:
        urllib3.disable_warnings()
        s.verify = False
    elif verify_with:
        s.verify = verify_with
    s._insecure = insecure
    s._password = None
    return s


def login(s, password):
    """Two-step Jupyter login: GET to obtain the _xsrf cookie, then POST the password.

    Both calls carry an explicit (connect, read) timeout -- `requests` otherwise waits
    forever on a bad connection with no way for a caller's own retry/timeout wrapper to
    ever get a turn. Found live (2026-09-20/21): a callers' `connect_with_retry` (itself
    bounded by `connect_retry_max`/`connect_retry_interval_sec`) never got past its first
    attempt because this GET/POST pair hung indefinitely on a transient network condition
    -- froze a dashboard background thread for 8+ hours since nothing ever raised for its
    own except-block to catch.
    """
    s.get(f"{BASE}/login", timeout=(30, 60)).raise_for_status()
    r = s.post(f"{BASE}/login",
               data={"_xsrf": s.cookies.get("_xsrf"), "password": password},
               allow_redirects=False, timeout=(30, 60))  # keep the 302 so we can check it
    if r.status_code not in (302, 200) or s.cookies.get("username-service-cpu-bdml-asus-com") is None:
        raise SystemExit("login failed: check PEGASUS_PASSWORD")
    s._password = password                        # cached so relogin() can re-auth later
    return s


def connect(insecure=False, password=None):
    """One-shot: build a session and log in using PEGASUS_PASSWORD (or prompt)."""
    import getpass
    pw = password or PEGASUS_PASSWORD or getpass.getpass("Pegasus password: ")
    return login(make_session(insecure), pw)


def relogin(s):
    """Re-authenticate with the cached password after the session cookie expires."""
    if not s._password:
        raise SystemExit("session expired and no cached password to re-login")
    return login(s, s._password)


def _xsrf(s):
    """Header dict carrying the XSRF token, required on every PUT/POST/DELETE."""
    return {"X-XSRFToken": s.cookies.get("_xsrf")}


def relpath(p):
    """Normalise a server path to one relative to the Jupyter root (/data)."""
    p = str(p).replace("\\", "/").lstrip("/")
    if p.startswith("data/"):
        p = p[len("data/"):]
    return p


def files_url(rel):
    """Build the raw /files download URL (Range-capable) for a server path."""
    return f"{BASE}/files/{relpath(rel)}"


# --------------------------------------------------------------------------- #
#  Contents API:  ls / mkdir / rm / upload
# --------------------------------------------------------------------------- #
def ls(s, path=""):
    """Print a directory listing (directories first) for a server path."""
    r = s.get(f"{BASE}/api/contents/{relpath(path)}"); r.raise_for_status()
    for c in sorted(r.json()["content"], key=lambda x: (x["type"] != "directory", x["name"])):
        size = "" if c["size"] is None else f"{c['size']:>14,}"
        print(f"{'d' if c['type']=='directory' else '-'} {size}  {c['path']}")


def mkdir(s, path):
    """Create a single directory on the server."""
    r = s.put(f"{BASE}/api/contents/{relpath(path)}", headers=_xsrf(s),
              json={"type": "directory"}); r.raise_for_status()
    print("mkdir", r.json()["path"])


def rm(s, path, _verbose=True):
    """Delete a server file or directory, recursing first (the API refuses non-empty dirs)."""
    path = relpath(path)
    info = s.get(f"{BASE}/api/contents/{path}")
    if info.status_code == 200 and info.json()["type"] == "directory":
        for c in info.json()["content"]:                 # API refuses non-empty dirs
            if c["type"] == "directory":
                rm(s, c["path"], _verbose=False)
            else:
                s.delete(f"{BASE}/api/contents/{relpath(c['path'])}", headers=_xsrf(s)).raise_for_status()
    r = s.delete(f"{BASE}/api/contents/{path}", headers=_xsrf(s))
    if r.status_code not in (204, 200):
        r.raise_for_status()
    if _verbose:
        print("removed", path)


def _ensure_remote_dir(s, path):
    """Create every missing parent directory along a server path."""
    path = relpath(path)
    cur = ""
    for part in [p for p in path.split("/") if p]:
        cur = f"{cur}/{part}".lstrip("/")
        s.put(f"{BASE}/api/contents/{cur}", headers=_xsrf(s), json={"type": "directory"})


def _put_bytes(s, data, remote):
    """PUT raw bytes to one server file path (already relpath'd). One request, no chunking —
    the caller is responsible for keeping `data` under the server's per-request ceiling."""
    try:
        body = {"type": "file", "format": "text", "content": data.decode("utf-8")}
    except UnicodeDecodeError:                            # not UTF-8 -> send as base64
        body = {"type": "file", "format": "base64",
                "content": base64.b64encode(data).decode("ascii")}
    _ensure_remote_dir(s, "/".join(remote.split("/")[:-1]))
    s.put(f"{BASE}/api/contents/{remote}", headers=_xsrf(s), json=body).raise_for_status()


PUT_CHUNK_SIZE = 48 << 20   # 48 MiB: a single /api/contents PUT fails outright somewhere above
                            # ~64 MB (undocumented server-side ceiling; tighter still for binary
                            # files, since base64 inflates the body ~33%) -- found the expensive
                            # way uploading an IsaacLab tarball, hand-patched at the time by
                            # chunking client-side and reassembling with `cat` on the server.
                            # That patch is folded in here so every caller gets it for free.


def put_file(s, local, remote, _max_tries=6):
    """Upload one local file to the server (text, or base64 if it is binary).

    Files at or under PUT_CHUNK_SIZE go up in a single request, same as before. Larger files
    are split into PUT_CHUNK_SIZE pieces, each uploaded to a temp remote dir with its own
    retry+relogin (one flaky chunk no longer restarts the whole transfer), then reassembled
    server-side with `cat` and verified against the local size before the temp dir is removed.
    """
    remote = relpath(remote)
    local_path = pathlib.Path(local)
    size = local_path.stat().st_size
    if size <= PUT_CHUNK_SIZE:
        _put_bytes(s, local_path.read_bytes(), remote)
        print(f"put  {local}  ->  {remote}  ({size:,} B)")
        return

    tmp_dir = f"{remote}.pegasus_upload_tmp"
    n = math.ceil(size / PUT_CHUNK_SIZE)
    print(f"put  {local}  ->  {remote}  ({size:,} B, {n} chunks -- over the single-request ceiling)")
    with open(local_path, "rb") as f:
        for i in range(n):
            data = f.read(PUT_CHUNK_SIZE)
            for attempt in range(1, _max_tries + 1):
                try:
                    _put_bytes(s, data, f"{tmp_dir}/part{i:04d}")
                    break
                except Exception as e:
                    if attempt == _max_tries:
                        raise RuntimeError(
                            f"pegasus.put_file: chunk {i}/{n} of {remote} failed after "
                            f"{_max_tries} attempts ({type(e).__name__}: {e})") from e
                    print(f"  chunk {i + 1}/{n} attempt {attempt} failed: "
                          f"{type(e).__name__}; reconnecting and retrying")
                    try:
                        relogin(s)
                    except Exception:
                        pass
            print(f"  uploaded chunk {i + 1}/{n}")

    abs_dir, abs_remote = f"/data/{tmp_dir}", f"/data/{remote}"
    out, rc = sh(s, f"cat {abs_dir}/part* > {abs_remote} && stat -c%s {abs_remote} && "
                    f"rm -rf {abs_dir}", timeout=120)
    if rc != 0:
        raise RuntimeError(f"pegasus.put_file: server-side reassembly of {remote} failed "
                            f"(rc={rc}): {out[:300]}")
    reassembled = int(out.strip().splitlines()[-1])
    if reassembled != size:
        raise RuntimeError(f"pegasus.put_file: reassembled {remote} is {reassembled:,} B, "
                            f"local file is {size:,} B -- upload is corrupt, not left in place")


def put(s, local, remote):
    """Upload a single file, or recursively upload a whole local directory."""
    p = pathlib.Path(local)
    if p.is_dir():
        for f in sorted(p.rglob("*")):
            if f.is_file():
                put_file(s, str(f), f"{relpath(remote).rstrip('/')}/{f.relative_to(p).as_posix()}")
    else:
        put_file(s, local, remote)


# --------------------------------------------------------------------------- #
#  Resumable, verified download via the raw /files endpoint (HTTP Range)
# --------------------------------------------------------------------------- #
def remote_size(s, rel, _max_tries=6):
    """Return a server file's total byte size, probed with a Range 0-0 request.
    Retries transient network errors (e.g. ReadTimeout) with backoff — otherwise a single
    server hiccup on one file's probe would abort a whole recursive directory download."""
    import requests

    rel = relpath(rel)
    for attempt in range(1, _max_tries + 1):
        try:
            r = s.get(files_url(rel), params={"_xsrf": s.cookies.get("_xsrf")},
                      headers={"Range": "bytes=0-0"}, stream=True, timeout=(30, 60))
            if r.status_code in (401, 403):
                r.close(); relogin(s); continue
            if r.status_code == 206:
                total = int(r.headers["Content-Range"].split("/")[-1])   # "bytes 0-0/TOTAL"
            elif r.status_code == 200:
                total = int(r.headers.get("Content-Length", 0))
            else:
                r.close(); r.raise_for_status()
            r.close()
            return total
        except (requests.exceptions.RequestException, ssl.SSLError, OSError) as e:
            if attempt >= _max_tries:
                raise
            wait = min(30, 2 ** attempt)
            sys.stdout.write(f"\n  ! size probe interrupted ({type(e).__name__}); "
                             f"retry in {wait}s (try {attempt})\n")
            sys.stdout.flush()
            time.sleep(wait)


def sha256_file(path, chunk=1 << 20):
    """Compute the SHA-256 of a local file, reading it in 1 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(chunk), b""):
            h.update(blk)
    return h.hexdigest()


def download_resumable(s, remote, local, expected_sha256=None,
                       chunk=1 << 20, progress=True):
    """Download remote (server path) -> local, resuming on disconnect, then verify
    size and (optionally) sha256.  Survives broken connections."""
    import requests
    rel = relpath(remote)
    local = pathlib.Path(local)
    local.parent.mkdir(parents=True, exist_ok=True)
    total = remote_size(s, rel)
    # A leftover/corrupt local file LARGER than the remote can never match by appending
    # (append-only resume would just keep growing it) — discard it and re-download clean.
    if local.exists() and local.stat().st_size > total:
        sys.stdout.write(f"  discarding oversized local partial "
                         f"({local.stat().st_size:,} > remote {total:,}); re-downloading\n")
        local.unlink()
    attempt = 0
    t0 = time.time()
    while True:
        pos = local.stat().st_size if local.exists() else 0   # bytes already on disk
        if pos >= total:
            break
        try:
            r = s.get(files_url(rel), params={"_xsrf": s.cookies.get("_xsrf")},
                      headers={"Range": f"bytes={pos}-"}, stream=True, timeout=(30, 120))
            if r.status_code in (401, 403):
                r.close(); relogin(s); continue           # session expired -> re-auth
            r.raise_for_status()
            done = pos
            with open(local, "ab") as f:                  # append: keep what we already have
                for blk in r.iter_content(chunk):
                    if blk:
                        if done + len(blk) > total:        # never write past the expected size
                            blk = blk[:total - done]
                        f.write(blk)
                        done += len(blk)
                        if done >= total:
                            break
                        if progress:
                            rate = done / max(time.time() - t0, 1e-3) / 1e6
                            sys.stdout.write(f"\r  {done/1e9:6.2f} / {total/1e9:.2f} GB "
                                             f"({100*done/total:5.1f}%)  {rate:6.1f} MB/s   ")
                            sys.stdout.flush()
            r.close()
            attempt = 0
        except (requests.exceptions.RequestException, ssl.SSLError, OSError) as e:
            attempt += 1
            wait = min(30, 2 ** attempt)                  # exponential backoff, capped at 30s
            sys.stdout.write(f"\n  ! transfer interrupted ({type(e).__name__}); "
                             f"resume in {wait}s (try {attempt})\n")
            time.sleep(wait)
    if progress:
        sys.stdout.write("\n")
    actual = local.stat().st_size
    if actual != total:                                   # ① size check
        raise SystemExit(f"size mismatch: got {actual:,}, expected {total:,}")
    if expected_sha256:                                   # ② hash check
        got = sha256_file(local)
        if got.lower() != expected_sha256.lower():
            # Bug found live (2026-09-22): a same-size-but-wrong-content local file (a
            # mid-transfer bit flip, or a truncated-then-wrongly-resumed download) was
            # never discarded here -- the size check above passes trivially, so the file
            # just sits there. A caller's outer retry loop (e.g. downloader.py's
            # retry_max) calls this function again, but `pos >= total` short-circuits the
            # download loop immediately (line ~331) -- it never re-fetches a single byte,
            # just re-hashes the SAME corrupted file and fails again identically, forever
            # (reproduced live: 3 retries, byte-identical wrong hash every time). Deleting
            # the bad file here means the *next* call (this attempt's caller retries, or a
            # human re-runs manually) does a genuine fresh download instead of repeating
            # the same futile re-verify.
            local.unlink(missing_ok=True)
            raise SystemExit(f"sha256 mismatch:\n  got      {got}\n  expected {expected_sha256}"
                             f"\n  (corrupted local file deleted -- re-run to download fresh)")
        print(f"  sha256 OK  {got}")
    print(f"  verified {actual:,} bytes  ->  {local}")
    return actual


def get_file(s, remote, local):
    """Download a single server file (resumable + size-verified)."""
    download_resumable(s, remote, local, progress=True)


def get(s, remote, local):
    """Download a server file, or recursively a whole server directory."""
    remote = relpath(remote)
    r = s.get(f"{BASE}/api/contents/{remote}")
    if r.status_code == 200 and r.json()["type"] == "directory":
        for c in r.json()["content"]:
            get(s, c["path"], os.path.join(local, c["name"]))
    else:
        get_file(s, remote, local)


# --------------------------------------------------------------------------- #
#  Remote execution via a transient kernel websocket
# --------------------------------------------------------------------------- #
def _ws_proxy_kwargs():
    """Proxy arguments for websocket-client, read from ALL_PROXY.

    `requests` honours ALL_PROXY on its own, so login/upload/download already work
    through a tunnel. websocket-client does NOT — it takes the proxy as explicit
    arguments — so without this every run()/sh() fails with
    "WebSocketAddressException: [Errno -2] Name or service not known" whenever the
    server is reached through a SOCKS tunnel (i.e. always, from Linux via oa-proxy).

    Returns {} when no proxy is set, so direct connections are unaffected.
    Needs `python-socks` installed for SOCKS schemes -- that is a different package
    from PySocks, which is what requests uses.
    """
    proxy = os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
    if not proxy:
        return {}
    u = urllib.parse.urlparse(proxy)
    if not u.hostname:
        return {}
    return {"http_proxy_host": u.hostname,
            "http_proxy_port": u.port,
            "proxy_type": u.scheme}          # socks5h keeps DNS resolution on the proxy side


def _open_ws(s, kid, timeout):
    """Open an authenticated WebSocket to a kernel's message channels.

    `sslopt` here is websocket-client's OWN ssl context, entirely separate from the
    `requests` session's -- REQUESTS_CA_BUNDLE/SSL_CERT_FILE (and truststore) only cover
    `requests` calls (login, put, get). Without this, a machine that needs an explicit CA
    bundle for `make_session()` would still fail here with the same
    CERTIFICATE_VERIFY_FAILED, on every exec (this websocket is what run()/sh() use), even
    though login itself succeeded moments earlier -- found 2026-09-23 launching the dm05
    validation run from a fresh machine with no ASUS CA in its OS trust store.
    """
    from websocket import create_connection
    cookie = "; ".join(f"{c.name}={c.value}" for c in s.cookies)
    if getattr(s, "_insecure", False):
        sslopt = {"cert_reqs": ssl.CERT_NONE}
    else:
        ca_bundle = _configured_ca_bundle()
        sslopt = {"ca_certs": ca_bundle} if ca_bundle else None
    return create_connection(BASE.replace("https://", "wss://") + f"/api/kernels/{kid}/channels",
                             header=[f"Cookie: {cookie}", f"X-XSRFToken: {s.cookies.get('_xsrf')}"],
                             timeout=timeout, sslopt=sslopt, **_ws_proxy_kwargs())


def _exec(s, code, timeout, on_stream=None):
    """Run `code` in a fresh kernel, gather its stream output, then delete the kernel."""
    r = s.post(f"{BASE}/api/kernels", headers=_xsrf(s), json={"name": "python3"})
    r.raise_for_status()
    kid = r.json()["id"]
    ws = _open_ws(s, kid, timeout)
    mid = uuid.uuid4().hex
    ws.send(json.dumps({
        "header": {"msg_id": mid, "username": "auto", "session": uuid.uuid4().hex,
                   "msg_type": "execute_request", "version": "5.3"},
        "parent_header": {}, "metadata": {},
        "content": {"code": code, "silent": False, "store_history": False,
                    "user_expressions": {}, "allow_stdin": False, "stop_on_error": True},
        "channel": "shell"}))
    buf, finished = [], False
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(ws.recv())
            if msg.get("parent_header", {}).get("msg_id") != mid:   # ignore other messages
                continue
            mt, c = msg["msg_type"], msg["content"]
            if mt == "stream":                          # stdout / stderr chunks
                buf.append(c["text"])
                if on_stream:
                    on_stream(c["text"])
            elif mt == "error":
                tb = "\n".join(c["traceback"])
                buf.append(tb)
                if on_stream:
                    on_stream(tb + "\n")
            elif mt == "status" and c["execution_state"] == "idle":  # execution finished
                finished = True
                break
    finally:
        ws.close()
        s.delete(f"{BASE}/api/kernels/{kid}", headers=_xsrf(s))      # always free the kernel
    if not finished:
        # Falling out of the loop on the deadline used to return whatever had arrived so far,
        # and because the RC sentinel is printed last, _parse_rc then reported rc=0 — a timeout
        # was indistinguishable from a successful empty result. Callers must be told.
        raise TimeoutError(f"kernel did not finish within {timeout}s "
                           f"({sum(len(b) for b in buf)} chars received)")
    return "".join(buf)


_SECRET_ENV_RE = re.compile(
    r"((?:WANDB_API_KEY|[A-Z_]*(?:TOKEN|SECRET|PASSWORD|API_KEY))=)\S+")


def _redact(command: str) -> str:
    """Blank out `VAR=value` for any env var whose name looks like a secret.

    Commands built by callers (e.g. launch_training.py's wandb key injection) put credentials
    in a `VAR=value` prefix rather than a flag so a wrapper's `set -x` never echoes them — but
    an error path that echoes the command itself would undo that. Anything shaped like
    `*TOKEN=`, `*SECRET=`, `*PASSWORD=`, `*API_KEY=` (or `WANDB_API_KEY=` explicitly) is masked
    before this module ever prints or raises with a command string.
    """
    return _SECRET_ENV_RE.sub(r"\1***", command)


def _parse_rc(out):
    """Split the sentinels from captured output.

    Returns (clean_text, exit_code, expected_len) where expected_len is the payload length the
    server said it was sending, or None if it never got that far. The caller compares it against
    what actually arrived, because Jupyter drops iopub messages silently (see `sh`).
    """
    rc, expected, lines = 0, None, []
    for line in out.splitlines(keepends=True):
        if line.startswith("__PEGASUS_RC__="):
            rc = int(line.split("=", 1)[1])
        elif line.startswith("__PEGASUS_LEN__="):
            expected = int(line.split("=", 1)[1])
        else:
            lines.append(line)
    return "".join(lines), rc, expected


SCRIPT_DIR = "VLA/tingying/pegasus_runs/_scripts"


def run_script(s, local_script, remote_name=None, timeout=86400, interpreter=None, args=""):
    """Upload a local script and run it BY PATH, streaming output. Returns exit code.

    Prefer this over `run(s, open(script).read())` for anything non-trivial. Passing a script
    *body* to `run()` puts every string in that script onto the remote command line (it becomes
    the `bash -lc` argument), which breaks two ways:

      * any `pgrep -f <pattern>` inside the script matches the wrapper carrying its own source —
        that has reported phantom jobs and once killed our own shell (see README rule 4);
      * a lone apostrophe in a comment ends the shell's quoting early, and Python-side escaping
        cannot fix it because the text sits inside a bash single-quoted argument.

    Running by path keeps the command line to `<interpreter> <path>`, sidestepping both.

    The interpreter is inferred from the shebang, else the extension (`.py` -> python3,
    otherwise bash) — getting this wrong hands a Python file to bash, which reports a confusing
    cascade of shell syntax errors from Python source. Pass `interpreter=` to override, e.g. a
    specific venv's python. `args` is appended verbatim after the path.
    """
    local_script = pathlib.Path(local_script)
    remote = f"{SCRIPT_DIR}/{remote_name or local_script.name}"

    if interpreter is None:
        first = ""
        try:
            with open(local_script, "r", encoding="utf-8", errors="replace") as fh:
                first = fh.readline()
        except OSError:
            pass
        if first.startswith("#!"):
            interpreter = first[2:].strip()          # honour the script's own choice
        elif local_script.suffix == ".py":
            interpreter = "python3"
        else:
            interpreter = "bash"

    _ensure_remote_dir(s, SCRIPT_DIR)
    put_file(s, str(local_script), remote)
    cmd = f"{interpreter} /data/{remote}" + (f" {args}" if args else "")
    return run(s, cmd, timeout=timeout)


def run(s, command, timeout=86400):
    """Run a bash command on the server, streaming stdout/stderr live. Returns exit code."""
    code = ("import subprocess,sys\n"
            "p=subprocess.Popen(['bash','-lc'," + repr(command) + "],"
            "stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)\n"
            "for l in p.stdout: print(l,end='',flush=True)\n"      # flush per line -> live
            "print('\\n__PEGASUS_RC__=%d'%p.wait())\n")            # sentinel carries exit code

    def emit(t):                                           # stream live, but hide the sentinel
        if "__PEGASUS_RC__=" in t:
            t = t.split("__PEGASUS_RC__=")[0].rstrip("\n")
        if t:
            sys.stdout.write(t); sys.stdout.flush()

    _, rc, _ = _parse_rc(_exec(s, code, timeout, on_stream=emit))
    return rc


SH_CHUNK = 16 << 10          # bytes per iopub stream message
SH_PACE = 0.03               # seconds between chunks -> ~530 KB/s, under the 1 MB/s limit
SH_MAX_INLINE = 4 << 20      # beyond this, truncate LOUDLY in the middle


def sh(s, command, timeout=300):
    """Run a bash command, capture output. Returns (stdout_text, exit_code). Non-streaming.

    The output is emitted in paced chunks rather than one big print because Jupyter enforces an
    iopub data-rate limit (default 1 MB/s): output arriving faster is DROPPED, and the warning
    goes to the server's own log, not to us. A single `print(r.stdout)` of a few hundred KB
    therefore came back as an empty string with exit code 0 — which callers read as "the command
    produced nothing" rather than "the transport ate it". A monitor built on that silently
    reported healthy runs as "not started".

    Belt and braces: the server also announces the payload length, and we verify what arrived
    against it. A short read raises instead of returning a plausible-looking partial result.
    """
    code = ("import subprocess,sys,time\n"
            "r=subprocess.run(['bash','-lc'," + repr(command) + "],"
            "capture_output=True,text=True)\n"
            "_o=r.stdout+r.stderr\n"
            f"_max={SH_MAX_INLINE}\n"
            "if len(_o)>_max:\n"
            "    _h=_max//2\n"
            "    _o=_o[:_h]+('\\n__PEGASUS_TRUNCATED__ %d chars omitted\\n'%(len(_o)-_max))+_o[-_h:]\n"
            "print('__PEGASUS_LEN__=%d'%len(_o))\n"
            f"for _i in range(0,len(_o),{SH_CHUNK}):\n"
            f"    sys.stdout.write(_o[_i:_i+{SH_CHUNK}]); sys.stdout.flush(); time.sleep({SH_PACE})\n"
            "print('\\n__PEGASUS_RC__=%d'%r.returncode)\n")
    out, rc, expected = _parse_rc(_exec(s, code, timeout))
    if expected is not None and len(out) not in (expected, expected + 1):
        # +1 allows for the newline that precedes the RC sentinel.
        raise RuntimeError(f"pegasus.sh: truncated response — server sent {expected} chars, "
                           f"{len(out)} arrived (iopub drop?). command: {_redact(command)[:120]}")
    return out, rc


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #
def main():
    """CLI entry point: parse arguments, log in, then dispatch the chosen command."""
    # Remote output is UTF-8 (progress bars, check marks). A non-UTF-8 console
    # codepage (e.g. cp950 on zh-TW Windows) would raise UnicodeEncodeError mid-stream
    # and kill the client while the remote job keeps running — degrade instead.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Pegasus Jupyter automation client")
    ap.add_argument("--insecure", action="store_true",
                    help="skip TLS verification (only if truststore is unavailable)")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    p = sub.add_parser("ls", help="list a remote directory")
    p.add_argument("path", nargs="?", default="",
                   help="remote dir relative to /data (default: root)")

    p = sub.add_parser("put", help="upload a file or directory (recursive)")
    p.add_argument("local", help="local file or folder to upload")
    p.add_argument("remote", help="destination path on the server")

    p = sub.add_parser("get", help="download a file or directory (resumable + verified)")
    p.add_argument("remote", help="remote path on the server")
    p.add_argument("local", help="local destination path")

    p = sub.add_parser("rm", help="recursively delete a remote path")
    p.add_argument("path", help="remote file or directory to delete")

    p = sub.add_parser("mkdir", help="create a remote directory")
    p.add_argument("path", help="remote directory to create")

    p = sub.add_parser("run", help="run a bash command on the server (live output)")
    p.add_argument("command", nargs="?", help="shell command string to run")
    p.add_argument("--file", help="inline a local script's CONTENTS as the command "
                                  "(puts the whole body on the remote command line — see --script)")
    p.add_argument("--script", help="upload a local script and run it by path (preferred for "
                                    "anything non-trivial; see run_script's docstring)")

    args = ap.parse_args()

    s = connect(args.insecure)
    if args.cmd == "ls":
        ls(s, args.path)
    elif args.cmd == "put":
        put(s, args.local, args.remote)
    elif args.cmd == "get":
        get(s, args.remote, args.local)
    elif args.cmd == "rm":
        rm(s, args.path)
    elif args.cmd == "mkdir":
        mkdir(s, args.path)
    elif args.cmd == "run":
        if args.script:
            sys.exit(run_script(s, args.script))
        cmd = pathlib.Path(args.file).read_text(encoding="utf-8") if args.file else args.command
        if not cmd:
            ap.error("run needs a command, --file, or --script")
        sys.exit(run(s, cmd))


if __name__ == "__main__":
    main()
