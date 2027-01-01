"""Admin single-active-page session: claim, write gate, re-checks, endpoint hygiene, CLI two-step.

Plan 2027-01-01-admin-single-active-page, Step 6 (tester lane).

WHAT THESE PIN. The admin control plane accepts config writes (switch and
reload) only from the active page-claim token (`X-Admin-Session`):
  - claim semantics: POST /admin/api/session returns a fresh token and an
    incremented generation; newest claimant wins and every earlier token is
    retired;
  - the write gate's refusal matrix (foreign / retired / absent token) for
    BOTH endpoints, in the Anthropic envelope (`api_error` /
    `admin_session_retired`), plus the two boundary probes the totality
    contract exists for: an arbitrary token on a fresh proxy before any claim
    and a non-ASCII header value (latin-1 decoding) must answer 409, never
    crash the handler into no-response;
  - refusal-matrix ordering: the gate sits BEFORE switch's Content-Length/body
    read and BEFORE reload's catalog read, so tokenless requests carrying an
    otherwise-400/413 body answer 409 instead — while token-bearing requests
    still reach each original refusal unchanged;
  - the pre-drain re-check (a newer claim between gate and press costs no
    drain) and the authoritative Phase 3 re-check (a newer claim during the
    drain cancels the press: 409, no swap, no epoch bump, disk untouched,
    session-check-first precedence over `config_reload_stale`);
  - endpoint hygiene: localhost-only, Origin rejection before any claim
    (generation unchanged), oversized body 413, negative Content-Length 400
    hardening, and a body-bearing claim read-and-discarded (200, no parse);
  - CLI two-step: claim-failure variants print the distinct error and never
    attempt the reload POST; a 409 `admin_session_retired` on the reload POST
    renders the envelope message;
  - the default-closed structural pattern: the gate call and both re-checks are
    present in BOTH config-write handlers.

Part of the claude-retry-proxy suite; runnable standalone.
"""
from _harness import (
    _admin_get,
    _admin_claim,
    _admin_post,
    _mode_tiers,
    _start_admin_proxy,
    fail,
    find_free_port,
    pass_,
    run_cli,
)
import io
import json
import os
import shutil
import tempfile
import types

_OMIT = object()


def _session_proxy():
    """Start a minimal admin proxy (one provider `p`, three standard tiers)."""
    upstream = find_free_port()
    tiers = _mode_tiers("p")
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(upstream), "key": "K"}}
    return _start_admin_proxy(tiers, vendors)


def _raw_post(proxy_port, path, body=b"", session_token=None,
              content_length=None, origin=None, omit_origin=False):
    """Raw admin POST with explicit header control; returns (status, text).

    `session_token=None` omits the X-Admin-Session header entirely (the absent
    arm). `content_length` overrides the declared Content-Length (to exercise
    the invalid-header refusals). `origin=None` sends the localhost origin
    header; `origin=<value>` sends that value; `omit_origin=True` sends no
    Origin header at all.
    """
    import http.client as _hc
    conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if not omit_origin:
        headers["Origin"] = (origin if origin is not None
                             else "http://127.0.0.1:{}".format(proxy_port))
    if session_token is not None:
        headers["X-Admin-Session"] = session_token
    if content_length is not None:
        headers["Content-Length"] = content_length
    else:
        headers["Content-Length"] = str(len(body))
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        status = resp.status
        conn.close()
        return status, text
    except Exception as e:
        conn.close()
        return 0, str(e)


def _assert_retired_envelope(label, status, data):
    """Assert a 409 admin_session_retired Anthropic envelope; returns bool."""
    if status != 409:
        fail("{}: expected 409, got {} ({!r})".format(
            label, status, str(data)[:200]))
        return False
    try:
        parsed = json.loads(data) if isinstance(data, (str, bytes, bytearray)) else data
    except Exception as e:
        fail("{}: refusal body is not JSON: {} ({!r})".format(
            label, e, str(data)[:200]))
        return False
    if not isinstance(parsed, dict):
        fail("{}: refusal body is not an object: {!r}".format(label, parsed))
        return False
    err = parsed.get("error")
    if (not isinstance(err, dict) or parsed.get("type") != "error"
            or err.get("type") != "api_error"
            or err.get("code") != "admin_session_retired"
            or not parsed.get("request_id")
            or not isinstance(err.get("message"), str) or not err.get("message")):
        fail("{}: expected the 409 admin_session_retired Anthropic envelope, "
             "got {!r}".format(label, parsed))
        return False
    return True


def _admin_generation(proxy_port):
    """Read the swap-status payload's generation (None when unavailable)."""
    status, body, _ = _admin_get(proxy_port, "/admin/api/swap-status")
    if status != 200:
        return None
    try:
        parsed = json.loads(body)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed.get("generation")


# ===========================================================================
# Claim semantics
# ===========================================================================

def test_admin_session_claim_semantics():
    """Claim: 200 returns token + generation; a second claim returns a NEW
    token and generation+1; the first token then fails a write (newest-wins)."""
    print("\n--- Test: Admin Session Claim Semantics ---")
    proxy_port, proc, mock_servers, temp_dir, cleanup = _session_proxy()
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, token1, gen1 = _admin_claim(proxy_port)
        if status != 200 or not isinstance(token1, str) or not token1:
            fail("first claim must return 200 with a non-empty token, got "
                 "status {} token {!r}".format(status, token1))
            return
        if not (isinstance(gen1, int) and not isinstance(gen1, bool) and gen1 == 1):
            fail("a fresh proxy's first claim must report generation 1, got "
                 "{!r}".format(gen1))
            return
        pass_("first claim answered 200 with a token and generation 1")

        status, token2, gen2 = _admin_claim(proxy_port)
        if status != 200 or not isinstance(token2, str) or not token2:
            fail("second claim must return 200 with a token, got status {} "
                 "token {!r}".format(status, token2))
            return
        if token2 == token1:
            fail("a second claim must mint a NEW token; got the same value")
            return
        if not (isinstance(gen2, int) and not isinstance(gen2, bool)
                and gen2 == gen1 + 1):
            fail("a second claim must increment generation to {}, got "
                 "{!r}".format(gen1 + 1, gen2))
            return
        pass_("second claim minted a new token and generation {}".format(gen2))

        body = {"tiers": dict(_mode_tiers("p"))}
        status, data = _admin_post(proxy_port, "/admin/api/switch", body,
                                   session_token=token1)
        if not _assert_retired_envelope("superseded token switch", status, data):
            return
        if token1 in str(data):
            fail("the refused token value was echoed in the refusal body")
            return
        pass_("the first token is retired: its switch answers 409 "
              "admin_session_retired and the token is not echoed")

        status, data = _admin_post(proxy_port, "/admin/api/switch", body,
                                   session_token=token2)
        if status != 200:
            fail("the newest token's switch write must succeed (200), got {} "
                 "({!r})".format(status, str(data)[:200]))
            return
        pass_("the newest token's write succeeds (200) — newest claimant wins")
    finally:
        cleanup()


# ===========================================================================
# Boundary probes: fresh pre-claim state and non-ASCII header values
# ===========================================================================

def test_admin_session_preclaim_and_nonascii_probes():
    """`is_active` is total: a token on a fresh proxy (no claim yet) and a
    non-ASCII header value both answer 409 — never a handler crash.

    The pre-first-claim `_active_token` is None; a str-vs-None compare_digest
    would raise TypeError out of do_POST with NO HTTP response at all. The
    non-ASCII value is reachable because http.server decodes header bytes as
    latin-1; a str-vs-str compare_digest raises on non-ASCII content, so the
    implementation compares bytes. Both are probed through the live endpoint
    (status 0 from the helper = no response at all) and the unit-level totality
    surface is pinned on a fresh local instance.
    """
    print("\n--- Test: Admin Session Pre-Claim and Non-ASCII Probes ---")
    proxy_port, proc, mock_servers, temp_dir, cleanup = _session_proxy()
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        if _admin_generation(proxy_port) != 0:
            fail("a fresh proxy must report generation 0 before any claim")
            return

        # Probe 1: an arbitrary token on a fresh proxy before ANY claim.
        for path, body in (("/admin/api/switch", b'{"tiers": {}}'),
                           ("/admin/api/reload", b"{}")):
            status, text = _raw_post(proxy_port, path, body=body,
                                     session_token="an-arbitrary-token")
            if status == 0:
                fail("{}: a token on a fresh proxy crashed the handler ({}"
                     " — no HTTP response at all)".format(path, text[:160]))
                return
            if not _assert_retired_envelope(
                    "{} pre-claim arbitrary token".format(path), status, text):
                return
        pass_("a token on a fresh pre-claim proxy answers 409 on switch and "
              "reload (never a crash)")

        # Probe 2: a non-ASCII header value (latin-1 decoding makes it
        # reachable). "ö" encodes to one latin-1 byte on the wire.
        for path, body in (("/admin/api/switch", b'{"tiers": {}}'),
                           ("/admin/api/reload", b"{}")):
            status, text = _raw_post(proxy_port, path, body=body,
                                     session_token="töken")
            if status == 0:
                fail("{}: a non-ASCII header value crashed the handler ({}"
                     " — no HTTP response at all)".format(path, text[:160]))
                return
            if not _assert_retired_envelope(
                    "{} non-ASCII token".format(path), status, text):
                return
        pass_("a non-ASCII X-Admin-Session value answers 409 on switch and "
              "reload (never a crash)")

        if _admin_generation(proxy_port) != 0:
            fail("neither refused probe may create a claim (generation moved)")
            return
        pass_("no refused probe created a claim (generation still 0)")

        # Unit-level totality on a FRESH local instance (no process-global
        # mutation, so this cannot disturb other tests' session state).
        from claude_retry_proxy.admin_session import _AdminSession
        session = _AdminSession()
        if session.generation() != 0:
            fail("a fresh _AdminSession must start at generation 0, got "
                 "{!r}".format(session.generation()))
            return
        if session.is_active("any-token") is not False:
            fail("a fresh _AdminSession must refuse any token (active is None)")
            return
        total_denials = (None, "", "x", "töken", 123, b"bytes",
                         "\ud800", ["list"])
        for value in total_denials:
            try:
                verdict = session.is_active(value)
            except Exception as e:
                fail("is_active raised on {!r} ({0}: {1}) — the totality "
                     "promise is broken".format(value, type(e).__name__, e))
                return
            if verdict is not False:
                fail("is_active({!r}) must be False, got {!r}".format(value, verdict))
                return
        token, gen = session.claim()
        if gen != 1 or session.generation() != 1:
            fail("claim() on a fresh instance must return/increment generation "
                 "1, got {!r}/{!r}".format(gen, session.generation()))
            return
        if session.is_active(token) is not True:
            fail("is_active(active token) must be True after claim()")
            return
        if session.is_active("foreign") is not False:
            fail("is_active(foreign) must be False")
            return
        if session.is_active("\ud800") is not False:
            fail("is_active must stay total for a lone surrogate")
            return
        pass_("is_active is total across None/empty/non-str/non-ASCII/lone-"
              "surrogate inputs; claim increments generation")
    finally:
        cleanup()


# ===========================================================================
# Write gate: refusal matrix on both endpoints
# ===========================================================================

def test_admin_session_write_gate_matrix():
    """Switch and reload each refuse foreign, retired, and absent tokens with
    409 admin_session_retired; the active token still writes."""
    print("\n--- Test: Admin Session Write Gate Matrix ---")
    proxy_port, proc, mock_servers, temp_dir, cleanup = _session_proxy()
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, token_old, _ = _admin_claim(proxy_port)
        if status != 200 or not token_old:
            fail("setup claim failed: {} {!r}".format(status, token_old))
            return
        status, token_active, _ = _admin_claim(proxy_port)
        if status != 200 or not token_active:
            fail("second setup claim failed: {} {!r}".format(status, token_active))
            return
        if token_active == token_old:
            fail("setup: the second claim reused the first token")
            return

        baseline_status, baseline_body, _ = _admin_get(proxy_port, "/admin/api/config")
        if baseline_status != 200:
            fail("GET /admin/api/config returned {}".format(baseline_status))
            return

        foreign = "foreign-page-token"
        switch_body = {"tiers": dict(_mode_tiers("p"))}
        for path, body in (("/admin/api/switch", switch_body),
                           ("/admin/api/reload", {})):
            for label, token in (("foreign", foreign),
                                 ("retired", token_old),
                                 ("absent", None)):
                status, data = _admin_post(proxy_port, path, body,
                                           session_token=token)
                if not _assert_retired_envelope(
                        "{} {} token".format(path, label), status, data):
                    return
                if token is not None and token in str(data):
                    fail("{} {}: the submitted token was echoed in the refusal "
                         "body".format(path, label))
                    return
            pass_("{}: foreign / retired / absent tokens each refused 409 "
                  "admin_session_retired".format(path))

        status, body, _ = _admin_get(proxy_port, "/admin/api/config")
        if status != 200 or body != baseline_body:
            fail("refused writes must leave the config unchanged: GET config "
                 "status {} body {!r}".format(status, body[:200]))
            return
        pass_("refused writes left /admin/api/config untouched")

        status, data = _admin_post(proxy_port, "/admin/api/switch", switch_body,
                                   session_token=token_active)
        if status != 200:
            fail("the active token must still be able to write (200), got {} "
                 "({!r})".format(status, str(data)[:200]))
            return
        pass_("the active token's switch write still answers 200")
    finally:
        cleanup()


# ===========================================================================
# Ordering: the gate precedes body validation / nesting / 413 / content-length
# ===========================================================================

def test_admin_session_refusal_matrix_after_gate():
    """Every switch refusal that existed before the gate now sits AFTER it.

    Each case is driven tokenless (must answer 409 admin_session_retired — the
    gate wins) and token-bearing (must answer the ORIGINAL refusal unchanged).
    One proxy, one table.
    """
    print("\n--- Test: Admin Session Refusal Matrix Sits After the Gate ---")
    from claude_retry_proxy.nesting import MAX_JSON_NESTING_DEPTH
    proxy_port, proc, mock_servers, temp_dir, cleanup = _session_proxy()
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        _, token, _ = _admin_claim(proxy_port)
        depth = MAX_JSON_NESTING_DEPTH
        cases = [
            ("missing tiers", b'{"tiers": {}}', None, 400, "missing tiers"),
            ("invalid JSON", b"{not json", None, 400, "invalid JSON"),
            ("nesting limit",
             b'{"tiers":' + b"[" * (depth + 1) + b"]" * (depth + 1) + b"}",
             None, 400, "nesting_limit_exceeded"),
            ("oversized body",
             b'{"pad": "' + b"x" * (64 * 1024 + 16) + b'"}',
             None, 413, "request body too large"),
            ("invalid Content-Length", b"", "abc", 400,
             "invalid Content-Length"),
            ("negative Content-Length", b"", "-1", 400, "invalid JSON"),
        ]
        for label, body, content_length, want_status, want_fragment in cases:
            status, text = _raw_post(proxy_port, "/admin/api/switch", body=body,
                                     session_token=None,
                                     content_length=content_length)
            if not _assert_retired_envelope(
                    "tokenless {} (gate first)".format(label), status, text):
                return
            pass_("{}: tokenless request refused 409 at the gate".format(label))

            status, text = _raw_post(proxy_port, "/admin/api/switch", body=body,
                                     session_token=token,
                                     content_length=content_length)
            if status != want_status or want_fragment not in text:
                fail("{}: with a valid token the original refusal must still "
                     "answer {} naming {!r}; got {} ({!r})".format(
                         label, want_status, want_fragment, status, text[:240]))
                return
            pass_("{}: token-bearing request reaches the original {} "
                  "refusal".format(label, want_status))

        # The nesting refusal keeps the admin surface's flat shape after the
        # gate (no envelope), matching the documented exclusion.
        status, text = _raw_post(
            proxy_port, "/admin/api/switch",
            body=b'{"tiers":' + b"[" * (depth + 1) + b"]" * (depth + 1) + b"}",
            session_token=token)
        parsed = json.loads(text)
        if set(parsed) != {"error", "code"}:
            fail("the nesting refusal after the gate must keep the flat "
                 "{{'error','code'}} shape, got {!r}".format(parsed))
            return
        pass_("the nesting refusal after the gate keeps the flat admin shape")
    finally:
        cleanup()


# ===========================================================================
# Session endpoint hygiene
# ===========================================================================

def test_admin_session_endpoint_hygiene():
    """Session endpoint: localhost-only, Origin rejection before any claim,
    413 over the cap, negative Content-Length 400 (hardening), and a
    body-bearing claim read-and-discarded (200, no parse)."""
    print("\n--- Test: Admin Session Endpoint Hygiene ---")
    proxy_port, proc, mock_servers, temp_dir, cleanup = _session_proxy()
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        # Origin rejection is shared across the session and switch routes:
        # missing / null / foreign Origin -> 403, and a rejected Origin creates
        # NO claim (generation unchanged).
        for path in ("/admin/api/session", "/admin/api/switch"):
            for label, origin in (("missing", None),
                                  ("null", "null"),
                                  ("foreign", "http://evil.com:9999")):
                status, text = _raw_post(
                    proxy_port, path, body=b"{}", session_token=None,
                    origin=origin, omit_origin=(label == "missing"))
                if status != 403:
                    fail("{} with {} Origin must be 403, got {} ({!r})".format(
                        path, label, status, text[:200]))
                    return
                if _admin_generation(proxy_port) != 0:
                    fail("{} with {} Origin must not create a claim "
                         "(generation moved)".format(path, label))
                    return
            pass_("{}: missing/null/foreign Origin rejected 403 before any "
                  "claim".format(path))

        # Non-localhost client -> 403 (localhost-only first check).
        import http.client as _hc
        try:
            conn = _hc.HTTPConnection(
                "127.0.0.1", proxy_port, timeout=10,
                source_address=("127.0.0.2", 0))
            try:
                conn.request(
                    "POST", "/admin/api/session", body=b"{}",
                    headers={"Origin": "http://127.0.0.1:{}".format(proxy_port),
                             "Content-Type": "application/json",
                             "Content-Length": "2"})
                resp = conn.getresponse()
                status = resp.status
                text = resp.read().decode("utf-8", "replace")
            finally:
                conn.close()
        except OSError as e:
            fail("cannot bind alternate loopback source: {} — environment "
                 "limited".format(e))
            return
        if status != 403:
            fail("session endpoint must be localhost-only: non-localhost "
                 "source got {} ({!r})".format(status, text[:200]))
            return
        if _admin_generation(proxy_port) != 0:
            fail("a non-localhost session request must not create a claim")
            return
        pass_("non-localhost session request rejected 403 before any claim")

        # Oversized body -> 413.
        big = b'{"pad": "' + b"x" * (64 * 1024 + 16) + b'"}'
        status, text = _raw_post(proxy_port, "/admin/api/session", body=big)
        if status != 413 or "request body too large" not in text:
            fail("oversized session body must answer 413, got {} ({!r})".format(
                status, text[:200]))
            return
        pass_("oversized session body refused 413")

        # Negative Content-Length -> 400 invalid Content-Length (hardening:
        # int("-1") is accepted by int() but rejected here explicitly).
        status, text = _raw_post(proxy_port, "/admin/api/session", body=b"",
                                 content_length="-1")
        if status != 400 or "invalid Content-Length" not in text:
            fail("negative Content-Length on the session branch must answer "
                 "400 invalid Content-Length, got {} ({!r})".format(
                     status, text[:200]))
            return
        pass_("negative Content-Length refused 400 invalid Content-Length")

        # A body-bearing claim is read and DISCARDED: even a non-JSON body
        # answers 200 with a token (no parse, therefore no nesting scan).
        for body in (b'{"anything": [1, 2, 3]}', b"not json at all"):
            status, text = _raw_post(proxy_port, "/admin/api/session", body=body)
            if status != 200:
                fail("a body-bearing session claim must be read and discarded "
                     "(200), got {} ({!r})".format(status, text[:200]))
                return
            try:
                parsed = json.loads(text)
            except Exception as e:
                fail("session claim 200 body is not JSON: {} ({!r})".format(
                    e, text[:200]))
                return
            if (not isinstance(parsed.get("token"), str) or not parsed["token"]
                    or not isinstance(parsed.get("generation"), int)
                    or isinstance(parsed.get("generation"), bool)):
                fail("session claim 200 must carry token + integer generation, "
                     "got {!r}".format(parsed))
                return
        if _admin_generation(proxy_port) != 2:
            fail("two body-bearing claims must bump generation to 2, got "
                 "{!r}".format(_admin_generation(proxy_port)))
            return
        pass_("body-bearing claims are read and discarded (200, no parse); "
              "generation advanced to 2")
    finally:
        cleanup()


# ===========================================================================
# In-process seams: pre-drain and Phase 3 re-checks
# ===========================================================================

def _snapshot_admin_process_state():
    """Snapshot the process-global config/drain fields an in-process drive reads."""
    import claude_retry_proxy.runtime_state as runtime_state
    import claude_retry_proxy.forwarder as forwarder
    return {
        "srv": {name: getattr(runtime_state, name) for name in (
            "_config_path", "_current_config", "_vendors")},
        "fwd": {name: getattr(forwarder._drain, name) for name in (
            "_config_epoch", "_config_swapping", "_inflight_count",
            "_swap_evictions", "_swap_started_at")},
    }


def _restore_admin_process_state(saved):
    import claude_retry_proxy.runtime_state as runtime_state
    import claude_retry_proxy.forwarder as forwarder
    for name, value in saved["srv"].items():
        setattr(runtime_state, name, value)
    for name, value in saved["fwd"].items():
        setattr(forwarder._drain, name, value)


def _inprocess_fixture(temp_dir):
    """Write config.json + models.json and stage the process globals for a drive.

    Returns (config_path, tiers, baseline_config).
    """
    import claude_retry_proxy.runtime_state as runtime_state
    import claude_retry_proxy.forwarder as forwarder
    provider = "p1"
    tiers = {
        "haiku": {"provider": provider, "model": "claude-haiku-4-5"},
        "sonnet": {"provider": provider, "model": "claude-sonnet-5"},
        "opus": {"provider": provider, "model": "claude-opus-5"},
    }
    models_doc = {"models": {provider: ["claude-haiku-4-5", "claude-sonnet-5",
                                        "claude-opus-5"]}}
    with open(os.path.join(temp_dir, "models.json"), "w", encoding="utf-8") as f:
        json.dump(models_doc, f)
    config_path = os.path.join(temp_dir, "config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump({"tiers": tiers}, f)
    runtime_state._config_path = config_path
    runtime_state._current_config = {
        "tiers": {t: dict(cfg) for t, cfg in tiers.items()},
        "models": models_doc["models"],
    }
    runtime_state._vendors = {provider: {"url": "http://127.0.0.1:1",
                                         "key": "k-" + provider}}
    forwarder._drain._config_epoch = 5
    forwarder._drain._config_swapping = False
    forwarder._drain._inflight_count = 0
    forwarder._drain._swap_evictions = 0
    baseline_config = dict(runtime_state._current_config)
    return config_path, tiers, baseline_config


def _drive_admin_post(srv, path, body_bytes, token=None):
    """Invoke do_POST for an admin path with no socket, capturing responses.

    The suite's object.__new__(ProxyHandler) pattern: headers carry the Origin
    plus X-Admin-Session when a token is supplied; `connection` is an inert
    timeout stand-in (read_body_bounded arms it); `_send_response` captures.
    """
    from claude_retry_proxy import admin_session
    captured = []
    handler = object.__new__(srv.ProxyHandler)
    handler.path = path
    handler.client_address = ("127.0.0.1", 55560)
    headers = {
        "Content-Length": str(len(body_bytes)),
        "Origin": "http://127.0.0.1:{}".format(srv.SETTINGS.port),
    }
    if token is not None:
        headers[admin_session.ADMIN_SESSION_HEADER] = token
    handler.headers = headers
    handler.connection = types.SimpleNamespace(
        gettimeout=lambda: None, settimeout=lambda t: None)
    handler.rfile = io.BytesIO(body_bytes)
    handler.wfile = io.BytesIO()
    handler._send_response = (
        lambda status, body, headers=None: captured.append((status, body)))
    handler.do_POST()
    return captured


def test_admin_session_predrain_recheck_skips_drain():
    """A claim landing between the gate and the press costs NO drain at all.

    Both config-write handlers re-check `is_active(token)` immediately before
    `_drain.drain()` (lock-free advisory read). The claim is landed on a seam
    between the gate and that re-check via the handler's own module seam
    (`admin_api.check_payload_nesting` for switch, `load_models_document` for
    reload) — deterministic, no scheduling race — and the drain is shadowed
    with a counter that must stay 0.
    """
    print("\n--- Test: Admin Session Pre-Drain Re-Check Skips the Drain ---")
    import claude_retry_proxy.server as srv
    import claude_retry_proxy.forwarder as forwarder
    import claude_retry_proxy.admin_api as admin_api
    import claude_retry_proxy.runtime_state as runtime_state
    from claude_retry_proxy import admin_session

    for path in ("/admin/api/switch", "/admin/api/reload"):
        temp_dir = tempfile.mkdtemp()
        saved = _snapshot_admin_process_state()
        real_drain = forwarder._drain.drain
        drain_calls = []
        shadow_attr = None
        shadow_orig = None
        my_token = None

        def counting_drain():
            drain_calls.append(1)
            return real_drain()

        try:
            config_path, tiers, baseline_config = _inprocess_fixture(temp_dir)
            with open(config_path, "r", encoding="utf-8") as f:
                baseline_disk = f.read()
            my_token, _gen = admin_session._session.claim()
            forwarder._drain.drain = counting_drain
            if path == "/admin/api/switch":
                shadow_attr = "check_payload_nesting"
                shadow_orig = admin_api.check_payload_nesting

                def nesting_claims(raw, _orig=shadow_orig,
                                   _probe=admin_session._session.claim):
                    _probe()  # a newer page claim lands after the gate
                    return _orig(raw)

                admin_api.check_payload_nesting = nesting_claims
                body = json.dumps({"tiers": tiers}).encode("utf-8")
            else:
                shadow_attr = "load_models_document"
                shadow_orig = admin_api.load_models_document

                def load_claims(models_path, _orig=shadow_orig,
                                _probe=admin_session._session.claim):
                    _probe()  # a newer page claim lands after the gate
                    return _orig(models_path)

                admin_api.load_models_document = load_claims
                body = b""

            captured = _drive_admin_post(srv, path, body, token=my_token)
            if not captured:
                fail("{}: the handler sent no response".format(path))
                return
            status, resp = captured[-1]
            if not _assert_retired_envelope(
                    "{} pre-drain claim".format(path), status, resp):
                return
            if drain_calls:
                fail("{}: a claim landed between the gate and the pre-drain "
                     "re-check, so the refusal must cost NO drain — the drain "
                     "ran {} time(s)".format(path, len(drain_calls)))
                return
            pass_("{}: pre-drain re-check refused 409 with zero drain "
                  "invocations".format(path))
            if runtime_state._current_config != baseline_config:
                fail("{}: the refused press changed the in-memory config"
                     .format(path))
                return
            if forwarder._drain._config_epoch != 5:
                fail("{}: the refused press bumped the epoch to {}".format(
                    path, forwarder._drain._config_epoch))
                return
            with open(config_path, "r", encoding="utf-8") as f:
                if f.read() != baseline_disk:
                    fail("{}: the refused press wrote config.json".format(path))
                    return
            if forwarder._drain._config_swapping:
                fail("{}: the refused press left the swapping flag set".format(path))
                return
            pass_("{}: no swap, epoch untouched (5), disk config unchanged"
                  .format(path))
        finally:
            if shadow_attr is not None:
                setattr(admin_api, shadow_attr, shadow_orig)
            if hasattr(forwarder._drain, "drain"):
                del forwarder._drain.drain
            _restore_admin_process_state(saved)
            shutil.rmtree(temp_dir, ignore_errors=True)


def test_admin_session_phase3_recheck_cancels_press():
    """A claim landing mid-drain cancels the press at Phase 3.

    The authoritative session re-check runs FIRST inside the Phase 3
    `_drain.lock` block, before any epoch comparison. A claim is landed from
    inside the shadowed drain (the established `test_admin_swap` /
    `test_admin_write` seam), so the press has already drained: the Phase 3
    answer is 409 `admin_session_retired`, no swap is performed, no epoch bump
    of its own is taken, and the disk config is unchanged. For reload the
    shadowed drain ALSO moves the epoch, pinning session-first precedence:
    the refusal code must be `admin_session_retired`, not
    `config_reload_stale`.
    """
    print("\n--- Test: Admin Session Phase 3 Re-Check Cancels the Press ---")
    import claude_retry_proxy.server as srv
    import claude_retry_proxy.forwarder as forwarder
    import claude_retry_proxy.runtime_state as runtime_state
    from claude_retry_proxy import admin_session

    for path in ("/admin/api/switch", "/admin/api/reload"):
        temp_dir = tempfile.mkdtemp()
        saved = _snapshot_admin_process_state()
        real_drain = forwarder._drain.drain
        my_token = None
        expected_epoch = 5
        try:
            config_path, tiers, baseline_config = _inprocess_fixture(temp_dir)
            with open(config_path, "r", encoding="utf-8") as f:
                baseline_disk = f.read()
            my_token, _gen = admin_session._session.claim()

            if path == "/admin/api/switch":
                def drain_claims_mid_swap():
                    admin_session._session.claim()  # newer claim mid-drain
                    return real_drain()

                forwarder._drain.drain = drain_claims_mid_swap
                body = json.dumps({"tiers": tiers}).encode("utf-8")
            else:
                def drain_claims_and_moves_epoch():
                    admin_session._session.claim()  # newer claim mid-drain
                    forwarder._drain._config_epoch += 1  # epoch also moves
                    return real_drain()

                forwarder._drain.drain = drain_claims_and_moves_epoch
                expected_epoch = 6
                body = b""

            captured = _drive_admin_post(srv, path, body, token=my_token)
            if not captured:
                fail("{}: the handler sent no response".format(path))
                return
            status, resp = captured[-1]
            if not _assert_retired_envelope(
                    "{} Phase 3 claim".format(path), status, resp):
                return
            parsed = json.loads(resp)
            if parsed["error"]["code"] != "admin_session_retired":
                fail("{}: expected admin_session_retired, got {!r}".format(
                    path, parsed["error"]["code"]))
                return
            pass_("{}: Phase 3 re-check answered 409 admin_session_retired "
                  "(session check precedes epoch logic)".format(path))
            if runtime_state._current_config != baseline_config:
                fail("{}: the cancelled press installed a config: {!r}".format(
                    path, runtime_state._current_config))
                return
            if forwarder._drain._config_epoch != expected_epoch:
                fail("{}: the cancelled press took its own epoch bump — "
                     "expected epoch {}, got {}".format(
                         path, expected_epoch, forwarder._drain._config_epoch))
                return
            with open(config_path, "r", encoding="utf-8") as f:
                if f.read() != baseline_disk:
                    fail("{}: the cancelled press wrote config.json".format(path))
                    return
            if forwarder._drain._config_swapping:
                fail("{}: the cancelled press left the swapping flag set"
                     .format(path))
                return
            pass_("{}: no swap installed, epoch {}, disk config unchanged, "
                  "swapping cleared".format(path, expected_epoch))
        finally:
            if hasattr(forwarder._drain, "drain"):
                del forwarder._drain.drain
            _restore_admin_process_state(saved)
            shutil.rmtree(temp_dir, ignore_errors=True)


# ===========================================================================
# Structural default-closed pattern
# ===========================================================================

def test_admin_session_structural_gates():
    """The gate call is present in BOTH config-write handlers.

    The future-endpoint guarantee is the pattern, and the pattern is what this
    check pins: each config-write handler calls `_require_active_session(self)`
    before any other refusal, threads the token to BOTH re-checks (pre-drain
    and Phase 3), switch's gate precedes its Content-Length/body read, and
    reload reads no body at all.
    """
    print("\n--- Test: Admin Session Structural Gates ---")
    import inspect
    from claude_retry_proxy import admin_api
    switch_src = inspect.getsource(admin_api.AdminHandlerMixin._admin_handle_switch)
    reload_src = inspect.getsource(admin_api.AdminHandlerMixin._admin_handle_reload)
    problems = []
    for name, src in (("switch", switch_src), ("reload", reload_src)):
        if "active, token = _require_active_session(self)" not in src:
            problems.append(
                "{}: no `active, token = _require_active_session(self)` gate "
                "call".format(name))
        elif "if not active:" not in src:
            problems.append("{}: gate result is not acted on".format(name))
        rechecks = src.count("admin_session._session.is_active(token)")
        if rechecks != 2:
            problems.append(
                "{}: expected TWO re-checks of "
                "`admin_session._session.is_active(token)` (pre-drain + Phase 3), "
                "found {}".format(name, rechecks))
    gate_at = switch_src.find("active, token = _require_active_session(self)")
    body_read_at = switch_src.find('self.headers.get("Content-Length"')
    if gate_at == -1 or body_read_at == -1 or gate_at > body_read_at:
        problems.append(
            "switch: the session gate does not precede the Content-Length/body "
            "read (gate_at={}, body_read_at={})".format(gate_at, body_read_at))
    if 'self.headers.get("Content-Length"' in reload_src:
        problems.append("reload: reads a Content-Length although reload reads "
                        "no request body")
    if problems:
        fail("; ".join(problems))
        return
    pass_("both config-write handlers carry the gate call + pre-drain + Phase 3 "
          "re-checks; switch's gate precedes the body read; reload reads no body")


# ===========================================================================
# CLI two-step: mock-surface failure branches
# ===========================================================================

class _FakeCliResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def _drive_cmd_reload(fake_open):
    """Run cli.cmd_reload against a fake localhost opener.

    Returns (rc, stdout_text, recorded_requests) where each request tuple is
    (method, full_url, header_items_list). `_read_state` is mocked to a live
    state naming this process's pid so cmd_reload needs no real proxy.
    """
    import contextlib
    import claude_retry_proxy.cli as cli

    class _Opener:
        def __init__(self):
            self.requests = []

        def open(self, req, timeout=None):
            self.requests.append(
                (req.get_method(), req.full_url,
                 [(k, v) for k, v in req.header_items()]))
            return fake_open(req, timeout)

    opener = _Opener()
    saved_state, saved_opener = cli._read_state, cli._LOCAL_OPENER
    out = io.StringIO()
    try:
        cli._read_state = lambda: {"pid": os.getpid(), "port": 54321}
        cli._LOCAL_OPENER = opener
        with contextlib.redirect_stdout(out):
            rc = cli.cmd_reload(None)
    finally:
        cli._read_state = saved_state
        cli._LOCAL_OPENER = saved_opener
    return rc, out.getvalue(), opener.requests


def _header_value(header_items, name):
    """Case-insensitive header lookup over [(name, value), ...]."""
    for key, value in header_items:
        if key.lower() == name.lower():
            return value
    return None


def test_cli_reload_claim_failure_no_reload():
    """Every claim-failure mode prints the distinct error, exits 1, and never
    attempts the reload POST."""
    print("\n--- Test: CLI Reload Claim Failure Never Attempts Reload ---")
    import urllib.error

    def raise_http_error(url, code, body):
        raise urllib.error.HTTPError(
            url, code, "Error", {}, io.BytesIO(body))

    def transport_failure(req, timeout):
        raise urllib.error.URLError("connection refused")

    def non_200(req, timeout):
        raise_http_error(req.full_url, 500, b"boom")

    def bad_json(req, timeout):
        return _FakeCliResponse(b"not json")

    def non_dict(req, timeout):
        return _FakeCliResponse(b"[1, 2]")

    def header_unsafe_token(req, timeout):
        return _FakeCliResponse(json.dumps(
            {"token": "a\nb", "generation": 1}).encode("utf-8"))

    def bool_generation(req, timeout):
        return _FakeCliResponse(json.dumps(
            {"token": "goodtoken", "generation": True}).encode("utf-8"))

    def missing_token(req, timeout):
        return _FakeCliResponse(json.dumps({"generation": 1}).encode("utf-8"))

    cases = [
        ("transport failure", transport_failure),
        ("non-200 claim response", non_200),
        ("malformed 200 (invalid JSON)", bad_json),
        ("malformed 200 (non-object)", non_dict),
        ("malformed 200 (header-unsafe token)", header_unsafe_token),
        ("malformed 200 (generation true)", bool_generation),
        ("malformed 200 (missing token)", missing_token),
    ]
    for label, fake_open in cases:
        rc, stdout, requests = _drive_cmd_reload(fake_open)
        if rc != 1:
            fail("{}: a claim failure must exit 1, got {}".format(label, rc))
            return
        if "could not claim an admin session" not in stdout:
            fail("{}: the claim-failure message is missing from stdout: "
                 "{!r}".format(label, stdout[:300]))
            return
        urls = [url for _method, url, _hdrs in requests]
        reload_urls = [u for u in urls if u.endswith("/admin/api/reload")]
        if reload_urls:
            fail("{}: the reload POST was attempted after a claim failure "
                 "({}) — the reload must never run tokenless".format(
                     label, reload_urls))
            return
        if len(urls) != 1 or not urls[0].endswith("/admin/api/session"):
            fail("{}: expected exactly one request (the session claim), got "
                 "{!r}".format(label, urls))
            return
        pass_("{}: exit 1 with the distinct message, no reload POST".format(label))


def test_cli_reload_session_retired_409_envelope():
    """A 409 admin_session_retired on the reload POST renders the envelope
    message, and the reload POST carries the claimed X-Admin-Session token."""
    print("\n--- Test: CLI Reload 409 admin_session_retired Envelope ---")
    import urllib.error

    retire_message = ("the admin session is no longer active; reload the admin "
                      "page to take control")
    envelope = {
        "type": "error",
        "error": {
            "type": "api_error",
            "code": "admin_session_retired",
            "message": retire_message,
        },
        "request_id": "req-cli-1",
    }

    def fake_open(req, timeout):
        if req.full_url.endswith("/admin/api/session"):
            return _FakeCliResponse(json.dumps(
                {"token": "goodtoken", "generation": 4}).encode("utf-8"))
        raise urllib.error.HTTPError(
            req.full_url, 409, "Conflict", {},
            io.BytesIO(json.dumps(envelope).encode("utf-8")))

    rc, stdout, requests = _drive_cmd_reload(fake_open)
    if rc != 1:
        fail("a 409 admin_session_retired on reload must exit 1, got "
             "{}".format(rc))
        return
    if retire_message not in stdout:
        fail("the envelope message was not rendered: {!r}".format(stdout[:300]))
        return
    if "api_error" in stdout or "request_id" in stdout:
        fail("the rendering leaked envelope structure instead of the message: "
             "{!r}".format(stdout[:300]))
        return
    urls = [url for _m, url, _h in requests]
    if len(urls) != 2 or not urls[0].endswith("/admin/api/session") \
            or not urls[1].endswith("/admin/api/reload"):
        fail("expected the claim then the reload POST, got {!r}".format(urls))
        return
    token_header = _header_value(requests[1][2], "X-Admin-Session")
    if token_header != "goodtoken":
        fail("the reload POST must carry the claimed X-Admin-Session token; "
             "got {!r}".format(token_header))
        return
    pass_("a 409 admin_session_retired reload renders the envelope message and "
          "the reload POST carried the claimed token")


ALL_TESTS = [
    ("admin-session-claim-semantics",
     test_admin_session_claim_semantics),
    ("admin-session-preclaim-and-nonascii-probes",
     test_admin_session_preclaim_and_nonascii_probes),
    ("admin-session-write-gate-matrix",
     test_admin_session_write_gate_matrix),
    ("admin-session-refusal-matrix-after-gate",
     test_admin_session_refusal_matrix_after_gate),
    ("admin-session-endpoint-hygiene",
     test_admin_session_endpoint_hygiene),
    ("admin-session-predrain-recheck-skips-drain",
     test_admin_session_predrain_recheck_skips_drain),
    ("admin-session-phase3-recheck-cancels-press",
     test_admin_session_phase3_recheck_cancels_press),
    ("admin-session-structural-gates",
     test_admin_session_structural_gates),
    ("cli-reload-claim-failure-no-reload",
     test_cli_reload_claim_failure_no_reload),
    ("cli-reload-session-retired-409-envelope",
     test_cli_reload_session_retired_409_envelope),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_admin_session")
