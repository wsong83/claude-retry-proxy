"""late_tool_blocks live-loop tests: the mid-conversation tool-announcement
blocks, their generic-400 complaint matcher, and the learn/strip/probe flow
through a live proxy.

Mirrors the context_management clusters deliberately (plan
2026-11-29-anthropic-late-tool-blocks): the suite is one module per feature,
and the coder's descriptor-driven dispatch means each per-feature copy pins the
new descriptor through the same branches. The CM counterpart of each mirrored
test is named in its docstring.
"""

import json
import shutil

from _harness import (
    fail,
    pass_,
    run_cli,
)

from _compat_support import (
    LATE_TOOL_GENERIC_400,
    OBSERVED_400_BODY,
    _body_has_late_tool_blocks,
    _bootstrap_learned_state,
    _compat_trace_events,
    _entries,
    _entry_values,
    _late_tool_count,
    _late_tool_request,
    _make_state_dir,
    _ok_response,
    _read_state_file,
    _reject_unstripped_late_tool_responder,
    _reject_unstripped_responder,
    _send,
    _start_compat_proxy,
    _walk_strips,
)

from claude_retry_proxy.nesting import MAX_JSON_NESTING_DEPTH

from test_compat_cm import STRUCTURED_400_BODY


def _late_tool_entries(state):
    """Every persisted entry whose feature is late_tool_blocks."""
    return [e for e in _entry_values(_entries(state or {}))
            if isinstance(e, dict) and e.get("feature") == "late_tool_blocks"]


def _cm_entries(state):
    """Every persisted entry whose feature is context_management."""
    return [e for e in _entry_values(_entries(state or {}))
            if isinstance(e, dict) and e.get("feature") == "context_management"]


def _always_generic_responder():
    def responder(info):
        return 400, "application/json", LATE_TOOL_GENERIC_400
    return responder


# ---------------------------------------------------------------------------
# Unit tests: presence, complaint match, strip
# ---------------------------------------------------------------------------
def test_late_tool_presence_detection():
    """Presence detection is true for either announcement block type, in any
    message role, and false for every shape it cannot interpret."""
    print("\n--- Test: Late Tool Presence Detection ---")
    import claude_retry_proxy.compat as compat
    present = compat._late_tool_blocks_present

    yes = [
        ("tool_addition in the system announcement", _late_tool_request()),
        ("tool_removal only",
         _late_tool_request(with_addition=False, with_removal=True)),
        ("both block types",
         _late_tool_request(with_addition=True, with_removal=True)),
        ("block in a non-system message", {
            "messages": [{"role": "user", "content": [
                {"type": "tool_removal", "tool": {"type": "tool_reference",
                                                  "name": "mcp__x__z"}}]}],
        }),
    ]
    for label, body in yes:
        if not present(body):
            fail("presence rejected the %s" % label)
            return

    no = [
        ("text-only announcement",
         _late_tool_request(with_addition=False)),
        ("string content",
         {"messages": [{"role": "user", "content": "hello"}]}),
        ("non-list content",
         {"messages": [{"role": "user", "content": {"type": "text"}}]}),
        ("non-dict body", ["tool_addition"]),
        ("missing messages key", {"model": "sonnet"}),
        ("non-dict messages entry",
         {"messages": ["not a dict", {"role": "user", "content": None}]}),
    ]
    for label, body in no:
        if present(body):
            fail("presence accepted the %s" % label)
            return
    pass_("presence: %d accepted, %d rejected" % (len(yes), len(no)))


def test_late_tool_complaint_match():
    """The generic-400 matcher accepts exactly the bare generic body, and
    rejects the context_management shapes it must never race, non-400 statuses,
    unparseable and empty bodies, and a body past the nesting limit."""
    print("\n--- Test: Late Tool Complaint Match ---")
    # Importing server binds the process-wide trace sink to PROXY_TRACE_FILE
    # (server.py's import-time sinks.configure); compat alone leaves the sink
    # pathless, so the nesting-limit event below would warn instead of landing
    # in the isolated trace file.
    import claude_retry_proxy.server  # noqa: F401
    import claude_retry_proxy.compat as compat
    match = compat._late_tool_blocks_complaint_match

    if not match(400, LATE_TOOL_GENERIC_400):
        fail("matcher rejected the generic 400 body it exists to recognize")
        return
    pass_("accepts the generic 400 body")

    deep = b"[" * (MAX_JSON_NESTING_DEPTH + 1) + b"]" * (MAX_JSON_NESTING_DEPTH + 1)
    rejected = [
        ("context_management message-form body", 400, OBSERVED_400_BODY),
        ("context_management structured body", 400, STRUCTURED_400_BODY),
        ("status 500", 500, LATE_TOOL_GENERIC_400),
        ("status 422", 422, LATE_TOOL_GENERIC_400),
        ("unparseable body", 400, b"this is not json at all"),
        ("empty body", 400, b""),
        ("body past the nesting limit", 400, deep),
    ]
    for label, status, body in rejected:
        try:
            got = match(status, body)
        except Exception as e:
            fail("matcher raised on the %s: %r" % (label, e))
            return
        if got:
            fail("matcher accepted the %s (status %d)" % (label, status))
            return
    pass_("rejects %d non-complaint shapes (CM shapes, non-400, bad bodies)"
          % len(rejected))


def test_late_tool_strip_body():
    """The strip removes both block types, keeps text/thinking/tool_use blocks
    and the top-level tools array, drops a message it empties, and leaves a
    malformed messages value untouched."""
    print("\n--- Test: Late Tool Strip Body ---")
    import claude_retry_proxy.compat as compat
    strip = compat._late_tool_blocks_strip

    # Both block types alongside the text announcement and the tools array.
    body = _late_tool_request(with_addition=True, with_removal=True)
    tools_before = json.dumps(body["tools"], sort_keys=True)
    removed = strip(body)
    if removed != 2:
        fail("strip removed %r elements (expected 2)" % (removed,))
        return
    if _body_has_late_tool_blocks(body):
        fail("strip left an announcement block in the body")
        return
    system_content = body["messages"][1]["content"]
    if not any(b.get("type") == "text" for b in system_content):
        fail("strip removed the accompanying text block")
        return
    if json.dumps(body["tools"], sort_keys=True) != tools_before:
        fail("strip mutated the top-level tools array")
        return
    pass_("removes both block types, keeps the text block and the tools array")

    # A message emptied by the strip is dropped entirely.
    emptied = {
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": "hi"}]},
            {"role": "system", "content": [
                {"type": "tool_addition", "tool": {"type": "tool_definition",
                                                   "definition": {}}}]},
        ],
        "tools": [],
    }
    if strip(emptied) != 1:
        fail("strip did not report the removed announcement block")
        return
    if len(emptied["messages"]) != 1:
        fail("strip kept a message it emptied (messages=%d)"
             % len(emptied["messages"]))
        return
    pass_("drops a message whose content list the strip emptied")

    # thinking / tool_use blocks survive; only the announcement goes.
    preserved = {
        "messages": [
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "hmm", "signature": "s"},
                {"type": "tool_use", "id": "t1", "name": "lookup", "input": {}},
                {"type": "tool_removal", "tool": {"type": "tool_reference",
                                                  "name": "mcp__x__z"}},
            ]},
        ],
    }
    if strip(preserved) != 1:
        fail("strip did not remove the announcement block from a mixed list")
        return
    types = [b.get("type") for b in preserved["messages"][0]["content"]]
    if types != ["thinking", "tool_use"]:
        fail("strip disturbed non-announcement blocks: %r" % (types,))
        return
    pass_("preserves thinking and tool_use blocks")

    # Malformed messages value: untouched, returns 0.
    malformed = {"messages": "not a list", "tools": []}
    if strip(malformed) != 0 or malformed["messages"] != "not a list":
        fail("strip disturbed a malformed messages value")
        return
    if strip({"messages": [{"content": "string content"}]}) != 0:
        fail("strip reported removals for string content")
        return
    if strip(["not", "a", "dict"]) != 0:
        fail("strip reported removals for a non-dict body")
        return
    pass_("malformed inputs left untouched (returns 0)")


# ---------------------------------------------------------------------------
# Integration: learn / strip / probe / delist through a live proxy
# ---------------------------------------------------------------------------
def test_late_tool_learn_on_400_stripped_2xx():
    """A generic 400 whose stripped retry succeeds learns late_tool_blocks;
    the next request is stripped immediately. Mirrors
    test_compat_learn_on_400_stripped_2xx."""
    print("\n--- Test: Late Tool Learn On 400 Stripped 2xx ---")
    state_dir, state_path = _make_state_dir()
    responders = {"p": _reject_unstripped_late_tool_responder()}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_compat_proxy(responders, state_path)
    if proc is None:
        shutil.rmtree(state_dir, ignore_errors=True)
        fail("Failed to set up test")
        return
    try:
        status, _ = _send(proxy_port, _late_tool_request())
        if status != 200:
            fail("learning request returned %s (expected 2xx from the "
                 "stripped retry)" % status)
            return
        reqs = mock_servers["p"]["requests"]
        if len(reqs) != 2 or _late_tool_count(reqs) != 1:
            fail("expected unstripped 400 + stripped 2xx (2 calls, 1 with a "
                 "block), got %d calls (%d with a block)"
                 % (len(reqs), _late_tool_count(reqs)))
            return
        pass_("discovery: generic 400 then a successful stripped retry")

        learned = [e for e in _compat_trace_events(
            trace_file, "compatibility_learned")
            if e.get("feature") == "late_tool_blocks"]
        if not learned:
            fail("no compatibility_learned event for late_tool_blocks")
            return
        entries = _late_tool_entries(_read_state_file(state_path))
        if len(entries) != 1:
            fail("expected exactly one late_tool_blocks state entry, got %d"
                 % len(entries))
            return
        pass_("compatibility_learned emitted; one late_tool_blocks entry "
              "persisted")

        before = len(reqs)
        status, _ = _send(proxy_port, _late_tool_request())
        new = reqs[before:]
        if status != 200 or len(new) != 1 or _late_tool_count(new) != 0:
            fail("second request not stripped (%s, %d calls, %d with a block)"
                 % (status, len(new), _late_tool_count(new)))
            return
        pass_("second request stripped immediately (1 call, no block)")
    finally:
        cleanup()
        shutil.rmtree(state_dir, ignore_errors=True)


def test_late_tool_cm_body_routes_to_cm():
    """A request carrying both context_management and an announcement block
    under a CM-rejecting gateway gets exactly one compatibility retry: the
    stripped retry drops context_management, context_management alone is
    learned, and no second retry or late_tool_blocks entry appears on the same
    request (one compatibility retry per request, no double-learn)."""
    print("\n--- Test: Late Tool CM Body Routes To CM ---")
    state_dir, state_path = _make_state_dir()
    # 400s with the CM message form when context_management is present; the
    # announcement block alone is tolerated (the both-present interaction is
    # test 9).
    responders = {"p": _reject_unstripped_responder()}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_compat_proxy(responders, state_path)
    if proc is None:
        shutil.rmtree(state_dir, ignore_errors=True)
        fail("Failed to set up test")
        return
    try:
        status, _ = _send(proxy_port, _late_tool_request(include_cm=True))
        if status != 200:
            fail("combined request returned %s (expected 200 from the "
                 "CM-stripped retry)" % status)
            return
        reqs = mock_servers["p"]["requests"]
        if len(reqs) != 2:
            fail("expected exactly 2 upstream calls (400 + stripped retry), "
                 "got %d" % len(reqs))
            return
        pass_("exactly one stripped retry (2 upstream calls, no double-learn)")

        learned = _compat_trace_events(trace_file, "compatibility_learned")
        if len(learned) != 1:
            fail("expected exactly one compatibility_learned event, got %d"
                 % len(learned))
            return
        if learned[0].get("feature") != "context_management":
            fail("learned feature was %r (expected context_management)"
                 % learned[0].get("feature"))
            return
        state = _read_state_file(state_path)
        if _late_tool_entries(state):
            fail("late_tool_blocks was learned on a CM-matching 400")
            return
        if len(_cm_entries(state)) != 1:
            fail("context_management entry not persisted")
            return
        pass_("learned context_management only; no late_tool_blocks entry")
    finally:
        cleanup()
        shutil.rmtree(state_dir, ignore_errors=True)


def test_late_tool_unconfirmed_400_learns_nothing():
    """A generic 400 that recurs on the stripped confirmation retry learns
    nothing: the client sees the original 400, one compatibility retry runs,
    and compatibility_rejection_detected fires without compatibility_learned."""
    print("\n--- Test: Late Tool Unconfirmed 400 Learns Nothing ---")
    state_dir, state_path = _make_state_dir()
    responders = {"p": _always_generic_responder()}
    temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_compat_proxy(responders, state_path)
    if proc is None:
        shutil.rmtree(state_dir, ignore_errors=True)
        fail("Failed to set up test")
        return
    try:
        status, body = _send(proxy_port, _late_tool_request())
        if status != 400:
            fail("expected the original 400, got %s" % status)
            return
        reqs = mock_servers["p"]["requests"]
        if len(reqs) != 2 or _late_tool_count(reqs) != 1:
            fail("expected exactly one compatibility retry (2 calls, 1 with a "
                 "block), got %d calls (%d with a block)"
                 % (len(reqs), _late_tool_count(reqs)))
            return
        pass_("failed confirmation returns the original 400 after one retry")

        detected = [e for e in _compat_trace_events(
            trace_file, "compatibility_rejection_detected")
            if e.get("feature") == "late_tool_blocks"]
        if not detected:
            fail("no compatibility_rejection_detected for late_tool_blocks "
                 "(the generic 400 does match the matcher)")
            return
        if _compat_trace_events(trace_file, "compatibility_learned"):
            fail("learned despite the failed confirmation")
            return
        if _late_tool_entries(_read_state_file(state_path)):
            fail("state file holds a late_tool_blocks entry after a failed "
                 "confirmation")
            return
        pass_("rejection detected, nothing learned, no state entry")
    finally:
        cleanup()
        shutil.rmtree(state_dir, ignore_errors=True)


def test_late_tool_probe_rejected_strips_retry():
    """At the threshold the request itself becomes the unstripped probe; a
    generic 400 on it doubles the threshold and the immediate stripped retry
    serves the client 2xx. Mirrors test_compat_initial_threshold_probe and
    test_compat_rejection_doubles_threshold."""
    print("\n--- Test: Late Tool Probe Rejected Strips Retry ---")
    state_dir, state_path = _bootstrap_learned_state(
        request_fn=_late_tool_request,
        responder_fn=_reject_unstripped_late_tool_responder)
    try:
        responders = {"p": _reject_unstripped_late_tool_responder()}
        temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
            _start_compat_proxy(responders, state_path)
        if proc is None:
            fail("restart proxy failed to start")
            return
        try:
            if not _walk_strips(proxy_port, mock_servers["p"], 31,
                                request_fn=_late_tool_request,
                                count_fn=_late_tool_count,
                                label="a block"):
                return
            pass_("31 requests stripped before any probe")

            before = len(mock_servers["p"]["requests"])
            status, _ = _send(proxy_port, _late_tool_request())
            reqs = mock_servers["p"]["requests"][before:]
            if status != 200:
                fail("probe request failed (%s)" % status)
                return
            if len(reqs) != 2 or _late_tool_count(reqs) != 1:
                fail("probe pattern wrong: %d calls, %d with a block "
                     "(expected 2 calls, 1 with a block)"
                     % (len(reqs), _late_tool_count(reqs)))
                return
            if _late_tool_count(reqs[1:]) != 0:
                fail("the stripped retry still carried an announcement block")
                return
            pass_("request 32 was the unstripped probe (400) then its stripped "
                  "retry (2xx, no block)")

            if not _compat_trace_events(trace_file,
                                        "compatibility_probe_rejected"):
                fail("no compatibility_probe_rejected event")
                return
            entries = _late_tool_entries(_read_state_file(state_path))
            if not entries:
                fail("late_tool_blocks entry vanished after the probe")
                return
            if entries[0].get("threshold") != 64:
                fail("threshold after rejection = %r (expected 64)"
                     % entries[0].get("threshold"))
                return
            pass_("probe rejected: threshold doubled 32 -> 64")
        finally:
            cleanup()
    finally:
        shutil.rmtree(state_dir, ignore_errors=True)


def test_late_tool_probe_and_delist():
    """Two successful probes delist the entry: the first moves it to probation
    with one success, and after the probation quantum the second success
    delists it. Mirrors test_compat_probation_cycle."""
    print("\n--- Test: Late Tool Probe And Delist ---")
    state_dir, state_path = _bootstrap_learned_state(
        request_fn=_late_tool_request,
        responder_fn=_reject_unstripped_late_tool_responder)
    try:
        def ok_responder(info):
            return _ok_response(info)

        responders = {"p": ok_responder}
        temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
            _start_compat_proxy(responders, state_path)
        if proc is None:
            fail("restart proxy failed to start")
            return
        try:
            if not _walk_strips(proxy_port, mock_servers["p"], 31,
                                request_fn=_late_tool_request,
                                count_fn=_late_tool_count,
                                label="a block"):
                return
            # Request 32: unstripped successful probe -> one probation success.
            before = len(mock_servers["p"]["requests"])
            status, _ = _send(proxy_port, _late_tool_request())
            reqs = mock_servers["p"]["requests"][before:]
            if not (status == 200 and len(reqs) == 1
                    and _late_tool_count(reqs) == 1):
                fail("request 32 not an unstripped successful probe "
                     "(status %s, %d calls, %d with a block)"
                     % (status, len(reqs), _late_tool_count(reqs)))
                return
            entries = _late_tool_entries(_read_state_file(state_path))
            if not entries or entries[0].get("state") != "probation":
                fail("after the first successful probe expected probation, "
                     "got %r" % (entries[0].get("state") if entries else None,))
                return
            if entries[0].get("probation_successes") != 1:
                fail("after the first successful probe expected "
                     "probation_successes == 1, got %r"
                     % (entries[0].get("probation_successes"),))
                return
            pass_("first successful probe transitions to probation with one "
                  "success")

            if not _walk_strips(proxy_port, mock_servers["p"], 7,
                                request_fn=_late_tool_request,
                                count_fn=_late_tool_count,
                                label="a block"):
                return
            before = len(mock_servers["p"]["requests"])
            status, _ = _send(proxy_port, _late_tool_request())
            reqs = mock_servers["p"]["requests"][before:]
            if not (status == 200 and len(reqs) == 1
                    and _late_tool_count(reqs) == 1):
                fail("request 40 not an unstripped successful probe "
                     "(status %s, %d calls, %d with a block)"
                     % (status, len(reqs), _late_tool_count(reqs)))
                return
            if not _compat_trace_events(trace_file, "compatibility_delisted"):
                fail("no compatibility_delisted event after the second probe")
                return
            if _late_tool_entries(_read_state_file(state_path)):
                fail("late_tool_blocks entry still persisted after delisting")
                return
            pass_("second successful probe delisted the entry")
        finally:
            cleanup()
    finally:
        shutil.rmtree(state_dir, ignore_errors=True)


def test_late_tool_learns_with_learned_cm():
    """A learned context_management strips pre-emptively while the
    still-unlearned announcement block rides along and is discovered; without
    the strip-decision fall-through the request would return the 400. Mirrors
    the multi-feature discovery fix (mega-audit H-A)."""
    print("\n--- Test: Late Tool Learns With Learned CM ---")
    state_dir, state_path = _bootstrap_learned_state()
    try:
        if not _cm_entries(_read_state_file(state_path)):
            fail("bootstrap did not learn context_management")
            return
        responders = {"p": _reject_unstripped_late_tool_responder()}
        temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup = \
            _start_compat_proxy(responders, state_path)
        if proc is None:
            fail("restart proxy failed to start")
            return
        try:
            status, _ = _send(proxy_port, _late_tool_request(include_cm=True))
            if status != 200:
                fail("combined request returned %s (expected 200 — the "
                     "pre-fix tree returns 400 because the CM strip decision "
                     "short-circuited discovery)" % status)
                return
            reqs = mock_servers["p"]["requests"]
            if len(reqs) != 2 or _late_tool_count(reqs) != 1:
                fail("expected CM-stripped 400 + block-stripped 2xx (2 calls, "
                     "1 with a block), got %d calls (%d with a block)"
                     % (len(reqs), _late_tool_count(reqs)))
                return
            if _late_tool_count(reqs[1:]) != 0:
                fail("the stripped retry still carried an announcement block")
                return
            pass_("CM stripped pre-emptively; block discovered on the 400 and "
                  "removed on the retry")

            learned = [e for e in _compat_trace_events(
                trace_file, "compatibility_learned")
                if e.get("feature") == "late_tool_blocks"]
            if not learned:
                fail("no compatibility_learned event for late_tool_blocks")
                return
            if not _late_tool_entries(_read_state_file(state_path)):
                fail("late_tool_blocks entry not persisted")
                return
            pass_("late_tool_blocks learned beside the existing "
                  "context_management entry")
        finally:
            cleanup()
    finally:
        shutil.rmtree(state_dir, ignore_errors=True)


ALL_TESTS = [
    # Unit: presence / matcher / strip
    ("late-tool-presence-detection", test_late_tool_presence_detection),
    ("late-tool-complaint-match", test_late_tool_complaint_match),
    ("late-tool-strip-body", test_late_tool_strip_body),
    # Integration: learn / route / confirm / probe / delist
    ("late-tool-learn-on-400-stripped-2xx",
     test_late_tool_learn_on_400_stripped_2xx),
    ("late-tool-cm-body-routes-to-cm", test_late_tool_cm_body_routes_to_cm),
    ("late-tool-unconfirmed-400-learns-nothing",
     test_late_tool_unconfirmed_400_learns_nothing),
    ("late-tool-probe-rejected-strips-retry",
     test_late_tool_probe_rejected_strips_retry),
    ("late-tool-probe-and-delist", test_late_tool_probe_and_delist),
    ("late-tool-learns-with-learned-cm", test_late_tool_learns_with_learned_cm),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_compat_late_tools")
