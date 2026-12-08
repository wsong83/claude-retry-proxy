"""Bounded inbound request-body read: the helper's contract and both call sites.

Plan 2026-12-08-inbound-read-bounds (tester lane). Families:

  - Helper units (socketpair, in-process): the zero-length short circuit, a
    prompt read, a stalled read converted to ``None``, previous-timeout
    preservation, a partial-then-stall read, and a FIN short read that stays
    bytes (the caller's body parse rejects it downstream, unchanged).
  - Spawn stall tests: a client that sends complete headers with a legal
    declared body and then sends no body bytes is answered ``408`` within the
    bound on the main request path (Anthropic envelope) and on the admin
    switch branch (flat ``{"error","code"}`` pair) — each followed by a health
    check proving the worker was released and the surface still works.
  - Flowing-body control: an honest client delivering its body in chunks
    inside the bound is unaffected (200), so the bound cannot trip a
    legitimate sender.

The spawn tests pin ``PROXY_READ_TIMEOUT`` to its validation floor (10 s, the
shortest legal bound), so each stall costs about that long — that is the bound
itself, not a regression.

Import order is load-bearing: ``_harness`` must be imported before any
``claude_retry_proxy`` import. ``settings.py`` binds the ``PROXY_*`` runtime
paths at import, and only the harness redirects them away from the live
``~/.claude`` files. ``scripts/check_spawn_isolation.py`` scans
``tmp/verification``, not ``tests/``, so it cannot substitute for this
ordering; compliance here is by construction.

Part of the claude-retry-proxy suite; runnable standalone.
"""
from _harness import (
    _admin_post,
    _mode_tiers,
    _send_proxy_request,
    _start_mode_proxy,
    _trace_events_named,
    fail,
    find_free_port,
    pass_,
    run_cli,
)
import json
import socket
import time
import types

from claude_retry_proxy.inbound_read import read_body_bounded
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
    """A stalled declared body on the admin switch is a flat 408 and released.

    The admin surface keeps its documented exclusion from the Anthropic
    envelope: the 408 is the flat {"error","code"} pair with the same
    inbound_body_timeout discriminator the nesting rejection uses. The
    request_id is minted before the read so the timeout path traces, and a
    valid switch afterwards proves the endpoint still works.
    """
    print("\n--- Test: Inbound Body Read Timeout — Admin Path ---")
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_stall_proxy()
    if proc is None:
        fail("Failed to set up the stall proxy")
        return
    try:
        request = (
            b"POST /admin/api/switch HTTP/1.0\r\n"
            b"Host: 127.0.0.1\r\n"
            b"Origin: http://127.0.0.1:" + str(proxy_port).encode() + b"\r\n"
            b"Content-Type: application/json\r\n"
            b"Content-Length: 20\r\n"
            b"\r\n")
        raw, elapsed = _stalled_exchange(proxy_port, request)
        status = _http_status(raw)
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
            proxy_port, "/admin/api/switch", {"tiers": _mode_tiers()})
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
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_inbound_read")
