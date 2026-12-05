"""CLI stop and state-file lifecycle tests: the stop command across live,
locked, and surviving proxies, the POSIX SIGTERM shutdown path, and the
_read_state contract that keeps an unreadable proxy-state.json distinct
from an absent one.

The command-surface, startup-abort, and port/readiness clusters live in
their own modules (test_cli_commands, test_cli_startup, test_cli_port),
chained through this module's ALL_TESTS (plan 2026-11-28-partition-cli);
the two cross-cluster helpers live in _cli_support.py.

Part of the claude-retry-proxy suite; runnable standalone."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from _harness import CLAUDE_PROXY, PROXY_DIR, PROXY_STATE_FILE, _backup_proxy_state, _cli_start_with_plain_keys, _create_test_config, _create_test_keys_plain, _remove_test_state_file, _restore_proxy_state, _start_proxy_server_directly, cleanup_lock_files, fail, find_free_port, info, pass_, run_cli, warn
from _cli_support import _sink_tiers_and_vendors
from test_cli_commands import ALL_TESTS as COMMANDS_TESTS
from test_cli_startup import ALL_TESTS as STARTUP_TESTS
from test_cli_port import ALL_TESTS as PORT_TESTS


# ===========================================================================
# Test Case 13: Stop Cleans proxy-state.json
# ===========================================================================

def test_stop_cleans_proxy_state():
    """Start proxy, force-kill server, run stop, verify proxy-state.json deleted."""
    print("\n--- Test 13: Stop Cleans proxy-state.json ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        # Ensure cmd_start doesn't refuse with "Proxy already running"
        _remove_test_state_file()

        port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_stop_state_")
        try:
            config_path = _create_test_config(temp_dir, {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            })
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": f"http://127.0.0.1:{find_free_port()}", "key": "k"}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            # Start proxy via CLI (writes proxy-state.json)
            info(f"Starting proxy on port {port}...")
            proc, stdout, stderr, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)
            if rc != 0:
                fail(f"Start failed (exit {rc}): {stdout} {stderr}")
                return

            # Verify proxy-state.json exists (server creates it on startup)
            if not os.path.exists(PROXY_STATE_FILE):
                fail("proxy-state.json not found after start — server may not have created it")
                return
            pass_("proxy-state.json exists after proxy start")

            # Read PID from proxy-state.json
            with open(PROXY_STATE_FILE) as f:
                state = json.load(f)
            pid = state.get("pid")

            # Force-kill the server process (simulating Windows taskkill /F)
            if pid:
                info(f"Force-killing proxy process PID {pid}...")
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
                else:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                time.sleep(0.5)

            # Verify proxy-state.json still exists (force kill bypasses server finally block)
            if os.path.exists(PROXY_STATE_FILE):
                pass_("proxy-state.json still exists after taskkill /F (server cleanup bypassed)")
            else:
                warn("proxy-state.json already gone — server may have cleaned up; test may be inconclusive")

            # Run stop — should clean up proxy-state.json
            info("Running claude-retry-proxy stop...")
            stop_result = subprocess.run(
                CLAUDE_PROXY + ["stop"],
                capture_output=True, text=True, timeout=10
            )
            stderr = stop_result.stderr

            # Verify proxy-state.json is deleted
            if not os.path.exists(PROXY_STATE_FILE):
                pass_("proxy-state.json deleted by claude-retry-proxy stop")
            else:
                fail("proxy-state.json still exists after stop — not cleaned up by cmd_stop")

            # Assert trace lines (dead-PID flow: force-kill, no graceful shutdown)
            if "cmd_stop: entering" in stderr:
                pass_("stderr trace shows 'cmd_stop: entering'")
            else:
                fail(f"stderr missing 'cmd_stop: entering'. stderr: {stderr[:300]}")
            if "cmd_stop: returning 0" in stderr:
                pass_("stderr trace shows 'cmd_stop: returning 0'")
            else:
                fail(f"stderr missing 'cmd_stop: returning 0'. stderr: {stderr[:300]}")
            if "proxy-state.json removed" in stderr or "proxy-state.json not found" in stderr:
                pass_("stderr trace shows proxy-state.json cleanup")
            else:
                fail(f"stderr missing proxy-state.json cleanup line. stderr: {stderr[:300]}")

            if stop_result.returncode != 0:
                fail(f"stop exited {stop_result.returncode}: {stop_result.stdout} {stderr}")
            else:
                pass_(f"stop exit code 0 ({stop_result.returncode})")

        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    finally:
        cleanup_lock_files()
        subprocess.run(
            CLAUDE_PROXY + ["stop"],
            capture_output=True, text=True, timeout=10
        )
        # Remove the stale state file so the restore reliably puts back the
        # pre-test backup (server wrote state on startup, force-kill bypassed
        # its cleanup, leaving a dead test PID).
        _remove_test_state_file()
        _restore_proxy_state(state_backup)


def test_stop_trace_with_proxy():
    """Start proxy, run claude-retry-proxy stop; verify stderr shows graceful-stop sequence."""
    print("\n--- Test 20: Stop Trace with Proxy Running ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        # Ensure cmd_start doesn't refuse with "Proxy already running"
        _remove_test_state_file()

        port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_stop_trace_")
        try:
            config_path = _create_test_config(temp_dir, {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            })
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": f"http://127.0.0.1:{find_free_port()}", "key": "k"}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            # Start proxy via CLI
            info(f"Starting proxy on port {port}...")
            proc, stdout, stderr_start, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)
            if rc != 0:
                fail(f"Start failed (exit {rc}): {stdout} {stderr_start}")
                return

            # Verify proxy is running (state file has live PID)
            if not os.path.exists(PROXY_STATE_FILE):
                fail("proxy-state.json not created after start")
                return

            # Run stop, capturing stderr separately
            info("Running claude-retry-proxy stop...")
            stop_result = subprocess.run(
                CLAUDE_PROXY + ["stop"],
                capture_output=True, text=True, timeout=30
            )
            stderr = stop_result.stderr

            if stop_result.returncode != 0:
                fail(f"stop exited {stop_result.returncode}: {stop_result.stdout} {stderr}")

            # Assert: deterministic graceful-shutdown trace lines (live proxy,
            # /admin/shutdown succeeds). Do NOT assert "force-killing" or
            # "proxy-state.json removed" — in the graceful path the server's
            # finally block removes proxy-state.json first, and the PID is dead.
            if "cmd_stop: entering" in stderr:
                pass_("stderr contains 'cmd_stop: entering'")
            else:
                fail(f"stderr missing 'cmd_stop: entering'. stderr: {stderr[:300]}")

            if "cmd_stop: shutdown request accepted" in stderr:
                pass_("stderr contains 'cmd_stop: shutdown request accepted'")
            else:
                fail(f"stderr missing 'cmd_stop: shutdown request accepted'. stderr: {stderr[:300]}")

            if "cmd_stop: proxy exited gracefully" in stderr:
                pass_("stderr contains 'cmd_stop: proxy exited gracefully'")
            else:
                fail(f"stderr missing 'cmd_stop: proxy exited gracefully'. stderr: {stderr[:300]}")

            if "cmd_stop: returning 0" in stderr:
                pass_("stderr contains 'cmd_stop: returning 0'")
            else:
                fail(f"stderr missing 'cmd_stop: returning 0'. stderr: {stderr[:300]}")

            # Assert: trace format uses [claude-retry-proxy] prefix
            if "[claude-retry-proxy]" in stderr:
                pass_("stderr trace lines use [claude-retry-proxy] prefix")
            else:
                fail(f"stderr missing [claude-retry-proxy] prefix. stderr: {stderr[:300]}")

            # Assert: stdout reports stopped
            if "Proxy: stopped" in stop_result.stdout:
                pass_("stdout contains 'Proxy: stopped'")
            else:
                fail(f"stdout missing 'Proxy: stopped'. stdout: {stop_result.stdout[:300]}")

        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    finally:
        cleanup_lock_files()
        subprocess.run(
            CLAUDE_PROXY + ["stop"],
            capture_output=True, text=True, timeout=10
        )
        _restore_proxy_state(state_backup)


# ===========================================================================
# Test Case 21: Stop Cleans proxy-state.json (dead PID)
# ===========================================================================

def test_stop_cleans_proxy_state_lock():
    """Create proxy-state.json with a dead PID; run stop; verify state file deleted."""
    print("\n--- Test 21: Stop Cleans proxy-state.json (dead PID) ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        # Create proxy directory if needed
        os.makedirs(PROXY_DIR, exist_ok=True)

        # Create proxy-state.json with a dead PID so cmd_stop enters the
        # kill/cleanup block and removes the state file.
        dead_pid = 99999  # Almost certainly not a real PID
        fake_state = {
            "pid": dead_pid,
            "port": 19999,
            "start_time": "2020-01-01T00:00:00Z",
            "config_path": "/nonexistent",
            "keys_path": "/nonexistent"
        }
        with open(PROXY_STATE_FILE, "w") as f:
            json.dump(fake_state, f)
        pass_("Created proxy-state.json with dead PID")

        # Run stop — dead PID = no-op kill, then state file removed
        info("Running claude-retry-proxy stop...")
        result = subprocess.run(
            CLAUDE_PROXY + ["stop"],
            capture_output=True, text=True, timeout=10
        )
        stderr = result.stderr

        # Assert: proxy-state.json is deleted
        if not os.path.exists(PROXY_STATE_FILE):
            pass_("proxy-state.json deleted by claude-retry-proxy stop")
        else:
            fail("proxy-state.json still exists after stop — not cleaned up by cmd_stop")

        # Assert: trace lines — dead-PID flow skips graceful shutdown, so the
        # server's finally block never runs and cmd_stop's own os.remove
        # succeeds ("proxy-state.json removed" is deterministic here).
        if "cmd_stop: entering" in stderr:
            pass_("stderr trace shows 'cmd_stop: entering'")
        else:
            fail(f"stderr missing 'cmd_stop: entering'. stderr: {stderr[:300]}")
        if "cmd_stop: proxy-state.json removed" in stderr:
            pass_("stderr trace shows 'cmd_stop: proxy-state.json removed'")
        else:
            fail(f"stderr missing 'cmd_stop: proxy-state.json removed'. stderr: {stderr[:300]}")
        if "cmd_stop: returning 0" in stderr:
            pass_("stderr trace shows 'cmd_stop: returning 0'")
        else:
            fail(f"stderr missing 'cmd_stop: returning 0'. stderr: {stderr[:300]}")

        # Assert: stdout reports stopped
        if "Proxy: stopped" in result.stdout:
            pass_("stdout contains 'Proxy: stopped'")
        else:
            fail(f"stdout missing 'Proxy: stopped'. stdout: {result.stdout[:300]}")

        if result.returncode != 0:
            fail(f"stop exited {result.returncode}: {result.stdout} {stderr}")
        else:
            pass_(f"stop exit code 0 ({result.returncode})")

    finally:
        cleanup_lock_files()
        subprocess.run(
            CLAUDE_PROXY + ["stop"],
            capture_output=True, text=True, timeout=10
        )
        _restore_proxy_state(state_backup)


# ===========================================================================
# Test: stop reports failure truthfully (plan 2026-10-15-posix-shutdown-and-
# stop-reporting)
# ===========================================================================

def test_stop_returns_one_and_keeps_state_file_when_proxy_survives():
    """cmd_stop returns 1 and preserves the state file when the PID survives.

    Regression guard for the cmd_stop reordering (Step 2 of
    2026-10-15-posix-shutdown-and-stop-reporting): the old code returned 0 on
    every path and deleted proxy-state.json BEFORE the force-kill, so a failed
    kill destroyed the only record of the orphan and no later `stop` could
    find it.

    Drives cmd_stop in a child process (the file's established driver
    pattern) with _read_state faked to a live-looking PID on port 1 — the
    graceful HTTP attempt fails fast against port 1 — is_pid_alive stubbed
    True, and both platform kill paths stubbed to no-ops so nothing is ever
    signalled. The child prints the return code and whether the state file
    survived; this test asserts rc == 1, the file was NOT removed, and the
    success headline stayed on the success path.
    """
    print("\n--- Test: stop Returns 1 And Keeps State File When Proxy Survives ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_stop_survives_")
    state_file = os.path.join(temp_dir, "proxy-state.json")
    try:
        with open(state_file, "w") as f:
            json.dump({"pid": 424242, "port": 1}, f)

        driver = (
            "import os, sys\n"
            "import claude_retry_proxy.cli as cli\n"
            "cli._read_state = lambda: {'pid': 424242, 'port': 1}\n"
            "cli.is_pid_alive = lambda pid: True\n"
            "cli.kill_process_windows = lambda pid: None\n"
            "os.kill = lambda pid, sig: None\n"
            "rc = cli.cmd_stop(None)\n"
            "print('DRIVER rc=%s state_exists=%s' % (\n"
            "    rc, os.path.exists(cli.PROXY_STATE_FILE)))\n"
        )
        env = os.environ.copy()
        env["PROXY_STATE_FILE"] = state_file
        proc = subprocess.run(
            [sys.executable, "-c", driver],
            capture_output=True, text=True, env=env, timeout=60)

        line = [l for l in proc.stdout.splitlines() if l.startswith("DRIVER ")]
        if not line:
            fail("child produced no DRIVER result (rc={}): stdout={!r} "
                 "stderr={!r}".format(proc.returncode, proc.stdout[-500:],
                                      proc.stderr[-500:]))
            return
        fields = dict(kv.split("=", 1) for kv in line[-1].split()[1:])

        if fields.get("rc") == "1":
            pass_("cmd_stop returned 1 with the proxy still alive")
        else:
            fail("cmd_stop returned {!r}, expected 1 (stderr: {!r})".format(
                fields.get("rc"), proc.stderr[-300:]))

        if fields.get("state_exists") == "True":
            pass_("state file preserved after the failed stop")
        else:
            fail("state file was removed despite the proxy surviving — the "
                 "PID record is destroyed and no later stop can find it")

        if "Proxy: stopped" not in proc.stdout:
            pass_("no 'Proxy: stopped' on the failure path")
        else:
            fail("'Proxy: stopped' printed despite the failed stop: {!r}".format(
                proc.stdout[:300]))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_sigterm_shutdown_is_graceful_on_posix():
    """POSIX-gated: SIGTERM runs the graceful shutdown path to completion.

    Regression guard for the _shutdown_handler deadlock (Step 1 of
    2026-10-15-posix-shutdown-and-stop-reporting): a Python signal handler
    runs ON the serve_forever thread, so calling server.shutdown() inline
    blocks until the very serve_forever call it is interrupting returns — an
    unrecoverable wedge. The fix dispatches shutdown to a daemon thread (the
    idiom the admin path's _delayed_shutdown already uses).

    Spawns a proxy directly, sends SIGTERM, and asserts the process exits
    within the budget, its state file is gone (main()'s finally), and the
    trace's final event is the proxy_stop marker written by that same finally
    block.

    Skipped on Windows by design: os.kill(pid, SIGTERM) there is
    TerminateProcess, which never runs the handler — the same gap that let
    the defect live on a Windows dev box with no POSIX CI. Do not delete this
    test for being permanently skipped here — it gates the branch on every
    POSIX environment.
    """
    print("\n--- Test: SIGTERM Shutdown Is Graceful on POSIX ---")
    if os.name != "posix":
        pass_("skipped on Windows — POSIX SIGTERM handler path by design; "
              "see docstring")
        return

    temp_dir = tempfile.mkdtemp(prefix="proxy_sigterm_")
    state_file = os.path.join(temp_dir, "proxy-state.json")
    trace_file = os.path.join(temp_dir, "trace.jsonl")
    port = find_free_port()
    tiers, vendors = _sink_tiers_and_vendors(find_free_port())
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys_plain(temp_dir, vendors)

    proc, probe_ok = _start_proxy_server_directly(
        port, config_path=config_path, keys_path=keys_path,
        passphrase=None, trace_file=trace_file,
        extra_env={"PROXY_STATE_FILE": state_file})
    try:
        if not probe_ok:
            fail("proxy failed to start for the SIGTERM test")
            return

        # Sync on the proxy_ready trace event, which main() emits AFTER
        # signal.signal() registers the handlers. The state file and the READY
        # marker both precede registration, so a SIGTERM sent on either can
        # take the default action — the process dies with no finally block,
        # no proxy_stop marker, and no state cleanup. Bounded poll (~10 s).
        deadline = time.monotonic() + 10
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                fail("proxy child exited (rc={}) before emitting proxy_ready"
                     .format(proc.returncode))
                return
            if os.path.exists(trace_file):
                with open(trace_file) as f:
                    for trace_line in f:
                        trace_line = trace_line.strip()
                        if not trace_line:
                            continue
                        try:
                            if json.loads(trace_line).get("event") == "proxy_ready":
                                ready = True
                                break
                        except Exception:
                            pass
                if ready:
                    break
            time.sleep(0.1)
        if ready:
            pass_("proxy_ready trace event observed; signal handlers registered")
        else:
            fail("proxy_ready trace event never appeared within 10s — handler "
                 "registration unconfirmed, refusing to SIGTERM")
            return

        os.kill(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=15)
            pass_("SIGTERM'd proxy exited within the 15s budget (rc={})".format(
                proc.returncode))
        except subprocess.TimeoutExpired:
            fail("proxy did not exit within 15s of SIGTERM — the signal "
                 "handler is blocking serve_forever inline (deadlock)")
            return

        # 4c: the exit code is the one behavioural pin for Step 1's thread
        # dispatch. A handler that crashes but still runs main()'s finally
        # (writing proxy_stop and removing the state file) exits rc=1 and
        # would otherwise pass every assertion below — exactly the regression
        # this test exists to catch.
        if proc.returncode == 0:
            pass_("SIGTERM exit code 0 — graceful path ran to completion")
        else:
            fail("SIGTERM'd proxy exited rc={} — expected 0; the handler "
                 "crashed or ran the default SIGTERM action"
                 .format(proc.returncode))

        if not os.path.exists(state_file):
            pass_("state file removed by the graceful shutdown")
        else:
            fail("state file still present after SIGTERM shutdown: {!r}".format(
                state_file))

        last_event = None
        if os.path.exists(trace_file):
            with open(trace_file) as f:
                for trace_line in f:
                    trace_line = trace_line.strip()
                    if not trace_line:
                        continue
                    try:
                        last_event = json.loads(trace_line).get("event")
                    except Exception:
                        pass
        if last_event == "proxy_stop":
            pass_("trace ends with proxy_stop")
        else:
            fail("trace final event is {!r}, expected 'proxy_stop' (trace: "
                 "{!r})".format(last_event, trace_file))
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_cli_unreadable_state_file_distinct_from_absent():
    """An unreadable `proxy-state.json` is not an absent one, and every call
    site says so (plan 2026-10-25-guard-totality-and-blank-admin, Step 10 edit A
    / Step 11 Part A).

    Step 1 widened `_read_state`'s guard to a total `except Exception`, which is
    right for the parse classes — but the function's old contract ("unreadable
    -> None") then made `cmd_stop` print "Proxy: not running (no state file)"
    and exit 0 over a state file that exists and whose proxy is alive, which
    contradicts the documented stop contract. The path is reachable on Windows
    without a corrupt file: the heartbeat rewrites the state every 30 s, so a
    transient sharing violation lands in that clause.

    WHAT IS PINNED, AND WHY BY IDENTITY. `_read_state` must return three
    distinct outcomes — the parsed dict, `None` for a genuinely absent file, and
    the `_UNREADABLE` sentinel for an existing-but-unreadable file. The
    sentinel is asserted with `is`, not truthiness: the whole defect was that a
    falsy result could not be told from `None`, so a truthiness assertion would
    pass on exactly the broken implementation. A directory stands in for the
    unreadable file because `open()` on it raises `IsADirectoryError` (an
    `OSError`) on every platform, with no dependence on file permissions this
    platform may not enforce.

    All four call sites are driven through `main()` so the dispatcher is
    exercised too (`cmd_start`'s branch sits behind config + keys validation,
    so it is reached with a valid temporary pair — it returns before any spawn).
    Each must exit 1 with the distinct diagnostic and must not fall through to
    "not running (no state file)".
    """
    print("\n--- Test: CLI Unreadable State File Is Not Absent ---")
    import io
    from contextlib import redirect_stdout

    import claude_retry_proxy.cli as cli_mod

    temp_dir = tempfile.mkdtemp(prefix="proxy_cli_unreadable_state_")
    orig_state = cli_mod.PROXY_STATE_FILE
    orig_argv = list(sys.argv)
    try:
        unreadable = temp_dir
        absent = os.path.join(temp_dir, "no-such-state.json")

        cli_mod.PROXY_STATE_FILE = unreadable
        got = cli_mod._read_state()
        if got is cli_mod._UNREADABLE:
            pass_("_read_state returns the _UNREADABLE sentinel (identity)")
        else:
            fail("_read_state returned {!r} for an existing-but-unreadable "
                 "state file; expected the _UNREADABLE sentinel".format(got))
        if cli_mod._UNREADABLE is not None and cli_mod._UNREADABLE is not False:
            pass_("the sentinel is distinct from None and from False")
        else:
            fail("the sentinel is indistinguishable from a falsy absence "
                 "marker — the distinction this guard exists for is gone")

        cli_mod.PROXY_STATE_FILE = absent
        got = cli_mod._read_state()
        if got is None:
            pass_("_read_state returns None for a genuinely absent file")
        else:
            fail("_read_state returned {!r} for an absent file; expected "
                 "None".format(got))

        # The four call sites, reached through main()'s dispatcher.
        cli_mod.PROXY_STATE_FILE = unreadable
        tiers = {
            "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
            "opus": {"provider": "p", "model": "claude-opus-5"},
        }
        vendors = {"p": {"url": "http://127.0.0.1:1", "key": "K",
                         "mode": "anthropic"}}
        config_path = _create_test_config(temp_dir, tiers)
        keys_path = _create_test_keys_plain(temp_dir, vendors)
        argv_by_command = {
            "start": ["start", "--config-path", config_path,
                      "--keys-path", keys_path],
            "stop": ["stop"],
            "status": ["status"],
            "reload": ["reload"],
        }
        for command in ("start", "stop", "status", "reload"):
            sys.argv = ["claude-retry-proxy"] + argv_by_command[command]
            buf = io.StringIO()
            rc = None
            with redirect_stdout(buf):
                try:
                    cli_mod.main()
                except SystemExit as e:
                    rc = e.code
            out = buf.getvalue()
            if rc == 1:
                pass_("`{}` exits 1 on an unreadable state file".format(command))
            else:
                fail("`{}` exited {} on an unreadable state file; the stop "
                     "contract requires 1".format(command, rc))
            if "could not be read" in out:
                pass_("`{}` reports that the state file could not be "
                      "read".format(command))
            else:
                fail("`{}` output does not say the state file could not be "
                     "read: {!r}".format(command, out[:400]))
            if "not running (no state file)" in out:
                fail("`{}` collapsed an unreadable state file into an absent "
                     "one — the pre-change defect: {!r}".format(
                         command, out[:400]))
            else:
                pass_("`{}` does not claim there is no state file".format(
                    command))
    finally:
        cli_mod.PROXY_STATE_FILE = orig_state
        sys.argv = orig_argv
        shutil.rmtree(temp_dir, ignore_errors=True)


ALL_TESTS = [
    ("cli-stop-cleans-proxy-state-lock", test_stop_cleans_proxy_state_lock),
    ("cli-stop-cleans-proxy-state", test_stop_cleans_proxy_state),
    ("cli-stop-trace-with-proxy", test_stop_trace_with_proxy),
    ("cli-stop-returns-one-and-keeps-state-when-proxy-survives", test_stop_returns_one_and_keeps_state_file_when_proxy_survives),
    ("sigterm-shutdown-is-graceful-on-posix", test_sigterm_shutdown_is_graceful_on_posix),
    ("cli-unreadable-state-file-distinct-from-absent", test_cli_unreadable_state_file_distinct_from_absent),
] + COMMANDS_TESTS + STARTUP_TESTS + PORT_TESTS


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli")
