"""CLI command-surface tests: start's stdout cleanliness, uncatalogued
model-selector validation, the template provisioning flow, invalid-config
rejection, status output, the cross-command tier/key display lines, and
reload."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from _harness import CLAUDE_PROXY, _admin_claim, _admin_post, _backup_proxy_state, _cli_start_with_plain_keys, _close_child_stdin, _create_test_config, _create_test_keys_plain, _read_child_stderr, _remove_test_state_file, _restore_proxy_state, _send_proxy_request, _start_mock_upstream, _start_proxy_server_directly, cleanup_lock_files, fail, find_free_port, info, pass_, proxy_status, run_cli, warn


def _wait_port_closed(port, timeout=10):
    """Poll until nothing accepts a TCP connection on 127.0.0.1:port.

    Returns True once the port is closed, False on timeout. Used to confirm a
    CLI-started proxy actually stopped: cmd_stop exits 0 on every path, so its
    return code cannot distinguish a stopped proxy from a leaked one.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.5)
        open_ = False
        try:
            sock.connect(("127.0.0.1", port))
            open_ = True
        except (socket.error, ConnectionRefusedError):
            open_ = False
        finally:
            try:
                sock.close()
            except OSError:
                pass
        if not open_:
            return True
        time.sleep(0.1)
    return False


# ===========================================================================
# Test Case 22: Start Stdout Not Contaminated by Trace
# ===========================================================================

def test_start_stdout_not_contaminated():
    """Start proxy with plain keys; assert stdout clean (no trace, no key material)."""
    print("\n--- Test 22: Start Stdout Not Contaminated ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        # Ensure cmd_start doesn't refuse with "Proxy already running"
        _remove_test_state_file()

        port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_stdout_")
        try:
            config_path = _create_test_config(temp_dir, {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            })
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": f"http://127.0.0.1:{find_free_port()}", "key": "test-api-key"}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            # Start proxy via CLI with plain keys
            info(f"Starting proxy on port {port}...")
            proc, stdout, stderr, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)

            if rc != 0:
                fail(f"Start failed (exit {rc}): {stdout} {stderr}")
                return

            # Assert: stdout contains startup messages
            if "Proxy started" in stdout:
                pass_("stdout contains 'Proxy started'")
            else:
                fail(f"stdout missing 'Proxy started'. stdout: {stdout[:300]}")

            if "Tiers:" in stdout:
                pass_("stdout contains 'Tiers:'")
            else:
                fail(f"stdout missing 'Tiers:'. stdout: {stdout[:300]}")

            # Assert: NO "Auth token:" on stdout (auth removed)
            if "Auth token:" in stdout:
                fail("stdout contains 'Auth token:' — auth should be removed")
            else:
                pass_("stdout does NOT contain 'Auth token:'")

            # Assert: NO key material on stdout
            if "test-api-key" in stdout:
                fail("stdout contains API key material — key leaked to stdout")
            else:
                pass_("stdout does NOT contain API key material")

            # Assert: NO trace lines on stdout (trace goes to stderr)
            if "[claude-retry-proxy]" in stdout:
                fail("stdout contains [claude-retry-proxy] trace lines — trace leaked to stdout")
            else:
                pass_("stdout does NOT contain [claude-retry-proxy] trace prefix")

            # Assert: trace IS on stderr (proves trace is working, just on the right stream)
            if "[claude-retry-proxy]" in stderr:
                pass_("stderr contains [claude-retry-proxy] trace lines (trace on correct stream)")
            else:
                warn("stderr missing [claude-retry-proxy] trace — tracing may not be active")

            # Clean up the running proxy
            stop_result = subprocess.run(
                CLAUDE_PROXY + ["stop"],
                capture_output=True, text=True, timeout=10
            )
            if stop_result.returncode != 0:
                fail(f"stop after start failed: {stop_result.stdout} {stop_result.stderr}")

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
# Test: CLI Reload
# ===========================================================================

def test_cli_reload():
    """claude-retry-proxy reload sends reload request to running proxy."""
    print("\n--- Test: CLI Reload ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        _remove_test_state_file()

        port = find_free_port()
        p_port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_cli_reload_")
        try:
            tiers_a = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "model-a"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path = _create_test_config(temp_dir, tiers_a)

            req_list = []
            mock_server = _start_mock_upstream(p_port, req_list)
            # The mock owns the port it actually bound; the URL follows it.
            p_port = mock_server.server_address[1]
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": f"http://127.0.0.1:{p_port}", "key": "k"}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            mock_started = True

            proc, stdout, stderr, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)
            if rc != 0:
                fail(f"Start failed (exit {rc}): {stdout} {stderr}")
                return

            # Probe the port to confirm proxy is ready
            probe_ok = False
            deadline = time.time() + 5
            while time.time() < deadline:
                try:
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock.settimeout(1)
                    sock.connect(("127.0.0.1", port))
                    sock.close()
                    probe_ok = True
                    break
                except (socket.error, ConnectionRefusedError):
                    time.sleep(0.1)
            if not probe_ok:
                fail("Proxy did not become ready on port")
                return

            # Reload no longer adopts config.json hand-edits: write a
            # disk-only tier edit AND a catalog edit to models.json.
            tiers_b = dict(tiers_a)
            tiers_b["sonnet"] = {"provider": "p", "model": "model-b"}
            with open(config_path, "w") as f:
                json.dump({"tiers": tiers_b}, f)
            with open(os.path.join(temp_dir, "models.json"), "w") as f:
                json.dump({"models": {"p": ["claude-haiku-4-5", "claude-opus-5",
                                            "model-a", "model-b"]}}, f)

            # A page session claimed BEFORE the CLI reload is retired by it:
            # the CLI claims its own session first (newest claimant wins), so
            # the prior token fails a write with 409 admin_session_retired.
            claim_status, page_token, _gen = _admin_claim(port)
            if claim_status != 200 or not page_token:
                fail(f"admin page claim before reload failed: {claim_status} {page_token!r}")
                return

            # Run claude-retry-proxy reload (no --port; reads from proxy-state.json)
            result = subprocess.run(CLAUDE_PROXY + ["reload"],
                                    capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                fail(f"reload exited {result.returncode}: {result.stdout} {result.stderr}")
                return
            pass_("claude-retry-proxy reload exited 0")

            # The CLI's claim retired the page session claimed just above.
            status, data = _admin_post(
                port, "/admin/api/switch",
                {"tiers": {"haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                           "sonnet": {"provider": "p", "model": "model-a"},
                           "opus": {"provider": "p", "model": "claude-opus-5"}}},
                session_token=page_token)
            if status == 409 and "admin_session_retired" in data:
                pass_("the CLI reload claimed its own session and retired the "
                      "open page token (409 admin_session_retired)")
            else:
                fail("the pre-reload page token must be retired by the CLI "
                     "reload (409 admin_session_retired), got {}: {}".format(
                         status, data[:200]))
            if "Providers reloaded successfully" in result.stdout:
                pass_("reload headline names the provider refresh")
            else:
                fail("reload headline missing 'Providers reloaded successfully': "
                     "{!r}".format(result.stdout[:300]))
            # Tier lines survive the headline replacement (pinned; if the
            # implementation drops them, that is the defect)
            if "model-a" in result.stdout:
                pass_("reload prints tier lines from the merged response config")
            else:
                fail("reload stdout dropped the tier lines: {!r}".format(
                    result.stdout[:300]))

            # Verify: routing keeps model-a (tiers do NOT follow the disk edit)
            status, resp_body = _send_proxy_request(port, body=json.dumps({
                "model": "sonnet", "messages": [{"role": "user", "content": "hi"}]}))
            if status != 200:
                fail(f"Post-reload request returned {status}")
                return
            if req_list and b"model-a" in req_list[-1]["body"]:
                pass_("Post-reload sonnet request still routes to model-a "
                      "(tiers not re-read from disk)")
            else:
                fail(f"Post-reload routing changed unexpectedly: {req_list[-1] if req_list else 'none'}")

            # Clean up the proxy. cmd_stop exits 0 on every path, so its
            # return code cannot confirm the proxy actually stopped — poll the
            # port closed so this test cannot return with a live proxy behind
            # it (a leaked proxy's heartbeat re-creates the state file naming
            # a live PID, defeating the next CLI start with "already running").
            subprocess.run(CLAUDE_PROXY + ["stop"],
                           capture_output=True, text=True, timeout=10)
            if not _wait_port_closed(port, timeout=10):
                fail("proxy still listening on port {} after stop".format(port))

        finally:
            if 'mock_started' in dir():
                mock_server.shutdown()
                mock_server.server_close()
            shutil.rmtree(temp_dir, ignore_errors=True)

    finally:
        cleanup_lock_files()
        subprocess.run(CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
        _restore_proxy_state(state_backup)


# ===========================================================================
# Test: CLI Start Invalid Config
# ===========================================================================

# ===========================================================================
# Plan 2026-09-17-extract-config-keys: canonical validation at CLI start
# (single-sourced validate_config) and the parameterized template flow
# ===========================================================================

def test_start_rejects_uncatalogued_model_selector_at_cli():
    """A config the old CLI copy accepted but canonical validate_config
    refuses fails cmd_start pre-spawn with the aggregated
    "Config validation failed:" list — the same config and the same error
    string are refused by the spawned server too (dual enforcement points).

    Two refusal variants, each checked at both points:
    - a tier "key" selector naming no key of the provider;
    - a tier-referenced provider with no config.models catalog entry.

    Keyed deliberately on key selectors and catalog presence, NOT on a
    tier-model-name typo — validate_config does not check model names
    against the catalog (that fails per-request at resolve_tier, unchanged).
    """
    print("\n--- Test: Start Rejects Uncatalogued Model Selector At CLI (dual enforcement) ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    p_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(p_port),
                     "keys": {"SW": "p1", "CZ": "p2"}}}
    key_sel_err = ("tier 'sonnet' references unknown key 'NOPE' for provider "
                   "'p' (available: SW, CZ)")

    def try_cli_start(config_path, keys_path, port=None):
        argv = ["start"]
        if port is not None:
            argv += ["--port", str(port)]
        proc = subprocess.Popen(
            CLAUDE_PROXY + argv + ["--config-path", config_path,
                                   "--keys-path", keys_path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.PIPE, text=True)
        _close_child_stdin(proc)
        try:
            stdout, stderr = proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            return -1, "", ""
        return proc.returncode, stdout, stderr

    try:
        temp_dir = tempfile.mkdtemp(prefix="proxy_cli_canon_gate_")
        sanity_started = False
        sanity_port = None
        try:
            keys_path = _create_test_keys_plain(temp_dir, vendors)

            # --- Variant 1: unknown key selector ---
            tiers_v1 = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5", "key": "NOPE"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path = _create_test_config(temp_dir, tiers_v1, models={
                "p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})

            # Enforcement point 1 — the CLI's pre-spawn check
            rc, stdout, stderr = try_cli_start(config_path, keys_path)
            combined = stdout + stderr
            if rc == 1:
                pass_("start with unknown key selector exited 1")
            else:
                fail("expected start exit 1 (pre-spawn refusal), got {}: {!r} {!r}".format(
                    rc, stdout[:400], stderr[:400]))
            if "ERROR: Config validation failed:" in stdout:
                pass_("CLI start prints the aggregated 'Config validation failed:' list")
            else:
                fail("stdout missing aggregated validation list header: {!r}".format(stdout[:400]))
            if key_sel_err in stdout:
                pass_("CLI start rejection names the exact validate_config error string")
            else:
                fail("stdout missing exact error {!r}: {!r}".format(key_sel_err, stdout[:400]))
            if "cmd_start: proxy spawned" in stderr:
                fail("CLI spawned the server although pre-spawn validation "
                     "should have refused (policy no longer single-sourced)")
            else:
                pass_("CLI refused pre-spawn: no server spawn appears in the stderr trace")

            # Enforcement point 2 — the spawned server refuses the same files,
            # with the same error string
            proc, probe_ok = _start_proxy_server_directly(
                find_free_port(), config_path=config_path, keys_path=keys_path)
            if probe_ok:
                fail("server started although validate_config must refuse the key selector")
                proc.kill()
            else:
                try:
                    srv_err = _read_child_stderr(proc, timeout=10)
                except Exception:
                    srv_err = ""
                if ("[proxy] ERROR: Config validation failed:" in srv_err
                        and key_sel_err in srv_err):
                    pass_("spawned server refused with the same error string "
                          "(dual enforcement point)")
                else:
                    fail("server refusal missing the expected gate header or "
                         "exact error string: {!r}".format(srv_err[:500]))

            # --- Variant 2: tier-referenced provider without a models entry ---
            tiers_v2 = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path2 = _create_test_config(temp_dir, tiers_v2, models={})
            catalog_err = ("provider 'p' (used by tier 'opus') has no entry in "
                           "config.models — add at least one model name for "
                           "this provider")

            rc, stdout, stderr = try_cli_start(config_path2, keys_path)
            if rc == 1 and ("ERROR: Config validation failed:" in stdout
                            and catalog_err in stdout):
                pass_("CLI start rejects a tier-referenced provider with an "
                      "empty models catalog, with the exact lists error")
            else:
                fail("expected aggregated catalog refusal, got rc={} stdout={!r}".format(
                    rc, stdout[:400]))

            proc, probe_ok = _start_proxy_server_directly(
                find_free_port(), config_path=config_path2, keys_path=keys_path)
            if probe_ok:
                fail("server started although the empty models catalog must be refused")
                proc.kill()
            else:
                try:
                    srv_err = _read_child_stderr(proc, timeout=10)
                except Exception:
                    srv_err = ""
                if "[proxy] ERROR: Config validation failed:" in srv_err and catalog_err in srv_err:
                    pass_("spawned server refused the empty-catalog config with "
                          "the same error string")
                else:
                    fail("server refusal not matching: {!r}".format(srv_err[:500]))

            # Sanity: a clean config still passes the same gate (the test rig
            # cannot have broken start for valid configs).
            config_ok = _create_test_config(temp_dir, {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }, models={"p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
            sanity_port = find_free_port()
            rc, stdout, stderr = try_cli_start(config_ok, keys_path,
                                               port=sanity_port)
            if rc == 0:
                pass_("clean config passes the canonical CLI gate and starts")
                sanity_started = True
            else:
                fail("clean config unexpectedly refused at the CLI gate (rc={}): "
                     "{!r} {!r}".format(rc, stdout[:400], stderr[:400]))
        finally:
            # Stop the sanity proxy on every path, not only the rc == 0 branch:
            # a failed assertion must not leak a live proxy whose heartbeat
            # re-creates the state file naming a live PID. Poll the port closed
            # because cmd_stop exits 0 even when nothing was killed.
            if sanity_started:
                subprocess.run(CLAUDE_PROXY + ["stop"],
                               capture_output=True, text=True, timeout=10)
                if not _wait_port_closed(sanity_port, timeout=10):
                    fail("sanity proxy still listening on port {} after stop".format(
                        sanity_port))
            shutil.rmtree(temp_dir, ignore_errors=True)
            _remove_test_state_file()
    finally:
        cleanup_lock_files()
        subprocess.run(CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
        _restore_proxy_state(state_backup)


def test_cli_start_template_flow():
    """Parameterized template copy flow: template present → copied and
    'Created config template at:' printed (exit 1); template absent →
    'ERROR: Config file not found:' plus the path install_template actually
    reads ('Template not available at:'), exit 1.

    In-process invocation: the branch is simulated by patching
    settings.SETTINGS.config_template_path, which the CLI's
    install_template (config.py) reads — a cli-side constant no longer
    participates. Patches are saved/restored around each run.
    """
    print("\n--- Test: CLI Start Template Flow (both branches) ---")
    import io
    from contextlib import redirect_stdout

    import claude_retry_proxy.cli as cli_mod
    import claude_retry_proxy.settings as settings_mod

    SETTINGS = settings_mod.SETTINGS
    real_template = settings_mod.SETTINGS.config_template_path
    if not os.path.exists(real_template):
        fail("precondition: package template expected at {!r}".format(real_template))
        return

    original = SETTINGS.config_template_path

    def run_start(config_path):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_mod.cmd_start(["--config-path", config_path])
        return rc, buf.getvalue()

    # cmd_start returns inside the config-exists branch before any keys path
    # or state read, so in-process runs touch nothing outside temp_dir.
    try:
        temp_dir = tempfile.mkdtemp(prefix="proxy_template_flow_")

        # Branch A: template present → both templates copied
        SETTINGS.config_template_path = real_template
        try:
            os.remove(os.path.join(temp_dir, "config.json"))
        except OSError:
            pass
        config_path = os.path.join(temp_dir, "config.json")
        rc, out = run_start(config_path)
        if rc == 1:
            pass_("template-present branch exits 1")
        else:
            fail("expected exit 1 in the template-present branch, got {}".format(rc))
        models_path = os.path.join(temp_dir, "models.json")
        if os.path.exists(config_path) and os.path.exists(models_path):
            pass_("both templates copied to the config path (config and models)")
        elif not os.path.exists(config_path):
            fail("config template NOT copied in the present branch")
        else:
            fail("models template NOT copied in the present branch")
        if "Created config template at: {}".format(config_path) in out:
            pass_("present branch prints 'Created config template at:' with the path")
        else:
            fail("present branch message wrong: {!r}".format(out[:400]))
        if "Created models template at: {}".format(models_path) in out:
            pass_("present branch prints 'Created models template at:' with the path")
        else:
            fail("present branch missing the Created models message: {!r}".format(
                out[:400]))

        # Branch A2: models.json already exists → preserved, not overwritten
        with open(models_path, "w") as f:
            json.dump({"models": {"hand-authored": ["m-1"]}}, f)
        os.remove(config_path)
        rc, out = run_start(config_path)
        if rc == 1:
            pass_("A2 (models present, config absent) exits 1")
        else:
            fail("expected exit 1 in the A2 preservation branch, got {}".format(rc))
        with open(models_path) as f:
            if json.load(f) == {"models": {"hand-authored": ["m-1"]}}:
                pass_("pre-existing models.json not overwritten when config.json is absent")
            else:
                fail("models.json was overwritten by the install path")
        if "Preserved existing models.json at: {}".format(models_path) in out \
                and "Created models template at:" not in out:
            pass_("A2 prints the Preserved message, not Created")
        else:
            fail("A2 preservation message wrong: {!r}".format(out[:400]))

        # Branch A3 (symmetric case the widened trigger creates): populated
        # config.json present, models.json absent → config NOT overwritten.
        os.remove(models_path)
        tuned_tiers = {"haiku": {"provider": "hand-tuned", "model": "m-h"},
                       "sonnet": {"provider": "hand-tuned", "model": "m-s"},
                       "opus": {"provider": "hand-tuned", "model": "m-o"}}
        with open(config_path, "w") as f:
            json.dump({"tiers": tuned_tiers}, f)
        rc, out = run_start(config_path)
        if rc == 1:
            pass_("A3 (config present, models absent) exits 1")
        else:
            fail("expected exit 1 in the A3 preservation branch, got {}".format(rc))
        with open(config_path) as f:
            if json.load(f) == {"tiers": tuned_tiers}:
                pass_("populated config.json byte-identical after the start "
                      "that provisions the missing models.json")
            else:
                fail("config.json was overwritten by the template on the "
                     "models-missing trigger: {!r}".format(f.read()[:200]))
        if "Preserved existing config.json at: {}".format(config_path) in out \
                and "Created config template at:" not in out:
            pass_("A3 prints the Preserved message, not Created")
        else:
            fail("A3 preservation message wrong: {!r}".format(out[:400]))

        # Branch B: template absent → both errors, no file created
        missing_template = os.path.join(temp_dir, "no", "template", "config.json")
        SETTINGS.config_template_path = missing_template
        try:
            os.remove(config_path)
        except OSError:
            pass
        rc, out = run_start(config_path)
        if rc == 1:
            pass_("template-absent branch exits 1")
        else:
            fail("expected exit 1 in the template-absent branch, got {}".format(rc))
        if not os.path.exists(config_path):
            pass_("no config file created when the template is absent")
        else:
            fail("config file created despite a missing template")
        if "ERROR: Config file not found: {}".format(config_path) in out:
            pass_("absent branch prints 'ERROR: Config file not found:'")
        else:
            fail("absent branch missing 'ERROR: Config file not found:': {!r}".format(out[:400]))
        if "Template not available at: {}".format(missing_template) in out:
            pass_("absent branch prints the path install_template actually reads")
        else:
            fail("absent branch 'Template not available at:' missing the "
                 "SETTINGS path: {!r}".format(out[:400]))

        # Branch C (truthfulness addition, plan Risks #2): template present but
        # the install fails (unwritable destination) → a truthful ERROR
        # refusal, never a false missing-template claim. install_template's
        # OSError names the path that actually failed ("cannot install the
        # <label> template at <dest>: ...") or the raw makedirs error.
        SETTINGS.config_template_path = real_template
        # The install target's parent chain runs through a plain file, so
        # install_template's makedirs raises OSError (verified: WinError 3
        # through a file component on this platform).
        blocker_file = os.path.join(temp_dir, "blocker-file")
        with open(blocker_file, "w") as f:
            f.write("placeholder-not-a-directory")
        rc, out = run_start(os.path.join(blocker_file, "sub", "config.json"))
        if rc == 1 and "ERROR:" in out \
                and "Template not available at:" not in out \
                and "ERROR: Config file not found:" not in out:
            pass_("create-failure branch refuses with a truthful ERROR, no "
                  "false missing-template claim")
        else:
            fail("expected a truthful ERROR refusal (rc=1, no missing-template "
                 "claim), got rc={} out={!r}".format(rc, out[:400]))
    finally:
        SETTINGS.config_template_path = original
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_cli_start_invalid_config():
    """Start with broken config → exit 1, specific error."""
    print("\n--- Test: CLI Start Invalid Config ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        _remove_test_state_file()

        temp_dir = tempfile.mkdtemp(prefix="proxy_cli_invalidcfg_")
        try:
            invalid_config_path = os.path.join(temp_dir, "config.json")
            with open(invalid_config_path, "w") as f:
                f.write("not valid json {{{")
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": "http://127.0.0.1:1", "key": "k"}
            })

            proc = subprocess.Popen(
                CLAUDE_PROXY + ["start", "--config-path", invalid_config_path,
                                "--keys-path", keys_path],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                stdin=subprocess.PIPE, text=True
            )
            _close_child_stdin(proc)
            stdout, stderr = proc.communicate(timeout=30)

            if proc.returncode == 1:
                pass_("Start with invalid config exited 1")
            else:
                fail(f"Start with invalid config exited {proc.returncode} (expected 1): {stdout} {stderr}")

            combined = stdout + stderr
            if "Invalid config" in combined or "ERROR" in combined:
                pass_("Error message mentions 'Invalid config' or 'ERROR'")
            else:
                fail(f"Error message missing 'Invalid config'/'ERROR'. stdout={stdout[:200]} stderr={stderr[:200]}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    finally:
        cleanup_lock_files()
        subprocess.run(CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
        _restore_proxy_state(state_backup)


# ===========================================================================
# Test: CLI Status Shows Tiers
# ===========================================================================

def test_cli_status_shows_tiers():
    """Status output includes tier → provider → model mapping."""
    print("\n--- Test: CLI Status Shows Tiers ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        _remove_test_state_file()

        port = find_free_port()
        p_port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_cli_status_")
        try:
            tiers = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path = _create_test_config(temp_dir, tiers)
            mock_server = _start_mock_upstream(p_port, [])
            # The mock owns the port it actually bound; the URL follows it.
            p_port = mock_server.server_address[1]
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": f"http://127.0.0.1:{p_port}", "key": "k"}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            proc, stdout, stderr, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)
            if rc != 0:
                fail(f"Start failed (exit {rc}): {stdout} {stderr}")
                return

            # Run claude-retry-proxy status
            stdout, stderr, status_rc = proxy_status()
            if status_rc == 0:
                pass_("claude-retry-proxy status exited 0")
            else:
                fail(f"status exited {status_rc}: {stdout} {stderr}")
                return

            for tier in ("haiku", "sonnet", "opus"):
                if tier in stdout:
                    pass_(f"status shows tier '{tier}'")
                else:
                    fail(f"status missing tier '{tier}'. stdout: {stdout[:300]}")

            # Provider/model info shown (e.g. "sonnet -> claude-sonnet-5 (p)")
            for needle in ("claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5", "(p)"):
                if needle in stdout:
                    pass_(f"status shows provider/model info '{needle}'")
                else:
                    fail(f"status missing '{needle}'. stdout: {stdout[:300]}")

            # Clean up the proxy
            stop_result = subprocess.run(CLAUDE_PROXY + ["stop"],
                                         capture_output=True, text=True, timeout=10)
            if stop_result.returncode != 0:
                fail(f"stop failed: {stop_result.stdout} {stop_result.stderr}")
            mock_server.shutdown()
            mock_server.server_close()

        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    finally:
        cleanup_lock_files()
        subprocess.run(CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
        _restore_proxy_state(state_backup)


def test_cli_status_shows_loader_error():
    """When the config pair cannot load (catalog unreadable), status prints
    a diagnostic naming the loader error instead of silently omitting the
    tier section."""
    print("\n--- Test: CLI Status Shows Loader Error ---")

    import claude_retry_proxy.cli as cli_mod
    import claude_retry_proxy.settings as settings_mod

    temp_dir = tempfile.mkdtemp(prefix="proxy_cli_status_err_")
    SETTINGS = settings_mod.SETTINGS
    orig_state_file = SETTINGS.state_file
    # PROXY_STATE_FILE is snapshotted from SETTINGS.state_file at cli import,
    # so patch the module constant (not just the settings attribute).
    fake_state = os.path.join(temp_dir, "proxy-state.json")
    orig_cli_state = cli_mod.PROXY_STATE_FILE
    cli_mod.PROXY_STATE_FILE = fake_state
    SETTINGS.state_file = fake_state
    try:
        tiers = {
            "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
            "opus": {"provider": "p", "model": "claude-opus-5"},
        }
        config_path = _create_test_config(temp_dir, tiers)
        # Break the catalog: malformed sibling models.json
        with open(os.path.join(temp_dir, "models.json"), "w") as f:
            f.write("{broken json")
        with open(fake_state, "w") as f:
            json.dump({"pid": os.getpid(), "port": 8080,
                       "start_time": "test", "config_path": config_path}, f)

        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_mod.cmd_status([])
        out = buf.getvalue()
        if rc == 0:
            pass_("status with a live pid exits 0 despite the loader error")
        else:
            fail(f"status exited {rc}: {out[:300]}")
        if "Config error" in out and "models.json" in out:
            pass_("status prints a diagnostic naming the loader error")
        else:
            fail("status diagnostic missing 'Config error'/'models.json': {!r}".format(
                out[:400]))
    finally:
        cli_mod.PROXY_STATE_FILE = orig_cli_state
        SETTINGS.state_file = orig_state_file
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_start_status_reload_tier_lines_show_key():
    """Tier display lines in start, status, and reload all carry the
    [key=NAME] suffix when a tier has a key selector set."""
    print("\n--- Test: Start/Status/Reload Tier Lines Show Key ---")
    state_backup = _backup_proxy_state()
    cleanup_lock_files()

    try:
        _remove_test_state_file()

        port = find_free_port()
        p_port = find_free_port()
        temp_dir = tempfile.mkdtemp(prefix="proxy_cli_key_col_")
        try:
            tiers = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5", "key": "SW"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5", "key": "CZ"},
                "opus": {"provider": "p", "model": "claude-opus-5", "key": "SW"},
            }
            config_path = _create_test_config(temp_dir, tiers, models={
                "p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
            mock_server = _start_mock_upstream(p_port, [])
            # The mock owns the port it actually bound; the URL follows it.
            p_port = mock_server.server_address[1]
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": "http://127.0.0.1:{}".format(p_port), "keys": {"SW": "p1", "CZ": "p2"}}
            })
            trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
            os.close(trace_fd)

            proc, stdout, stderr, rc = _cli_start_with_plain_keys(
                port, config_path, keys_path, trace_file)
            if rc != 0:
                fail("Start failed (exit {}): {} {}".format(rc, stdout, stderr))
                return
            try:
                if "[key=CZ]" in stdout:
                    pass_("start tier lines show [key=CZ]")
                else:
                    fail("start stdout missing [key=CZ]. stdout: {!r}".format(stdout[:400]))

                out, err, status_rc = proxy_status()
                if status_rc == 0 and "[key=CZ]" in out:
                    pass_("status tier lines show [key=CZ]")
                else:
                    fail("status missing [key=CZ] (rc={}): {!r}".format(status_rc, out[:400]))

                reload_result = subprocess.run(
                    CLAUDE_PROXY + ["reload"], capture_output=True, text=True, timeout=30
                )
                if reload_result.returncode == 0 and "[key=CZ]" in reload_result.stdout:
                    pass_("reload tier lines show [key=CZ]")
                else:
                    fail("reload missing [key=CZ] (rc={}): {!r}".format(
                        reload_result.returncode, reload_result.stdout[:400]))
            finally:
                stop_result = subprocess.run(
                    CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
                if stop_result.returncode != 0:
                    fail("stop after start failed: {} {}".format(
                        stop_result.stdout, stop_result.stderr))
                mock_server.shutdown()
                mock_server.server_close()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    finally:
        cleanup_lock_files()
        subprocess.run(CLAUDE_PROXY + ["stop"], capture_output=True, text=True, timeout=10)
        _restore_proxy_state(state_backup)


ALL_TESTS = [
    ("cli-reload", test_cli_reload),
    ("start-rejects-uncatalogued-model-selector-at-cli", test_start_rejects_uncatalogued_model_selector_at_cli),
    ("cli-start-template-flow", test_cli_start_template_flow),
    ("cli-start-invalid-config", test_cli_start_invalid_config),
    ("cli-status-shows-tiers", test_cli_status_shows_tiers),
    ("cli-status-shows-loader-error", test_cli_status_shows_loader_error),
    ("start-status-reload-tier-lines-show-key", test_start_status_reload_tier_lines_show_key),
    ("cli-start-stdout-not-contaminated", test_start_stdout_not_contaminated),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli_commands")
