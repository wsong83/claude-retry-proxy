"""Trace-log tests: markers, oversized-body 413, relative log path,
trace pruning, retry-event enrichment.

Part of the claude-retry-proxy suite; runnable standalone.
"""

import contextlib
import http
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

from _harness import (
    PROXY_SERVER,
    _admin_post,
    _create_test_config,
    _create_test_config_with_flag,
    _create_test_keys,
    _drain_child_stderr,
    _mode_tiers,
    _send_proxy_request,
    _start_mode_proxy,
    _trace_events_named,
    fail,
    find_free_port,
    info,
    pass_,
    run_cli,
)




# ===========================================================================
# Test Case 6: Trace Markers
# ===========================================================================

def test_trace_markers():
    """Start proxy, send requests, kill; verify trace has start/end markers with counters."""
    print("\n--- Test 6: Trace Markers ---")

    upstream_port = find_free_port()
    proxy_port = find_free_port()

    class TraceHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            if content_len > 0:
                self.rfile.read(content_len)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"id":"ok","type":"message"}')

        def log_message(self, format, *args):
            pass

    mock_server = http.server.ThreadingHTTPServer(("127.0.0.1", upstream_port), TraceHandler)
    mock_thread = threading.Thread(target=mock_server.serve_forever, daemon=True)
    mock_thread.start()
    time.sleep(0.3)

    # Create temp config and keys
    temp_dir = tempfile.mkdtemp(prefix="proxy_trace_test_")
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": f"http://127.0.0.1:{upstream_port}", "key": "test-api-key"}
    }
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys(temp_dir, vendors)

    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    env = os.environ.copy()
    env["PROXY_PORT"] = str(proxy_port)
    env["PROXY_TRACE_FILE"] = trace_file

    proc = subprocess.Popen(
        PROXY_SERVER + ["--port", str(proxy_port), "--config-path", config_path, "--keys-path", keys_path],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True
    )
    _drain_child_stderr(proc)

    # Pipe passphrase to server
    if proc.stdin:
        try:
            proc.stdin.write("test-passphrase\n")
            proc.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    # TCP probe for readiness
    probe_ok = False
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            sock.connect(("127.0.0.1", proxy_port))
            sock.close()
            probe_ok = True
            break
        except (socket.error, ConnectionRefusedError):
            time.sleep(0.1)

    if not probe_ok:
        proc.kill()
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)
        fail("Proxy server failed to start for trace test")
        return

    try:
        # Send a few requests
        for i in range(3):
            _send_proxy_request(proxy_port)

        time.sleep(0.5)

        # Stop the proxy through the graceful path this test targets:
        # POST /admin/shutdown carries the CSRF Origin header and makes
        # serve_forever() return, so the process runs its finally block and
        # write_stop_marker() actually fires. proc.terminate() is
        # TerminateProcess on Windows, which bypasses that path entirely —
        # which is why the marker assertion below could never fail before.
        status, data = _admin_post(proxy_port, "/admin/shutdown", {})
        if status == 200:
            pass_("graceful shutdown accepted (HTTP 200)")
        else:
            fail("admin shutdown returned {}: {!r} — the graceful path is "
                 "unreachable, so the proxy_stop assertion cannot be trusted"
                 .format(status, data[:200]))

        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            fail("proxy did not exit after /admin/shutdown")

        time.sleep(0.5)

        # Read trace file
        if not os.path.exists(trace_file):
            fail(f"Trace file not created: {trace_file}")
            return

        with open(trace_file) as f:
            lines = [json.loads(line) for line in f if line.strip()]

        # Verify proxy_start event
        start_events = [l for l in lines if l.get("event") == "proxy_start"]
        if len(start_events) >= 1:
            pass_(f"proxy_start event found (port={start_events[0].get('port')})")
        else:
            fail("No proxy_start event in trace")

        # Verify proxy_ready event (4d of 2026-10-15-posix-shutdown-and-
        # stop-reporting): emitted once per run immediately after the signal
        # handlers are registered. This pin MUST run on every platform — the
        # only other reference to the event lives inside the POSIX-gated SIGTERM
        # test in test_cli.py, which skips on Windows, so removing or renaming
        # the event would otherwise go unnoticed by any runnable test. The field
        # set (pid + port) matches its lifecycle siblings proxy_start/proxy_stop.
        ready_events = [l for l in lines if l.get("event") == "proxy_ready"]
        if len(ready_events) >= 1:
            ready = ready_events[0]
            if ready.get("pid") is not None:
                pass_(f"proxy_ready event found (pid={ready.get('pid')})")
            else:
                fail(f"proxy_ready event missing 'pid': {ready}")
            if ready.get("port") is not None:
                pass_(f"proxy_ready event carries port={ready.get('port')}")
            else:
                fail(f"proxy_ready event missing 'port': {ready}")
        else:
            fail("No proxy_ready event in trace — readiness no longer "
                 "post-dates signal-handler registration, or the event was "
                 "removed/renamed")

        # Verify request events
        request_events = [l for l in lines if l.get("event") == "request"]
        if len(request_events) >= 3:
            pass_(f"Found {len(request_events)} request events")
        else:
            fail(f"Only {len(request_events)} request events found, expected at least 3")

        # Verify proxy_stop event
        stop_events = [l for l in lines if l.get("event") == "proxy_stop"]
        if len(stop_events) >= 1:
            pass_("proxy_stop event found")
            if stop_events[0].get("requests_total") is not None:
                pass_(f"requests_total counter present: {stop_events[0].get('requests_total')}")
            else:
                fail("proxy_stop missing requests_total counter")
        else:
            fail("No proxy_stop event in trace — the graceful shutdown path "
                 "did not write its stop marker")

    finally:
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test Case 11: Relative Log Path
# ===========================================================================

def test_relative_log_path():
    """Start proxy server directly with '-l relative.jsonl' and cwd=temp dir.

    Validates Step 2 (relative --log resolved to absolute via os.getcwd())
    and the Step 1 guard (log_trace dirname check). The trace file must
    be created in the temp CWD, not under ~/.claude/logs/.
    """
    print("\n--- Test 11: Relative Log Path ---")

    tmpdir = tempfile.mkdtemp(prefix="proxy_test_log_")
    trace_arg = "relative.jsonl"
    expected_path = os.path.join(tmpdir, trace_arg)

    port = find_free_port()
    upstream_port = find_free_port()

    # Start a mock upstream on upstream_port
    class MockUpstreamHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            resp = json.dumps({"id": "msg_test", "type": "message", "content": [{"text": "ok"}]})
            self.wfile.write(resp.encode())

        def log_message(self, format, *args):
            pass

    mock_server = http.server.ThreadingHTTPServer(("127.0.0.1", upstream_port), MockUpstreamHandler)
    mock_thread = threading.Thread(target=mock_server.serve_forever, daemon=True)
    mock_thread.start()
    time.sleep(0.3)

    info(f"Mock upstream on port {upstream_port}")

    # Create temp config and keys
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": f"http://127.0.0.1:{upstream_port}", "key": "test-api-key"}
    }
    config_path = _create_test_config(tmpdir, tiers)
    keys_path = _create_test_keys(tmpdir, vendors)

    env = os.environ.copy()
    env["PROXY_PORT"] = str(port)

    extra_args = ["--port", str(port), "--config-path", config_path, "--keys-path", keys_path, "-l", trace_arg]

    # Start proxy server directly with relative log in temp CWD
    info(f"Starting proxy server directly on port {port} with -l {trace_arg} in cwd={tmpdir}")
    proc = subprocess.Popen(
        PROXY_SERVER + extra_args,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        text=True, cwd=tmpdir
    )
    _drain_child_stderr(proc)

    # Pipe passphrase to server
    if proc.stdin:
        try:
            proc.stdin.write("test-passphrase\n")
            proc.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    # TCP probe for readiness
    probe_ok = False
    deadline = time.time() + 10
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
        proc.kill()
        mock_server.shutdown()
        shutil.rmtree(tmpdir, ignore_errors=True)
        fail("Failed to start proxy server directly")
        return

    try:
        # Send one request to trigger trace events
        status, body = _send_proxy_request(port)
        if status == 0:
            fail(f"Proxy request failed (connection error): {body}")
        else:
            pass_(f"Proxy forwarded request: HTTP {status}")

        info(f"Checking for trace file at {expected_path}...")
        # Kill the server
        try:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        except OSError:
            pass

        # Give the server a moment to flush writes
        time.sleep(0.3)

        # Assert trace file exists at the resolved absolute path (in tmpdir)
        if os.path.exists(expected_path):
            pass_(f"Trace file created at expected location: {expected_path}")
        else:
            fail(f"Trace file NOT found at {expected_path}")
            # Check if it was created elsewhere (e.g. repo root or ~/.claude/logs)
            if os.path.exists("relative.jsonl"):
                fail("Trace file created in repo root (CWD was not overridden)")
            home_log = os.path.join(os.path.expanduser("~"), ".claude", "logs", "relative.jsonl")
            if os.path.exists(home_log):
                fail(f"Trace file created under ~/.claude/logs/: {home_log}")
            return

        # Verify content: must contain a proxy_start event
        with open(expected_path) as f:
            lines = f.readlines()
        if not lines:
            fail("Trace file is empty")
            return

        first_event = json.loads(lines[0].strip())
        if first_event.get("event") == "proxy_start":
            pass_(f"Trace file contains proxy_start event (port={first_event.get('port')})")
        else:
            fail(f"First event is not proxy_start: {first_event}")

        # Verify all lines parse as valid JSON
        valid = True
        for i, line in enumerate(lines):
            try:
                json.loads(line.strip())
            except json.JSONDecodeError:
                fail(f"Line {i + 1} is not valid JSON: {line[:100]}")
                valid = False
        if valid:
            pass_(f"All {len(lines)} trace entries are valid JSON")

    finally:
        # Cleanup temp dir
        try:
            mock_server.shutdown()
        except Exception:
            pass
        shutil.rmtree(tmpdir, ignore_errors=True)




def test_trace_logs_oversized_body():
    """Send POST with body exceeding PROXY_MAX_BODY_SIZE; verify 413 AND trace entry."""
    print("\n--- Test 18: Trace Logs Oversized Body ---")

    import http.client as http_client

    upstream_port = find_free_port()
    proxy_port = find_free_port()

    class OversizedHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"id":"should-not-reach"}')

        def log_message(self, format, *args):
            pass

    mock_server = http.server.ThreadingHTTPServer(("127.0.0.1", upstream_port), OversizedHandler)
    mock_thread = threading.Thread(target=mock_server.serve_forever, daemon=True)
    mock_thread.start()
    time.sleep(0.3)

    # Create temp config and keys
    temp_dir = tempfile.mkdtemp(prefix="proxy_oversized_test_")
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": f"http://127.0.0.1:{upstream_port}", "key": "test-api-key"}
    }
    config_path = _create_test_config(temp_dir, tiers)
    keys_path = _create_test_keys(temp_dir, vendors)

    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    # Start proxy with a SMALL max body size so the test body is oversized.
    # PROXY_MAX_BODY_SIZE has min_val=1024, so use exactly 1024 and send > 1024 bytes.
    env = os.environ.copy()
    env["PROXY_PORT"] = str(proxy_port)
    env["PROXY_TRACE_FILE"] = trace_file
    env["PROXY_MAX_BODY_SIZE"] = "1024"  # minimum allowed; test body will exceed this

    proc = subprocess.Popen(
        PROXY_SERVER + ["--port", str(proxy_port), "--config-path", config_path, "--keys-path", keys_path],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True
    )
    _drain_child_stderr(proc)

    # Pipe passphrase to server
    if proc.stdin:
        try:
            proc.stdin.write("test-passphrase\n")
            proc.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    # TCP probe for readiness
    probe_ok = False
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            sock.connect(("127.0.0.1", proxy_port))
            sock.close()
            probe_ok = True
            break
        except (socket.error, ConnectionRefusedError):
            time.sleep(0.1)

    if not probe_ok:
        proc.kill()
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)
        fail("Proxy server failed to start")
        return

    try:
        # Send request with oversized body (>1024 bytes)
        oversized_body = json.dumps({
            "model": "sonnet",
            "messages": [{"role": "user", "content": "x" * 1500}]
        })
        conn = http_client.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        conn.request("POST", "/v1/messages", body=oversized_body,
                    headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        status = resp.status
        resp.read()
        conn.close()

        # Verify 413 response
        if status == 413:
            pass_("Oversized body returned HTTP 413")
        else:
            fail(f"Expected 413 for oversized body, got {status}")

        # Kill proxy to flush trace
        time.sleep(0.3)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        time.sleep(0.3)

        # Read trace file
        if not os.path.exists(trace_file):
            fail(f"Trace file not created: {trace_file}")
            return

        with open(trace_file) as f:
            lines = [json.loads(line) for line in f if line.strip()]

        request_events = [l for l in lines if l.get("event") == "request"]
        if len(request_events) >= 1:
            pass_(f"Found {len(request_events)} request trace event(s) for oversized body")
            size_event = request_events[0]
            if size_event.get("status") == "failure":
                pass_("Trace entry has status: 'failure'")
            else:
                fail(f"Trace entry status is '{size_event.get('status')}', expected 'failure'")
            if size_event.get("http_status") == 413:
                pass_("Trace entry has http_status: 413")
            else:
                fail(f"Trace entry http_status is {size_event.get('http_status')}, expected 413")
            if size_event.get("model") == "unknown":
                pass_("Trace entry has model: 'unknown' (body rejected before parsing)")
            else:
                info(f"Trace entry model: '{size_event.get('model')}'")
        else:
            fail("No request trace event found — oversized body rejection was NOT logged")

    finally:
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test Case 28: Start Prunes Old Trace Entries (Step 3 — Fix D)
# ===========================================================================

def test_start_prunes_old_trace_entries():
    """Directly import prune_trace_file from claude_retry_proxy.cli; create temp
    trace file with entries dated now, 10 days ago, and a malformed line;
    assert return is (2, 1), old entry removed, today+malformed kept, summary printed."""
    print("\n--- Test 28: Start Prunes Old Trace Entries ---")

    from claude_retry_proxy.cli import prune_trace_file

    # Create a temp trace file
    fd, temp_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)

    try:
        now = time.time()
        ten_days_ago = now - 10 * 86400

        now_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        old_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ten_days_ago))

        today_entry = json.dumps({
            "timestamp": now_ts,
            "event": "request",
            "request_id": "test-today",
            "http_status": 200,
            "status": "success",
        })
        old_entry = json.dumps({
            "timestamp": old_ts,
            "event": "request",
            "request_id": "test-old",
            "http_status": 429,
            "status": "failure",
        })
        malformed_line = "not json{"

        with open(temp_path, "w") as f:
            f.write(today_entry + "\n")
            f.write(old_entry + "\n")
            f.write(malformed_line + "\n")

        # Capture stdout
        import io
        saved_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            kept, removed = prune_trace_file(temp_path)
        finally:
            stdout_output = sys.stdout.getvalue()
            sys.stdout = saved_stdout

        # Assert: return value is (2, 1)
        if kept == 2 and removed == 1:
            pass_(f"prune_trace_file returned ({kept}, {removed}) — expected (2, 1)")
        else:
            fail(f"prune_trace_file returned ({kept}, {removed}), expected (2, 1)")

        # Assert: summary line printed
        if "Trace:" in stdout_output:
            pass_("Summary line printed to stdout")
        else:
            fail(f"No summary line on stdout: {stdout_output[:200]}")

        # Assert: file now contains today entry and malformed line but NOT old entry
        with open(temp_path) as f:
            remaining = f.read()

        if now_ts in remaining:
            pass_("Today entry preserved in file")
        else:
            fail("Today entry missing from file after prune")

        if malformed_line in remaining:
            pass_("Malformed line preserved in file")
        else:
            fail("Malformed line missing from file after prune")

        if old_ts not in remaining:
            pass_("Old entry removed from file")
        else:
            fail("Old entry still in file after prune")

        # Verify line count (should be 2: today + malformed)
        lines_after = remaining.strip().split("\n")
        if len(lines_after) == 2:
            pass_(f"File has {len(lines_after)} lines after prune (expected 2)")
        else:
            fail(f"File has {len(lines_after)} lines after prune, expected 2")

    finally:
        try:
            os.unlink(temp_path)
        except OSError:
            pass




# ===========================================================================
# Test Case 28b: Prune Trace File Edge Cases
# ===========================================================================

def test_prune_trace_file_edge_cases():
    """Edge cases for prune_trace_file: file doesn't exist → (0, 0);
    empty file → (0, 0)."""
    print("\n--- Test 28b: Prune Trace File Edge Cases ---")

    from claude_retry_proxy.cli import prune_trace_file

    # Edge case 1: file doesn't exist
    nonexistent = tempfile.mktemp(suffix=".jsonl")
    try:
        kept, removed = prune_trace_file(nonexistent)
        if kept == 0 and removed == 0:
            pass_("prune_trace_file on nonexistent file returns (0, 0)")
        else:
            fail(f"prune_trace_file on nonexistent file returned ({kept}, {removed}), expected (0, 0)")
    finally:
        try:
            os.unlink(nonexistent)
        except OSError:
            pass
        try:
            os.unlink(nonexistent + ".tmp")
        except OSError:
            pass

    # Edge case 2: empty file
    fd, empty_path = tempfile.mkstemp(suffix=".jsonl")
    os.close(fd)
    try:
        kept, removed = prune_trace_file(empty_path)
        if kept == 0 and removed == 0:
            pass_("prune_trace_file on empty file returns (0, 0)")
        else:
            fail(f"prune_trace_file on empty file returned ({kept}, {removed}), expected (0, 0)")
    finally:
        try:
            os.unlink(empty_path)
        except OSError:
            pass




def test_retry_trace_event_enriched():
    """Retry trace events include model, provider, request_id."""
    print("\n--- Test: Retry Trace Event Enriched ---")

    upstream_port = find_free_port()
    proxy_port = find_free_port()
    request_count = [0]
    count_lock = threading.Lock()

    class FlakyTraceHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            content_len = int(self.headers.get("Content-Length", 0))
            if content_len > 0:
                self.rfile.read(content_len)
            with count_lock:
                request_count[0] += 1
                current = request_count[0]
            if current <= 1:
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

    mock_server = http.server.ThreadingHTTPServer(("127.0.0.1", upstream_port), FlakyTraceHandler)
    threading.Thread(target=mock_server.serve_forever, daemon=True).start()
    time.sleep(0.3)

    temp_dir = tempfile.mkdtemp(prefix="proxy_drct_trace_test_")
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {"test-provider": {"url": f"http://127.0.0.1:{upstream_port}", "key": "test-api-key"}}
    config_path = _create_test_config_with_flag(temp_dir, tiers, None)  # no flag
    keys_path = _create_test_keys(temp_dir, vendors)

    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)

    env = os.environ.copy()
    env["PROXY_PORT"] = str(proxy_port)
    env["PROXY_MAX_RETRIES"] = "3"
    env["PROXY_TRACE_FILE"] = trace_file

    proc = subprocess.Popen(
        PROXY_SERVER + ["--port", str(proxy_port), "--config-path", config_path, "--keys-path", keys_path],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True
    )
    _drain_child_stderr(proc)
    if proc.stdin:
        try:
            proc.stdin.write("test-passphrase\n")
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass

    probe_ok = False
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            sock.connect(("127.0.0.1", proxy_port))
            sock.close()
            probe_ok = True
            break
        except (socket.error, ConnectionRefusedError):
            time.sleep(0.1)

    if not probe_ok:
        proc.kill()
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)
        fail("Proxy server failed to start")
        return

    try:
        status, resp_body = _send_proxy_request(proxy_port)
        if status != 200:
            fail(f"Request did not succeed (status={status})")
            return

        # Give the trace a moment to flush
        time.sleep(0.3)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        time.sleep(0.3)

        with open(trace_file) as f:
            entries = [json.loads(line) for line in f if line.strip()]

        retry_events = [e for e in entries if e.get("event") == "retry"]
        if not retry_events:
            fail("No retry trace events found")
            return

        retry = retry_events[0]
        if "model" in retry and "provider" in retry and "request_id" in retry:
            pass_(f"Retry event has model={retry['model']!r}, provider={retry['provider']!r}, request_id={retry['request_id']!r}")
        else:
            fail(f"Retry event missing model/provider/request_id: {retry}")

        if "reason" in retry:
            pass_(f"Retry event has reason={retry['reason']!r}")
        else:
            fail("Retry event missing 'reason'")

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        mock_server.shutdown()
        shutil.rmtree(temp_dir, ignore_errors=True)


# --- extra_request_headers in trace events ---
# (plan 2026-09-06-opencode-session-header)

def _read_request_events(trace_file):
    """Read all 'request' trace events from the trace file."""
    events = []
    if not trace_file or not os.path.exists(trace_file):
        return events
    with open(trace_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") == "request":
                events.append(ev)
    return events


def test_extra_request_headers_in_trace():
    """Request trace events include extra_request_headers (resolved map) for a
    ruled provider, omit it for an unruled provider, and omit it on the
    unknown-model 400 error path (provider None)."""
    print("\n--- Test: extra_request_headers in trace events ---")
    upstream1 = find_free_port()
    upstream2 = find_free_port()
    tiers = {
        "haiku": {"provider": "opencode-go", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "opencode-go", "model": "sonnet"},
        "opus": {"provider": "other", "model": "opaque-model-other"},
    }
    vendors = {
        "opencode-go": {"url": "http://127.0.0.1:{}".format(upstream1), "key": "K-OG"},
        "other": {"url": "http://127.0.0.1:{}".format(upstream2), "key": "K-OTHER"},
    }
    extra = {
        "opencode-go": [
            {"header": "x-opencode-session",
             "from": ["x-claude-code-session-id"],
             "fallback": "request_id"},
        ],
    }
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        tiers, vendors, extra_headers=extra)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # (1) ruled provider 200 with inbound session header
        status, _ = _send_proxy_request(
            proxy_port, headers={"X-Claude-Code-Session-Id": "trace-sess"})
        if status != 200:
            fail("ruled provider request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        ev = [e for e in events
              if e.get("provider") == "opencode-go" and e.get("http_status") == 200]
        if not ev:
            fail("no request trace event for the ruled-provider request")
            return
        ev = ev[-1]
        if ev.get("extra_request_headers") == {"x-opencode-session": "trace-sess"}:
            pass_("ruled provider request event carries extra_request_headers={!r}".format(
                ev.get("extra_request_headers")))
        else:
            fail("expected extra_request_headers={{'x-opencode-session': 'trace-sess'}}, got {!r}".format(
                ev.get("extra_request_headers")))

        # (2) unruled provider request omits the key
        status, _ = _send_proxy_request(
            proxy_port,
            body=json.dumps({"model": "opaque-model-other",
                             "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("unruled provider request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        ev = [e for e in events
              if e.get("provider") == "other" and e.get("http_status") == 200][-1]
        if "extra_request_headers" not in ev:
            pass_("unruled provider request event omits extra_request_headers")
        else:
            fail("expected unruled provider trace to omit extra_request_headers, got {!r}".format(
                ev.get("extra_request_headers")))

        # (3) unknown-model 400 (provider None) omits the key
        status, _ = _send_proxy_request(
            proxy_port,
            body=json.dumps({"model": "zz-not-a-model",
                             "messages": [{"role": "user", "content": "hi"}]}))
        if status != 400:
            fail("unknown model expected 400, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        ev = [e for e in events if e.get("http_status") == 400]
        if not ev:
            fail("no request trace event for the unknown-model 400 path")
            return
        ev = ev[-1]
        if ev.get("provider") is None and "extra_request_headers" not in ev:
            pass_("unknown-model 400 event (provider None) omits extra_request_headers")
        else:
            fail("expected 400 event without extra_request_headers, got provider={!r}, keys={!r}".format(
                ev.get("provider"), sorted(ev.keys())))
    finally:
        cleanup()


def test_trace_includes_key_name_not_payload():
    """Request trace events carry the resolved key *name* for a multi-key tier
    (never the payload); the unknown-model 400 path still delivers the 400
    response with a trace entry that omits the key field; and an EXTRA
    (non-standard) tier routed via reverse model lookup also carries its key
    in the trace (generic re-resolution, no tier whitelist)."""
    print("\n--- Test: Trace Includes Key Name Not Payload ---")
    upstream = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5", "key": "CZ"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5", "key": "SW"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
        "extra": {"provider": "p", "model": "extra-model", "key": "CZ"},
    }
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream),
                     "keys": {"SW": "p1", "CZ": "p2"}}}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # (1) multi-key tier request carries the resolved key name; no payload
        status, _ = _send_proxy_request(proxy_port)
        if status != 200:
            fail("ruled request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        ev = [e for e in events if e.get("provider") == "p" and e.get("http_status") == 200][-1]
        if ev.get("key") == "SW":
            pass_("request trace carries resolved key name SW")
        else:
            fail("expected trace key 'SW', got {!r}".format(ev.get("key")))
        with open(trace_file) as f:
            raw = f.read()
        if "p1" not in raw and "p2" not in raw:
            pass_("trace JSONL contains no key payload strings")
        else:
            fail("trace JSONL leaked a key payload (p1/p2 present)")

        # (2) unknown-model 400: response delivered AND trace entry without key
        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "zz-not-a-model", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 400:
            fail("unknown model expected 400, got {}".format(status))
            return
        pass_("unknown-model request still delivered a 400 response")
        events = _read_request_events(trace_file)
        ev = [e for e in events if e.get("http_status") == 400][-1]
        if "key" not in ev and ev.get("provider") is None:
            pass_("400 trace entry omits the key field (provider None, no crash)")
        else:
            fail("expected 400 event without key, got provider={!r} keys={!r}".format(
                ev.get("provider"), sorted(ev.keys())))

        # (3) extra (non-standard) tier routed via reverse model lookup carries
        #     its key in the trace too (generic re-resolution, no whitelist)
        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "extra-model", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("extra-tier request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        ev = [e for e in events
              if e.get("tier") == "extra" and e.get("http_status") == 200][-1]
        if ev.get("key") == "CZ":
            pass_("extra-tier request trace carries key CZ (generic resolution)")
        else:
            fail("expected extra-tier trace key 'CZ', got tier={!r} key={!r}".format(
                ev.get("tier"), ev.get("key")))
    finally:
        cleanup()


# --- client_user_agent in trace events ---
# (plan 2026-10-21-trace-client-user-agent)

REQUEST_BODY = json.dumps({"model": "sonnet",
                           "messages": [{"role": "user", "content": "hi"}]}).encode()

# The values the docs state for the two server constants (doc/trace-log.html,
# README.md and CLAUDE.md all name 512 and "[proxy: user-agent truncated]").
# Pinned as literals here so a change to the server constants cannot leave the
# prose stale while every test stays green: test_client_user_agent_in_trace
# asserts the pair matches before using the module's own values.
DOCUMENTED_CLIENT_UA_MAX_CHARS = 512
DOCUMENTED_CLIENT_UA_MARKER = "[proxy: user-agent truncated]"


def test_client_user_agent_in_trace():
    """The request entry carries the client User-Agent as received: verbatim
    when short, truncated to exactly 512 characters with a visible marker when
    long, and OMITTED entirely (not null) when absent, empty or whitespace-only.
    The cap is characters, which for latin-1-decoded header values is bytes."""
    print("\n--- Test: client User-Agent in trace events ---")
    import claude_retry_proxy.server as srv
    cap = srv.CLIENT_USER_AGENT_MAX_CHARS
    marker = srv.CLIENT_USER_AGENT_TRUNCATION_MARKER
    # Pin the documented literals: without this, changing the constant to 1024
    # would keep every test green while the three documents still say 512.
    if (cap != DOCUMENTED_CLIENT_UA_MAX_CHARS
            or marker != DOCUMENTED_CLIENT_UA_MARKER):
        fail("the server's client-UA constants ({!r} / {!r}) no longer match the "
             "documented values ({!r} / {!r}); update doc/trace-log.html, "
             "README.md and CLAUDE.md in the same change".format(
                 cap, marker, DOCUMENTED_CLIENT_UA_MAX_CHARS,
                 DOCUMENTED_CLIENT_UA_MARKER))
        return
    pass_("server cap/marker match the documented literals")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), {"p": {"url": "http://127.0.0.1:{}".format(find_free_port()),
                              "key": "K"}})
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        def ua_of(headers):
            """Send one request and return (status, its own request entry).

            The trace write precedes the response on this path:
            `log_trace(trace_entry)` is immediately followed by
            `self._send_response(status, resp_body, resp_headers)`, so
            `events[-1]` is deterministic — but assert the entry count grew by
            exactly one, so a stale read can never pass silently.
            """
            before = len(_read_request_events(trace_file))
            status, _ = _send_proxy_request(proxy_port, headers=headers)
            events = _read_request_events(trace_file)
            if len(events) != before + 1:
                fail("expected exactly one new request entry, {} -> {}".format(
                    before, len(events)))
                return status, None
            return status, events[-1]

        # (a) a short UA is recorded verbatim
        status, ev = ua_of({"User-Agent": "Python-urllib/3.11"})
        if status != 200 or ev is None:
            fail("short-UA request expected 200 + a trace entry, got {}".format(status))
            return
        if ev.get("client_user_agent") != "Python-urllib/3.11":
            fail("expected the UA verbatim, got {!r}".format(ev.get("client_user_agent")))
            return
        pass_("short UA recorded verbatim")

        # (b) no UA -> the key is ABSENT, not null
        status, ev = ua_of({})
        if status != 200 or ev is None:
            fail("no-UA request expected 200 + a trace entry, got {}".format(status))
            return
        if "client_user_agent" not in ev:
            pass_("absent UA omits the key")
        else:
            fail("expected the key to be omitted for a UA-less request, got {!r}".format(
                ev.get("client_user_agent")))
            return

        # (c) empty and whitespace-only UA -> also absent
        for label, sent in (("empty", ""), ("whitespace-only", "   ")):
            status, ev = ua_of({"User-Agent": sent})
            if ev is None or "client_user_agent" in ev:
                fail("{} UA must omit the key, got {!r}".format(
                    label, ev.get("client_user_agent") if ev else None))
                return
        pass_("empty and whitespace-only UA omit the key")

        # (d) an oversize ASCII UA -> exactly the cap, head preserved, marker last
        sent = "A" * (cap + 88)
        status, ev = ua_of({"User-Agent": sent})
        got = (ev or {}).get("client_user_agent")
        if not isinstance(got, str) or len(got) != cap:
            fail("oversize UA must truncate to exactly {} chars, got {!r}".format(
                cap, len(got) if isinstance(got, str) else got))
            return
        if not got.endswith(marker) or got != "A" * (cap - len(marker)) + marker:
            fail("expected head + marker, got {!r}".format(got))
            return
        pass_("oversize ASCII UA truncated to exactly {} chars with the marker".format(cap))

        # (e) an oversize NON-ASCII UA pins the byte bound: 512 chars == 512
        #     latin-1 bytes. http.client sends these as latin-1 bytes, and the
        #     handler decodes them back latin-1, so a 600-char feed must come
        #     back as exactly 512 characters AND 512 bytes.
        status, ev = ua_of({"User-Agent": "é" * (cap + 88)})
        got = (ev or {}).get("client_user_agent")
        if not isinstance(got, str) or len(got) != cap:
            fail("non-ASCII oversize UA must be {} chars, got {!r}".format(
                cap, len(got) if isinstance(got, str) else got))
            return
        if len(got.encode("latin-1")) != cap:
            fail("the cap must be {} latin-1 BYTES, got {}".format(
                cap, len(got.encode("latin-1"))))
            return
        pass_("non-ASCII oversize UA is exactly {} chars == {} latin-1 bytes".format(cap, cap))
    finally:
        cleanup()


def test_client_user_agent_control_characters_stay_one_line():
    """A hostile UA cannot forge a trace line. Control bytes (NUL, ESC, BEL, C1
    CSI) sent through the normal helper, and a literal CRLF injected by a header
    continuation line over a raw socket, must all leave the JSONL file with
    exactly one physical line per entry, parse as JSON, and round-trip to the
    value the client actually sent."""
    print("\n--- Test: client User-Agent — control characters stay one line ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), {"p": {"url": "http://127.0.0.1:{}".format(find_free_port()),
                              "key": "K"}})
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # (a) control bytes that http.client accepts
        hostile = "x\x00y\x1b[31mz\x07w\x9bv"
        status, _ = _send_proxy_request(proxy_port, headers={"User-Agent": hostile})
        if status != 200:
            fail("hostile-UA request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        got = events[-1].get("client_user_agent") if events else None
        if got != hostile:
            fail("control characters must survive verbatim, got {!r}".format(got))
            return
        pass_("NUL / ESC / BEL / C1-CSI survive verbatim in the entry")

        # (b) a literal CRLF via obs-fold, over a raw socket — http.client
        #     refuses to send this, so build the request by hand.
        raw = (b"POST /v1/messages HTTP/1.1\r\n"
               b"Host: 127.0.0.1\r\n"
               b"User-Agent: foldhead\r\n foldtail\r\n"
               b"Content-Type: application/json\r\n"
               b"Content-Length: " + str(len(REQUEST_BODY)).encode() +
               b"\r\n\r\n" + REQUEST_BODY)
        s = socket.create_connection(("127.0.0.1", proxy_port), timeout=10)
        try:
            s.sendall(raw)
            s.recv(65536)
        finally:
            s.close()

        # (c) the file is intact: one physical line per entry, every line parses.
        #     `TraceSink._emit` writes json.dumps(payload) + "\n", so the number
        #     of newlines equals the number of entries -- a raw newline smuggled
        #     in through the UA would show up here as a surplus, and the torn
        #     halves would fail to parse.
        with open(trace_file, "rb") as f:
            raw_bytes = f.read()
        physical = [ln for ln in raw_bytes.split(b"\n") if ln.strip()]
        parsed = []
        for i, ln in enumerate(physical):
            try:
                parsed.append(json.loads(ln))
            except Exception as e:
                fail("physical line {} does not parse as JSON: {}".format(i, e))
                return
        if raw_bytes.count(b"\n") != len(physical):
            fail("entry count and newline count disagree ({} vs {}) — a raw "
                 "newline reached the file".format(raw_bytes.count(b"\n"), len(physical)))
            return
        for i, obj in enumerate(parsed):
            if not isinstance(obj, dict) or "event" not in obj or "timestamp" not in obj:
                fail("physical line {} is not a trace entry: {!r}".format(i, obj))
                return
        folded = [e for e in parsed if str(e.get("client_user_agent", "")).startswith("foldhead")]
        if not folded:
            fail("the obs-fold request produced no request entry")
            return
        if folded[-1].get("client_user_agent") != "foldhead\r\n foldtail":
            fail("expected the folded value with its literal CRLF, got {!r}".format(
                folded[-1].get("client_user_agent")))
            return
        # every line is pure ASCII: json.dumps escapes control chars and non-ASCII
        for i, ln in enumerate(physical):
            try:
                ln.decode("ascii")
            except UnicodeDecodeError:
                fail("physical line {} carries raw non-ASCII bytes — the sink's "
                     "json.dumps no longer escapes them".format(i))
                return
        pass_("obs-fold CRLF escaped; every line parses and is pure ASCII")
    finally:
        cleanup()


def test_client_user_agent_ungated_and_entry_scoped():
    """The field is NOT gated by --all (a normal request carries it while
    request_body does not), it lands on the `request` entry and NOT on
    `mode_dispatch`, and it is absent from the pre-routing 413 entry — whose
    reduced shape is a documented exclusion, not an oversight."""
    print("\n--- Test: client User-Agent — ungated and entry-scoped ---")
    # PROXY_MAX_BODY_SIZE is lowered to its 1024-byte minimum so part (c) can
    # reach the 413 path with a 1.5 KB body; the same idiom as
    # test_trace_logs_oversized_body (tests/test_trace.py:432-436).
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), {"p": {"url": "http://127.0.0.1:{}".format(find_free_port()),
                              "key": "K", "mode": "chat"}},
        extra_env={"PROXY_MAX_BODY_SIZE": "1024"})
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # (a) present on a normal request, with --all off (the default)
        status, _ = _send_proxy_request(proxy_port, headers={"User-Agent": "gated/probe"})
        if status != 200:
            fail("chat-mode request expected 200, got {}".format(status))
            return
        events = _read_request_events(trace_file)
        if not events:
            fail("no request trace entry")
            return
        ev = events[-1]
        if ev.get("client_user_agent") != "gated/probe":
            fail("the field must be present without --all, got {!r}".format(
                ev.get("client_user_agent")))
            return
        if "request_body" in ev:
            fail("this test assumes --all is OFF; request_body is present")
            return
        pass_("present without --all (and request_body correctly absent)")

        # (b) the mode_dispatch event for the same request does NOT carry it
        dispatches = _trace_events_named(trace_file, "mode_dispatch")
        if not dispatches:
            fail("chat mode produced no mode_dispatch event")
            return
        if any("client_user_agent" in d for d in dispatches):
            fail("mode_dispatch must not carry the field")
            return
        pass_("mode_dispatch carries no client_user_agent")

        # (c) the pre-routing 413 entry omits it (documented exclusion).
        #     The body must exceed the lowered 1024-byte cap; 1500 does.
        huge = json.dumps({"model": "sonnet",
                           "messages": [{"role": "user", "content": "x" * 1500}]}).encode()
        import http.client as _hc
        conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        conn.request("POST", "/v1/messages", body=huge,
                     headers={"Content-Type": "application/json",
                              "User-Agent": "oversize/probe"})
        resp = conn.getresponse()
        resp.read()
        conn.close()
        if resp.status != 413:
            fail("expected 413 for an oversized body, got {}".format(resp.status))
            return
        # The 413 path RESPONDS first and writes its trace entry second, so a
        # client that returns as soon as the response lands can outrun the
        # write. Poll for the 413 entry ITSELF under a deadline:
        # `_wait_for_trace_events(trace_file, "request")` returns as soon as ANY
        # request event exists -- part (a) already wrote one -- so it would
        # return immediately and never wait for this entry.
        deadline = time.time() + 5.0
        while True:
            ev413 = [e for e in _read_request_events(trace_file)
                     if e.get("http_status") == 413]
            if ev413 or time.time() >= deadline:
                break
            time.sleep(0.05)
        if not ev413:
            fail("no 413 request entry in the trace")
            return
        if "client_user_agent" in ev413[-1]:
            fail("the 413 entry must omit the field — its absence is documented; "
                 "if this is deliberate, update doc/trace-log.html and this test together")
            return
        pass_("413 entry omits the field, as documented")
    finally:
        cleanup()


def test_client_user_agent_duplicate_headers_match_forwarded():
    """With more than one User-Agent header, the traced value names the line the
    forwarding path actually sends. `do_POST` hands `forward_request` a plain
    dict built from `self.headers.items()`, which keeps the LAST value per
    distinct key, and `http.client` then sends that dict in order: same-cased
    duplicates reach the upstream as ONE line carrying the second value, and
    differently-cased ones as TWO lines. The entry records the last of them --
    never the first, which for same-cased duplicates the upstream never received.

    Duplicate headers cannot be sent by `http.client`, so these go over a raw
    socket, as the obs-fold case above already does."""
    print("\n--- Test: client User-Agent — duplicates match what was forwarded ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), {"p": {"url": "http://127.0.0.1:{}".format(find_free_port()),
                              "key": "K"}})
    if proc is None:
        fail("Failed to set up test")
        return

    def raw_ua_request(pairs):
        """POST REQUEST_BODY with the given User-Agent header lines, by hand."""
        lines = [b"POST /v1/messages HTTP/1.1",
                 b"Host: 127.0.0.1",
                 b"Content-Type: application/json",
                 b"Content-Length: " + str(len(REQUEST_BODY)).encode()]
        for k, v in pairs:
            lines.append(("{}: {}".format(k, v)).encode("latin-1"))
        raw = b"\r\n".join(lines) + b"\r\n\r\n" + REQUEST_BODY
        s = socket.create_connection(("127.0.0.1", proxy_port), timeout=15)
        try:
            s.sendall(raw)
            s.recv(65536)
        finally:
            s.close()

    try:
        cases = (
            # (label, header lines to send, how many UA lines must reach upstream)
            ("same-cased duplicates", [("User-Agent", "one"),
                                       ("User-Agent", "two")], 1),
            ("mixed-cased duplicates", [("User-Agent", "one"),
                                        ("user-agent", "two")], 2),
            ("interleaved casings", [("User-Agent", "a"), ("user-agent", "b"),
                                     ("User-Agent", "c")], 2),
        )
        for _label, pairs, _n in cases:
            raw_ua_request(pairs)

        # Each raw request completes before the next is sent, and this path
        # writes the trace entry BEFORE the response (log_trace precedes
        # _send_response), so the last len(cases) entries are these requests.
        entries = _read_request_events(trace_file)[-len(cases):]
        reqs = mock_servers["p"]["requests"][-len(cases):]
        if len(entries) != len(cases) or len(reqs) != len(cases):
            fail("expected {} request entries and {} upstream requests, got {} and {}"
                 .format(len(cases), len(cases), len(entries), len(reqs)))
            return
        for i, (label, _pairs, n_lines) in enumerate(cases):
            wire = ((reqs[i].get("headers") or {}).get("user-agent"))
            if wire is None or len(wire) != n_lines:
                fail("{}: expected {} user-agent line(s) at the upstream, got {!r}"
                     .format(label, n_lines, wire))
                return
            traced = entries[i].get("client_user_agent")
            if traced != wire[-1]:
                fail("{}: the entry records {!r} but the upstream received {!r} — the "
                     "traced value must name the UA that was forwarded".format(
                         label, traced, wire))
                return
        pass_("duplicate User-Agent headers: the traced value is the last line forwarded")
    finally:
        cleanup()


# --- Sink I/O failure guards (plan 2026-09-10-guard-trace-state-sinks) ---
#
# The trace and state sinks must never raise into their callers: a trace-write
# OSError inside the retry loop's `except (socket.error, ConnectionError,
# OSError)` clause would be misread as a connection error and re-issue the
# upstream POST.

class _FastTime(object):
    """Delegates to the real time module, but shortens sleep().

    heartbeat_loop sleeps a hardcoded 30s with no env override; this keeps the
    heartbeat tests from stalling the suite.
    """
    def sleep(self, _seconds):
        time.sleep(0.02)

    def __getattr__(self, name):
        return getattr(time, name)


class _FailingStderr(object):
    """A stderr whose write() raises OSError(28), like a full disk.

    The server's stderr is a file on the same volume as the state file
    (cli.py -> ~/.claude/proxy/proxy-stderr.log), so an ENOSPC condition breaks
    the sink write and the warning print together.
    """
    encoding = "utf-8"

    def write(self, _s):
        raise OSError(28, "No space left on device")

    def flush(self):
        pass

    def close(self):
        pass

    def isatty(self):
        return False


def test_sink_failure_does_not_drop_response():
    """A failing trace sink must not drop an otherwise successful response, nor
    make the retry loop re-issue the upstream POST.

    The sink is blocked *at runtime* — the healthy trace file is replaced by a
    directory after startup — because startup itself fails fast on an
    unwritable trace path, so runtime degradation is only observable on a proxy
    that started cleanly.
    """
    print("\n--- Test: Sink Failure Does Not Drop Response ---")

    upstream = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream), "key": "K"}}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_mode_proxy(_mode_tiers(), vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # Block the trace sink: the path must exist and be a directory. On
        # Windows open() raises PermissionError; on POSIX IsADirectoryError —
        # both OSError subclasses.
        os.remove(trace_file)
        os.mkdir(trace_file)

        status, body = _send_proxy_request(proxy_port)
        if status == 200:
            pass_("client received 200 despite the failing trace sink")
        else:
            fail("expected 200 with a failing trace sink, got {} ({!r})".format(
                status, body[:200]))

        reqs = mock_servers["p"]["requests"]
        if len(reqs) == 1:
            pass_("upstream received exactly 1 request (no retry misclassification)")
        else:
            fail("expected exactly 1 upstream request, got {} — a trace-write "
                 "failure was misread as a connection error".format(len(reqs)))
    finally:
        cleanup()


def test_heartbeat_survives_failed_state_write():
    """The heartbeat thread survives a failing state write.

    Before the guard, an OSError escaping write_state propagated out of
    heartbeat_loop and killed the thread permanently — proxy-state.json then
    stopped updating for the rest of the process's life. This runs the real
    heartbeat_loop with its 30s sleep shortened, blocks the state path at
    runtime, and asserts the thread is still alive and that the obstruction
    clears on the next cycle.

    Scope is survival and recovery only. The state file's field *values* are
    asserted by test_heartbeat_preserves_state (tests/test_config_keys.py); a
    presence-only re-check here would be a strictly weaker copy of it.
    """
    print("\n--- Test: Heartbeat Survives Failed State Write ---")

    import claude_retry_proxy.server as srv
    import claude_retry_proxy.runtime_state as runtime_state
    from claude_retry_proxy import sinks

    root = tempfile.mkdtemp(prefix="proxy_hb_blocked_")
    blocked = os.path.join(root, "state.json")
    os.mkdir(blocked)

    # The state sink is redirected through configure(); the fresh health keeps
    # this test's failure episode off the process-wide reporter that later
    # tests share. Both are restored in the finally block.
    prev_health = sinks._health
    prev_state_path = sinks._state._path
    saved = (runtime_state._startup_state, runtime_state._shutting_down, runtime_state.time)
    sinks.configure(state_path=blocked, health=sinks._SinkHealth())
    runtime_state._startup_state = {
        "pid": 12345,
        "port": 8080,
        "started_at": "2026-09-10T00:00:00Z",
        "owner_pid": 54321,
        "last_heartbeat": "2026-09-10T00:00:00Z",
        "last_request_at": "2026-09-10T00:00:00Z",
    }
    runtime_state._shutting_down = False
    runtime_state.time = _FastTime()

    thread = None
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf):
            thread = threading.Thread(target=runtime_state.heartbeat_loop, daemon=True)
            thread.start()

            deadline = time.time() + 5
            while (time.time() < deadline
                   and "state sink write failed" not in buf.getvalue()):
                time.sleep(0.02)
            if thread.is_alive():
                pass_("heartbeat thread alive after a failing state write")
            else:
                fail("heartbeat thread died on a failing state write")

            # Clear the obstruction; the next cycle should succeed.
            for _ in range(50):
                try:
                    os.rmdir(blocked)
                    break
                except OSError:
                    time.sleep(0.05)
            deadline = time.time() + 5
            while time.time() < deadline and not os.path.exists(blocked):
                time.sleep(0.02)

            runtime_state._shutting_down = True
            thread.join(timeout=5)

        if os.path.exists(blocked):
            pass_("state file rewritten after the obstruction was cleared")
        else:
            fail("state file was not rewritten after the obstruction was cleared")

        if "resumed" in buf.getvalue():
            pass_("recovery notice emitted for the state sink")
        else:
            fail("no recovery notice after the state sink recovered")
    finally:
        runtime_state._shutting_down = True
        if thread is not None:
            thread.join(timeout=5)
        runtime_state._startup_state, runtime_state._shutting_down, runtime_state.time = saved
        sinks.configure(state_path=prev_state_path, health=prev_health)
        shutil.rmtree(root, ignore_errors=True)


def test_sink_emission_survives_failing_stderr():
    """The guard's own warning/recovery emission must not raise.

    The motivating fault: the server's stderr is a file on the same volume as
    the state file, so a full disk breaks the sink write and the warning print
    together. Before Step 4 the emission escaped the guard — log_trace and
    write_state raised anyway, and a real heartbeat_loop thread died, which is
    the original harm returning through the reporting path.
    """
    print("\n--- Test: Sink Emission Survives Failing stderr ---")

    import claude_retry_proxy.server as srv
    import claude_retry_proxy.runtime_state as runtime_state
    from claude_retry_proxy import sinks

    root = tempfile.mkdtemp(prefix="proxy_stderr_fail_")
    good_state = os.path.join(root, "state.json")
    blocked_state = os.path.join(root, "state-is-a-directory")
    blocked_trace = os.path.join(root, "trace-is-a-directory")
    os.mkdir(blocked_state)
    os.mkdir(blocked_trace)

    # Redirect the process-wide sinks through configure(), with a fresh health
    # that keeps the DEFAULT stderr report: a capturing report would make the
    # "must not raise while stderr is broken" assertion vacuous.
    prev_health = sinks._health
    prev_trace_path = sinks._trace._path
    prev_state_path = sinks._state._path
    saved = (runtime_state._startup_state, runtime_state._shutting_down, runtime_state.time, sys.stderr)
    health = sinks._SinkHealth()
    sinks.configure(trace_path=blocked_trace, state_path=blocked_state,
                    health=health)
    thread = None
    try:
        sys.stderr = _FailingStderr()

        # (1) Blocked trace path — the sink fails AND the warning print fails.
        try:
            result = srv.log_trace({"event": "stderr_fail_probe"})
            if result is False:
                pass_("log_trace returned False without raising")
            else:
                fail("log_trace returned {!r}, expected False".format(result))
        except Exception as e:
            fail("log_trace raised with a failing stderr: {!r}".format(e))

        # (2) Success path — the recovery emission cannot raise either.
        sinks.configure(state_path=good_state)
        try:
            result = srv.write_state({"pid": 1})
            if result is True:
                pass_("write_state returned True without raising (good path)")
            else:
                fail("write_state returned {!r}, expected True".format(result))
        except Exception as e:
            fail("write_state raised with a failing stderr: {!r}".format(e))

        # (3) Blocked state path — fails and opens a reportable episode.
        sinks.configure(state_path=blocked_state)
        try:
            result = srv.write_state({"pid": 1})
            if result is False:
                pass_("write_state returned False without raising (blocked path)")
            else:
                fail("write_state returned {!r}, expected False".format(result))
        except Exception as e:
            fail("write_state raised with a failing stderr: {!r}".format(e))

        # (4) Closing the open episode must not raise.
        try:
            health.success("state")
            pass_("the health reporter's success() did not raise")
        except Exception as e:
            fail("health.success() raised with a failing stderr: {!r}".format(e))

        # (5) A real heartbeat thread survives the whole condition.
        runtime_state._startup_state = {
            "pid": 12345,
            "port": 8080,
            "started_at": "2026-09-10T00:00:00Z",
            "owner_pid": 54321,
            "last_heartbeat": "2026-09-10T00:00:00Z",
            "last_request_at": "2026-09-10T00:00:00Z",
        }
        runtime_state._shutting_down = False
        runtime_state.time = _FastTime()
        thread = threading.Thread(target=runtime_state.heartbeat_loop, daemon=True)
        thread.start()
        time.sleep(1.0)
        alive = thread.is_alive()
        runtime_state._shutting_down = True
        thread.join(timeout=5)
        if alive:
            pass_("heartbeat thread survived failing writes with a failing stderr")
        else:
            fail("heartbeat thread died — the guard's own emission raised")
    finally:
        runtime_state._shutting_down = True
        if thread is not None:
            thread.join(timeout=5)
        runtime_state._startup_state, runtime_state._shutting_down, runtime_state.time, sys.stderr = saved
        sinks.configure(trace_path=prev_trace_path, state_path=prev_state_path,
                        health=prev_health)
        shutil.rmtree(root, ignore_errors=True)


def test_best_effort_stderr_wrapper():
    """_BestEffortStderr makes a failing stderr stream non-raising.

    Runtime diagnostics — server.py's own and, on the forward path,
    forwarder.py's — include several inside the retry loop's try block (the
    loop lives in forwarder.py's `_forward_request_impl`). An OSError from one
    of those prints is read by the loop's
    `except (httpx2.RequestError, httpx2.StreamError, OSError)` clause as a
    connection error, so guarding the stream covers every present and future
    print site.
    """
    print("\n--- Test: Best-Effort stderr Wrapper ---")

    import claude_retry_proxy.server as srv

    # (1) A raising stream: write returns a length instead of raising.
    w = srv._BestEffortStderr(_FailingStderr())
    try:
        result = w.write("hello")
        if result == 5:
            pass_("write over a raising stream returned len(data)=5, no raise")
        else:
            fail("write returned {!r}, expected 5".format(result))
    except Exception as e:
        fail("write raised out of the wrapper: {!r}".format(e))

    # (1b) The failure return is total: a payload with no __len__ must not turn
    # the swallowed write failure into a TypeError escaping the wrapper.
    try:
        result = w.write(42)
        if result == 0:
            pass_("write(42) over a raising stream returned 0, no TypeError")
        else:
            fail("write(42) returned {!r}, expected 0".format(result))
    except Exception as e:
        fail("write(42) raised out of the wrapper: {!r}".format(e))

    # (2) flush over the raising stream is swallowed.
    try:
        w.flush()
        pass_("flush over a raising stream is silent")
    except Exception as e:
        fail("flush raised out of the wrapper: {!r}".format(e))

    # (3) Attribute access delegates to the wrapped stream.
    inner = _FailingStderr()
    w2 = srv._BestEffortStderr(inner)
    if w2.encoding == "utf-8":
        pass_("`encoding` delegates to the wrapped stream: {!r}".format(w2.encoding))
    else:
        fail("`encoding` did not delegate, got {!r}".format(getattr(w2, "encoding", None)))
    try:
        if w2.isatty() is False:
            pass_("`isatty()` delegates to the wrapped stream")
        else:
            fail("`isatty()` did not delegate")
    except Exception as e:
        fail("`isatty()` raised instead of delegating: {!r}".format(e))

    # (4) A healthy wrapped stream still receives the text.
    healthy = io.StringIO()
    w3 = srv._BestEffortStderr(healthy)
    w3.write("delegated text")
    if healthy.getvalue() == "delegated text":
        pass_("healthy wrapped stream receives the text")
    else:
        fail("healthy stream got {!r}".format(healthy.getvalue()))


ALL_TESTS = [
    ("start-prunes-old-trace-entries", test_start_prunes_old_trace_entries),
    ("prune-trace-file-edge-cases", test_prune_trace_file_edge_cases),
    ("trace-markers", test_trace_markers),
    ("trace-logs-oversized-body", test_trace_logs_oversized_body),
    ("relative-log-path", test_relative_log_path),
    ("retry-trace-event-enriched", test_retry_trace_event_enriched),
    ("extra-request-headers-in-trace", test_extra_request_headers_in_trace),
    ("trace-includes-key-name-not-payload", test_trace_includes_key_name_not_payload),
    ("sink-failure-does-not-drop-response", test_sink_failure_does_not_drop_response),
    ("heartbeat-survives-failed-state-write", test_heartbeat_survives_failed_state_write),
    ("sink-emission-survives-failing-stderr", test_sink_emission_survives_failing_stderr),
    ("best-effort-stderr-wrapper", test_best_effort_stderr_wrapper),
    ("client-user-agent-in-trace", test_client_user_agent_in_trace),
    ("client-user-agent-control-characters-stay-one-line",
     test_client_user_agent_control_characters_stay_one_line),
    ("client-user-agent-ungated-and-entry-scoped",
     test_client_user_agent_ungated_and_entry_scoped),
    ("client-user-agent-duplicate-headers-match-forwarded",
     test_client_user_agent_duplicate_headers_match_forwarded),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_trace")
