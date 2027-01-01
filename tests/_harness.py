"""Shared test infrastructure for the claude-retry-proxy suite.

Module-scope environment isolation (trace file, state file, and the
compatibility state file) is applied here before any server module
import, so tests never touch the user's live ~/.claude files. Also
hosts the shared runner (run_cli) used by the aggregator and by each
standalone cluster module.
"""


import argparse
import errno
import http.server
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import weakref




# Tests must never write into the user's live proxy trace. server.py binds
# PROXY_TRACE_FILE at import time (in-process transforms log via log_trace),
# and forwarder.py does the same — it is the third settings-importing module
# alongside server.py and cli.py — and subprocess spawn helpers inherit the
# test runner's env via os.environ.copy(). Force it to a session temp file
# before any of those modules is imported, so every route stays isolated from
# ~/.claude/logs.
os.environ["PROXY_TRACE_FILE"] = os.path.join(
    tempfile.gettempdir(), "claude-retry-proxy-test-trace.jsonl")



# Same isolation for the CLI/state file. cli.py and server.py read
# PROXY_STATE_FILE from the env (added 2026-08-28 to fix the
# test-suite-kills-live-proxy hazard), and forwarder.py imports the same
# settings module — the settings singleton binds all three PROXY_*_FILE paths
# at import, so forwarder.py is the third module this block must precede.
# Force it to a per-run path before any CLI subprocess or proxy module is
# spawned, so the dummy proxies the tests launch read/write an isolated state
# file and can never stop or touch the live proxy's
# ~/.claude/proxy/proxy-state.json.
#
# The path lives IN ~/.claude/proxy with the distinct PID-keyed filename
# below that keeps it separate from the live proxy's proxy-state.json. The
# same-directory placement is now a convention, not a constraint: it was
# required while cli.py's _write_state created its atomic-write temp with
# mkstemp(dir=PROXY_DIR) — a temp and destination on different devices fail
# the rename with OSError EXDEV ("Invalid cross-device link"), which on
# Linux (home partition vs /tmp) crashed every successful
# `claude-retry-proxy start` after the proxy had already spawned.
# _write_state now creates its temp beside the target itself
# (mkstemp(dir=dirname(PROXY_STATE_FILE))), so EXDEV no longer binds and
# PROXY_STATE_FILE may name any directory; what still separates the test
# file from the live proxy's file is the PID-keyed name. (The server's own
# StateSink wrote its temp beside its destination already, so it was never
# affected.)
#
# The path carries a PER-PROCESS discriminator (this runner's pid), never a
# fixed machine-global name. A fixed name let a dead proxy's PID survive
# across runs; Windows recycles PID numbers, so cli.py's is_pid_alive() gate
# could report an unrelated live process as "Proxy already running" and fail
# test_start_rejects_uncatalogued_model_selector_at_cli. The discriminator is
# per-PROCESS, not per-test: the harness, every spawned CLI subprocess, and
# every spawned server must agree on one path within a run, and they inherit
# it through os.environ.copy().
os.environ["PROXY_STATE_FILE"] = os.path.join(
    os.path.expanduser("~"), ".claude", "proxy",
    "claude-retry-proxy-test-state-%d.json" % os.getpid())




# ---------------------------------------------------------------------------
# Test infrastructure
# ---------------------------------------------------------------------------

CLAUDE_PROXY = [sys.executable, "-m", "claude_retry_proxy.cli"]


PROXY_SERVER = [sys.executable, "-m", "claude_retry_proxy.server"]



SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")


PROXY_DIR = os.path.join(os.path.expanduser("~"), ".claude", "proxy")


# Isolated test state path (set above); must match what cli.py/server.py read
# from PROXY_STATE_FILE so CLI subprocesses and the tests' own checks agree.
PROXY_STATE_FILE = os.environ["PROXY_STATE_FILE"]


def _remove_test_state_file():
    """Best-effort removal of this run's per-process state file.

    The file lives in ~/.claude/proxy (same directory as the CLI's
    atomic-write temp, so the rename cannot cross devices), not in a test's
    temp_dir, so rmtree never reaches it; and a hard-killed server runs no
    Python cleanup — TerminateProcess on Windows, SIGKILL on POSIX — so the
    server's own finally: os.remove(...) never fires either. Called from
    every layer that leaks it: harness import
    (clean slate), the three wrapper cleanup() closures (wrapper tests),
    run_cli's per-test loop (the chokepoint every module passes through —
    the only point that covers direct _start_proxy_server_directly spawns),
    and test_cli.py's test bodies, which clear the file before invoking a CLI
    start so cmd_start cannot refuse the run with "Proxy already running".
    Never raises: cleanup must stay best-effort.
    """
    try:
        os.remove(PROXY_STATE_FILE)
    except OSError:
        pass


# Start every run from a clean slate. The per-process path above normally cannot
# collide across runs, but a crashed or killed run can still leave this
# process's own name behind (Windows reuses pids), and _backup_proxy_state() /
# _restore_proxy_state() would then propagate that stale entry through every CLI
# test in the run. The removal is best-effort; the flag below captures whether
# anything survived it, and test_state_file_path_is_per_run_isolated asserts the
# flag is False — so a failed removal surfaces as a named test failure instead
# of being silently inherited.
_remove_test_state_file()
_STATE_FILE_PRESENT_AFTER_IMPORT = os.path.exists(PROXY_STATE_FILE)


URL_LOCK_FILE = os.path.join(PROXY_DIR, "base-url.lock")


URL_SWAP_LOCK_FILE = os.path.join(PROXY_DIR, "url-swap.lock")



errors = []
# Set by fail() and read by the builders' cleanup() closures: a failed
# test's temp_dir (trace file + child stderr + artifacts) is the only
# record of what the proxy actually did, so it is preserved instead of
# deleted.
_TEST_FAILED = False


warnings_list = []




def fail(msg):
    global _TEST_FAILED
    _TEST_FAILED = True
    errors.append(msg)
    print(f"  FAIL: {msg}")




def warn(msg):
    warnings_list.append(msg)
    print(f"  WARN: {msg}")




def info(msg):
    print(f"  INFO: {msg}")




def pass_(msg):
    print(f"  PASS: {msg}")




def cleanup_lock_files():
    """Remove proxy lock files left from previous test runs."""
    for f in [URL_LOCK_FILE, URL_SWAP_LOCK_FILE]:
        try:
            os.remove(f)
        except OSError:
            pass




def _backup_proxy_state():
    """Back up proxy-state.json, return backup content or None."""
    if os.path.exists(PROXY_STATE_FILE):
        with open(PROXY_STATE_FILE) as f:
            return f.read()
    return None




def _restore_proxy_state(backup):
    """Restore proxy-state.json from backup, or delete if None."""
    if backup is not None:
        os.makedirs(PROXY_DIR, exist_ok=True)
        with open(PROXY_STATE_FILE, "w") as f:
            f.write(backup)
    else:
        try:
            os.remove(PROXY_STATE_FILE)
        except OSError:
            pass




def _close_child_stdin(proc, line=None):
    """Close a child's stdin (sending EOF), then drop the parent's handle.

    `line`, when given, is written first — the passphrase-pipe protocol is
    unchanged: the child still receives its `<passphrase>\\n` followed by EOF.

    Dropping the handle (`proc.stdin = None`) is the close-then-communicate
    fix: subprocess._communicate flushes `self.stdin` catching only
    BrokenPipeError, so a closed TextIOWrapper raises ValueError: I/O
    operation on closed file before any pipe output is read (POSIX; the
    call sites here all communicate with the child later).
    """
    if proc.stdin is None:
        return
    try:
        if line is not None:
            proc.stdin.write(line)
    except (BrokenPipeError, OSError):
        pass
    try:
        proc.stdin.close()
    except OSError:
        pass
    proc.stdin = None


def _cli_start_with_plain_keys(port, config_path, keys_path, trace_file):
    """Start proxy via CLI with plain keys. Returns (proc, stdout, stderr, returncode)."""
    cmd = CLAUDE_PROXY + [
        "start", "--port", str(port),
        "--config-path", config_path,
        "--keys-path", keys_path,
        "--log", trace_file
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.PIPE, text=True)
    # Close stdin — plain keys, no passphrase needed
    _close_child_stdin(proc)
    try:
        stdout, stderr = proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return proc, "", "", "timeout"
    return proc, stdout, stderr, proc.returncode




def start_proxy(port=19876, extra_args=None, timeout=30):
    """Start proxy via claude-retry-proxy start. Returns (proc, stdout, stderr, returncode)."""
    cmd = CLAUDE_PROXY + ["start", "--port", str(port)]
    if extra_args:
        cmd.extend(extra_args)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return None, None, None, "timeout"
    return proc, stdout.strip(), stderr.strip(), proc.returncode




def stop_proxy(timeout=30):
    """Stop proxy via claude-retry-proxy stop."""
    proc = subprocess.run(
        CLAUDE_PROXY + ["stop"],
        capture_output=True, text=True, timeout=timeout
    )
    return proc.stdout.strip(), proc.stderr.strip(), proc.returncode




def proxy_status():
    """Get proxy status via claude-retry-proxy status."""
    proc = subprocess.run(
        CLAUDE_PROXY + ["status"],
        capture_output=True, text=True, timeout=10
    )
    return proc.stdout.strip(), proc.stderr.strip(), proc.returncode




# ---------------------------------------------------------------------------
# Utility: find free port
# ---------------------------------------------------------------------------

def find_free_port():
    """Find a free TCP port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _record_request_headers(headers):
    """Capture a mock-upstream request's full outbound header set.

    Returns {lowercased_name: [value, ...]} preserving duplicate header
    lines (http.client may merge/split headers), so tests can assert both
    values and line counts (e.g. exactly one User-Agent line).
    """
    out = {}
    for k, v in headers.items():
        out.setdefault(str(k).lower(), []).append(str(v))
    return out




# ===========================================================================
# Test Case 4: Concurrent Requests
# ===========================================================================

def _derive_models_from_tiers(tiers):
    """Derive a provider-keyed models catalog from tier mappings.

    Each tier's configured model is listed under its provider. Used so that
    generated configs satisfy the models-per-provider startup validation
    (every provider in keys-index.json needs >=1 model in config.models).
    """
    models = {}
    for tier in tiers.values():
        if isinstance(tier, dict) and tier.get("provider") and tier.get("model"):
            models.setdefault(tier["provider"], []).append(tier["model"])
    return {provider: sorted(set(names)) for provider, names in models.items()}




def _models_for_vendors(tiers, vendors):
    """Provider-keyed models catalog covering every vendor in keys-index.json.

    The proxy's startup validation requires each provider in keys to have at
    least one model in config.models. Models from the tiers cover the providers
    those tiers reference; vendors referenced by no tier get the union of all
    configured model names (the catalog content only drives the admin page's
    suggestion list, not routing).
    """
    derived = _derive_models_from_tiers(tiers)
    known = sorted({name for names in derived.values() for name in names})
    for vendor in vendors:
        if vendor not in derived:
            derived[vendor] = list(known)
    return derived




def _create_test_config(temp_dir, tiers, models=None, extra_request_headers=None,
                        reasoning_field_switch=None,
                        reasoning_roundtrip=None):
    """Create a temp config.json / models.json pair.

    Writes a tiers-only config.json and a sibling models.json carrying the
    catalog (plus extra_request_headers / reasoning_field_switch when given),
    so sibling-path resolution via the config path keeps every call site
    unchanged.

    Args:
        temp_dir: Directory to create the pair in
        tiers: Dict mapping tier names to {provider, model}
        models: Optional dict mapping provider names to model lists. When None,
            a provider-keyed catalog is derived from the tier mappings so the
            config passes models-per-provider startup validation.
        extra_request_headers: Optional provider-keyed extra_request_headers
            map to write into the config. When None the key is omitted
            entirely (matches existing behavior — the key is optional).
        reasoning_field_switch: Optional {"saturation_max",
            "saturation_on_switch"} policy object written into the sibling
            models.json. None omits the key (the loader's 10/3 defaults then
            apply). Threading the knob here is the established channel: the
            document is read once at proxy startup, so editing models.json
            after the spawn would not reach the running process.
        reasoning_roundtrip: Optional {"provider/model": "always"} map written
            into the sibling models.json (the policy-scoped always-present
            reasoning field). None omits the key entirely (off by default).

    Returns:
        Path to created config.json
    """
    if models is None:
        models = _derive_models_from_tiers(tiers)
    config = {
        "tiers": tiers
    }
    path = os.path.join(temp_dir, "config.json")
    with open(path, "w") as f:
        json.dump(config, f)
    models_doc = {"models": models}
    if extra_request_headers is not None:
        models_doc["extra_request_headers"] = extra_request_headers
    if reasoning_field_switch is not None:
        models_doc["reasoning_field_switch"] = reasoning_field_switch
    if reasoning_roundtrip is not None:
        models_doc["reasoning_roundtrip"] = reasoning_roundtrip
    models_path = os.path.join(temp_dir, "models.json")
    with open(models_path, "w") as f:
        json.dump(models_doc, f)
    return path




def _create_test_keys(temp_dir, vendors, passphrase="test-passphrase"):
    """Create an encrypted keys-index.json for testing.

    Encrypts using vim blowfish2 format (VimCrypt~03!) compatible with vimcrypt.decrypt.

    Args:
        temp_dir: Directory to create keys-index.json in
        vendors: Dict mapping vendor names to {url, key}
        passphrase: Passphrase to encrypt with

    Returns:
        Path to created keys-index.json
    """
    import hashlib
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    # Prepare plaintext
    keys_data = json.dumps({"vendors": vendors}).encode()
    plaintext = keys_data

    # Generate random salt and seed
    salt = os.urandom(8)
    seed = os.urandom(8)

    # Derive key (same as vimcrypt._derive_key)
    digest = hashlib.sha256(passphrase.encode("utf-8") + salt).hexdigest()
    for _ in range(1000):
        digest = hashlib.sha256(digest.encode("ascii") + salt).hexdigest()
    key = bytes.fromhex(digest)

    # Encrypt using CFB-64 mode (same as vimcrypt but in reverse)
    def swap_words(block8):
        return block8[0:4][::-1] + block8[4:8][::-1]

    encryptor = Cipher(algorithms.Blowfish(key), modes.ECB()).encryptor()

    def bf_ecb(block8):
        return swap_words(encryptor.update(swap_words(block8)))

    # CFB-64 encrypt
    register = seed
    ciphertext = bytearray()
    for i in range(0, len(plaintext), 8):
        block = plaintext[i : i + 8]
        keystream = bf_ecb(register)
        encrypted_block = bytearray()
        for j, byte in enumerate(block):
            encrypted_block.append(byte ^ keystream[j])
        ciphertext.extend(encrypted_block)
        register = bytes(encrypted_block)

    # Write vim blowfish2 format
    path = os.path.join(temp_dir, "keys-index.json")
    with open(path, "wb") as f:
        f.write(b"VimCrypt~03!")  # magic
        f.write(salt)
        f.write(seed)
        f.write(bytes(ciphertext))

    return path




def _create_test_keys_plain(temp_dir, vendors):
    """Create a plain (unencrypted) keys-index.json for testing."""
    path = os.path.join(temp_dir, "keys-index.json")
    with open(path, "w") as f:
        json.dump({"vendors": vendors}, f)
    return path




# The child signals its own readiness: server.py prints this marker on stdout
# after it has bound its listening socket, started the heartbeat thread, and
# registered its signal handlers — SIGTERM on every platform, SIGINT
# additionally on POSIX (READY post-dates signal.signal() since
# 2026-10-15-posix-shutdown-and-stop-reporting, so a proxy that has emitted
# this marker will run the graceful-shutdown handler if signalled) — still
# before serve_forever().
_READY_MARKER = "READY"

# Readiness deadline for a directly spawned server. A READY marker normally
# arrives within a second or two; the deadline only bounds the pathological
# cases (a child that binds but never speaks, or a port already held by an
# unrelated listener). It is deliberately generous because whole-suite load
# can stretch a child's import-and-bind past the old 10 s: a healthy child was
# measured still alive and listening when that deadline expired, failing the
# test at setup (see the suite-readiness-probe-timeout report). A child that
# dies is detected immediately via proc.poll(), so a longer deadline costs
# nothing on the ordinary failure paths.
_READY_DEADLINE_SECONDS = 30.0


def _await_child_ready_marker(proc, ready_event, seen):
    """Read a child's stdout until its READY marker arrives (or EOF).

    Runs in a daemon thread so the caller's readiness wait can time out
    independently of a child that never speaks. The server writes exactly one
    line to stdout — the READY marker, after it has bound its socket — so
    returning as soon as it is seen cannot starve the child on a full stdout
    pipe. Any non-marker line the child did write is kept in `seen` so nothing
    is silently dropped.

    stderr is deliberately NOT touched here: its owner is the daemon reader
    that _drain_child_stderr installs at spawn, and the refusal diagnostics the
    callers assert on are read back through _read_child_stderr from that
    reader's buffer. Reading stderr here as well would race that reader for the
    same pipe.
    """
    try:
        for line in proc.stdout:
            text = line.rstrip("\n")
            if text.strip() == _READY_MARKER:
                ready_event.set()
                return
            if text.strip():
                seen.append(text)
    except (OSError, ValueError):
        pass


def _wait_for_readiness(proc, port, ready_event, window_s=_READY_DEADLINE_SECONDS):
    """Probe for child readiness within `window_s`; one liveness-gated retry.

    Returns True when the READY marker arrives or the TCP probe connects.
    A child that outlives the first window under whole-suite load is slow,
    not dead — dead children exit the wait via proc.poll() and never earn
    a second window. Worst case for a hung-alive child is bounded: exactly
    two windows, then failure with the same probe_ok=False contract.

    Extracted verbatim from _start_proxy_server_directly's inline loop so the
    contract is deterministically testable with a fake proc (plan
    2026-11-03-gate-scope-echo-retirement, Step 5). The extension is what
    closes the recurring full-suite SETUP flake: a healthy child whose
    import-and-bind ran past a single fixed window failed its test without an
    assertion ever running.
    """
    for _attempt in (1, 2):
        deadline = time.time() + window_s
        while time.time() < deadline:
            if ready_event.is_set():
                return True
            if proc.poll() is not None:
                return False
            # Every socket this probe creates is closed EXACTLY ONCE by the
            # `finally` below — on the successful-connect path after the
            # connect returns, and on the refusal path AFTER the handler's
            # 0.1 s sleep (the sleep is in `except`, the close in `finally`,
            # so the close follows the sleep rather than preceding it). The
            # refusal path is the COMMON one during a normal startup wait
            # (refused every 0.1 s until the child binds), so leaving it to
            # the garbage collector abandoned one short-lived socket per 0.1 s
            # of waiting
            # (defer-issue-readiness-wait-socket-leak-on-refusal). Creation
            # stays inside the handler that swallows connect failures: a
            # socket that cannot even be constructed was previously retried
            # rather than propagated, and `sock` stays None so `finally`
            # cannot raise UnboundLocalError.
            sock = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(1)
                sock.connect(("127.0.0.1", port))
                return True
            except (socket.error, ConnectionRefusedError):
                time.sleep(0.1)
            finally:
                if sock is not None:
                    sock.close()
        # The extension's explicit gate: a child that died during window 1 must
        # never earn window 2. Under TODAY's loop shape this is redundant with
        # window 2's own in-loop poll — once a real process has exited, poll()
        # stays non-None (monotonic), so the in-loop check observes the same
        # death on every real input, which is also why the contract tests do
        # not pin this line. It is load-bearing under refactor: a changed
        # extension count, or a window-2 loop that stops polling, would make
        # this the only guard between a dead child and a whole extra window.
        if proc.poll() is not None:
            return False   # died during the window - no extension helps
    return False


# Children whose stderr is drained by a background reader, keyed BY THE CHILD
# (not by id(proc) — CPython reuses id() values once an object is collected, so
# an address-keyed entry that outlives its child can be found again by a later,
# unrelated child). A WeakKeyDictionary releases the entry when the child goes,
# which is also what makes the retention here bounded.
_CHILD_STDERR_BUFFERS = weakref.WeakKeyDictionary()
_CHILD_STDERR_READERS = weakref.WeakKeyDictionary()


def _drain_child_stderr(proc):
    """Continuously drain a long-lived child's stderr into a buffer.

    The child is spawned with stderr=subprocess.PIPE and outlives the test
    body, so nothing reads that pipe until teardown: a chatty child under
    whole-suite load can fill the buffer and block. A daemon reader thread
    removes the mechanism. The captured text is appended to the module-level
    buffer that _read_child_stderr consults when the pipe is no longer the
    source of truth.
    """
    chunks = []
    _CHILD_STDERR_BUFFERS[proc] = chunks

    def reader():
        try:
            # text=True at both call sites, so readline yields str and "" at EOF.
            for line in iter(proc.stderr.readline, ""):
                chunks.append(line)
        except (OSError, ValueError):
            # The pipe closed under us — teardown killed the child, or the
            # handle was closed. Whatever was read is still the diagnostic.
            pass

    thread = threading.Thread(target=reader, name="stderr-drain", daemon=True)
    thread.start()
    _CHILD_STDERR_READERS[proc] = thread
    return thread


def _read_child_stderr(proc, timeout=2):
    """Return a child's stderr text, bounded and never blocking.

    For a child spawned by a drain-owning helper the background reader holds
    the pipe, so this waits the child out and returns the captured buffer —
    calling communicate() here would race that reader for the same pipe. For
    every other child it keeps the original path: kill first (this is the
    readiness-failure path, where the child is discarded anyway), then read
    whatever it emitted. A TimeoutExpired or any other error yields "" rather
    than propagating — the diagnostic must never be the thing that fails the
    test.

    The read is repeatable: the buffer belongs to the child and is released when
    the child is collected, so calling this twice returns the same text rather
    than falling through to communicate() and returning "". It is best-effort
    only in one direction -- if the reader has not reached EOF within `timeout`
    (possible only for a child that survived the kill), the text captured so far
    is what comes back.
    """
    if proc in _CHILD_STDERR_BUFFERS:
        chunks = _CHILD_STDERR_BUFFERS[proc]
        reader = _CHILD_STDERR_READERS.get(proc)
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
        if reader is not None:
            # join() is idempotent, so a repeat read returns immediately.
            reader.join(timeout=timeout)
        # The entry is released by the WeakKeyDictionary when the child goes,
        # not here: popping it would make a second read fall through to
        # communicate() and silently return "".
        return "".join(chunks)
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass
    try:
        _, stderr = proc.communicate(timeout=timeout)
        return stderr or ""
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        return ""
    except (OSError, ValueError):
        return ""


def _start_proxy_server_directly(port, config_path=None, keys_path=None,
                                  passphrase="test-passphrase", trace_file=None, cwd=None,
                                  extra_env=None, _readiness_detail=None):
    """Start proxy server directly (not via claude-retry-proxy CLI) for testing.

    New flow: uses config.json + keys-index.json + passphrase instead of settings.json.

    Args:
        port: Port to listen on
        config_path: Path to config.json (required for new flow)
        keys_path: Path to keys-index.json (required for new flow)
        passphrase: Passphrase to decrypt keys (default: "test-passphrase")
        trace_file: Optional path for trace log
        cwd: Optional working directory

    Returns:
        (proc, probe_ok) tuple
    """
    env = os.environ.copy()
    env["PROXY_PORT"] = str(port)
    if trace_file:
        env["PROXY_TRACE_FILE"] = trace_file
    if extra_env:
        env.update(extra_env)

    extra_args = []
    if config_path:
        extra_args.extend(["--config-path", config_path])
    if keys_path:
        extra_args.extend(["--keys-path", keys_path])
    if trace_file:
        extra_args.extend(["-l", trace_file])

    proc = subprocess.Popen(
        PROXY_SERVER + ["--port", str(port)] + extra_args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        text=True, cwd=cwd
    )
    _drain_child_stderr(proc)

    # Pipe passphrase to server (or close stdin for plain keys); the handle
    # is dropped after the close so a later proc.communicate() — the refusal
    # tests drain the child's stderr through it — cannot flush a closed file.
    if passphrase is not None:
        _close_child_stdin(proc, line=passphrase + "\n")
    else:
        # Plain keys: close stdin so server doesn't block on read
        _close_child_stdin(proc)

    # Wait for server to be ready.
    #
    # The child's own READY marker on stdout is the primary signal: it is
    # emitted by the child after it has bound its socket, so a slow-but-healthy
    # child cannot be mistaken for a dead one, and a child that died before
    # binding is detected the moment its stdout closes. The TCP connect below
    # is kept as a fallback for any child that binds without speaking, and to
    # preserve the pre-existing readiness contract byte-for-byte for such a
    # child. The deadline is generous (see _READY_DEADLINE_SECONDS): under
    # whole-suite load a healthy child was measured missing the old 10 s, and
    # the extra headroom costs nothing because a dead child ends the wait via
    # proc.poll(). _wait_for_readiness grants exactly ONE liveness-gated extra
    # window (see its docstring): a child still alive when the first expires is
    # slow, not dead, while a dead child returns False immediately. The stderr
    # diagnostic on ultimate failure is unchanged.
    ready_event = threading.Event()
    ready_lines = []
    threading.Thread(
        target=_await_child_ready_marker,
        args=(proc, ready_event, ready_lines),
        daemon=True,
    ).start()

    probe_ok = _wait_for_readiness(proc, port, ready_event)
    if _readiness_detail is not None:
        # True from the TCP fallback alone does not mean the CHILD is
        # listening — a foreign listener holding the port also accepts the
        # connect. The bind-retry wrapper reads marker_seen from this dict
        # to discriminate; every other caller ignores the kwarg.
        _readiness_detail["marker_seen"] = ready_event.is_set()
    return proc, probe_ok


_BIND_RACE_GRACE_SECONDS = 1.5


def _spawn_proxy_with_bind_retry(port, **kwargs):
    """Spawn the proxy via _start_proxy_server_directly, retrying once on a
    fresh port when the child died of a busy listen port.

    The proxy's own port comes from find_free_port() and carries the same
    TOCTOU window as the mock ports. Two facts shape the discrimination:
    (1) the server pre-probes its port and exits with the fixed message
    "[proxy] Port {N} is already in use." — the raw OSError text reaches
    stderr only in the narrow probe-close-to-bind window, so both forms
    are matched; (2) the readiness probe's TCP-connect fallback succeeds
    against a FOREIGN listener holding the port, so probe_ok=True does not
    by itself mean the child is up. marker_seen (plumbed through the
    optional _readiness_detail dict) is the trustworthy success signal; a
    connect-only success is confirmed by the child staying alive past a
    short grace — a child that lost its bind exits within ~1s of spawn.
    Real startup failures (bad config, bad keys) die with other stderr and
    surface unchanged. _start_proxy_server_directly's signature is
    unchanged apart from the optional kwarg; its direct test-file callers
    keep today's behavior.

    Returns (port, proc, probe_ok): `port` is the port actually bound and
    must replace the caller's copy.
    """
    for attempt in (0, 1):
        detail = {}
        proc, probe_ok = _start_proxy_server_directly(
            port, _readiness_detail=detail, **kwargs)
        if probe_ok and not detail.get("marker_seen"):
            # Connect-only success: the connect may have reached a foreign
            # listener holding the port. A child that lost its bind exits
            # quickly; confirm liveness before trusting the probe.
            try:
                proc.wait(timeout=_BIND_RACE_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                pass
            if proc.poll() is None:
                return port, proc, True
            probe_ok = False
        if probe_ok:
            return port, proc, True
        if attempt == 1:
            return port, proc, False
        if proc.poll() is None:
            # Alive but not ready: not a bind race; surface as before.
            return port, proc, False
        stderr = _read_child_stderr(proc) or ""
        proc.wait()  # reap the dead first attempt; returncode is set
        if ("is already in use" not in stderr
                and "Address already in use" not in stderr
                and "Errno 98" not in stderr
                and "10048" not in stderr):
            # Died of something else; surface as before.
            return port, proc, False
        port = find_free_port()
    return port, proc, probe_ok  # unreachable


def _send_proxy_request(port, path="/v1/messages", body=None, headers=None):
    """Send an HTTP request to the proxy and return (status, response_body).

    headers: optional dict of extra inbound request headers (merged over the
    default Content-Type; passed verbatim to http.client).
    """
    import http.client as _hc
    if body is None:
        body = json.dumps({"model": "sonnet", "messages": [{"role": "user", "content": "hi"}]})
    conn = _hc.HTTPConnection("127.0.0.1", port, timeout=10)
    req_headers = {
        "Content-Type": "application/json",
    }
    if headers:
        req_headers.update(headers)
    try:
        conn.request("POST", path, body=body, headers=req_headers)
        resp = conn.getresponse()
        status = resp.status
        resp_body = resp.read()
        conn.close()
        return status, resp_body
    except Exception as e:
        conn.close()
        return 0, str(e).encode()




def _admin_post(proxy_port, path, body, origin=None, timeout=10,
                session_token=None):
    """POST to admin API with CSRF Origin header. Returns (status, data).

    `timeout` bounds the whole exchange. A switch/reload drain is unbounded by
    design (it waits for in-flight work to finish), so a test whose switch
    legitimately waits out a live stream must raise this past the 10 s default
    — otherwise the client gives up while the server-side swap still succeeds.

    `session_token`, when supplied (not None), rides the request as the
    X-Admin-Session header — the admin write gate's page-claim token. A
    tokenless call omits the header entirely (the refusal matrix's absent-token
    arm relies on the header being absent, not empty).

    Transport failures are tolerated the way `_send_proxy_request` tolerates
    them: the caller receives (0, "<error text>") and fails an assertion that
    carries the reason, rather than an exception escaping the test body and
    surfacing as "Test crashed" with no diagnostic. This makes the flake
    diagnosable; it does not make it pass.
    """
    import http.client as _hc
    conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=timeout)
    headers = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    else:
        headers["Origin"] = "http://127.0.0.1:{}".format(proxy_port)
    if session_token is not None:
        headers["X-Admin-Session"] = session_token
    try:
        conn.request("POST", path, body=json.dumps(body), headers=headers)
        resp = conn.getresponse()
        data = resp.read().decode()
        status = resp.status
        conn.close()
        return status, data
    except Exception as e:
        conn.close()
        return 0, str(e)


def _admin_claim(proxy_port, timeout=10):
    """Claim an admin page session. Returns (status, token, generation).

    POSTs /admin/api/session with the localhost Origin header and no body and
    decodes the reply. On any non-200, transport failure, or malformed body it
    returns (status, None, None) — the caller asserts on `status`/`token`.

    Harness contract: claim ONCE per test/proxy and SHARE the token across
    every press and every thread. A second claim retires the previous token
    (newest claimant wins), which would 409 the press the test meant to
    exercise.
    """
    import http.client as _hc
    conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=timeout)
    headers = {"Origin": "http://127.0.0.1:{}".format(proxy_port)}
    try:
        conn.request("POST", "/admin/api/session", headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
        status = resp.status
        conn.close()
    except Exception as e:
        conn.close()
        return 0, None, None
    if status != 200:
        return status, None, None
    try:
        data = json.loads(raw)
    except Exception:
        return status, None, None
    if not isinstance(data, dict):
        return status, None, None
    return status, data.get("token"), data.get("generation")




# ===========================================================================
# New tests for plan 2026-08-23-cc-switch-mode (Multi-Provider Tier Routing)
# ===========================================================================


def _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file):
    """Build the shared spawn-teardown cleanup closure for the three spawn
    helpers (_setup_tier_routing_test, _start_admin_proxy, _start_mode_proxy).

    Consolidates the formerly inline teardown closures (plan
    2026-12-31-harness-cleanup-dedup) into one place. The mock-server loop
    uses the guarded form (`if ms["server"] is not None:`): a no-op where
    servers are always set, strictly safer at the caller_owns_ports path.
    The failure branch stays INSIDE the returned closure — the exception
    probe it reads is thread-global state evaluated at call time, so
    hoisting the branch into the factory body would change semantics.
    """
    def cleanup():
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        for ms in mock_servers.values():
            if ms["server"] is not None:
                ms["server"].shutdown()
                ms["server"].server_close()
        if _TEST_FAILED or sys.exc_info()[0] is not None:
            # The failure's evidence (trace, child stderr, artifacts) is
            # the only record of what the proxy actually did — keep it for
            # triage. sys.exc_info covers crash-shaped failures: an
            # uncaught exception unwinds through this finally BEFORE
            # run_cli records anything, so the flag alone would miss
            # exactly the hardest failures to diagnose.
            stderr_path = os.path.join(temp_dir, "proxy-stderr.log")
            try:
                with open(stderr_path, "w", encoding="utf-8") as f:
                    f.write(_read_child_stderr(proc) or "")
            except Exception:
                pass
            print("  NOTE: test failed — artifacts preserved at {} (trace: {}; stderr: {})".format(
                temp_dir, trace_file, stderr_path))
        else:
            shutil.rmtree(temp_dir, ignore_errors=True)
        # Shared removal for the per-run state file — see
        # _remove_test_state_file for why rmtree and the child's own cleanup
        # cannot be relied on here.
        _remove_test_state_file()

    return cleanup


# ---------------------------------------------------------------------------
# Helper: standard test setup with mock upstreams and config
# ---------------------------------------------------------------------------

def _setup_tier_routing_test(tiers_config, vendors, default_passphrase="test-passphrase",
                             caller_owns_ports=False):
    """Set up a standard tier routing test environment.

    Creates temp directory with config.json and keys-index.json, starts mock
    upstream servers for each vendor, and starts the proxy server.

    Args:
        tiers_config: Dict mapping tier -> {provider, model}
        vendors: Dict mapping vendor -> {url, key}
        default_passphrase: Passphrase for keys decryption
        caller_owns_ports: True when the caller pre-binds its own listener
            on each vendor URL's port (the SSE-rewrite family); that
            listener IS the upstream, so this helper's own bind is skipped
            on bind collision (EADDRINUSE / winerror 10048) instead of
            rebound. False (default): this helper's bind is the vendor's
            only upstream — bind preferred-first with an ephemeral
            fallback and repoint the vendor URL at the port actually owned.

    Returns:
        (temp_dir, proxy_port, proxy_proc, mock_servers, cleanup_fn)
    """
    temp_dir = tempfile.mkdtemp(prefix="proxy_tier_test_")
    proxy_port = find_free_port()

    # Start mock upstreams FIRST (same reason as _start_admin_proxy): when
    # caller_owns_ports is False, a mock that lost its preferred port to
    # EADDRINUSE rebinds ephemeral (_bind_mock_server) and the vendor URL
    # written into keys below carries the bound port.
    mock_servers = {}
    for vendor_name, vendor_info in vendors.items():
        # Parse port from URL
        from urllib.parse import urlparse
        parsed = urlparse(vendor_info["url"])
        port = parsed.port

        # Create mock handler that records requests
        # Use a factory function to properly capture requests_received per iteration
        requests_received = []

        MockHandler = _mock_upstream_handler(requests_received)
        if caller_owns_ports:
            # The pre-binding family: the caller's own listener on this
            # port IS the upstream; this helper's bind is the redundant
            # one, so on bind collision (EADDRINUSE / winerror 10048) skip
            # it and leave `server` None so teardown skips it. The no-reuse
            # class makes the collision fail loudly on every platform — a
            # reuse-flagged binder over a reuse-flagged holder binds
            # successfully on Windows, sharing the port with the caller's
            # listener and serving from the wrong handler.
            try:
                server = _NoReuseHTTPServer(("127.0.0.1", port), MockHandler)
            except OSError as e:
                if not _bind_collision(e):
                    raise
                server = None
        else:
            # The majority: this bind is the vendor's ONLY upstream. Bind
            # preferred-first with an ephemeral fallback and let the URL
            # carry the port actually owned.
            server = _bind_mock_server(MockHandler, port)
            actual_port = server.server_address[1]
            if actual_port != port:
                vendor_info["url"] = "{}://{}:{}".format(
                    parsed.scheme, parsed.hostname, actual_port)
        if server is not None:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            time.sleep(0.1)
        mock_servers[vendor_name] = {"server": server, "requests": requests_received}

    # Create config — every vendor in keys needs >=1 model for startup validation
    config_path = _create_test_config(
        temp_dir, tiers_config, models=_models_for_vendors(tiers_config, vendors)
    )

    # Create keys (plain or encrypted depending on passphrase)
    if default_passphrase is None:
        keys_path = _create_test_keys_plain(temp_dir, vendors)
    else:
        keys_path = _create_test_keys(temp_dir, vendors, default_passphrase)

    # Start proxy
    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    proxy_port, proc, probe_ok = _spawn_proxy_with_bind_retry(
        proxy_port, config_path=config_path, keys_path=keys_path,
        passphrase=default_passphrase, trace_file=trace_file
    )

    if not probe_ok:
        child_stderr = _read_child_stderr(proc)
        if child_stderr.strip():
            info("readiness probe failed; child stderr follows:")
            info(child_stderr.rstrip())
        for ms in mock_servers.values():
            if ms["server"] is not None:
                ms["server"].shutdown()
                ms["server"].server_close()
        proc.kill()
        # A failed spawn IS the failure: keep its evidence for triage —
        # the trace AND the child's stderr, which is buffered in memory
        # and lost once the proc is collected.
        stderr_path = os.path.join(temp_dir, "proxy-stderr.log")
        try:
            with open(stderr_path, "w", encoding="utf-8") as f:
                f.write(child_stderr or "")
        except Exception:
            pass
        print("  NOTE: setup failed — artifacts preserved at {} (trace: {}; stderr: {})".format(
            temp_dir, trace_file, stderr_path))
        return None, None, None, None, None

    cleanup = _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)

    return temp_dir, proxy_port, proc, mock_servers, cleanup


def _default_three_tier_tiers():
    """The default three-tier tiers mapping (provider "p"), a fresh dict per
    call — never a shared mutable constant, so callers cannot alias each
    other's fixture."""
    return {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }


def _setup_default_three_tier_test():
    """The standard one-provider three-tier fixture (provider "p", key "k").

    Returns the _setup_tier_routing_test result tuple
    (temp_dir, proxy_port, proc, mock_servers, cleanup). Callers keep the
    proc-is-None guard: fail-and-return is the test-local idiom.
    """
    upstream_port = find_free_port()
    tiers = _default_three_tier_tiers()
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}
    return _setup_tier_routing_test(tiers, vendors)


def _setup_sse_rewrite_case(handler_class):
    """The SSE-rewrite test spine, moved verbatim from the five tests in
    tests/test_model_rewrite.py (plan 2026-12-30-model-rewrite-sse-dedup),
    delegated to _bind_mock_server (plan 2026-12-31-test-bind-hazard-hardening).

    Binds the caller's mock-upstream handler class through _bind_mock_server
    with the explicit no-reuse server class (_NoReuseHTTPServer: a bind over
    an in-use port must fail loudly on every platform), starts its
    serve_forever thread, then runs the default three-tier setup with
    caller_owns_ports=True. Declared shapings relative to the moved lines:
    the bind takes the handler class as the `handler_class` parameter; the
    bind is delegated to _bind_mock_server with the explicit
    _NoReuseHTTPServer class and its ephemeral fallback; the vendors URL is
    built from `actual_port` (the bound server's `server_address[1]`)
    rather than `upstream_port`; the tiers come from
    `_default_three_tier_tiers()`; and the return tuple is reshaped.
    `temp_dir`, `mock_servers` and `upstream_port` are dropped from the
    return — no call site uses them.

    The delegated bind is preferred-first with an ephemeral fallback: the
    preferred port comes from find_free_port() and is unowned until the
    bind, so a competitor claiming it in the TOCTOU window makes the bind
    collide and the fallback land ephemeral. The vendors URL is built from
    the port the server actually owns (`mock_server.server_address[1]`) —
    what keeps forwarded request traffic, including its auth-key header,
    on the listener this test owns. Only collision-shaped refusals
    (EADDRINUSE / winerror 10048) are recovered; a non-collision OSError
    still propagates.

    Returns (mock_server, proxy_port, proc, cleanup).

    Failure shape: on setup failure _setup_tier_routing_test returns
    (None,)*5, so this helper returns (mock_server, None, None, None) —
    `cleanup` is None. Every caller MUST keep the
    `if proc is None: mock_server.shutdown(); fail(...); return` guard.
    """
    upstream_port = find_free_port()
    mock_server = _bind_mock_server(
        handler_class, upstream_port, server_cls=_NoReuseHTTPServer)
    actual_port = mock_server.server_address[1]
    mock_thread = threading.Thread(target=mock_server.serve_forever, daemon=True)
    mock_thread.start()
    time.sleep(0.2)
    tiers = _default_three_tier_tiers()
    vendors = {"p": {"url": f"http://127.0.0.1:{actual_port}", "key": "k"}}
    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(
        tiers, vendors, caller_owns_ports=True)
    return mock_server, proxy_port, proc, cleanup


def _send_sse_rewrite_stream_request(proxy_port):
    """The SSE-rewrite streaming request block, moved byte-verbatim from the
    four streaming tests in tests/test_model_rewrite.py (plan
    2026-12-30-model-rewrite-sse-dedup).

    Sends one streaming message to the proxy and returns the decoded response
    body (`resp_data`). The block's unguarded socket operations (no
    try/except; `conn.close()` skipped on error) are a deliberate
    verbatim-move preservation of today's behavior — the same reason
    `_send_proxy_request_stream` was rejected for reuse (different contract:
    timeout 30 vs 10, chunked-bytes return vs full-read str).
    """
    body = json.dumps({"model": "sonnet", "messages": [{"role": "user", "content": "hi"}], "stream": True})
    import http.client as _hc
    conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
    conn.request("POST", "/v1/messages", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    resp_data = resp.read().decode()
    conn.close()
    return resp_data


# ===========================================================================
# Test: Admin API Switch
# ===========================================================================

class _MockHTTPServer(http.server.ThreadingHTTPServer):
    """ThreadingHTTPServer with POSIX-only SO_REUSEADDR, mirroring the
    proxy's own _ProxyHTTPServer (src lifecycle.py, re-exported by
    server.py): http.server's default
    allow_reuse_address=1 lets a second listener bind a port a live
    listener already holds on Windows, which would defeat the EADDRINUSE
    fallback _bind_mock_server depends on."""
    allow_reuse_address = (sys.platform != "win32")


class _NoReuseHTTPServer(http.server.ThreadingHTTPServer):
    """ThreadingHTTPServer with SO_REUSEADDR off on every platform: a bind
    over any in-use port must fail loudly, never hijack — the
    caller_owns_ports probe bind must never take traffic from the caller's
    own listener (and on Windows a reuse-flagged binder over a reuse-flagged
    holder binds successfully, sharing one port between two listeners)."""
    allow_reuse_address = False


def _bind_collision(exc):
    """True when *exc* is a bind-collision OSError: errno EADDRINUSE, or
    Windows winerror 10048 (WSAEADDRINUSE).

    On Windows errno.EADDRINUSE == 10048 and a real refusal arrives with
    both errno and winerror 10048 (measured), so the errno arm already
    matches it; the winerror arm is defense-in-depth for any error whose
    errno is not populated.
    """
    return (exc.errno == errno.EADDRINUSE
            or getattr(exc, "winerror", None) == 10048)


def _bind_mock_server(handler_cls, preferred_port, server_cls=_MockHTTPServer):
    """Bind a server on preferred_port, falling back to an ephemeral port on
    a bind collision (EADDRINUSE / winerror 10048, matched by
    _bind_collision).

    find_free_port() hands out a port nobody owns between its probe's
    close and the caller's real bind (the TOCTOU behind the intermittent
    [Errno 98] setup crashes). Binding preferred-first with an ephemeral
    fallback keeps the requested port in the common case and removes the
    crash; callers that embed the port in a config/keys URL must use the
    port the server actually owns — server.server_address[1] — not the
    number they asked for.

    server_cls defaults to _MockHTTPServer; the caller_owns_ports spine
    passes _NoReuseHTTPServer so its bind over an in-use port fails loudly
    on every platform (the POSIX-flipped _MockHTTPServer would double-bind
    on BSD-lineage systems).
    """
    try:
        server = server_cls(("127.0.0.1", preferred_port), handler_cls)
    except OSError as e:
        # Measured on Windows: a bind collision arrives as errno 10048
        # (== errno.EADDRINUSE) with winerror 10048; _bind_collision
        # matches both arms. The real hazard is the SO_REUSEADDR
        # double-bind — a reuse-flagged binder over a reuse-flagged holder
        # binds successfully — so the loud-failure paths bind a no-reuse
        # class.
        if not _bind_collision(e):
            raise
        server = server_cls(("127.0.0.1", 0), handler_cls)
    return server


def _echo_model_responder(info):
    """Default canned response: 200 JSON echoing the request's model."""
    try:
        model = json.loads(info["body"]).get("model", "unknown")
    except Exception:
        model = "unknown"
    body = json.dumps({
        "id": "ok",
        "type": "message",
        "model": model,
        "content": [{"text": "response"}]
    }).encode()
    return 200, "application/json", body


def _mock_upstream_handler(req_list, responder=None, streamer=None):
    """The one mock-upstream handler class for every harness server.

    Exactly one of responder/streamer may be given; both None selects the
    canned echo (`_echo_model_responder`). Every request is appended to
    req_list with the unified info dict (path, body, api_key,
    authorization, anthropic_beta, headers) and served over HTTP/1.0 —
    the protocol all four predecessor builders used.
    """
    class MockHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_len) if content_len > 0 else b""
            info = {
                "path": self.path,
                "body": body,
                "api_key": self.headers.get("x-api-key", ""),
                "authorization": self.headers.get("authorization", ""),
                "anthropic_beta": self.headers.get("anthropic-beta", ""),
                "headers": _record_request_headers(self.headers),
            }
            req_list.append(info)
            if streamer is not None:
                streamer(self, info)
                return
            if responder is None:
                status, content_type, resp_body = _echo_model_responder(info)
            else:
                status, content_type, resp_body = responder(info)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)

        def log_message(self, format, *args):
            pass
    return MockHandler


def _start_mock_upstream(port, req_list):
    """Start a mock upstream server recording requests into req_list."""
    server = _bind_mock_server(_mock_upstream_handler(req_list), port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.1)
    return server




def _start_streaming_mock_upstream(port, req_list, handler_fn):
    """Start a mock upstream whose fixture owns the whole response.

    Unlike _start_mode_mock_upstream (which computes one body and writes it in
    a single shot), `handler_fn(handler, info)` drives the response itself: it
    sends the status/headers, flushes bytes incrementally, can block on events
    the test sets, and can hold the socket open. `info` carries
    path/body/api_key/authorization/anthropic_beta/headers; every request is
    appended to req_list. HTTP/1.0 with no Content-Length makes the response
    close-delimited, so returning from handler_fn ends the stream.
    """
    server = _bind_mock_server(_mock_upstream_handler(req_list, streamer=handler_fn), port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.1)
    return server


def _start_counting_flaky_upstream(preferred_port, fail_first):
    """Start a counted-failure mock upstream: fail_first 503s, then 200.

    The one factory for the four counted-failure stub handlers (plan
    2026-12-31-flaky-upstream-stub-dedup). Each request's declared body is
    read, a lock-guarded request counter is incremented, and the response is
    503 with {"error":"Service Unavailable"} while the running count is
    <= fail_first, else 200 with {"id":"ok","type":"message"}. So N = N
    503s followed by a 200, and 0 = never 503.

    Binds through _bind_mock_server with the explicit no-reuse server class
    (_NoReuseHTTPServer: a bind over an in-use port must fail loudly on every
    platform), starts the serve_forever thread, and keeps the 0.3 s readiness
    sleep inside. Teardown is the caller's: mock_server.shutdown() followed by
    mock_server.server_close(). A non-collision OSError from _bind_mock_server
    propagates by design (same as the _setup_sse_rewrite_case spine).

    Entry validation (ValueError at factory entry, never a lazy TypeError
    inside the handler thread): fail_first must be an int (bool excluded)
    >= 0; preferred_port must be an int in 0-65535 (a find_free_port()
    result).

    Returns (mock_server, request_count). request_count is the shared [0]
    list the handler increments under the factory's internal lock; callers
    read it and may reset request_count[0] between sequential requests (the
    handler increments before writing its response, and each client request
    completes before the next one starts, so the unsynchronized caller
    reads/resets are race-free).
    """
    if (isinstance(fail_first, bool) or not isinstance(fail_first, int)
            or fail_first < 0):
        raise ValueError(
            "fail_first must be an int >= 0 (bool excluded), got {!r}".format(
                fail_first))
    if (isinstance(preferred_port, bool)
            or not isinstance(preferred_port, int)
            or not 0 <= preferred_port <= 65535):
        raise ValueError(
            "preferred_port must be an int in 0-65535, got {!r}".format(
                preferred_port))
    request_count = [0]
    count_lock = threading.Lock()

    class CountingFlakyHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            if content_len > 0:
                self.rfile.read(content_len)
            with count_lock:
                request_count[0] += 1
                current = request_count[0]
            if current <= fail_first:
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"Service Unavailable"}')
            else:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"id":"ok","type":"message"}')

        def log_message(self, format, *args):
            pass

    mock_server = _bind_mock_server(
        CountingFlakyHandler, preferred_port, server_cls=_NoReuseHTTPServer)
    threading.Thread(target=mock_server.serve_forever, daemon=True).start()
    time.sleep(0.3)
    return mock_server, request_count


def _start_admin_proxy(tiers, vendors, models=None, extra_env=None,
                       responders=None, streamers=None):
    """Start proxy via _start_proxy_server_directly with plain keys.

    extra_env: additional env vars for the proxy subprocess (e.g. a reduced
    PROXY_SWAP_SILENCE_TIMEOUT, without which every swap test silently runs at
    the 30 s default).
    responders: optional vendor -> responder(info) -> (status, content_type,
    body) map, served by the canned mode upstream.
    streamers: optional vendor -> handler_fn(handler, info) map for a
    fixture-driven streaming upstream (_start_streaming_mock_upstream); it wins
    over `responders` for the same vendor. A vendor in neither keeps the
    default canned 200-JSON upstream.

    Returns (proxy_port, proc, mock_servers, temp_dir, cleanup).
    """
    temp_dir = tempfile.mkdtemp(prefix="proxy_admin_")
    proxy_port = find_free_port()
    if models is None:
        # Every vendor in keys needs >=1 model for startup validation
        models = _models_for_vendors(tiers, vendors)

    # Bind the mock upstreams BEFORE the config/keys files are written: a
    # mock that lost its preferred port to EADDRINUSE rebinds ephemeral
    # (_bind_mock_server), and the vendor URL written into keys.json must
    # carry the port the mock actually owns, not the number it asked for.
    mock_servers = {}
    for vendor_name, vendor_info in vendors.items():
        from urllib.parse import urlparse
        parsed = urlparse(vendor_info["url"])
        port = parsed.port
        req_list = []
        if streamers and vendor_name in streamers:
            server = _start_streaming_mock_upstream(
                port, req_list, streamers[vendor_name])
        elif responders and vendor_name in responders:
            server = _start_mode_mock_upstream(
                port, req_list, responders[vendor_name])
        else:
            server = _start_mock_upstream(port, req_list)
        actual_port = server.server_address[1]
        if actual_port != port:
            vendor_info["url"] = "{}://{}:{}".format(
                parsed.scheme, parsed.hostname, actual_port)
        mock_servers[vendor_name] = {"server": server, "requests": req_list}

    config_path = _create_test_config(temp_dir, tiers, models=models)
    keys_path = _create_test_keys_plain(temp_dir, vendors)

    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    proxy_port, proc, probe_ok = _spawn_proxy_with_bind_retry(
        proxy_port, config_path=config_path, keys_path=keys_path,
        passphrase=None, trace_file=trace_file, extra_env=extra_env
    )

    if not probe_ok:
        child_stderr = _read_child_stderr(proc)
        if child_stderr.strip():
            info("readiness probe failed; child stderr follows:")
            info(child_stderr.rstrip())
        for ms in mock_servers.values():
            ms["server"].shutdown()
            ms["server"].server_close()
        proc.kill()
        # A failed spawn IS the failure: keep its evidence for triage —
        # the trace AND the child's stderr, which is buffered in memory
        # and lost once the proc is collected.
        stderr_path = os.path.join(temp_dir, "proxy-stderr.log")
        try:
            with open(stderr_path, "w", encoding="utf-8") as f:
                f.write(child_stderr or "")
        except Exception:
            pass
        print("  NOTE: setup failed — artifacts preserved at {} (trace: {}; stderr: {})".format(
            temp_dir, trace_file, stderr_path))
        return None, None, None, None, None

    cleanup = _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)

    return proxy_port, proc, mock_servers, temp_dir, cleanup




# ===========================================================================
# Part B (Steps 9-15): disable_retry_claude_count_token
# ===========================================================================

def _create_test_config_with_flag(temp_dir, tiers, flag_value=None,
                                  extra_request_headers=None,
                                  reasoning_field_switch=None,
                                  reasoning_roundtrip=None):
    """Create a config.json / models.json pair with an optional
    disable_retry_claude_count_token, extra_request_headers map, and/or
    reasoning_field_switch policy.

    flag_value: True/False to set, or None to omit the key entirely.
    extra_request_headers: provider-keyed map to set, or None to omit.
    reasoning_field_switch: {"saturation_max", "saturation_on_switch"} to set,
    or None to omit (the loader defaults then apply).
    reasoning_roundtrip: {"provider/model": "always"} map to set, or None to
    omit.
    The flag, the header map, the switch policy, and the roundtrip policy all
    land in the sibling models.json — only the catalog and its riders live
    there now; config.json carries tiers and nothing else.
    """
    config = {"tiers": tiers}
    path = os.path.join(temp_dir, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f)
    models_doc = {"models": _derive_models_from_tiers(tiers)}
    if flag_value is not None:
        models_doc["disable_retry_claude_count_token"] = flag_value
    if extra_request_headers is not None:
        models_doc["extra_request_headers"] = extra_request_headers
    if reasoning_field_switch is not None:
        models_doc["reasoning_field_switch"] = reasoning_field_switch
    if reasoning_roundtrip is not None:
        models_doc["reasoning_roundtrip"] = reasoning_roundtrip
    models_path = os.path.join(temp_dir, "models.json")
    with open(models_path, "w", encoding="utf-8") as f:
        json.dump(models_doc, f)
    return path


# ===========================================================================
# Mode dispatch tests (plan 2026-08-27-support-three-endpoint-modes)
# ===========================================================================

def _require_server_func(name):
    """Import claude_retry_proxy.server and return the named function.

    Returns None (with a recorded failure) if the module or function does not
    exist yet so the rest of the suite still runs cleanly.
    """
    try:
        import claude_retry_proxy.server as srv
    except Exception as e:
        fail("cannot import claude_retry_proxy.server: {}".format(e))
        return None
    fn = getattr(srv, name, None)
    if fn is None:
        fail("server.py does not define {} (not implemented yet)".format(name))
        return None
    return fn




def _mode_tiers(provider="p", model="claude-sonnet-5"):
    """Three-tier config mapping for mode-dispatch tests."""
    return {
        "haiku": {"provider": provider, "model": "claude-haiku-4-5"},
        "sonnet": {"provider": provider, "model": model},
        "opus": {"provider": provider, "model": "claude-opus-5"},
    }




def _start_mode_mock_upstream(port, req_list, responder):
    """Start a mock upstream for mode-dispatch tests.

    responder(info) -> (status, content_type, body_bytes). info is a dict with
    keys path, body, api_key, authorization. Every request (all retries
    included) is appended to req_list.
    """
    server = _bind_mock_server(_mock_upstream_handler(req_list, responder=responder), port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.1)
    return server




def _mode_default_responder(info):
    """Default responder: 200 JSON echoing the request's model (anthropic shape)."""
    try:
        model = json.loads(info["body"]).get("model", "unknown")
    except Exception:
        model = "unknown"
    body = json.dumps({
        "id": "msg_ok",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": "hello"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }).encode()
    return 200, "application/json", body




def _start_mode_proxy(tiers, vendors, responders=None, extra_env=None,
                      extra_headers=None, streamers=None,
                      reasoning_field_switch=None, reasoning_roundtrip=None):
    """Start proxy + mode-aware mock upstreams (plain keys).

    vendors maps vendor -> {url, key, mode?}. responders maps vendor ->
    responder(info). extra_env passes additional env vars to the proxy
    subprocess (e.g. reduced PROXY_MAX_DELAY for fast retry tests).
    extra_headers: optional provider-keyed extra_request_headers map written
    into the config. streamers: optional vendor -> handler_fn(handler, info)
    map for a fixture-driven streaming upstream; it wins over `responders` for
    the same vendor. reasoning_field_switch: optional
    {"saturation_max", "saturation_on_switch"} policy object written into the
    fixture's models.json before the proxy starts (the document is read at
    startup, so a post-spawn edit would not reach the running process).
    reasoning_roundtrip: optional {"provider/model": "always"} map written into
    the fixture's models.json the same way.
    Returns
    (temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup).
    """
    temp_dir = tempfile.mkdtemp(prefix="proxy_mode_")
    proxy_port = find_free_port()

    # Bind the mock upstreams BEFORE the config/keys files are written
    # (same reason as _start_admin_proxy): the vendor URL in keys.json
    # must carry the port the mock actually owns.
    responders = responders or {}
    mock_servers = {}
    for vendor_name, vendor_info in vendors.items():
        from urllib.parse import urlparse
        parsed = urlparse(vendor_info["url"])
        port = parsed.port
        req_list = []
        if streamers and vendor_name in streamers:
            server = _start_streaming_mock_upstream(
                port, req_list, streamers[vendor_name])
        else:
            responder = responders.get(vendor_name, _mode_default_responder)
            server = _start_mode_mock_upstream(port, req_list, responder)
        actual_port = server.server_address[1]
        if actual_port != port:
            vendor_info["url"] = "{}://{}:{}".format(
                parsed.scheme, parsed.hostname, actual_port)
        mock_servers[vendor_name] = {"server": server, "requests": req_list}

    config_path = _create_test_config(
        temp_dir, tiers, models=_models_for_vendors(tiers, vendors),
        extra_request_headers=extra_headers,
        reasoning_field_switch=reasoning_field_switch,
        reasoning_roundtrip=reasoning_roundtrip)
    keys_path = _create_test_keys_plain(temp_dir, vendors)

    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    proxy_port, proc, probe_ok = _spawn_proxy_with_bind_retry(
        proxy_port, config_path=config_path, keys_path=keys_path,
        passphrase=None, trace_file=trace_file, extra_env=extra_env
    )

    if not probe_ok:
        child_stderr = _read_child_stderr(proc)
        if child_stderr.strip():
            info("readiness probe failed; child stderr follows:")
            info(child_stderr.rstrip())
        for ms in mock_servers.values():
            ms["server"].shutdown()
            ms["server"].server_close()
        proc.kill()
        # A failed spawn IS the failure: keep its evidence for triage —
        # the trace AND the child's stderr, which is buffered in memory
        # and lost once the proc is collected.
        stderr_path = os.path.join(temp_dir, "proxy-stderr.log")
        try:
            with open(stderr_path, "w", encoding="utf-8") as f:
                f.write(child_stderr or "")
        except Exception:
            pass
        print("  NOTE: setup failed — artifacts preserved at {} (trace: {}; stderr: {})".format(
            temp_dir, trace_file, stderr_path))
        return None, None, None, None, None, None

    cleanup = _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)

    return temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup




def _send_proxy_request_stream(port, body, path="/v1/messages"):
    """POST to the proxy and read the full response until close (SSE).

    Returns (status, content_type, raw_body_bytes).
    """
    import http.client as _hc
    conn = _hc.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("POST", path, body=json.dumps(body),
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    status = resp.status
    content_type = resp.getheader("Content-Type", "")
    chunks = []
    while True:
        chunk = resp.read(4096)
        if not chunk:
            break
        chunks.append(chunk)
    conn.close()
    return status, content_type, b"".join(chunks)




def _parse_sse_frames(raw):
    """Split an SSE byte stream into [(event_type_or_None, data_or_raw)] frames."""
    frames = []
    text = raw.decode("utf-8", errors="replace")
    for block in text.split("\n\n"):
        block = block.strip("\n").strip("\r")
        if not block:
            continue
        event_type = None
        data_val = None
        for line in block.split("\n"):
            line = line.strip("\r")
            if line.startswith("event:"):
                event_type = line[6:].strip()
            elif line.startswith("data:"):
                payload = line[5:].strip()
                try:
                    data_val = json.loads(payload)
                except Exception:
                    data_val = payload
        frames.append((event_type, data_val))
    return frames




def _sse_frame_type(frame):
    """Effective SSE frame type: event: line if present, else data JSON type field."""
    name, data = frame
    if name:
        return name
    if isinstance(data, dict):
        return data.get("type")
    return None




def _sse_frames_with_type(frames, wanted):
    """Return data dicts of frames whose effective type equals wanted."""
    out = []
    for name, data in frames:
        if _sse_frame_type((name, data)) == wanted and isinstance(data, dict):
            out.append(data)
    return out




def _sse_types(frames):
    return [_sse_frame_type(f) for f in frames]




def _admin_get(proxy_port, path, source_ip=None):
    """GET an admin endpoint; returns (status, body_bytes, status_text)."""
    import http.client as _hc
    kwargs = {"timeout": 10}
    if source_ip is not None:
        kwargs["source_address"] = (source_ip, 0)
    conn = _hc.HTTPConnection("127.0.0.1", proxy_port, **kwargs)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        status = resp.status
        stat = resp.reason
        conn.close()
        return status, body, stat
    except Exception as e:
        conn.close()
        return 0, str(e).encode(), "connect-error"




def _trace_events_for_request(request_id):
    """Read the session trace file, return events matching request_id (or [] if unavailable)."""
    trace_file = os.environ.get("PROXY_TRACE_FILE")
    if not trace_file or not os.path.exists(trace_file):
        return []
    out = []
    with open(trace_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("request_id") == request_id:
                out.append(ev)
    return out




def _trace_file_in(temp_dir):
    """Return the trace file an _start_admin_proxy temp_dir carries, or None.

    _start_admin_proxy returns the temp_dir but not its trace path (its 5-tuple
    return is depended on by many tests); the trace is the only .jsonl the
    helper's mkstemp creates there.
    """
    try:
        names = os.listdir(temp_dir)
    except OSError:
        return None
    for name in sorted(names):
        if name.endswith(".jsonl"):
            return os.path.join(temp_dir, name)
    return None




def _trace_events_named(trace_file, event_name):
    """Return every trace event in `trace_file` whose "event" is `event_name`."""
    out = []
    if not trace_file or not os.path.exists(trace_file):
        return out
    with open(trace_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") == event_name:
                out.append(ev)
    return out




def _wait_for_trace_events(trace_file, event_name, timeout_s=3.0):
    """Poll trace_file until at least one `event_name` event appears.

    A client that returns at message_stop can outrun the proxy's trace write:
    the terminal frames are flushed to the wire before chat_sse_drain (or the
    detector events) reach the sink, so a single immediate read races the
    proxy process. Returns the events found, or [] if none landed within
    `timeout_s` seconds.
    """
    deadline = time.time() + timeout_s
    while True:
        out = _trace_events_named(trace_file, event_name)
        if out or time.time() >= deadline:
            return out
        time.sleep(0.05)




def _message_delta_usage(frames):
    """Return the usage dict on the first message_delta frame, or None."""
    deltas = _sse_frames_with_type(frames, "message_delta")
    if not deltas:
        return None
    return deltas[0].get("usage")




def _wait_admin_swapping(proxy_port, timeout_s=8.0):
    """Poll GET /admin/api/swap-status until swapping is True.

    Returns the status payload, or None if the swap never became visible.
    """
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, body, _ = _admin_get(proxy_port, "/admin/api/swap-status")
        try:
            data = json.loads(body)
        except Exception:
            data = None
        if status == 200 and isinstance(data, dict) and data.get("swapping") is True:
            return data
        time.sleep(0.05)
    return None




def _wait_upstream_request(mock_servers, vendor, timeout_s=5.0):
    """Wait until `vendor`'s mock upstream has recorded at least one request."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if mock_servers[vendor]["requests"]:
            return True
        time.sleep(0.02)
    return False




# --- Step 8: chat-mode SSE transformation ---

def _sse_stream_chunks(chunks):
    return "".join("data: {}\n\n".format(json.dumps(c)) for c in chunks).encode()




def _cc(delta, finish=None):
    """One minimal OpenAI chat-completion chunk."""
    return {"id": "c1", "object": "chat.completion.chunk", "created": 1,
            "model": "gpt-4o",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}




def _sse_stop_reason(frames):
    """Return the stop_reason from the first message_delta frame, or None."""
    deltas = _sse_frames_with_type(frames, "message_delta")
    if not deltas:
        return None
    return (deltas[0].get("delta") or {}).get("stop_reason")




def _sse_content_block_starts(frames):
    """Return [(index, type)] for every content_block_start, in stream order."""
    out = []
    for name, data in frames:
        if _sse_frame_type((name, data)) == "content_block_start" and isinstance(data, dict):
            out.append((data.get("index"), (data.get("content_block") or {}).get("type")))
    return out




def _sse_tool_use_blocks(frames):
    """Reconstruct Anthropic tool_use blocks from parsed SSE frames.

    Joins input_json_delta partial_json fragments per content_block_start
    (tool_use) and JSON-decodes the concatenation. Returns dicts
    {index, id, name, input, closed} in content_block_start order.
    """
    blocks = []
    for name, data in frames:
        ftype = _sse_frame_type((name, data))
        if not isinstance(data, dict):
            continue
        if ftype == "content_block_start":
            cb = data.get("content_block") or {}
            if cb.get("type") == "tool_use":
                blocks.append({"index": data.get("index"), "id": cb.get("id"),
                               "name": cb.get("name"), "fragments": [],
                               "closed": False})
        elif ftype == "content_block_delta":
            dd = data.get("delta") or {}
            if dd.get("type") == "input_json_delta":
                frag = dd.get("partial_json")
                idx = data.get("index")
                for b in blocks:
                    if b["index"] == idx and not b["closed"] and isinstance(frag, str):
                        b["fragments"].append(frag)
        elif ftype == "content_block_stop":
            for b in blocks:
                if b["index"] == data.get("index"):
                    b["closed"] = True
    out = []
    for b in blocks:
        joined = "".join(b["fragments"])
        try:
            parsed = json.loads(joined) if joined else {}
        except Exception:
            parsed = joined
        out.append({"index": b["index"], "id": b["id"], "name": b["name"],
                    "input": parsed, "closed": b["closed"]})
    return out




def _start_chat_sse_proxy(chunks, add_done=True):
    """Start a chat-mode proxy whose mock upstream streams the given OpenAI chunks.

    Returns (proxy_port, trace_file, cleanup) or (None, None, None) on failure.
    """
    upstream_port = find_free_port()
    tiers = _mode_tiers()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K", "mode": "chat"}}
    sse_body = _sse_stream_chunks(chunks)
    if add_done:
        sse_body += b"data: [DONE]\n\n"
    responders = {"p": lambda info: (200, "text/event-stream", sse_body)}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        tiers, vendors, responders=responders)
    if proc is None:
        fail("Failed to set up test")
        return None, None, None
    return proxy_port, trace_file, cleanup




def _chat_sse_fetch_frames(proxy_port, body=None):
    """POST a chat-mode streaming request and return parsed frames (None on non-200)."""
    if body is None:
        body = {"model": "sonnet", "messages": [{"role": "user", "content": "hi"}], "stream": True}
    status, content_type, raw = _send_proxy_request_stream(proxy_port, body=body)
    if status != 200:
        fail("expected 200, got {}".format(status))
        return None
    return _parse_sse_frames(raw)




def _degraded_trace_events(trace_file):
    """Return every chat_sse_tool_degradation trace event in the trace file."""
    out = []
    if not trace_file or not os.path.exists(trace_file):
        return out
    with open(trace_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") == "chat_sse_tool_degradation":
                out.append(ev)
    return out




def _assert_degradation_metadata_only(ev):
    """Assert a chat_sse_tool_degradation event carries only fixed metadata fields."""
    fixed = {"timestamp", "event", "request_id", "malformed_tool_count",
             "overflow_tool_count", "dropped_fragment_count",
             "unparseable_arg_count", "scalar_after_tools_dropped",
             "frame_dropped"}
    keys = set(ev)
    if keys != fixed:
        fail("degradation event key set must be the fixed metadata fields, got {!r}".format(keys))
        return False
    return True


# Same isolation for the compatibility learned-state file (plan
# 2026-09-01-learn-context-management-compatibility). server.py reads
# PROXY_FEATURE_COMPAT_FILE, so spawned proxies and in-process imports use an
# isolated state path and can never touch the live user file
# ~/.claude/proxy/feature-compatibility.json.
os.environ["PROXY_FEATURE_COMPAT_FILE"] = os.path.join(
    tempfile.gettempdir(), "claude-retry-proxy-test-compat-state.json")


def run_cli(all_tests, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--test", "-t", type=str, nargs="*",
                        choices=[t[0] for t in all_tests],
                        help="Specific tests to run (default: all)")
    parser.add_argument("--list", action="store_true",
                        help="List available tests")
    args = parser.parse_args()

    if args.list:
        for name, func in all_tests:
            print(f"  {name}")
        return

    selected = args.test if args.test else [t[0] for t in all_tests]
    test_map = dict(all_tests)

    # Verify prerequisites
    import importlib.util
    if importlib.util.find_spec("claude_retry_proxy") is None:
        print("ERROR: claude-retry-proxy not installed; run: pip install -e .")
        sys.exit(2)
    if not os.path.exists(SETTINGS_FILE):
        print(f"ERROR: settings.json not found at {SETTINGS_FILE}")
        sys.exit(2)

    print(f"Running {len(selected)} of {len(all_tests)} tests...")
    print(f"Settings: {SETTINGS_FILE}")

    passed = 0
    failed = 0

    for name in selected:
        func = test_map[name]
        # Clear per-test errors
        global errors
        errors = []
        global _TEST_FAILED
        _TEST_FAILED = False
        try:
            func()
        except Exception as e:
            fail(f"Test crashed: {e}")
            import traceback
            traceback.print_exc()

        # Chokepoint for the per-run state file (plan
        # 2026-10-03-stale-test-state-file-pid-reuse): direct spawns bypass the
        # wrapper cleanup() closures (TerminateProcess runs no Python cleanup),
        # and ~/.claude/proxy is out of rmtree(temp_dir)'s reach, so a
        # direct-spawned server's state file survives the test body. Removing
        # it here — after
        # func() returns, before the tally — is the one point every module's
        # test passes through, and runs strictly after the server is dead, so
        # there is no race with the child's own write.
        _remove_test_state_file()

        if errors:
            failed += 1
            print(f"  >> {name}: FAILED ({len(errors)} error(s))")
        else:
            passed += 1
            print(f"  >> {name}: PASSED")

    print(f"\n{'=' * 60}")
    print(f"Results: {passed} passed, {failed} failed, {len(selected)} total")
    if warnings_list:
        print(f"Warnings: {len(warnings_list)}")
        for w in warnings_list:
            print(f"  - {w}")

    # Write test output to a temp file for the session report
    test_output = []
    test_output.append(f"Tests run: {len(selected)}")
    test_output.append(f"Passed: {passed}")
    test_output.append(f"Failed: {failed}")
    if warnings_list:
        test_output.append(f"Warnings: {len(warnings_list)}")

    global TEST_OUTPUT_TEXT
    TEST_OUTPUT_TEXT = "\n".join(test_output)

    sys.exit(0 if failed == 0 else 1)


TEST_OUTPUT_TEXT = ""