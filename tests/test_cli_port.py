"""Port-ownership and readiness tests: occupied-port refusals at the CLI
and the directly spawned server, the platform allow_reuse_address pin,
per-attempt stderr diagnostics, and the readiness wait's two-window
liveness contract."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from _harness import PROXY_STATE_FILE, _backup_proxy_state, _cli_start_with_plain_keys, _create_test_config, _create_test_keys_plain, _remove_test_state_file, _restore_proxy_state, _start_proxy_server_directly, cleanup_lock_files, fail, find_free_port, info, pass_, run_cli
from _cli_support import _drain_after_exit, _sink_tiers_and_vendors


# --- Port ownership and per-attempt stderr diagnostics (plan ---------------
# 2026-10-18-start-truthfulness) --------------------------------------------
#
# Two coupled attribution defects in what `start` reports. On Windows the
# pre-bind guard set SO_REUSEADDR, which there permits binding a port that
# already has a live listener: the child printed READY, the CLI's TCP probe
# connected to the pre-existing socket, and start reported success while a
# different process served the port. Separately, proxy-stderr.log is
# append-only across runs, so a failed start's diagnostic reached back into
# earlier sessions' output.

def _occupied_reuse_port():
    """Bind and listen on a free port with SO_REUSEADDR set before binding.

    The proxy's own listener sets the flag, and on Windows a reuse-bound
    listener is the one occupier class a reuse-bound probe accepts — so a
    plain-bound occupier is already refused on the pre-fix tree and would pin
    nothing. Returns (sock, port); the caller closes the socket.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    return sock, sock.getsockname()[1]


def _kill_pid(pid):
    """Best-effort termination of a leaked child by PID. Never raises."""
    if not pid:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True, timeout=10)
        else:
            os.kill(pid, signal.SIGTERM)
            time.sleep(0.3)
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass


def _terminate_state_file_child():
    """Terminate the PID the state file names, if any.

    A false-success start — the pre-fix behavior on Windows — exits 0 and
    leaves a live child plus a state file naming it. Killing that child keeps a
    red run from leaking a proxy into the rest of the suite. The state file
    itself is left in place: the callers assert on its absence, and the harness
    loop clears it. Never raises.
    """
    try:
        with open(PROXY_STATE_FILE) as f:
            _kill_pid(json.load(f).get("pid"))
    except (OSError, ValueError):
        pass


def _accepts_connection(port, timeout=3.0):
    """True once something accepts a TCP connection on 127.0.0.1:port.

    Polls rather than probing once: a just-killed child's socket teardown is
    not instantaneous on Windows, so a single immediate connect would race it.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            s = socket.create_connection(("127.0.0.1", port), 1.0)
            s.close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def test_start_refuses_occupied_port():
    """`start` against a port held by a reuse-bound listener must fail.

    Regression guard for plan 2026-10-18-start-truthfulness Step 1. A
    reuse-bound occupier is the only class the pre-fix guard accepted on
    Windows, so it is the only occupier that pins the defect. After the fix the
    probe and the listener both use a plain bind on Windows, the child refuses
    the port before READY, and the existing "Proxy exited during startup" path
    reports it — no CLI-side pre-flight check is involved.

    On POSIX this passes before and after the change, where the semantics were
    already correct. It is load-bearing on Windows, where it is red on HEAD.
    """
    print("\n--- Test: Start Refuses Occupied Port ---")

    state_backup = _backup_proxy_state()
    cleanup_lock_files()
    listener = None
    temp_dir = tempfile.mkdtemp(prefix="proxy_start_occupied_")
    try:
        _remove_test_state_file()

        listener, port = _occupied_reuse_port()
        tiers, vendors = _sink_tiers_and_vendors(find_free_port())
        config_path = _create_test_config(temp_dir, tiers)
        keys_path = _create_test_keys_plain(temp_dir, vendors)
        trace_file = os.path.join(temp_dir, "trace.jsonl")

        _proc, stdout, stderr, rc = _cli_start_with_plain_keys(
            port, config_path, keys_path, trace_file)
        combined = (stdout or "") + (stderr or "")

        # A false success leaves a live child bound to the port. Kill it before
        # the occupancy check below so that check sees only the occupier; the
        # state file is deliberately left in place for the absence check.
        _terminate_state_file_child()

        if rc == 1:
            pass_("start refused the occupied port (exit 1)")
        else:
            fail("start did not fail against an occupied port (exit {}): "
                 "{!r}".format(rc, combined[-400:]))

        if "Port {} is already in use".format(port) in combined:
            pass_("the caller was told the port is already in use")
        else:
            fail("no port diagnostic in the start output: {!r}".format(
                combined[-400:]))

        if not os.path.exists(PROXY_STATE_FILE):
            pass_("no state file survived the failed start")
        else:
            fail("a start that should have failed left a state file at "
                 "{!r}".format(PROXY_STATE_FILE))

        if _accepts_connection(port):
            pass_("the occupying listener is untouched")
        else:
            fail("the occupying listener stopped accepting connections")
    finally:
        _terminate_state_file_child()
        _remove_test_state_file()
        if listener is not None:
            try:
                listener.close()
            except OSError:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)
        cleanup_lock_files()
        _restore_proxy_state(state_backup)


def test_server_refuses_occupied_port_directly():
    """The server's own port guard refuses a reuse-bound occupier.

    Isolates the server-side half of Step 1 from the CLI. A directly spawned
    server must abort against an occupied port, must exit non-zero, and must
    name the port as already in use — the message the CLI's failure path then
    surfaces. On Windows the pre-fix guard's SO_REUSEADDR permitted the bind,
    so the server started happily and reported readiness.

    Readiness is asserted from the `proxy_ready` trace event, NOT from the
    spawn helper's `probe_ok`: that flag's readiness wait falls back to a TCP
    connect, which succeeds against the OCCUPIER's socket, so it reads True
    whether the child bound the port itself or refused it. Asserting on it
    would fail on the fixed tree (measured) — the same socket-attribution
    weakness this plan fixes at the CLI. `proxy_ready` is emitted after
    handler registration and only once the server has bound its own socket, so
    its absence is the discriminating signal.
    """
    print("\n--- Test: Server Refuses Occupied Port Directly ---")

    listener = None
    temp_dir = tempfile.mkdtemp(prefix="proxy_server_occupied_")
    try:
        listener, port = _occupied_reuse_port()
        tiers, vendors = _sink_tiers_and_vendors(find_free_port())
        config_path = _create_test_config(temp_dir, tiers)
        keys_path = _create_test_keys_plain(temp_dir, vendors)
        trace_file = os.path.join(temp_dir, "trace.jsonl")

        proc, probe_ok = _start_proxy_server_directly(
            port, config_path=config_path, keys_path=keys_path,
            passphrase=None, trace_file=trace_file)
        try:
            _stdout, stderr = _drain_after_exit(proc)
            info("spawn helper probe_ok={} (unreliable here — the occupier "
                 "answers its TCP fallback)".format(probe_ok))

            trace_text = ""
            if os.path.exists(trace_file):
                with open(trace_file, encoding="utf-8", errors="replace") as f:
                    trace_text = f.read()

            if "proxy_ready" not in trace_text:
                pass_("the server never reached readiness (no proxy_ready event)")
            else:
                fail("the server reached readiness against an occupied port")

            if proc.returncode not in (0, None):
                pass_("the server exited non-zero ({})".format(proc.returncode))
            else:
                fail("expected a non-zero exit, got {}".format(proc.returncode))

            if "Port {} is already in use".format(port) in (stderr or ""):
                pass_("the server's stderr names the port as already in use")
            else:
                fail("expected a port diagnostic on stderr, got: {!r}".format(
                    (stderr or "")[-400:]))
        finally:
            if proc.poll() is None:
                proc.kill()
    finally:
        if listener is not None:
            try:
                listener.close()
            except OSError:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_proxy_http_server_class_pins_platform_reuse():
    """The listening class refuses a live listener when the probe is bypassed.

    Pins the listener half of plan 2026-10-18-start-truthfulness Step 1. The
    CLI-level occupancy tests cannot reach it: the pre-bind probe refuses an
    occupied port before the listening class is ever constructed, so reverting
    `allow_reuse_address` to the pre-fix unconditional `True` leaves the rest
    of the suite green (measured). The flag is nevertheless load-bearing — with
    `True` the class binds a live SO_REUSEADDR-bound occupier on Windows, which
    is the false success this plan exists to remove.

    Both assertions are needed for a non-vacuous pin on every platform:
      * the attribute itself, universally — on POSIX the constructor refuses a
        second LISTEN either way, so only the attribute discriminates there;
      * the constructor's refusal, which is the behavioral half on Windows.
    """
    print("\n--- Test: Proxy HTTP Server Class Pins Platform Reuse ---")

    import claude_retry_proxy.server as srv

    # The universal pin: the platform-conditional flag itself. A revert to the
    # pre-fix unconditional True fails here on every platform.
    expected = sys.platform != "win32"
    if srv._ProxyHTTPServer.allow_reuse_address == expected:
        pass_("allow_reuse_address is platform-conditional ({})".format(expected))
    else:
        fail("_ProxyHTTPServer.allow_reuse_address is {!r}, expected {!r} "
             "(sys.platform={!r})".format(
                 srv._ProxyHTTPServer.allow_reuse_address, expected,
                 sys.platform))

    # The behavioral half. A reuse-bound occupier is the one class a reverted
    # unconditional True would bind, so it is the occupier that pins the flag.
    listener = None
    server = None
    try:
        listener, port = _occupied_reuse_port()
        try:
            server = srv._ProxyHTTPServer(("127.0.0.1", port), srv.ProxyHandler)
        except OSError as exc:
            pass_("the class refuses a live reuse-bound listener (OSError: "
                  "{})".format(exc))
        else:
            fail("_ProxyHTTPServer bound 127.0.0.1:{} although a live "
                 "listener holds it — allow_reuse_address must be False on "
                 "Windows".format(port))
    finally:
        if server is not None:
            try:
                server.server_close()
            except OSError:
                pass
        if listener is not None:
            try:
                listener.close()
            except OSError:
                pass


def test_start_failure_reports_only_this_attempts_stderr():
    """A failed start reports this attempt's stderr window, not an earlier run's.

    proxy-stderr.log is append-only across runs, and two failing starts in
    sequence each write a line naming their own blocked trace path. The second
    attempt's reported diagnostic must carry its own line and must not reach
    back into the first attempt's window — the pre-fix diagnostics read the
    last 2048 bytes of the whole file (and, on the stdin-failure path, its
    first 2048).

    This appends a few lines to the live ~/.claude/proxy/proxy-stderr.log. The
    path is not overridable and the log is append-only by design, so the test
    never truncates or removes it.
    """
    print("\n--- Test: Start Failure Reports Only This Attempt's stderr ---")

    state_backup = _backup_proxy_state()
    cleanup_lock_files()
    temp_dir = tempfile.mkdtemp(prefix="proxy_start_stderr_window_")
    try:
        _remove_test_state_file()
        tiers, vendors = _sink_tiers_and_vendors(find_free_port())
        config_path = _create_test_config(temp_dir, tiers)
        keys_path = _create_test_keys_plain(temp_dir, vendors)

        # Two distinct blocked trace paths, each a directory named as the
        # trace file — the technique the unwritable-trace-path test already
        # uses. Each child exits before READY with a line naming its own path.
        blocked_a = os.path.join(temp_dir, "trace-attempt-a-is-a-directory")
        blocked_b = os.path.join(temp_dir, "trace-attempt-b-is-a-directory")
        os.mkdir(blocked_a)
        os.mkdir(blocked_b)

        _proc_a, out_a, err_a, rc_a = _cli_start_with_plain_keys(
            find_free_port(), config_path, keys_path, blocked_a)
        _proc_b, out_b, err_b, rc_b = _cli_start_with_plain_keys(
            find_free_port(), config_path, keys_path, blocked_b)
        combined_b = (out_b or "") + (err_b or "")

        line_a = "[proxy] ERROR: trace file {}".format(blocked_a)
        line_b = "[proxy] ERROR: trace file {}".format(blocked_b)

        if rc_a not in (0, None):
            pass_("the first start failed as designed (exit {})".format(rc_a))
        else:
            fail("the first start unexpectedly succeeded (exit {})".format(rc_a))
        if rc_b not in (0, None):
            pass_("the second start failed as designed (exit {})".format(rc_b))
        else:
            fail("the second start unexpectedly succeeded (exit {})".format(rc_b))

        if line_b in combined_b:
            pass_("the second attempt's diagnostic names its own trace path")
        else:
            fail("the second attempt's own child line is missing: {!r}".format(
                combined_b[-400:]))

        if line_a not in combined_b:
            pass_("the second attempt's diagnostic excludes the first attempt's line")
        else:
            fail("the first attempt's child line leaked into the second "
                 "attempt's report — the diagnostic window is not bounded by "
                 "this attempt's start offset: {!r}".format(combined_b[-800:]))
    finally:
        _terminate_state_file_child()
        _remove_test_state_file()
        shutil.rmtree(temp_dir, ignore_errors=True)
        cleanup_lock_files()
        _restore_proxy_state(state_backup)


# ===========================================================================
# Readiness wait contract: one liveness-gated extension
#
# Plan 2026-11-03-gate-scope-echo-retirement, Step 5. `_harness._wait_for_readiness`
# is the readiness wait extracted from _start_proxy_server_directly so its
# contract can be driven by a fake proc and a stubbed connect: no child is
# spawned, and each case is bounded by its own two-window budget — the longest
# is case A at 0.8 s (window_s=0.4; its marker fires at 1.2 x window); the
# other two use window_s=0.3, so 0.6 s.
# ===========================================================================

class _FakeProc:
    """A spawned-child stand-in: the readiness wait reads only poll()."""

    def __init__(self, poll_result=None):
        self._poll = poll_result

    def poll(self):
        return self._poll


class _RefusingSocket:
    """A socket stand-in whose connect always says 'nothing is listening'.

    Creation and closure are counted at CLASS level so a contract test can
    prove the probe closes every socket it creates: a leaked socket surfaces
    as `created > closed`. The case that asserts on them calls
    `reset_counts()` immediately before its wait, so the pair describes one
    case window rather than the whole run.
    """

    created = 0
    closed = 0

    @classmethod
    def reset_counts(cls):
        cls.created = 0
        cls.closed = 0

    def __init__(self):
        type(self).created += 1

    def settimeout(self, _timeout):
        pass

    def connect(self, _address):
        raise ConnectionRefusedError("nothing is listening")

    def close(self):
        type(self).closed += 1


class _RefusingSocketModule:
    """Stands in for the `socket` module inside `_harness` during a case.

    The host's TCP behaviour is not a usable clock for these cases: measured
    on this machine, a connect to a closed localhost port black-holes for the
    full 1 s socket timeout instead of refusing at once, so each window would
    cost ~1.1 s instead of ~0.3 s and the two-window bound would be untestable
    (and the whole suite would pay seconds per run). The stub refuses
    immediately, leaving the window's 0.1 s poll sleep as its only cost.
    """

    AF_INET = socket.AF_INET
    SOCK_STREAM = socket.SOCK_STREAM
    error = socket.error

    @staticmethod
    def socket(*_args, **_kwargs):
        return _RefusingSocket()


class _always_refusing:
    """Context manager swapping `_harness.socket` for the refusing stub.

    INVARIANT: no live daemon thread touches `_harness.socket` while a case
    window is open. The swap is PROCESS-GLOBAL — anything reaching
    `_harness.socket` during the window receives the refusing stub — and it is
    safe only because the suite's runner is sequential and the spawn helpers'
    background readers (`_drain_child_stderr`, `_await_child_ready_marker`)
    read pipes, never sockets. A future concurrent runner, or a new daemon
    thread that probes a socket, would silently get the stub and fail here for
    an unrelated reason; this note is what says so. `__exit__` restores the
    real module even when a case raises.
    """

    def __enter__(self):
        import _harness
        self._saved = _harness.socket
        _harness.socket = _RefusingSocketModule()
        return self

    def __exit__(self, _exc_type, _exc, _tb):
        import _harness
        _harness.socket = self._saved
        return False


def test_readiness_wait_grants_second_window_to_slow_alive_child():
    """Case A: a child still ALIVE when the first window expires is slow, not
    dead, and earns exactly one extra window.

    The fake proc's poll() returns None throughout (the child never exits) and
    its READY marker arrives only inside the SECOND window — the shape of the
    real flake, where a healthy child's marker landed after the deadline. A
    single-window wait returns probe_ok=False; the liveness-gated extension
    returns True. The elapsed-time assertion pins that the success came from
    the SECOND window rather than an early signal.

    TIMING BUDGET. The marker fires at 1.2 x window and window 2 closes at
    2 x window, so a late Timer thread has 0.8 x window of headroom — 0.32 s at
    window_s = 0.4 — before the very test that exists to stop load flakes could
    false-FAIL. The elapsed lower bound stays at ONE full window: the marker
    cannot fire before 1.2 x window, so an elapsed at or past 1.0 x window can
    only be a signal observed after window 1 ended.
    """
    print("\n--- Test: Readiness Wait Grants A Second Window To A Slow-Alive "
          "Child ---")
    import _harness

    window = 0.4
    port = find_free_port()
    proc = _FakeProc(poll_result=None)
    ready_event = threading.Event()
    marker = threading.Timer(window * 1.2, ready_event.set)
    marker.start()
    started = time.time()
    try:
        with _always_refusing():
            ok = _harness._wait_for_readiness(proc, port, ready_event,
                                             window_s=window)
            elapsed = time.time() - started
    finally:
        marker.cancel()

    if not ok:
        fail("the wait gave up on a still-alive child whose READY marker "
             "arrived at 1.2x the window (probe_ok=False after {:.2f}s) — no "
             "liveness-gated extension exists".format(elapsed))
        return
    pass_("the wait returned True for a still-alive child whose READY "
          "marker arrived at 1.2x the window")
    if elapsed >= window:
        pass_("the readiness signal came from the second window ({:.2f}s >= "
              "the {:.2f}s first window)".format(elapsed, window))
    else:
        fail("the wait succeeded before the first window expired ({:.2f}s), so "
             "this case did not exercise the extension".format(elapsed))


def test_readiness_wait_returns_false_fast_for_dead_child():
    """Case B: a child that has EXITED fails the wait immediately.

    poll() returns an exit code on the first check, so no window is consumed
    and no extension is granted — the pre-change and post-change contract are
    identical here, which is what makes the extension safe.
    """
    print("\n--- Test: Readiness Wait Returns False Fast For A Dead Child ---")
    import _harness

    window = 0.3
    port = find_free_port()
    proc = _FakeProc(poll_result=1)
    ready_event = threading.Event()
    started = time.time()
    with _always_refusing():
        ok = _harness._wait_for_readiness(proc, port, ready_event,
                                         window_s=window)
        elapsed = time.time() - started

    if ok:
        fail("the wait reported readiness for a child that had exited")
    else:
        pass_("a dead child ends the wait with probe_ok=False")
    if elapsed < window:
        pass_("the dead child returned without consuming a window "
              "({:.3f}s < {:.2f}s)".format(elapsed, window))
    else:
        fail("a dead child consumed a whole window ({:.2f}s >= {:.2f}s) — the "
             "liveness check does not gate the extension".format(elapsed, window))


def test_readiness_wait_bounds_hung_alive_child():
    """Case C: an alive child that NEVER becomes ready is bounded.

    Nothing ever answers the probe and poll() stays None, so the wait must run
    exactly two windows and then fail with the same probe_ok=False contract —
    no third window, no unbounded loop. The lower bound (1.5 windows) is the
    discriminating assertion: a single-window wait returns early and fails
    here. The upper bound is generous (6 windows) so machine load cannot trip
    it; it only has to catch an unbounded wait.

    This is also the case that drives the refusal path hardest (alive child,
    every probe refused, two full windows), so it carries the socket-leak
    regression guard: the stub counts creations and closures, and the wait
    must close every socket it created. Deleting the probe's `finally` — the
    pre-fix leak shape — leaves `created > closed` and fails here.
    """
    print("\n--- Test: Readiness Wait Bounds A Hung-Alive Child ---")
    import _harness

    window = 0.3
    port = find_free_port()
    proc = _FakeProc(poll_result=None)
    ready_event = threading.Event()
    started = time.time()
    with _always_refusing():
        _RefusingSocket.reset_counts()
        ok = _harness._wait_for_readiness(proc, port, ready_event,
                                         window_s=window)
        elapsed = time.time() - started
        created = _RefusingSocket.created
        closed = _RefusingSocket.closed

    if ok:
        fail("the wait reported readiness for a child that never answered the "
             "probe")
    else:
        pass_("a hung-alive child ends the wait with probe_ok=False")
    lower = window * 1.5
    upper = window * 6.0
    if elapsed < lower:
        fail("the wait gave up after {:.2f}s, under {:.2f}s (one and a half "
             "windows) — only one window ran, so the liveness-gated extension "
             "is missing".format(elapsed, lower))
    elif elapsed > upper:
        fail("the wait ran {:.2f}s, past the {:.2f}s upper bound — the "
             "extension is not bounded at two windows".format(elapsed, upper))
    else:
        pass_("the wait was bounded at two windows ({:.2f}s in [{:.2f}s, "
              "{:.2f}s])".format(elapsed, lower, upper))

    if created >= 1:
        pass_("the wait drove the refusal probe ({} socket(s) created)".format(
            created))
    else:
        fail("the wait never probed — no socket was created, so this case "
             "does not exercise the refusal path")
    if created == closed:
        pass_("every probe socket was closed ({} created / {} closed)".format(
            created, closed))
    else:
        fail("the probe leaked {} socket(s) ({} created / {} closed) — the "
             "probe's closure is missing, so a long startup wait abandons one "
             "socket per 0.1 s of refusal polling".format(
                 created - closed, created, closed))


ALL_TESTS = [
    ("start-refuses-occupied-port", test_start_refuses_occupied_port),
    ("server-refuses-occupied-port-directly", test_server_refuses_occupied_port_directly),
    ("start-failure-reports-only-this-attempts-stderr", test_start_failure_reports_only_this_attempts_stderr),
    ("proxy-http-server-class-pins-platform-reuse", test_proxy_http_server_class_pins_platform_reuse),
    ("readiness-wait-grants-second-window-to-slow-alive-child", test_readiness_wait_grants_second_window_to_slow_alive_child),
    ("readiness-wait-returns-false-fast-for-dead-child", test_readiness_wait_returns_false_fast_for_dead_child),
    ("readiness-wait-bounds-hung-alive-child", test_readiness_wait_bounds_hung_alive_child),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli_port")
