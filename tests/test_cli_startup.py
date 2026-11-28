"""CLI startup-abort and state-path tests: unwritable trace and state
paths, relative state paths, the abort stderr contract, per-run state
isolation, and the run_cli loop's direct-spawn state-file cleanup."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from _harness import PROXY_STATE_FILE, _STATE_FILE_PRESENT_AFTER_IMPORT, _create_test_config, _create_test_keys, _create_test_keys_plain, _start_proxy_server_directly, fail, find_free_port, pass_, run_cli
from _cli_support import _drain_after_exit, _sink_tiers_and_vendors


def _assert_startup_aborted(proc, probe_ok, blocked, label):
    """Assert a direct server invocation exited before READY, naming `blocked`.

    Readiness is asserted from `probe_ok`, the signal
    _start_proxy_server_directly actually computes -- not from the child's
    stdout, which that helper's _await_child_ready_marker daemon thread has
    already read to EOF, so the communicate() in _drain_after_exit returns ""
    and a READY-marker check against stdout could never fail.
    """
    _, stderr = _drain_after_exit(proc)
    if proc.returncode not in (0, None):
        pass_("{}: server exited non-zero ({})".format(label, proc.returncode))
    else:
        fail("{}: expected non-zero exit, got {}".format(label, proc.returncode))
    if not probe_ok:
        pass_("{}: server never signalled readiness".format(label))
    else:
        fail("{}: server signalled readiness despite the unwritable path".format(label))
    if "is not writable" in (stderr or "") and blocked in (stderr or ""):
        pass_("{}: stderr ERROR names the unwritable path".format(label))
    else:
        fail("{}: expected an ERROR naming {!r}, got: {!r}".format(
            label, blocked, (stderr or "")[-400:]))


def test_startup_aborts_on_unwritable_trace_path():
    """An unwritable trace path aborts startup before READY.

    write_start_marker() returns False, so main() prints an ERROR naming the
    path and exits non-zero — the CLI surfaces this as "Proxy exited during
    startup" with the stderr tail.
    """
    print("\n--- Test: Startup Aborts On Unwritable Trace Path ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_start_trace_")
    port = find_free_port()
    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": "http://127.0.0.1:{}".format(upstream_port),
                          "key": "test-api-key"}
    }
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys_plain(temp_dir, vendors)

    blocked = os.path.join(temp_dir, "trace-is-a-directory")
    os.mkdir(blocked)

    proc, probe = _start_proxy_server_directly(
        port, config_path=config_path, keys_path=keys_path,
        passphrase=None, trace_file=blocked)
    try:
        _assert_startup_aborted(proc, probe, blocked, "unwritable trace path")
    finally:
        if proc.poll() is None:
            proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_startup_aborts_on_unwritable_state_path():
    """An unwritable state path aborts startup before READY.

    write_state() returns False on the initial state write, so main() prints an
    ERROR naming the path and exits non-zero.
    """
    print("\n--- Test: Startup Aborts On Unwritable State Path ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_start_state_")
    port = find_free_port()
    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": "http://127.0.0.1:{}".format(upstream_port),
                          "key": "test-api-key"}
    }
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys_plain(temp_dir, vendors)

    # The trace path stays writable so only the state sink is under test.
    trace_file = os.path.join(temp_dir, "trace.jsonl")
    blocked = os.path.join(temp_dir, "state-is-a-directory")
    os.mkdir(blocked)

    proc, probe = _start_proxy_server_directly(
        port, config_path=config_path, keys_path=keys_path, passphrase=None,
        trace_file=trace_file, extra_env={"PROXY_STATE_FILE": blocked})
    try:
        _assert_startup_aborted(proc, probe, blocked, "unwritable state path")
    finally:
        if proc.poll() is None:
            proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_relative_state_path_starts_and_writes():
    """A bare relative PROXY_STATE_FILE must not abort startup.

    write_state called os.makedirs(os.path.dirname(STATE_FILE)) with no
    empty-dirname guard, so a directoryless value like "proxy-state.json" made
    os.makedirs("") raise FileNotFoundError — which the fail-fast then reported
    as "state file ... is not writable", naming the wrong cause.
    """
    print("\n--- Test: Relative State Path Starts And Writes ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_rel_state_")
    port = find_free_port()
    tiers, vendors = _sink_tiers_and_vendors(find_free_port())
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys_plain(temp_dir, vendors)
    trace_file = os.path.join(temp_dir, "trace.jsonl")

    proc, probe_ok = _start_proxy_server_directly(
        port, config_path=config_path, keys_path=keys_path, passphrase=None,
        trace_file=trace_file, cwd=temp_dir,
        extra_env={"PROXY_STATE_FILE": "proxy-state.json"})
    try:
        if probe_ok:
            pass_("server started with a bare relative PROXY_STATE_FILE")
        else:
            fail("server aborted with a relative PROXY_STATE_FILE "
                 "(os.makedirs('') guarded?)")

        written = os.path.join(temp_dir, "proxy-state.json")
        if os.path.exists(written):
            pass_("state file written relative to the server's cwd")
            with open(written) as f:
                state = json.load(f)
            if state.get("pid") and state.get("port") == port:
                pass_("state file carries this process's pid and port")
            else:
                fail("unexpected state contents: {!r}".format(state))
        else:
            fail("state file not written at {!r}".format(written))
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_startup_abort_exits_one_with_failing_stderr():
    """An unwritable trace path still aborts with exit 1 when stderr is broken.

    The two fail-fast ERROR prints are wrapped so sys.exit(1) is reached
    deterministically instead of the abort depending on an unhandled traceback.
    The raising sys.stderr is installed inside the child driver: a subprocess's
    real stderr cannot be made to fail portably (a broken pipe aborts the child
    at the CRT level rather than raising a catchable OSError).

    Encrypted keys and an explicit vendor mode keep every other startup print
    out of the way, so the only print that can fail here is the guarded
    fail-fast ERROR line.
    """
    print("\n--- Test: Startup Abort Exits 1 With Failing stderr ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_abort_stderr_")
    port = find_free_port()
    tiers, vendors = _sink_tiers_and_vendors(find_free_port())
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys(temp_dir, vendors, "test-passphrase")
    state_file = os.path.join(temp_dir, "state.json")
    blocked_trace = os.path.join(temp_dir, "trace-is-a-directory")
    os.mkdir(blocked_trace)

    driver = (
        "import sys\n"
        "class _Raising(object):\n"
        "    encoding = 'utf-8'\n"
        "    def write(self, d):\n"
        "        raise OSError(28, 'No space left on device')\n"
        "    def flush(self): pass\n"
        "    def isatty(self): return False\n"
        "sys.stderr = _Raising()\n"
        "import claude_retry_proxy.server as s\n"
        "sys.argv = ['server', '--port', {port}, '--config-path', {cfg}, "
        "'--keys-path', {keys}, '-l', {trace}]\n"
        "s.main()\n"
    ).format(port=repr(str(port)), cfg=repr(config_path),
             keys=repr(keys_path), trace=repr(blocked_trace))

    env = os.environ.copy()
    env["PROXY_STATE_FILE"] = state_file
    proc = subprocess.Popen(
        [sys.executable, "-c", driver],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, text=True)
    try:
        try:
            stdout, stderr = proc.communicate(
                input="test-passphrase\n", timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()

        if proc.returncode == 1:
            pass_("server exited 1 with a failing stderr")
        else:
            fail("expected exit code 1, got {}".format(proc.returncode))

        if "READY" not in (stdout or ""):
            pass_("no READY marker on stdout")
        else:
            fail("READY printed despite the unwritable trace path")

        # Guarded, the abort reaches sys.exit(1) and CPython's excepthook never
        # runs. Unguarded, the print's OSError propagates, the excepthook then
        # fails against the same raising stderr, and CPython dumps the object
        # repr plus "lost sys.stderr" to the real fd 2. Note it emits NO
        # "Traceback" line, so a traceback check alone passes either way.
        dump_markers = [m for m in ("lost sys.stderr", "object repr")
                        if m in (stderr or "")]
        if not dump_markers:
            pass_("no CPython excepthook failure dump on the real stderr")
        else:
            fail("fail-fast print raised unguarded — CPython dumped {!r} to "
                 "fd 2: {!r}".format(dump_markers, (stderr or "")[-300:]))
    finally:
        if proc.poll() is None:
            proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_state_file_path_is_per_run_isolated():
    """The suite's state path is keyed to the runner pid, not a fixed name.

    Regression guard for the stale-state-file defect. A fixed machine-global
    path let a dead proxy's PID survive across runs; Windows recycles PID
    numbers, so cli.py's is_pid_alive() gate could report an unrelated live
    process as "Proxy already running" and fail the clean-config sanity start
    in test_start_rejects_uncatalogued_model_selector_at_cli.
    """
    print("\n--- Test: State File Path Is Per-Run Isolated ---")

    legacy = os.path.join(tempfile.gettempdir(), "claude-retry-proxy-test-state.json")
    expected = "claude-retry-proxy-test-state-{}.json".format(os.getpid())

    actual = os.path.basename(PROXY_STATE_FILE)
    if actual == expected:
        pass_("state path carries this runner's pid: {}".format(actual))
    else:
        fail("state path basename is {!r}, expected {!r}".format(actual, expected))

    if actual != os.path.basename(legacy):
        pass_("state path is distinct from the legacy fixed name")
    else:
        fail("state path reverted to the fixed machine-global name {!r}".format(
            os.path.basename(legacy)))

    # Stable WITHIN a run: the harness, CLI subprocesses, and spawned servers
    # all inherit the path through os.environ.copy(), so they must agree.
    if PROXY_STATE_FILE == os.environ.get("PROXY_STATE_FILE"):
        pass_("harness and environment agree on the state path within this run")
    else:
        fail("harness PROXY_STATE_FILE {!r} disagrees with the environment "
             "{!r}".format(PROXY_STATE_FILE, os.environ.get("PROXY_STATE_FILE")))

    # Import-time guard: the harness removes any leftover at this path when it
    # loads and captures whether anything survived into
    # _STATE_FILE_PRESENT_AFTER_IMPORT. A failed removal (locked/permission)
    # would otherwise be silently inherited through _backup_proxy_state() /
    # _restore_proxy_state() and resurface as the original PID-gate refusal.
    if not _STATE_FILE_PRESENT_AFTER_IMPORT:
        pass_("no file survived the harness's import-time removal at the state path")
    else:
        fail("a file remained at {!r} after the harness's import-time removal — "
             "a stale entry would be inherited by this run".format(PROXY_STATE_FILE))


def test_run_cli_loop_clears_direct_spawn_state_file():
    """run_cli's per-test loop removes the state file a direct spawn leaves.

    Regression guard for the run_cli-loop chokepoint of plan
    2026-10-03-stale-test-state-file-pid-reuse. A direct
    _start_proxy_server_directly spawn writes PROXY_STATE_FILE from the server
    child process; the wrapper cleanup() closures never see a direct spawn,
    and a hard kill runs no Python cleanup, so the file survives the test
    body — only run_cli's post-func removal can clear it. Without this guard a
    future revert of that removal would go unnoticed and a per-run state file
    would bleed from one module into the next (the original defect).

    Drives two tests through a child run_cli: the first spawns a server
    directly, confirms the file exists, and hard-kills the server leaving it
    behind; the second asserts the file is gone. If the loop removal is
    reverted, the second test fails and the child exits non-zero.
    """
    print("\n--- Test: run_cli Loop Clears Direct-Spawn State File ---")

    tests_dir = os.path.dirname(os.path.abspath(__file__))
    child = r'''
import shutil, sys, tempfile, time, os

sys.path.insert(0, sys.argv[1])
import _harness


def leak_test():
    temp_dir = tempfile.mkdtemp(prefix="proxy_chokepoint_")
    try:
        tiers = {"haiku": {"provider": "p", "model": "m1"},
                 "sonnet": {"provider": "p", "model": "m2"},
                 "opus": {"provider": "p", "model": "m3"}}
        vendors = {"p": {"url": "http://127.0.0.1:9", "key": "k"}}
        config_path = _harness._create_test_config(
            temp_dir, tiers, models=_harness._models_for_vendors(tiers, vendors))
        keys_path = _harness._create_test_keys_plain(temp_dir, vendors)
        trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
        os.close(trace_fd)
        port = _harness.find_free_port()
        proc, probe_ok = _harness._start_proxy_server_directly(
            port, config_path=config_path, keys_path=keys_path,
            passphrase=None, trace_file=trace_file)
        try:
            if not probe_ok:
                raise RuntimeError("direct spawn port probe failed")
            # The server writes the state file before its READY marker, so the
            # file must exist once the probe succeeded; poll briefly anyway.
            deadline = time.time() + 5
            while time.time() < deadline and not os.path.exists(_harness.PROXY_STATE_FILE):
                time.sleep(0.1)
            if not os.path.exists(_harness.PROXY_STATE_FILE):
                raise RuntimeError("state file never appeared after direct spawn")
        finally:
            # Hard kill (TerminateProcess / SIGKILL), not terminate(): the
            # premise below — no Python cleanup runs in the child, so the
            # state file survives — must hold on POSIX too, where
            # terminate() would deliver SIGTERM and the server's handler
            # would remove the file itself.
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        # The hard kill must leave the file behind — this is exactly the leak
        # run_cli's loop has to close.
        if not os.path.exists(_harness.PROXY_STATE_FILE):
            _harness.fail("state file vanished with the child — unexpected cleanup ran")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def sentinel_test():
    # Runs after leak_test, so the loop's removal has happened between them.
    if os.path.exists(_harness.PROXY_STATE_FILE):
        _harness.fail("state file survived the run_cli loop — leak not closed")


saved_argv = sys.argv
sys.argv = ["_harness-chokepoint-guard"]
try:
    rc = 0
    try:
        _harness.run_cli([("leak", leak_test), ("sentinel", sentinel_test)],
                         "chokepoint guard")
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
finally:
    sys.argv = saved_argv
print("CHOKEPOINT rc={} file_gone={}".format(
    rc, not os.path.exists(_harness.PROXY_STATE_FILE)))
'''
    proc = subprocess.run([sys.executable, "-c", child, tests_dir],
                          capture_output=True, text=True)
    line = [l for l in proc.stdout.splitlines() if l.startswith("CHOKEPOINT ")]
    if not line:
        fail("child produced no CHOKEPOINT result (rc={}): stdout={!r} "
             "stderr={!r}".format(proc.returncode, proc.stdout[-500:],
                                  proc.stderr[-500:]))
        return
    fields = dict(kv.split("=", 1) for kv in line[-1].split()[1:])
    if fields.get("rc") == "0" and fields.get("file_gone") == "True":
        pass_("direct-spawn state file removed by the run_cli loop "
              "(child rc=0, file gone after run)")
    else:
        fail("run_cli loop chokepoint broken: {} (child rc={}); "
             "child output tail: {!r}".format(line[-1], proc.returncode,
                                              proc.stdout[-500:]))


ALL_TESTS = [
    ("startup-aborts-on-unwritable-trace-path", test_startup_aborts_on_unwritable_trace_path),
    ("startup-aborts-on-unwritable-state-path", test_startup_aborts_on_unwritable_state_path),
    ("relative-state-path-starts-and-writes", test_relative_state_path_starts_and_writes),
    ("startup-abort-exits-one-with-failing-stderr", test_startup_abort_exits_one_with_failing_stderr),
    ("state-file-path-is-per-run-isolated", test_state_file_path_is_per_run_isolated),
    ("run-cli-loop-clears-direct-spawn-state-file", test_run_cli_loop_clears_direct_spawn_state_file),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli_startup")
