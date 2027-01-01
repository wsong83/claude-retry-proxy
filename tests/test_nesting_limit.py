"""Nesting-limit guard tests across the client, upstream, SSE, transform, capture, and admin sites.

Part of the claude-retry-proxy suite; runnable standalone.
"""

import json
from _harness import (
    _admin_claim,
    _admin_post,
    _mode_tiers,
    _send_proxy_request,
    _send_proxy_request_stream,
    _start_mode_proxy,
    _trace_events_named,
    _wait_for_trace_events,
    fail,
    find_free_port,
    pass_,
    run_cli,
)
from claude_retry_proxy.nesting import MAX_JSON_NESTING_DEPTH


def test_nesting_limit_client_body():
    """The client nesting boundary: accept at the limit, reject past it.

    One parameterized test so the accept case is the same request shape (model,
    route, tool schema) the reject cases refuse:

      - at exactly MAX_JSON_NESTING_DEPTH, forced through the scanner's SLOW
        path (two sibling chains push the total open count past the limit, so
        the count fast path cannot decide) -> the request is served, and the
        transform demonstrably ran: the tool-schema pattern reaches the
        upstream normalized and no transform_failure event is logged. Without
        that second half, a silent degrade to the untransformed body would
        look green.
      - at limit+1 -> 400 with error.code "nesting_limit_exceeded", the limit
        and a $-rooted path in the message; the upstream receives nothing.
      - far past the limit -> the same rejection (the scanner reports the
        FIRST crossing, not the deepest).
    """
    print("\n--- Test: Client Body Nesting Limit ---")

    limit = MAX_JSON_NESTING_DEPTH
    # A chain of limit-1 arrays under the root reaches exactly the limit.
    chain = "[" * (limit - 1) + "]" * (limit - 1)
    base = {
        "model": "sonnet",
        "messages": [{"role": "user", "content": "hi"}],
        "tools": [{"name": "mcp__exa__agent_run",
                   "input_schema": {"type": "object",
                                    "properties": {"query": {"type": "string",
                                                             "pattern": r"^agent\_run\_"}}}}],
    }
    head = json.dumps(base)[:-1]
    accept_body = head + ',"a":' + chain + ',"b":' + chain + "}"
    if accept_body.count("[") + accept_body.count("{") <= limit:
        fail("accept fixture does not force the slow path ({} opens, limit {})".format(
            accept_body.count("[") + accept_body.count("{"), limit))
        return
    reject_body = head + ',"a":' + "[" * limit + "]" * limit + "}"
    far_body = head + ',"a":' + "[" * (limit * 10) + "]" * (limit * 10) + "}"

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, resp_body = _send_proxy_request(proxy_port, body=accept_body)
        if status != 200:
            fail("accept at the limit ({} levels) returned {}, expected 200: {!r}".format(
                limit, status, resp_body[:200]))
            return
        reqs = mock_servers["p"]["requests"]
        if len(reqs) != 1:
            fail("accept at the limit: upstream received {} requests, expected 1".format(
                len(reqs)))
            return
        try:
            upstream_body = json.loads(reqs[0]["body"])
        except Exception as e:
            fail("upstream body is not JSON: {} ({!r})".format(e, reqs[0]["body"][:200]))
            return
        pattern = ((((upstream_body.get("tools") or [{}])[0].get("input_schema") or {})
                    .get("properties") or {}).get("query") or {}).get("pattern")
        if pattern != "^agent_run_":
            fail("the accept case did not run the transform: upstream pattern "
                 "{!r}, expected the sanitized '^agent_run_'".format(pattern))
            return
        if upstream_body.get("messages") != base["messages"]:
            fail("verbatim forward altered the messages: {!r}".format(
                upstream_body.get("messages")))
            return
        events = _trace_events_named(trace_file, "transform_failure")
        if events:
            fail("accept at the limit logged {} transform_failure event(s) — the "
                 "body degraded instead of transforming".format(len(events)))
            return
        events = _trace_events_named(trace_file, "nesting_limit_exceeded")
        if events:
            fail("accept at the limit logged a nesting event: {!r}".format(events[0]))
            return
        pass_("accept at the limit (slow path, {} bytes): served, transform ran, "
              "pattern normalized".format(len(accept_body)))

        for label, body, expected_depth_floor in (
                ("limit+1", reject_body, limit + 1),
                ("far past the limit", far_body, limit + 1)):
            status, resp_body = _send_proxy_request(proxy_port, body=body)
            if status == 0:
                fail("{}: connection dropped instead of a 400 ({!r})".format(
                    label, resp_body[:120]))
                return
            if status != 400:
                fail("{}: expected 400, got {}".format(label, status))
                return
            try:
                data = json.loads(resp_body)
            except Exception as e:
                fail("{}: 400 body is not JSON: {} ({!r})".format(
                    label, e, resp_body[:200]))
                return
            err = data.get("error") or {}
            if err.get("code") != "nesting_limit_exceeded":
                fail("{}: expected error.code nesting_limit_exceeded, got {!r}".format(
                    label, err.get("code")))
                return
            message = err.get("message") or ""
            if "limit of {} levels".format(limit) not in message:
                fail("{}: message does not name the limit: {!r}".format(label, message))
                return
            if ": $" not in message:
                fail("{}: message carries no $-rooted path: {!r}".format(label, message))
                return
            pass_("{} -> 400 nesting_limit_exceeded with limit and path".format(label))

        if len(mock_servers["p"]["requests"]) != 1:
            fail("a rejected body reached the upstream ({} requests)".format(
                len(mock_servers["p"]["requests"])))
            return
        events = [e for e in _trace_events_named(trace_file, "nesting_limit_exceeded")
                  if e.get("site") == "request_body"]
        if len(events) != 2:
            fail("expected 2 request_body nesting events (one per reject), got {}".format(
                len(events)))
            return
        for ev in events:
            if ev.get("depth", 0) < limit + 1:
                fail("event depth {} is not past the limit {}".format(
                    ev.get("depth"), limit))
                return
        entry = [e for e in _trace_events_named(trace_file, "request")
                 if e.get("http_status") == 400 and e.get("model") == "unknown"]
        if len(entry) != 2:
            fail("each rejection must also write a pre-routing request entry "
                 "(http_status 400, model unknown); found {}".format(len(entry)))
            return
        pass_("rejections: upstream untouched, 2 request_body events, 2 mirrored "
              "request entries")
    finally:
        cleanup()


def test_nesting_limit_leading_close_body():
    """A ']'-prefixed deep body gets a 400, never a dropped connection.

    The scanner ignores a close at depth 0, so leading stray closes must not
    stop it from finding the crossing behind them. The body is not valid JSON,
    so the repaired-prefix diagnostic fails and the message carries the
    offset-only form — the same failure class (a zero-byte abort) the pre-plan
    guards were added to remove.
    """
    print("\n--- Test: Leading-Close Deep Body ---")

    limit = MAX_JSON_NESTING_DEPTH
    body = b"]" * 4 + b"[" * (limit + 1) + b"]" * (limit + 1)

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, resp_body = _send_proxy_request(proxy_port, body=body)
        if status == 0:
            fail("']'-prefixed deep body dropped the connection ({!r})".format(
                resp_body[:120]))
            return
        if status != 400:
            fail("expected 400, got {}".format(status))
            return
        try:
            data = json.loads(resp_body)
        except Exception as e:
            fail("400 body is not JSON: {} ({!r})".format(e, resp_body[:200]))
            return
        err = data.get("error") or {}
        if err.get("code") != "nesting_limit_exceeded":
            fail("expected error.code nesting_limit_exceeded, got {!r}".format(
                err.get("code")))
            return
        message = err.get("message") or ""
        if "body may not be valid JSON" not in message:
            fail("expected the offset-only diagnostic for an unrepairable prefix, "
                 "got {!r}".format(message))
            return
        if mock_servers["p"]["requests"]:
            fail("the rejected body reached the upstream ({} requests)".format(
                len(mock_servers["p"]["requests"])))
            return
        pass_("']'-prefixed deep body -> 400 with the offset-only diagnostic")
    finally:
        cleanup()


def test_nesting_limit_buffered_response_body():
    """A buffered upstream body past the limit is forwarded byte-identical.

    Degrade, not error: the client receives the upstream's own bytes (so the
    model is NOT rewritten to the tier), and the trace records the event at
    site "response_rewrite" — the site that carries the tier in scope. The
    pre-plan behaviour for this shape was interpreter-dependent (a parse that
    might raise with no fence); the boundary check makes it deterministic.
    """
    print("\n--- Test: Buffered Upstream Body Nesting Limit ---")

    limit = MAX_JSON_NESTING_DEPTH
    probe = (b'{"id":"msg_up","type":"message","model":"claude-sonnet-5",'
             b'"content":[{"type":"text","text":"hi"}],"x":'
             + b"[" * (limit + 1) + b"]" * (limit + 1) + b"}")

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    responders = {"p": lambda info: (200, "application/json", probe)}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors, responders=responders)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, resp_body = _send_proxy_request(proxy_port)
        if status == 0:
            fail("a >limit buffered response dropped the connection ({!r})".format(
                resp_body[:120]))
            return
        if status != 200:
            fail("expected 200, got {}".format(status))
            return
        if resp_body != probe:
            fail("expected the upstream bytes forwarded unchanged ({} bytes), "
                 "got {} bytes".format(len(probe), len(resp_body)))
            return
        events = [e for e in _trace_events_named(trace_file, "nesting_limit_exceeded")
                  if e.get("site") == "response_rewrite"]
        if len(events) != 1:
            fail("expected exactly one nesting event with site response_rewrite, "
                 "got {!r}".format(_trace_events_named(trace_file, "nesting_limit_exceeded")))
            return
        ev = events[0]
        if ev.get("tier") != "sonnet":
            fail("response_rewrite event must carry the tier, got {!r}".format(
                ev.get("tier")))
            return
        if ev.get("depth", 0) < limit + 1:
            fail("event depth {} is not past the limit {}".format(
                ev.get("depth"), limit))
            return
        if [e for e in _trace_events_named(trace_file, "transform_failure")]:
            fail("the degrade must not also log transform_failure")
            return
        pass_(">limit upstream body forwarded byte-identical; response_rewrite event "
              "carries tier and depth {}".format(ev.get("depth")))
    finally:
        cleanup()


def test_nesting_limit_admin_body():
    """An admin body past the limit is refused with the flat admin shape.

    The admin surface keeps its documented exclusion from the Anthropic
    envelope: a flat {"error": <message>, "code": ...} object with no "type"
    and no top-level "request_id". A normal admin body must still be served,
    so the check cannot be passing by breaking the branch.
    """
    print("\n--- Test: Admin Body Nesting Limit ---")
    import http.client as _hc

    limit = MAX_JSON_NESTING_DEPTH
    body = b'{"tiers":' + b"[" * (limit + 1) + b"]" * (limit + 1) + b"}"

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        _, token, _ = _admin_claim(proxy_port)
        conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        try:
            conn.request("POST", "/admin/api/switch", body=body, headers={
                "Content-Type": "application/json",
                "Origin": "http://127.0.0.1:{}".format(proxy_port),
                "X-Admin-Session": token,
            })
            resp = conn.getresponse()
            status = resp.status
            raw = resp.read()
        finally:
            conn.close()
        if status == 0:
            fail("a >limit admin body dropped the connection")
            return
        if status != 400:
            fail("expected 400, got {} ({!r})".format(status, raw[:200]))
            return
        try:
            data = json.loads(raw)
        except Exception as e:
            fail("admin 400 is not JSON: {} ({!r})".format(e, raw[:200]))
            return
        if set(data) != {"error", "code"}:
            fail("admin rejection must keep the flat shape {{'error','code'}}, "
                 "got keys {!r}".format(sorted(data)))
            return
        if data.get("code") != "nesting_limit_exceeded":
            fail("expected code nesting_limit_exceeded, got {!r}".format(data.get("code")))
            return
        message = data.get("error") or ""
        if not isinstance(message, str) or "limit of {} levels".format(limit) not in message:
            fail("admin message does not name the limit: {!r}".format(message))
            return
        events = [e for e in _trace_events_named(trace_file, "nesting_limit_exceeded")
                  if e.get("site") == "admin_body"]
        if len(events) != 1:
            fail("expected one nesting event with site admin_body, got {!r}".format(
                _trace_events_named(trace_file, "nesting_limit_exceeded")))
            return
        if not events[0].get("request_id"):
            fail("the admin branch must own a request_id on its event: {!r}".format(
                events[0]))
            return
        pass_(">limit admin body -> flat 400 with code nesting_limit_exceeded")

        status, text = _admin_post(proxy_port, "/admin/api/reload", {},
                                   session_token=token)
        if status != 200:
            fail("a normal admin body must still be served, got {} ({!r})".format(
                status, text[:200]))
            return
        pass_("normal admin body still served (200)")
    finally:
        cleanup()


def test_nesting_limit_sse_first_event_forwarded():
    """A >limit first SSE event is forwarded byte-identical, no model rewrite.

    The anthropic-mode stream buffers its first event to rewrite the model to
    the tier. When that event's JSON payload is nested past the limit the
    rewrite is skipped and the event is forwarded verbatim, so the client sees
    the UPSTREAM model name — the documented degrade. The trace records
    ``nesting_limit_exceeded`` with ``site: "sse_first_event"`` carrying the
    tier (that field was missing before Step 11) and the shared builder's
    ``degrade`` field (null here, since the well-formed crossing resolves a
    path), and the rest of the stream still flows (the second event and byte
    equality prove it).

    This branch had no behavioural coverage before Step 12; its own comment
    claimed "documented and tested" while nothing reached it.
    """
    print("\n--- Test: SSE First Event Nesting Limit ---")

    limit = MAX_JSON_NESTING_DEPTH
    first_event = (b'data: {"type":"message_start","message":{"model":"claude-sonnet-5"},'
                   b'"x":' + b"[" * (limit + 1) + b"]" * (limit + 1) + b"}\n\n")
    second_event = b'data: {"type":"content_block_delta","delta":{"text":"Hi"}}\n\n'
    sse_body = first_event + second_event

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    responders = {"p": lambda info: (200, "text/event-stream", sse_body)}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors, responders=responders)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, content_type, raw = _send_proxy_request_stream(
            proxy_port,
            body={"model": "sonnet",
                  "messages": [{"role": "user", "content": "hi"}],
                  "stream": True})
        if status != 200:
            fail("expected 200, got {} ({!r})".format(status, raw[:160]))
            return
        if raw != sse_body:
            fail("expected the whole stream byte-identical to upstream "
                 "({} bytes), got {} bytes: {!r}".format(
                     len(sse_body), len(raw), raw[:200]))
            return
        if b'"model":"claude-sonnet-5"' not in raw:
            fail("the forwarded first event must keep the upstream model name, "
                 "got {!r}".format(raw[:200]))
            return
        if b'"model":"sonnet"' in raw:
            fail("the first event was rewritten to the tier despite the "
                 "nesting violation: {!r}".format(raw[:200]))
            return
        events = [e for e in _wait_for_trace_events(trace_file,
                                                    "nesting_limit_exceeded")
                  if e.get("site") == "sse_first_event"]
        if len(events) != 1:
            fail("expected one nesting event with site sse_first_event, got "
                 "{!r}".format(_trace_events_named(trace_file,
                                                   "nesting_limit_exceeded")))
            return
        ev = events[0]
        if ev.get("tier") != "sonnet":
            fail("the sse_first_event event must carry the tier, got {!r}".format(
                ev.get("tier")))
            return
        if ev.get("degrade") is not None or not isinstance(ev.get("path"), str):
            fail("the sse_first_event event must carry the shared degrade field "
                 "(null here: the crossing is well-formed, so a path resolves), "
                 "got path {!r} degrade {!r}".format(
                     ev.get("path"), ev.get("degrade")))
            return
        if ev.get("depth", 0) < limit + 1:
            fail("event depth {} is not past the limit {}".format(
                ev.get("depth"), limit))
            return
        if not ev.get("request_id"):
            fail("the sse_first_event event must carry a request_id: {!r}".format(ev))
            return
        pass_(">limit first event forwarded byte-identical (upstream model name "
              "kept); sse_first_event event carries tier")
    finally:
        cleanup()


def test_nesting_limit_response_transform():
    """A >limit buffered chat-mode body degrades in _transform_and_guard.

    Chat/response modes run the buffered upstream body through
    ``_transform_and_guard``; a body past the limit is forwarded unchanged
    with ``nesting_limit_exceeded`` at ``site: "response_transform"`` (mode,
    provider and tier in scope) and WITHOUT a ``transform_failure`` — the
    distinct site proves the nesting guard fired, not the total-parse guard.
    """
    print("\n--- Test: Response Transform Nesting Limit ---")

    limit = MAX_JSON_NESTING_DEPTH
    probe = (b'{"id":"chatcmpl-1","object":"chat.completion","model":"gpt-4o",'
             b'"choices":[{"index":0,"message":{"role":"assistant","content":"hi"},'
             b'"finish_reason":"stop"}],'
             b'"usage":{"prompt_tokens":1,"completion_tokens":1},"x":'
             + b"[" * (limit + 1) + b"]" * (limit + 1) + b"}")

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port),
                     "key": "K", "mode": "chat"}}
    responders = {"p": lambda info: (200, "application/json", probe)}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors, responders=responders)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, resp_body = _send_proxy_request(proxy_port)
        if status == 0:
            fail("a >limit chat-mode body dropped the connection ({!r})".format(
                resp_body[:120]))
            return
        if status != 200:
            fail("expected 200, got {} ({!r})".format(status, resp_body[:160]))
            return
        if resp_body != probe:
            fail("expected the upstream bytes forwarded unchanged ({} bytes), "
                 "got {} bytes".format(len(probe), len(resp_body)))
            return
        events = [e for e in _wait_for_trace_events(trace_file,
                                                    "nesting_limit_exceeded")
                  if e.get("site") == "response_transform"]
        if len(events) != 1:
            fail("expected one nesting event with site response_transform, got "
                 "{!r}".format(_trace_events_named(trace_file,
                                                   "nesting_limit_exceeded")))
            return
        ev = events[0]
        if (ev.get("mode") != "chat" or ev.get("provider") != "p"
                or ev.get("tier") != "sonnet"):
            fail("response_transform event must carry mode/provider/tier, got "
                 "{!r}".format(ev))
            return
        if ev.get("depth", 0) < limit + 1:
            fail("event depth {} is not past the limit {}".format(
                ev.get("depth"), limit))
            return
        if [e for e in _trace_events_named(trace_file, "transform_failure")]:
            fail("the nesting degrade must not also log transform_failure")
            return
        pass_(">limit chat-mode body forwarded byte-identical; "
              "response_transform event carries mode/provider/tier")
    finally:
        cleanup()


def test_nesting_limit_response_body_capture():
    """The --all response-body capture degrades past the limit.

    Under ``PROXY_LOG_ALL`` the buffered upstream body is a SECOND parsed
    payload (distinct from the request body), so it is bounded at its own
    site: ``response_body_capture``. The trace entry then carries the raw
    decoded text rather than a parsed object, and the client still receives
    the upstream bytes unchanged. The event carries its routing identity —
    ``tier``, which is in scope at this site and was the field Step 17's
    single-sourced builder restored — plus the shared ``degrade`` field (null
    here, since a well-formed crossing resolves a path). The anthropic-mode
    rewrite fires its own ``response_rewrite`` event for the same body — both
    are expected.
    """
    print("\n--- Test: Response Body Capture Nesting Limit ---")

    limit = MAX_JSON_NESTING_DEPTH
    probe = (b'{"id":"msg_up","type":"message","model":"claude-sonnet-5",'
             b'"content":[{"type":"text","text":"hi"}],"x":'
             + b"[" * (limit + 1) + b"]" * (limit + 1) + b"}")

    upstream_port = find_free_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream_port), "key": "K"}}
    responders = {"p": lambda info: (200, "application/json", probe)}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = _start_mode_proxy(
        _mode_tiers(), vendors, responders=responders,
        extra_env={"PROXY_LOG_ALL": "1"})
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, resp_body = _send_proxy_request(proxy_port)
        if status != 200:
            fail("expected 200, got {} ({!r})".format(status, resp_body[:160]))
            return
        if resp_body != probe:
            fail("expected the upstream bytes forwarded unchanged ({} bytes), "
                 "got {} bytes".format(len(probe), len(resp_body)))
            return
        events = [e for e in _wait_for_trace_events(trace_file,
                                                    "nesting_limit_exceeded")
                  if e.get("site") == "response_body_capture"]
        if len(events) != 1:
            fail("expected one nesting event with site response_body_capture, "
                 "got {!r}".format(_trace_events_named(trace_file,
                                                       "nesting_limit_exceeded")))
            return
        ev = events[0]
        if ev.get("depth", 0) < limit + 1:
            fail("event depth {} is not past the limit {}".format(
                ev.get("depth"), limit))
            return
        if not ev.get("request_id"):
            fail("the response_body_capture event must carry a request_id: "
                 "{!r}".format(ev))
            return
        if ev.get("tier") != "sonnet":
            fail("the response_body_capture event must carry the tier — it is "
                 "in scope here and was the field the single-sourced builder "
                 "restored — got {!r}".format(ev.get("tier")))
            return
        if ev.get("degrade") is not None or not isinstance(ev.get("path"), str):
            fail("the response_body_capture event must carry the shared degrade "
                 "field (null here: a well-formed crossing resolves a path), "
                 "got path {!r} degrade {!r}".format(
                     ev.get("path"), ev.get("degrade")))
            return
        entries = [e for e in _wait_for_trace_events(trace_file, "request")
                   if "response_body" in e]
        if len(entries) != 1:
            fail("expected one request entry carrying response_body, got "
                 "{}".format(len(entries)))
            return
        captured = entries[0].get("response_body")
        if not isinstance(captured, str):
            fail("the capture must fall back to the decoded-text form (a str), "
                 "got {!r}".format(type(captured).__name__))
            return
        if captured != probe.decode("utf-8"):
            fail("the decoded-text capture does not match the upstream body")
            return
        pass_(">limit --all capture fell back to decoded text; "
              "response_body_capture event logged")
    finally:
        cleanup()


NESTING_LIMIT_TESTS = [
    ("nesting-limit-client-body", test_nesting_limit_client_body),
    ("nesting-limit-leading-close-body", test_nesting_limit_leading_close_body),
    ("nesting-limit-buffered-response-body", test_nesting_limit_buffered_response_body),
    ("nesting-limit-admin-body", test_nesting_limit_admin_body),
    ("nesting-limit-sse-first-event-forwarded", test_nesting_limit_sse_first_event_forwarded),
    ("nesting-limit-response-transform", test_nesting_limit_response_transform),
    ("nesting-limit-response-body-capture", test_nesting_limit_response_body_capture),
]


if __name__ == "__main__":
    run_cli(NESTING_LIMIT_TESTS, "claude-retry-proxy tests: test_nesting_limit")
