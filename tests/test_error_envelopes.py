"""Request-entry rejection and error-envelope conformance tests.

Part of the claude-retry-proxy suite; runnable standalone.
"""

import json
import shutil
import socket
import subprocess
import tempfile
from _harness import (
    _create_test_config,
    _create_test_keys_plain,
    _send_proxy_request,
    _setup_tier_routing_test,
    _start_proxy_server_directly,
    fail,
    find_free_port,
    pass_,
    run_cli,
)


# ===========================================================================
# Standard-envelope conformance tests
#
# The proxy is a drop-in replacement for the Anthropic Messages API, so its
# own error responses must carry the standard envelope:
#   {"type":"error","error":{"type":<taxonomy>,"code":<proxy code>,
#    "message":…},"request_id":…}
# error.code is the proxy discriminator; error.type is the Anthropic category.
# ===========================================================================

def test_non_object_body_rejected():
    """Every non-object JSON body returns 400 invalid_body_type, never a
    dropped connection.

    A body that is valid JSON but not an object (null, 123, "x", [1,2],
    true, 3.14) previously raised AttributeError on data.get(...) and
    aborted the request with zero bytes. Each shape must now produce a
    parseable 400 with error.code == "invalid_body_type" and the upstream
    must receive nothing.
    """
    print("\n--- Test: Non-Object Body Rejected With invalid_body_type ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}

    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return

    corpus = ["null", "123", '"x"', "[1,2]", "true", "3.14"]
    try:
        for label in corpus:
            status, resp_body = _send_proxy_request(proxy_port, body=label)
            if status == 400:
                try:
                    data = json.loads(resp_body)
                except Exception as e:
                    fail("body {}: 400 is not valid JSON: {} ({!r})".format(
                        label, e, resp_body[:200]))
                    continue
                code = (data.get("error") or {}).get("code")
                if code == "invalid_body_type":
                    pass_("body {} -> 400 invalid_body_type".format(label))
                else:
                    fail("body {}: expected error.code invalid_body_type, got {!r}".format(
                        label, code))
            elif status == 0:
                fail("body {} caused crash (connection error)".format(label))
            else:
                fail("body {} should return 400, got {}".format(label, status))

        reqs = mock_servers["p"]["requests"]
        if len(reqs) == 0:
            pass_("Upstream received no requests for any non-object body")
        else:
            fail("Upstream received {} requests for non-object bodies".format(len(reqs)))

    finally:
        cleanup()


def test_error_envelope_shape():
    """Representative error per status family carries the standard envelope.

    path_not_allowed (400), payload_too_large (413) and upstream_unreachable
    (502, read from the RESPONSE not the trace) each carry top-level
    type=="error", an error object with type/code/message, and a non-empty
    top-level request_id.
    """
    print("\n--- Test: Error Envelope Shape ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}

    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return

    def _check(label, status, resp_body, expect_type, expect_code):
        if status == 0:
            fail("{}: caused crash (connection error)".format(label))
            return
        try:
            data = json.loads(resp_body)
        except Exception as e:
            fail("{}: body is not valid JSON: {} ({!r})".format(label, e, resp_body[:200]))
            return
        if data.get("type") != "error":
            fail("{}: top-level type != 'error': {!r}".format(label, data.get("type")))
            return
        err = data.get("error")
        if not isinstance(err, dict):
            fail("{}: error is not an object: {!r}".format(label, err))
            return
        if err.get("type") != expect_type:
            fail("{}: error.type expected {!r}, got {!r}".format(label, expect_type, err.get("type")))
            return
        if err.get("code") != expect_code:
            fail("{}: error.code expected {!r}, got {!r}".format(label, expect_code, err.get("code")))
            return
        if not isinstance(err.get("message"), str) or err.get("message") == "":
            fail("{}: error.message missing or empty: {!r}".format(label, err.get("message")))
            return
        rid = data.get("request_id")
        if not isinstance(rid, str) or rid == "":
            fail("{}: top-level request_id missing or empty: {!r}".format(label, rid))
            return
        pass_("{}: envelope type/code/request_id correct".format(label))

    try:
        # 400 family — method_not_allowed is unreachable via the client (non-POST
        # /v1/* falls through to the framework 501); path_not_allowed is
        # reachable only for methods that reach _forward_request_impl, so drive
        # the "Method not allowed" branch via OPTIONS on /v1/* is not possible
        # either. payload_too_large is reachable by Content-Length over the cap.
        body = json.dumps({"model": "sonnet", "messages": [{"role": "user", "content": "hi"}]})

        # 400 — path_not_allowed: POST to a non-/v1/ path reaches the impl with
        # method POST, so the method check passes and the path check trips.
        status, resp_body = _send_proxy_request(proxy_port, path="/not-v1/messages", body=body)
        _check("path_not_allowed (400)", status, resp_body,
               "invalid_request_error", "path_not_allowed")

        # 413 — payload_too_large: advertise a Content-Length over the cap.
        import http.client as _hc
        conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        conn.putrequest("POST", "/v1/messages")
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(32 * 1024 * 1024 + 1))
        conn.endheaders()
        resp = conn.getresponse()
        status = resp.status
        resp_body = resp.read()
        conn.close()
        _check("payload_too_large (413)", status, resp_body,
               "request_too_large", "payload_too_large")

        # 502 — upstream_unreachable: point the provider at a closed port.
        # _setup_tier_routing_test would bind a live mock at that port, so
        # drive the server directly with a two-file pair and a bounded retry
        # count (a dead port would otherwise cost 10 retries of backoff).
        dead_port = find_free_port()
        dead_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        dead_sock.bind(("127.0.0.1", dead_port))
        dead_sock.close()
        d_temp = tempfile.mkdtemp(prefix="proxy_deadup_")
        d_tiers = {
            "haiku": {"provider": "dead", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "dead", "model": "claude-sonnet-5"},
            "opus": {"provider": "dead", "model": "claude-opus-5"},
        }
        d_vendors = {"dead": {"url": f"http://127.0.0.1:{dead_port}", "key": "k"}}
        d_config = _create_test_config(
            d_temp, d_tiers, models={"dead": ["claude-haiku-4-5",
                                              "claude-sonnet-5",
                                              "claude-opus-5"]})
        d_keys = _create_test_keys_plain(d_temp, d_vendors)
        d_port = find_free_port()
        d_proc = None
        try:
            d_proc, d_ok = _start_proxy_server_directly(
                d_port, config_path=d_config, keys_path=d_keys, passphrase=None,
                extra_env={"PROXY_MAX_RETRIES": "1",
                           "PROXY_INITIAL_DELAY": "1",
                           "PROXY_MAX_DELAY": "1"})
            if not d_ok:
                fail("502 check: failed to start dead-upstream proxy")
            else:
                status, resp_body = _send_proxy_request(d_port, body=body)
                _check("upstream_unreachable (502)", status, resp_body,
                       "api_error", "upstream_unreachable")
        finally:
            # Terminate the directly-spawned dead-upstream proxy before the
            # temp dir goes. Leaving it live leaks a LISTENING socket whose
            # heartbeat re-creates the per-run state file naming a live PID,
            # so a later CLI `start` reads "Proxy already running".
            if d_proc is not None:
                d_proc.terminate()
                try:
                    d_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    d_proc.kill()
            shutil.rmtree(d_temp, ignore_errors=True)

    finally:
        cleanup()


def test_unrecognized_model_injection_safe():
    """A model name carrying JSON metacharacters cannot break the envelope.

    The message interpolates the client-supplied model name verbatim, so the
    body must be produced by json.dumps, not string interpolation — a "
    or \\ in the model name would otherwise yield malformed JSON or allow
    field injection. The response must round-trip through json.loads with the
    model name confined to error.message.
    """
    print("\n--- Test: Unrecognized Model Injection Safety ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}

    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return

    evil_model = 'x\\",\\"code\\":\\"pwn'
    body = json.dumps({"model": evil_model, "messages": [{"role": "user", "content": "hi"}]})
    try:
        status, resp_body = _send_proxy_request(proxy_port, body=body)
        if status != 400:
            fail("injection case: expected 400, got {}".format(status))
            return
        try:
            data = json.loads(resp_body)
        except Exception as e:
            fail("injection case: body did not round-trip through json.loads: {} ({!r})".format(
                e, resp_body[:200]))
            return

        if set(data.keys()) != {"type", "error", "request_id"}:
            fail("injection case: top-level keys unexpected: {!r}".format(sorted(data.keys())))
            return
        err = data["error"]
        if set(err.keys()) != {"type", "code", "message"}:
            fail("injection case: error keys unexpected: {!r}".format(sorted(err.keys())))
            return
        if err.get("code") != "unrecognized_model":
            fail("injection case: expected code unrecognized_model, got {!r}".format(err.get("code")))
            return
        if evil_model not in err.get("message", ""):
            fail("injection case: model name not confined to error.message: {!r}".format(err.get("message")))
            return
        pass_("injection-safe: model name round-trips inside error.message only")

    finally:
        cleanup()


def test_get_v1_models_404_envelope():
    """GET /v1/models is an Anthropic-surface 404 carrying the envelope.

    do_GET's default branch answers any non-admin GET. That response is not
    admin, so it must use the standard envelope with error.type
    not_found_error and code not_found.
    """
    print("\n--- Test: GET /v1/models 404 Envelope ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}

    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return

    import http.client as _hc
    try:
        conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        conn.request("GET", "/v1/models")
        resp = conn.getresponse()
        status = resp.status
        resp_body = resp.read()
        conn.close()

        if status != 404:
            fail("GET /v1/models: expected 404, got {}".format(status))
            return
        try:
            data = json.loads(resp_body)
        except Exception as e:
            fail("GET /v1/models: 404 body is not valid JSON: {} ({!r})".format(e, resp_body[:200]))
            return
        err = data.get("error")
        if not isinstance(err, dict):
            fail("GET /v1/models: error is not an object: {!r}".format(err))
            return
        if err.get("type") != "not_found_error" or err.get("code") != "not_found":
            fail("GET /v1/models: expected not_found_error/not_found, got {!r}/{!r}".format(
                err.get("type"), err.get("code")))
            return
        if data.get("type") != "error":
            fail("GET /v1/models: top-level type != 'error': {!r}".format(data.get("type")))
            return
        rid = data.get("request_id")
        if not isinstance(rid, str) or rid == "":
            fail("GET /v1/models: request_id missing or empty: {!r}".format(rid))
            return
        pass_("GET /v1/models -> 404 not_found_error/not_found envelope")

    finally:
        cleanup()


ERROR_ENVELOPE_TESTS = [
    ("non-object-body-rejected", test_non_object_body_rejected),
    ("error-envelope-shape", test_error_envelope_shape),
    ("unrecognized-model-injection-safe", test_unrecognized_model_injection_safe),
    ("get-v1-models-404-envelope", test_get_v1_models_404_envelope),
]


if __name__ == "__main__":
    run_cli(ERROR_ENVELOPE_TESTS, "claude-retry-proxy tests: test_error_envelopes")
