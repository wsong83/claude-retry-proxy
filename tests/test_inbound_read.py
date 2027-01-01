"""Bounded inbound reads: the body helper, the read wrapper, and their callers.

Plans 2026-12-08-inbound-read-bounds and 2026-12-08-inbound-header-read-bound
(tester lane). Families:

  - Body-helper units (socketpair, in-process): the zero-length short circuit, a
    prompt read, a stalled read converted to ``None``, previous-timeout
    preservation, a partial-then-stall read, and a FIN short read that stays
    bytes (the caller's body parse rejects it downstream, unchanged).
  - Read-wrapper units (socketpair/TCP, in-process): a silent peer's readline
    timing out with the previous timeout restored and exactly one
    ``inbound_header_timeout`` event traced; a line arriving inside the bound
    returning with no event; the REAL nesting shape (``read_body_bounded``
    driven over the wrapped reader) returning ``None`` with the wrapper's event
    suppressed; bytes sent before the read served buffered (no event); a failed
    timeout restore never masking the read's outcome on either path; delegation
    to the inner reader with the missing-slot recursion guard; and a connection
    reset propagating unchanged with no timeout event.
  - Spawn stall tests (body): a client that sends complete headers with a legal
    declared body and then sends no body bytes is answered ``408`` within the
    bound on the main request path (Anthropic envelope) and on the admin
    switch branch (flat ``{"error","code"}`` pair) — each followed by a health
    check proving the worker was released and the surface still works.
  - Spawn stall tests (header phase): a silent connect and a partial request
    line are each released (EOF within the ceiling) with the
    ``inbound_header_timeout`` event traced; three concurrent silent connects
    are released independently; and a complete request asking for keep-alive
    still closes promptly after ONE response with no timeout event — the
    single-request-per-connection pin guarding the suppression precondition.
  - Flowing-body control: an honest client delivering its body in chunks
    inside the bound is unaffected (200), so the bound cannot trip a
    legitimate sender.

The spawn tests pin ``PROXY_READ_TIMEOUT`` to its validation floor (10 s, the
shortest legal bound), so each stall costs about that long — that is the bound
itself, not a regression.

The wrapper unit cases that assert event counts each configure the process
trace sink on a FRESH per-case file (and restore the previous sink pair in
``finally``): standalone the sinks start unconfigured, so a "no event"
assertion would otherwise be vacuous, and a shared file would let one case's
event count another's.

Import order is load-bearing: ``_harness`` must be imported before any
``claude_retry_proxy`` import. ``settings.py`` binds the ``PROXY_*`` runtime
paths at import, and only the harness redirects them away from the live
``~/.claude`` files. ``scripts/check_spawn_isolation.py`` scans
``tmp/verification``, not ``tests/``, so it cannot substitute for this
ordering; compliance here is by construction.

Part of the claude-retry-proxy suite; runnable standalone.
"""
from _harness import (
    _admin_claim,
    _admin_post,
    _mode_tiers,
    _send_proxy_request,
    _start_mode_proxy,
    _trace_events_named,
    _wait_for_trace_events,
    fail,
    find_free_port,
    pass_,
    run_cli,
)
import json
import os
import shutil
import socket
import struct
import tempfile
import threading
import time
import types

from claude_retry_proxy import sinks
from claude_retry_proxy.inbound_read import arm_inbound_reads, read_body_bounded
from claude_retry_proxy.settings import SETTINGS


# The env floor of PROXY_READ_TIMEOUT (settings.py clamps 10-600); the spawn
# tests arm the shortest legal bound so one stall costs ~10 s.
READ_TIMEOUT_FLOOR = 10
# Generous ceiling for the 408 to arrive. The design property is the worker
# release, not exact timing — the lower bound is asserted separately.
RESPONSE_CEILING_SECONDS = 30
# Bound used by the in-process timeout units: short enough to keep the module
# fast, long enough that an eager return cannot be mistaken for the bound.
UNIT_TIMEOUT_SECONDS = 0.3


def _pair_handler(connection_timeout=None):
    """A handler double over one end of a socketpair, plus the peer end.

    The production shape read_body_bounded touches: ``connection`` is the
    socket it arms, ``rfile`` the buffered reader it reads from.
    """
    conn, peer = socket.socketpair()
    if connection_timeout is not None:
        conn.settimeout(connection_timeout)
    handler = types.SimpleNamespace(
        connection=conn, rfile=conn.makefile("rb"))
    return handler, conn, peer


def _close_pair(handler, conn, peer):
    """Close the reader wrapper and both ends; a double close is harmless."""
    for obj in (handler.rfile, conn, peer):
        try:
            obj.close()
        except OSError:
            pass


def _wrapped_handler(peer_address=("127.0.0.1", 54321)):
    """A handler double whose rfile is the arming wrapper, plus the peer end.

    The production shape the wrapper touches: ``connection`` is the socket it
    arms and reports timeouts on, ``client_address`` the peer it traces. Built
    in two steps — the stub must exist (carrying ``connection``) before the
    wrapper is constructed, because the wrapper needs the handler reference.
    """
    conn, peer = socket.socketpair()
    stub = types.SimpleNamespace(connection=conn, client_address=peer_address)
    stub.rfile = arm_inbound_reads(conn.makefile("rb"), stub)
    return stub, conn, peer


def _fresh_trace_sink():
    """Configure the process trace sink on a fresh per-case file.

    Returns ``(trace_path, restore)``. Standalone the sinks start unconfigured
    (``log_trace`` fails silently), so a "no event" assertion would be vacuous
    without this; a per-case file keeps one case's event count out of another's.
    ``restore`` rebinds the previous sink pair and removes the temp directory.
    """
    root = tempfile.mkdtemp(prefix="proxy_inbound_read_trace_")
    trace_path = os.path.join(root, "trace.jsonl")
    saved = (sinks._trace, sinks._state, sinks._health)
    sinks.configure(trace_path=trace_path)

    def restore():
        sinks._trace, sinks._state, sinks._health = saved
        shutil.rmtree(root, ignore_errors=True)

    return trace_path, restore


def _timeout_events(trace_path):
    """The ``inbound_header_timeout`` events in one case's trace file."""
    return _trace_events_named(trace_path, "inbound_header_timeout")


class _RestoreFailConnection:
    """Connection double whose arm succeeds and whose restore raises OSError.

    The wrapper calls ``settimeout`` twice per read (arm, then restore); the
    second call raises to exercise the "a failed restore never masks the read
    result" guard.
    """

    def __init__(self, sock):
        self._sock = sock
        self._settimeout_calls = 0

    def gettimeout(self):
        return self._sock.gettimeout()

    def settimeout(self, value):
        self._settimeout_calls += 1
        if self._settimeout_calls > 1:
            raise OSError("simulated restore failure")
        self._sock.settimeout(value)


def _connect_read_to_eof(port, send_bytes=b"", ceiling=RESPONSE_CEILING_SECONDS):
    """Connect to the proxy, optionally send bytes, then read until it closes.

    Returns ``(raw, elapsed)``. ``raw`` is ``b""`` on a clean close and
    ``None`` when the ceiling elapsed with the connection still open — the
    unarmed-server shape, where the worker stays pinned and the client would
    wait forever. Sending nothing (the default) is the silent-connect case.
    """
    sock = socket.create_connection(("127.0.0.1", port), timeout=ceiling)
    try:
        start = time.time()
        if send_bytes:
            sock.sendall(send_bytes)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks), time.time() - start
    except socket.timeout:
        return None, time.time() - start
    finally:
        sock.close()


def _start_stall_proxy():
    """Spawn a proxy whose inbound read bound sits at the env floor."""
    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port),
                     "key": "K"}}
    return _start_mode_proxy(
        _mode_tiers(), vendors,
        extra_env={"PROXY_READ_TIMEOUT": str(READ_TIMEOUT_FLOOR)})


def _stalled_exchange(port, request_bytes, ceiling=RESPONSE_CEILING_SECONDS):
    """Send headers only, then read the proxy's answer to connection close.

    Returns (raw_response_bytes, elapsed_seconds); raw is b"" when the peer
    closed without answering.
    """
    sock = socket.create_connection(("127.0.0.1", port), timeout=ceiling)
    try:
        start = time.time()
        sock.sendall(request_bytes)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks), time.time() - start
    finally:
        sock.close()


def _http_status(raw):
    """The integer status of a raw HTTP response, or None when unparsable."""
    line = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    parts = line.split(" ")
    if len(parts) < 2:
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


def _response_body(raw):
    """The bytes after the header/body separator (b"" when absent)."""
    marker = raw.find(b"\r\n\r\n")
    return raw[marker + 4:] if marker != -1 else b""


def _request_entries(trace_file, path):
    """Trace `request` entries for one path, in file order."""
    return [e for e in _trace_events_named(trace_file, "request")
            if e.get("path") == path]


def test_inbound_read_zero_length_short_circuits():
    """A non-positive declared length reads nothing and arms no timeout.

    The helper returns b"" before touching the connection, so a request with
    no body never pays the bound (and never disturbs a previously set
    socket timeout on the shared pair).
    """
    print("\n--- Test: read_body_bounded — zero length ---")
    handler, conn, peer = _pair_handler()
    try:
        for length in (0, -1):
            out = read_body_bounded(handler, length)
            if out != b"":
                fail("length {}: expected b\"\", got {!r}".format(length, out))
                return
        if conn.gettimeout() is not None:
            fail("the connection timeout was touched for a zero-length read: "
                 "{!r}".format(conn.gettimeout()))
            return
        pass_("b\"\" for 0 and -1, connection timeout untouched (None)")
    finally:
        _close_pair(handler, conn, peer)


def test_inbound_read_prompt_body_returned():
    """A body already on the socket is returned verbatim, timeout restored."""
    print("\n--- Test: read_body_bounded — prompt body ---")
    handler, conn, peer = _pair_handler()
    try:
        peer.sendall(b"hello")
        out = read_body_bounded(handler, 5)
        if out != b"hello":
            fail("expected b\"hello\", got {!r}".format(out))
            return
        if conn.gettimeout() is not None:
            fail("the previous timeout (None) was not restored, got {!r}".format(
                conn.gettimeout()))
            return
        pass_("declared bytes returned; connection timeout restored to None")
    finally:
        _close_pair(handler, conn, peer)


def test_inbound_read_stall_returns_none():
    """No body byte within the bound returns None — the caller's 408 marker.

    SETTINGS.read_timeout is mutated in place (the ProxySettings test
    contract) and restored in finally.
    """
    print("\n--- Test: read_body_bounded — stalled read ---")
    saved = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    handler, conn, peer = _pair_handler()
    try:
        start = time.time()
        out = read_body_bounded(handler, 5)
        elapsed = time.time() - start
        if out is not None:
            fail("a stalled read must return None, got {!r}".format(out))
            return
        if elapsed < UNIT_TIMEOUT_SECONDS * 0.5:
            fail("returned None after {:.3f}s — too early for the "
                 "{}s bound".format(elapsed, UNIT_TIMEOUT_SECONDS))
            return
        if elapsed >= 2.0:
            fail("the bound did not fire promptly: None after {:.1f}s".format(
                elapsed))
            return
        if conn.gettimeout() is not None:
            fail("the timeout was not restored after a timeout outcome: "
                 "{!r}".format(conn.gettimeout()))
            return
        pass_("None after {:.2f}s; connection timeout restored to None".format(
            elapsed))
    finally:
        SETTINGS.read_timeout = saved
        _close_pair(handler, conn, peer)


def test_inbound_read_restores_previous_timeout():
    """A pre-set socket timeout survives a successful bounded read."""
    print("\n--- Test: read_body_bounded — previous timeout preserved ---")
    handler, conn, peer = _pair_handler(connection_timeout=7)
    try:
        peer.sendall(b"ab")
        out = read_body_bounded(handler, 2)
        if out != b"ab":
            fail("expected b\"ab\", got {!r}".format(out))
            return
        if conn.gettimeout() != 7:
            fail("the previous 7 s timeout was not restored, got {!r}".format(
                conn.gettimeout()))
            return
        pass_("body returned; the 7 s timeout is back on the connection")
    finally:
        _close_pair(handler, conn, peer)


def test_inbound_read_partial_then_stall_returns_none():
    """Bytes short of the declared length plus silence is still a timeout.

    The partial body is discarded with the None marker — the caller answers
    408 rather than parsing a truncated body.
    """
    print("\n--- Test: read_body_bounded — partial then stall ---")
    saved = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    handler, conn, peer = _pair_handler()
    try:
        peer.sendall(b"xy")
        out = read_body_bounded(handler, 10)
        if out is not None:
            fail("a partial-then-stalled body must return None, got {!r}".format(
                out))
            return
        if conn.gettimeout() is not None:
            fail("the timeout was not restored, got {!r}".format(
                conn.gettimeout()))
            return
        pass_("2 of 10 bytes then silence -> None; timeout restored")
    finally:
        SETTINGS.read_timeout = saved
        _close_pair(handler, conn, peer)


def test_inbound_read_fin_short_read_returns_bytes():
    """A peer FIN is a short read, not a timeout — unchanged from today.

    The helper returns what arrived; the caller's body parse rejects the
    truncated body downstream. Keeping this a short read (and not None)
    pins that the bound did not change EOF handling.
    """
    print("\n--- Test: read_body_bounded — FIN short read ---")
    handler, conn, peer = _pair_handler()
    try:
        peer.sendall(b"xyz")
        peer.close()
        out = read_body_bounded(handler, 10)
        if out != b"xyz":
            fail("a peer FIN must yield the bytes received, got {!r}".format(out))
            return
        pass_("FIN after 3 of 10 bytes returns the 3 bytes (not None)")
    finally:
        _close_pair(handler, conn, peer)


def test_inbound_body_read_timeout_main_path():
    """A stalled declared body on the main path is answered 408 and released.

    The request declares 16 bytes and sends none: before the bound the
    worker blocked on the read forever. The 408 carries the Anthropic
    envelope (api_error / inbound_body_timeout — proxy detail lives in
    error.code) and a tier-less request trace entry mirroring the
    pre-routing 413 shape, with a measured latency. The health check
    afterwards proves the worker thread was released.
    """
    print("\n--- Test: Inbound Body Read Timeout — Main Path ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        request = (
            b"POST /v1/messages HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: 16\r\n"
            b"\r\n")
        raw, elapsed = _stalled_exchange(proxy_port, request)
        status = _http_status(raw)
        if status != 408:
            fail("a stalled declared body must be answered 408, got status "
                 "{!r} after {:.1f}s ({!r})".format(
                     status, elapsed,
                     raw.split(b"\r\n", 1)[0][:120]))
            return
        if elapsed > RESPONSE_CEILING_SECONDS:
            fail("the 408 arrived after {:.1f}s, past the {:.0f}s "
                 "ceiling".format(elapsed, RESPONSE_CEILING_SECONDS))
            return
        if elapsed < READ_TIMEOUT_FLOOR - 2:
            fail("the 408 arrived after {:.1f}s — before the armed {}s bound "
                 "could have elapsed".format(elapsed, READ_TIMEOUT_FLOOR))
            return
        pass_("408 answered after {:.1f}s (bound {}s)".format(
            elapsed, READ_TIMEOUT_FLOOR))

        try:
            data = json.loads(_response_body(raw))
        except Exception as e:
            fail("the 408 body is not JSON: {} ({!r})".format(
                e, _response_body(raw)[:200]))
            return
        err = data.get("error")
        if not isinstance(err, dict):
            fail("the 408 must carry the Anthropic envelope, got {!r}".format(
                data))
            return
        if err.get("type") != "api_error" or err.get("code") != "inbound_body_timeout":
            fail("expected api_error / inbound_body_timeout, got {!r} / "
                 "{!r}".format(err.get("type"), err.get("code")))
            return
        if not data.get("request_id"):
            fail("the 408 envelope carries no request_id: {!r}".format(data))
            return
        pass_("408 body: api_error / inbound_body_timeout with a request_id")

        entries = _request_entries(trace_file, "/v1/messages")
        stalled = [e for e in entries if e.get("http_status") == 408]
        if len(stalled) != 1:
            fail("expected exactly one trace request entry with http_status "
                 "408, got {}".format([(e.get("path"), e.get("http_status"))
                                       for e in entries]))
            return
        ev = stalled[0]
        if ev.get("model") != "unknown" or ev.get("status") != "failure":
            fail("the 408 trace entry must mirror the pre-routing shape "
                 "(model 'unknown', status 'failure'), got {!r}".format(ev))
            return
        latency = ev.get("total_latency_sec")
        if not isinstance(latency, (int, float)) or latency < READ_TIMEOUT_FLOOR - 2:
            fail("the 408 trace entry's total_latency_sec must be the measured "
                 "read time, got {!r}".format(latency))
            return
        pass_("trace: one tier-less 408 request entry, total_latency_sec "
              "{:.1f}".format(latency))

        status, body = _send_proxy_request(proxy_port)
        if status != 200:
            fail("the proxy is unhealthy after the 408: a normal request "
                 "returned {} ({!r})".format(status, body[:200]))
            return
        pass_("health: a normal /v1/messages request still returns 200")
    finally:
        cleanup()


def test_inbound_body_read_timeout_admin_path():
    """A stalled declared body on the admin switch: 409 tokenless, flat 408 with a token.

    The admin surface keeps its documented exclusion from the Anthropic
    envelope: the 408 is the flat {"error","code"} pair with the same
    inbound_body_timeout discriminator the nesting rejection uses. The
    request_id is minted before the read so the timeout path traces, and a
    valid switch afterwards proves the endpoint still works.

    Parameterized on token presence over ONE stalled-admin fixture (the session
    gate sits BEFORE the body read):
      - tokenless: the gate refuses 409 admin_session_retired promptly — the
        declared body is never read (no 408, elapsed well under the read bound,
        no trace request entry);
      - token-bearing: the same stalled request reaches the bounded read and
        answers the flat 408 at its bound, traced once, and a valid
        token-bearing press still succeeds.
    """
    print("\n--- Test: Inbound Body Read Timeout — Admin Path ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        _, token, _ = _admin_claim(proxy_port)
        for with_token in (False, True):
            label = "token-bearing" if with_token else "tokenless"
            request = (
                b"POST /admin/api/switch HTTP/1.0\r\n"
                b"Host: 127.0.0.1\r\n"
                b"Origin: http://127.0.0.1:" + str(proxy_port).encode() + b"\r\n"
                b"Content-Type: application/json\r\n"
                + (b"X-Admin-Session: " + token.encode("ascii") + b"\r\n"
                   if with_token else b"")
                + b"Content-Length: 20\r\n"
                b"\r\n")
            raw, elapsed = _stalled_exchange(proxy_port, request)
            status = _http_status(raw)

            if not with_token:
                if status != 409:
                    fail("tokenless stalled switch must be refused 409 by the "
                         "session gate, never reach the 408 read path; got "
                         "status {!r} after {:.1f}s ({!r})".format(
                             status, elapsed,
                             raw.split(b"\r\n", 1)[0][:120]))
                    return
                if elapsed >= READ_TIMEOUT_FLOOR - 2:
                    fail("tokenless stalled switch took {:.1f}s — it waited on "
                         "the body read instead of refusing at the gate".format(
                             elapsed))
                    return
                try:
                    data = json.loads(_response_body(raw))
                except Exception as e:
                    fail("the tokenless 409 body is not JSON: {} ({!r})".format(
                        e, _response_body(raw)[:200]))
                    return
                err = data.get("error") if isinstance(data, dict) else None
                if (not isinstance(err, dict)
                        or err.get("type") != "api_error"
                        or err.get("code") != "admin_session_retired"):
                    fail("the tokenless 409 must carry the "
                         "admin_session_retired envelope, got {!r}".format(data))
                    return
                pass_("tokenless stalled switch refused 409 admin_session_retired "
                       "in {:.2f}s (no body read)".format(elapsed))
                continue

            if status != 408:
                fail("a stalled admin switch body must be answered 408, got "
                     "status {!r} after {:.1f}s ({!r})".format(
                         status, elapsed,
                         raw.split(b"\r\n", 1)[0][:120]))
                return
            if elapsed > RESPONSE_CEILING_SECONDS:
                fail("the 408 arrived after {:.1f}s, past the {:.0f}s "
                     "ceiling".format(elapsed, RESPONSE_CEILING_SECONDS))
                return
            if elapsed < READ_TIMEOUT_FLOOR - 2:
                fail("the 408 arrived after {:.1f}s — before the armed {}s bound "
                     "could have elapsed".format(elapsed, READ_TIMEOUT_FLOOR))
                return
            pass_("408 answered after {:.1f}s (bound {}s)".format(
                elapsed, READ_TIMEOUT_FLOOR))

            try:
                data = json.loads(_response_body(raw))
            except Exception as e:
                fail("the admin 408 body is not JSON: {} ({!r})".format(
                    e, _response_body(raw)[:200]))
                return
            if set(data) != {"error", "code"}:
                fail("the admin 408 must keep the flat {{'error','code'}} shape, "
                     "got keys {!r}".format(sorted(data)))
                return
            if (data.get("code") != "inbound_body_timeout"
                    or data.get("error") != "inbound body read timed out"):
                fail("expected the documented flat refusal, got {!r}".format(data))
                return
            pass_("408 body: flat {'error','code'} with inbound_body_timeout")

        entries = _request_entries(trace_file, "/admin/api/switch")
        if [e for e in entries if e.get("http_status") == 409]:
            fail("the gate refusal must not emit a request trace entry: "
                 "{}".format([(e.get("path"), e.get("http_status"))
                              for e in entries]))
            return
        stalled = [e for e in entries if e.get("http_status") == 408]
        if len(stalled) != 1:
            fail("expected exactly one trace request entry for the admin "
                 "switch with http_status 408, got {}".format(
                     [(e.get("path"), e.get("http_status")) for e in entries]))
            return
        ev = stalled[0]
        latency = ev.get("total_latency_sec")
        if ev.get("model") != "unknown" or not ev.get("request_id"):
            fail("the admin 408 trace entry must be metadata-light with a "
                 "request_id and model 'unknown', got {!r}".format(ev))
            return
        if not isinstance(latency, (int, float)) or latency < READ_TIMEOUT_FLOOR - 2:
            fail("the admin 408 trace entry's total_latency_sec must be the "
                 "measured read time, got {!r}".format(latency))
            return
        pass_("trace: one admin 408 request entry with a request_id and "
              "measured latency")

        status, data_raw = _admin_post(
            proxy_port, "/admin/api/switch", {"tiers": _mode_tiers()},
            session_token=token)
        if status != 200:
            fail("the admin switch is unhealthy after the 408: a valid press "
                 "returned {} ({!r})".format(status, data_raw[:200]))
            return
        pass_("health: a valid switch press still answers 200")
    finally:
        cleanup()


def test_inbound_body_read_flowing_client_unaffected():
    """A body delivered in chunks inside the bound completes normally.

    Every inter-chunk gap is far under the bound, so the read cannot trip on
    an honest client — and the upstream sees the reassembled body, so this is
    a real end-to-end pass, not just a status check.
    """
    print("\n--- Test: Inbound Body Read — Flowing Client Unaffected ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        body = json.dumps({
            "model": "sonnet",
            "messages": [{"role": "user", "content": "hi"}],
        }).encode()
        head = (
            b"POST /v1/messages HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"\r\n")
        sock = socket.create_connection(
            ("127.0.0.1", proxy_port), timeout=RESPONSE_CEILING_SECONDS)
        try:
            sock.sendall(head)
            third = max(1, len(body) // 3)
            for i in range(0, len(body), third):
                sock.sendall(body[i:i + third])
                time.sleep(0.4)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            raw = b"".join(chunks)
        finally:
            sock.close()

        status = _http_status(raw)
        if status != 200:
            fail("a chunked body with sub-bound gaps must return 200, got "
                 "status {!r} ({!r})".format(
                     status, raw.split(b"\r\n", 1)[0][:120]))
            return
        pass_("three-chunk body with 0.4s gaps returned 200")

        upstream_requests = mock_servers["p"]["requests"]
        if len(upstream_requests) != 1:
            fail("expected exactly one upstream request, got {}".format(
                len(upstream_requests)))
            return
        # The proxy maps the tier alias to the provider model name on the
        # way out; everything else must be the reassembled bytes we sent.
        try:
            forwarded = json.loads(upstream_requests[0].get("body") or "")
        except Exception as e:
            fail("the upstream body is not the reassembled JSON: {} "
                 "({!r})".format(e, upstream_requests[0].get("body")))
            return
        expected = json.loads(body)
        expected["model"] = _mode_tiers()["sonnet"]["model"]
        if forwarded != expected:
            fail("the upstream did not receive the reassembled body: "
                 "{!r}".format(forwarded))
            return
        pass_("the upstream received the reassembled body (model mapped to "
              "the tier's provider model)")
    finally:
        cleanup()


# ===========================================================================
# The inbound read wrapper (arm_inbound_reads / _BoundedInboundReader)
# ===========================================================================

def test_inbound_header_readline_timeout_traced():
    """A silent peer's readline times out, restores, and traces ONE event.

    The wrapper arms SETTINGS.read_timeout around the read and lets the
    TimeoutError propagate verbatim (stdlib handle_one_request's catch closes
    the connection — the header phase has no HTTP surface to answer with). A
    fresh trace sink per case keeps "exactly one event" reading only this
    case's destination.
    """
    print("\n--- Test: inbound read wrapper — readline timeout traced ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    trace_path, restore_sinks = _fresh_trace_sink()
    stub, conn, peer = _wrapped_handler()
    try:
        start = time.time()
        try:
            stub.rfile.readline()
        except (TimeoutError, socket.timeout):
            elapsed = time.time() - start
        except Exception as e:
            fail("a silent peer must raise a timeout, got {}: {}".format(
                type(e).__name__, e))
            return
        else:
            fail("a silent peer returned from readline instead of timing out")
            return
        if elapsed < UNIT_TIMEOUT_SECONDS * 0.5:
            fail("timed out after {:.3f}s — too early for the {}s "
                 "bound".format(elapsed, UNIT_TIMEOUT_SECONDS))
            return
        if elapsed >= 2.0:
            fail("the bound did not fire promptly: timeout after "
                 "{:.1f}s".format(elapsed))
            return
        pass_("readline raised TimeoutError after {:.2f}s".format(elapsed))
        if conn.gettimeout() is not None:
            fail("the previous timeout (None) was not restored: {!r}".format(
                conn.gettimeout()))
            return
        pass_("connection timeout restored to None")

        events = _timeout_events(trace_path)
        if len(events) != 1:
            fail("expected exactly one inbound_header_timeout event, got "
                 "{}: {!r}".format(len(events), events))
            return
        ev = events[0]
        if ev.get("read") != "readline":
            fail("the event must name the read method, got {!r}".format(
                ev.get("read")))
            return
        if ev.get("timeout_sec") != UNIT_TIMEOUT_SECONDS:
            fail("the event must carry the armed bound, got {!r}".format(
                ev.get("timeout_sec")))
            return
        if ev.get("peer") != "127.0.0.1:54321":
            fail("the event must carry the peer address, got {!r}".format(
                ev.get("peer")))
            return
        if "request_id" in ev:
            fail("the header-phase event must carry no request_id (no request "
                 "exists yet): {!r}".format(ev))
            return
        pass_("one event: read='readline', timeout_sec={}, peer={}, no "
              "request_id".format(ev.get("timeout_sec"), ev.get("peer")))
    finally:
        SETTINGS.read_timeout = saved_timeout
        _close_pair(stub, conn, peer)
        restore_sinks()


def test_inbound_header_read_flowing_line_returned():
    """A line arriving inside the bound returns; no event is traced.

    The send comes from a helper thread AFTER the read is pending, so the read
    is served by the socket rather than by pre-buffered data (the buffered case
    is separate). The bound sits comfortably above the send delay so a loaded
    host cannot turn this control into a flake.
    """
    print("\n--- Test: inbound read wrapper — flowing line ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = 1.0
    trace_path, restore_sinks = _fresh_trace_sink()
    stub, conn, peer = _wrapped_handler()

    def _send_soon():
        time.sleep(0.05)
        try:
            peer.sendall(b"GET / HTTP/1.0\r\n")
        except OSError:
            pass

    sender = threading.Thread(target=_send_soon, daemon=True)
    try:
        sender.start()
        line = stub.rfile.readline()
        sender.join(timeout=2.0)
        if line != b"GET / HTTP/1.0\r\n":
            fail("a line sent inside the bound must be returned whole, got "
                 "{!r}".format(line))
            return
        pass_("readline returned the line sent while the read was pending")
        if conn.gettimeout() is not None:
            fail("the previous timeout (None) was not restored: {!r}".format(
                conn.gettimeout()))
            return
        pass_("connection timeout restored to None")
        events = _timeout_events(trace_path)
        if events:
            fail("a flowing read must not trace a timeout event: {!r}".format(
                events))
            return
        pass_("no inbound_header_timeout event traced")
    finally:
        SETTINGS.read_timeout = saved_timeout
        _close_pair(stub, conn, peer)
        restore_sinks()


def test_inbound_read_wrapper_nesting_suppressed():
    """read_body_bounded over the wrapped reader: None, and NO wrapper event.

    This drives the REAL production nesting shape, not a hand-armed
    simulation: read_body_bounded arms the socket itself, so the wrapper's
    arming sees a non-None previous timeout and suppresses its own event. One
    stall, one accounting — the body path's 408 entry, never a second event.
    """
    print("\n--- Test: inbound read wrapper — nesting suppression ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    trace_path, restore_sinks = _fresh_trace_sink()
    stub, conn, peer = _wrapped_handler()
    try:
        start = time.time()
        out = read_body_bounded(stub, 5)
        elapsed = time.time() - start
        if out is not None:
            fail("a silent body under the bound must return None, got "
                 "{!r}".format(out))
            return
        if elapsed < UNIT_TIMEOUT_SECONDS * 0.5:
            fail("returned None after {:.3f}s — too early for the {}s "
                 "bound".format(elapsed, UNIT_TIMEOUT_SECONDS))
            return
        pass_("read_body_bounded returned None after {:.2f}s".format(elapsed))
        if conn.gettimeout() is not None:
            fail("read_body_bounded's own restore did not return the "
                 "connection timeout to None: {!r}".format(conn.gettimeout()))
            return
        pass_("read_body_bounded restored the connection timeout to None")
        events = _timeout_events(trace_path)
        if events:
            fail("the wrapper must suppress its event inside a body window; "
                 "got {!r}".format(events))
            return
        pass_("wrapper event suppressed inside read_body_bounded's window")
    finally:
        SETTINGS.read_timeout = saved_timeout
        _close_pair(stub, conn, peer)
        restore_sinks()


def test_inbound_header_readline_buffered_bytes():
    """Bytes sent before the read are served buffered; the bound never fires."""
    print("\n--- Test: inbound read wrapper — buffered bytes ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    trace_path, restore_sinks = _fresh_trace_sink()
    stub, conn, peer = _wrapped_handler()
    try:
        peer.sendall(b"abc\r\n")
        line = stub.rfile.readline()
        if line != b"abc\r\n":
            fail("pre-buffered bytes must be returned whole, got {!r}".format(
                line))
            return
        pass_("readline returned the pre-buffered line")
        if conn.gettimeout() is not None:
            fail("the previous timeout (None) was not restored: {!r}".format(
                conn.gettimeout()))
            return
        events = _timeout_events(trace_path)
        if events:
            fail("buffered serving must not trip the bound or trace an "
                 "event: {!r}".format(events))
            return
        pass_("no timeout, no event — buffered serving never trips the bound")
    finally:
        SETTINGS.read_timeout = saved_timeout
        _close_pair(stub, conn, peer)
        restore_sinks()


def test_inbound_reader_restore_failure_never_masks():
    """A failed timeout restore cannot convert the read's outcome.

    Both outcomes are exercised against a connection double whose arm succeeds
    and whose restore raises OSError: a successful read still returns its
    bytes, and a timed-out read still propagates TimeoutError.
    """
    print("\n--- Test: inbound read wrapper — restore failure never masks ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    trace_path, restore_sinks = _fresh_trace_sink()
    try:
        # Successful read: bytes survive the restore failure.
        conn, peer = socket.socketpair()
        stub = types.SimpleNamespace(
            connection=_RestoreFailConnection(conn),
            client_address=("127.0.0.1", 1))
        stub.rfile = arm_inbound_reads(conn.makefile("rb"), stub)
        try:
            peer.sendall(b"ok\n")
            line = stub.rfile.readline()
            if line != b"ok\n":
                fail("a successful read must return its bytes despite a "
                     "failed restore, got {!r}".format(line))
                return
            pass_("successful read returned its bytes (restore raised OSError)")
        finally:
            _close_pair(stub, conn, peer)

        # Timed-out read: TimeoutError still propagates.
        conn, peer = socket.socketpair()
        stub = types.SimpleNamespace(
            connection=_RestoreFailConnection(conn),
            client_address=("127.0.0.1", 1))
        stub.rfile = arm_inbound_reads(conn.makefile("rb"), stub)
        try:
            try:
                stub.rfile.readline()
            except (TimeoutError, socket.timeout):
                pass
            except Exception as e:
                fail("a timed-out read must still raise TimeoutError, got "
                     "{}: {}".format(type(e).__name__, e))
                return
            else:
                fail("a timed-out read returned instead of raising")
                return
            pass_("timed-out read still raised TimeoutError (restore raised "
                  "OSError)")
        finally:
            _close_pair(stub, conn, peer)
    finally:
        SETTINGS.read_timeout = saved_timeout
        restore_sinks()


def test_inbound_reader_delegates_to_inner():
    """Non-read attributes pass through; a missing slot raises, never recurses.

    ``closed`` and ``close()`` resolve on the inner reader via ``__getattr__``;
    deleting a slot then probing it must raise AttributeError (the recursion
    guard) instead of looping through ``__getattr__`` forever.
    """
    print("\n--- Test: inbound read wrapper — delegation and recursion guard ---")
    stub, conn, peer = _wrapped_handler()
    try:
        if stub.rfile.closed:
            fail("the wrapper reports closed before any close")
            return
        stub.rfile.close()
        if not stub.rfile.closed:
            fail("close() did not reach the inner reader")
            return
        pass_("closed/close() delegate to the inner reader")
        saved_inner = stub.rfile._inner
        del stub.rfile._inner
        try:
            getattr(stub.rfile, "_inner")
        except AttributeError:
            pass_("probing a missing slot raises AttributeError (no recursion)")
        else:
            fail("probing a missing slot must raise AttributeError, not "
                 "recurse")
            return
        finally:
            stub.rfile._inner = saved_inner
    finally:
        _close_pair(stub, conn, peer)


def test_inbound_reader_propagates_connection_reset():
    """A peer reset propagates verbatim out of readline — no conversion, no event.

    A real TCP pair: the peer closes with SO_LINGER(0), which sends RST; the
    wrapper must let the resulting ConnectionResetError through unchanged. A
    reset is not a timeout and must never be traced as one.
    """
    print("\n--- Test: inbound read wrapper — connection reset propagates ---")
    saved_timeout = SETTINGS.read_timeout
    SETTINGS.read_timeout = UNIT_TIMEOUT_SECONDS
    trace_path, restore_sinks = _fresh_trace_sink()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    client = socket.create_connection(listener.getsockname(), timeout=5)
    server_side, _ = listener.accept()
    stub = types.SimpleNamespace(
        connection=server_side, client_address=("127.0.0.1", 1))
    stub.rfile = arm_inbound_reads(server_side.makefile("rb"), stub)
    try:
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                          struct.pack("ii", 1, 0))
        client.close()
        try:
            out = stub.rfile.readline()
        except (ConnectionResetError, BrokenPipeError) as e:
            pass_("readline raised {} (unchanged, not a timeout)".format(
                type(e).__name__))
        except (TimeoutError, socket.timeout):
            fail("a reset must not surface as a timeout")
            return
        except Exception as e:
            fail("expected ConnectionResetError/BrokenPipeError, got {}: "
                 "{}".format(type(e).__name__, e))
            return
        else:
            fail("a reset connection returned from readline instead of "
                 "raising: {!r}".format(out))
            return
        events = _timeout_events(trace_path)
        if events:
            fail("a reset must not trace an inbound_header_timeout event: "
                 "{!r}".format(events))
            return
        pass_("no inbound_header_timeout event traced for a reset")
    finally:
        SETTINGS.read_timeout = saved_timeout
        _close_pair(stub, server_side, client)
        listener.close()
        restore_sinks()


# ===========================================================================
# Spawn stall tests: the request-line/header phase
# ===========================================================================

def test_inbound_header_silent_connect_released():
    """A silent TCP connect is released by the bound and traced.

    The client sends NOTHING — before the wrapper this pins a worker in
    stdlib's request-line readline for the process lifetime. EOF within the
    ceiling IS the release proof (the connection can only close once
    handle_one_request woke via the bound); the trace event names the read
    phase, and the health request proves the server still serves.
    """
    print("\n--- Test: Inbound Header Stall — Silent Connect ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        raw, elapsed = _connect_read_to_eof(proxy_port)
        if raw is None:
            fail("a silent connect was not closed within {:.0f}s — the "
                 "request-line read stayed unbounded".format(
                     RESPONSE_CEILING_SECONDS))
            return
        if raw != b"":
            fail("a silent connect must be closed without a response, got "
                 "{!r}".format(raw[:120]))
            return
        pass_("silent connect closed (EOF) after {:.1f}s".format(elapsed))

        events = _wait_for_trace_events(trace_file, "inbound_header_timeout",
                                        timeout_s=5.0)
        if len(events) != 1:
            fail("expected exactly one inbound_header_timeout event, got "
                 "{}".format(len(events)))
            return
        ev = events[0]
        if (ev.get("read") != "readline"
                or ev.get("timeout_sec") != READ_TIMEOUT_FLOOR):
            fail("the event must name readline and the armed bound, got "
                 "{!r}".format(ev))
            return
        if not ev.get("peer"):
            fail("the event must carry the peer address: {!r}".format(ev))
            return
        pass_("trace: read='readline', timeout_sec={}, peer={}".format(
            ev.get("timeout_sec"), ev.get("peer")))

        status, body = _send_proxy_request(proxy_port)
        if status != 200:
            fail("the proxy is unhealthy after the stall: a normal request "
                 "returned {} ({!r})".format(status, body[:200]))
            return
        pass_("health: a normal /v1/messages request still returns 200")
    finally:
        cleanup()


def test_inbound_header_partial_line_released():
    """A partial request line (no CRLF) is released by the bound and traced."""
    print("\n--- Test: Inbound Header Stall — Partial Request Line ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        raw, elapsed = _connect_read_to_eof(
            proxy_port, b"POST /v1/messages HT")
        if raw is None:
            fail("a partial request line was not closed within {:.0f}s — the "
                 "header read stayed unbounded".format(RESPONSE_CEILING_SECONDS))
            return
        if raw != b"":
            fail("a partial request line must be closed without a response, "
                 "got {!r}".format(raw[:120]))
            return
        pass_("partial line closed (EOF) after {:.1f}s".format(elapsed))

        events = _wait_for_trace_events(trace_file, "inbound_header_timeout",
                                        timeout_s=5.0)
        if len(events) != 1 or events[0].get("read") != "readline":
            fail("expected exactly one readline inbound_header_timeout event, "
                 "got {!r}".format(events))
            return
        pass_("trace: one inbound_header_timeout event, read='readline'")

        status, body = _send_proxy_request(proxy_port)
        if status != 200:
            fail("the proxy is unhealthy after the stall: a normal request "
                 "returned {} ({!r})".format(status, body[:200]))
            return
        pass_("health: a normal /v1/messages request still returns 200")
    finally:
        cleanup()


def test_inbound_single_request_per_connection_pin():
    """A keep-alive ask still closes promptly after ONE response, untraced.

    The proxy is HTTP/1.0 (``protocol_version`` never set) and stdlib's
    keep-alive branch requires HTTP/1.1, so ``handle_one_request`` runs exactly
    once per connection. This pins that semantics AND the wrapper's
    suppression precondition (no inbound read follows the body read): a
    complete request answered with a fast 400 must close WELL under the 10 s
    bound, with no ``inbound_header_timeout`` event. A future keep-alive enable
    would hang here — a deliberate, separately audited decision.
    """
    print("\n--- Test: Inbound Reads — Single Request Per Connection Pin ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        body = json.dumps({
            "model": "no-such-model",
            "messages": [{"role": "user", "content": "hi"}],
        }).encode()
        request = (
            b"POST /v1/messages HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Connection: keep-alive\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"\r\n" + body)
        raw, elapsed = _connect_read_to_eof(proxy_port, request)
        if raw is None:
            fail("the connection stayed open past {:.0f}s after a complete "
                 "request — a keep-alive/idle read appeared".format(
                     RESPONSE_CEILING_SECONDS))
            return
        status = _http_status(raw)
        if status != 400:
            fail("an unknown model must be rejected 400, got {!r} ({!r})".format(
                status, raw.split(b"\r\n", 1)[0][:120]))
            return
        if elapsed >= READ_TIMEOUT_FLOOR - 2:
            fail("the connection closed after {:.1f}s — that is the {}s bound "
                 "firing, not a prompt close".format(elapsed,
                                                     READ_TIMEOUT_FLOOR))
            return
        pass_("400 answered and the connection closed after {:.2f}s (well "
              "under the {}s bound)".format(elapsed, READ_TIMEOUT_FLOOR))
        events = _timeout_events(trace_file)
        if events:
            fail("no inbound read should have stalled on a complete request: "
                 "{!r}".format(events))
            return
        pass_("no inbound_header_timeout event traced")
    finally:
        cleanup()


def test_inbound_header_concurrent_connects_released():
    """Three concurrent silent connects are released independently.

    Each connection gets its own worker thread and its own armed bound; the
    health check afterwards proves at least one worker survives all three
    stalls (release independence, not a shared serialization).
    """
    print("\n--- Test: Inbound Header Stall — Concurrent Silent Connects ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        socks = [socket.create_connection(("127.0.0.1", proxy_port),
                                          timeout=RESPONSE_CEILING_SECONDS)
                 for _ in range(3)]
        start = time.time()
        results = []
        try:
            for sock in socks:
                chunks = []
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                results.append(b"".join(chunks))
        except socket.timeout:
            fail("concurrent silent connects were not all closed within "
                 "{:.0f}s".format(RESPONSE_CEILING_SECONDS))
            return
        finally:
            for sock in socks:
                sock.close()
        elapsed = time.time() - start
        for i, raw in enumerate(results):
            if raw != b"":
                fail("silent connect {} was not closed cleanly: {!r}".format(
                    i, raw[:80]))
                return
        pass_("all three silent connects closed cleanly after {:.1f}s".format(
            elapsed))

        events = _wait_for_trace_events(trace_file, "inbound_header_timeout",
                                        timeout_s=5.0)
        if len(events) != 3:
            fail("expected three inbound_header_timeout events (one per "
                 "connection), got {}".format(len(events)))
            return
        pass_("trace: three events — one per released connection")

        status, body = _send_proxy_request(proxy_port)
        if status != 200:
            fail("the proxy is unhealthy after the stalls: a normal request "
                 "returned {} ({!r})".format(status, body[:200]))
            return
        pass_("health: a normal /v1/messages request still returns 200")
    finally:
        cleanup()


ALL_TESTS = [
    ("inbound-read-zero-length-short-circuits", test_inbound_read_zero_length_short_circuits),
    ("inbound-read-prompt-body-returned", test_inbound_read_prompt_body_returned),
    ("inbound-read-stall-returns-none", test_inbound_read_stall_returns_none),
    ("inbound-read-restores-previous-timeout", test_inbound_read_restores_previous_timeout),
    ("inbound-read-partial-then-stall-returns-none", test_inbound_read_partial_then_stall_returns_none),
    ("inbound-read-fin-short-read-returns-bytes", test_inbound_read_fin_short_read_returns_bytes),
    ("inbound-body-read-timeout-main-path", test_inbound_body_read_timeout_main_path),
    ("inbound-body-read-timeout-admin-path", test_inbound_body_read_timeout_admin_path),
    ("inbound-body-read-flowing-client-unaffected", test_inbound_body_read_flowing_client_unaffected),
    ("inbound-header-readline-timeout-traced", test_inbound_header_readline_timeout_traced),
    ("inbound-header-read-flowing-line-returned", test_inbound_header_read_flowing_line_returned),
    ("inbound-read-wrapper-nesting-suppressed", test_inbound_read_wrapper_nesting_suppressed),
    ("inbound-header-readline-buffered-bytes", test_inbound_header_readline_buffered_bytes),
    ("inbound-reader-restore-failure-never-masks", test_inbound_reader_restore_failure_never_masks),
    ("inbound-reader-delegates-to-inner", test_inbound_reader_delegates_to_inner),
    ("inbound-reader-propagates-connection-reset", test_inbound_reader_propagates_connection_reset),
    ("inbound-header-silent-connect-released", test_inbound_header_silent_connect_released),
    ("inbound-header-partial-line-released", test_inbound_header_partial_line_released),
    ("inbound-single-request-per-connection-pin", test_inbound_single_request_per_connection_pin),
    ("inbound-header-concurrent-connects-released", test_inbound_header_concurrent_connects_released),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_inbound_read")
