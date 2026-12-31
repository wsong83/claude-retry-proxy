"""Harness-behavior tests: port-ownership fallback, proxy-port bind
retry, failure artifact preservation (plan
2026-11-12-test-harness-port-hardening); plus the bind-hazard pins — the
bind-collision predicate arms, the no-reuse server class contract, the
plain-socket fallback mechanic, and the AST wiring pin (plan
2026-12-31-test-bind-hazard-hardening)."""
import ast
import errno
import http.server
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading

import _harness
from _harness import (
    _MockHTTPServer,
    _NoReuseHTTPServer,
    _bind_collision,
    _bind_mock_server,
    _create_test_config,
    _create_test_keys_plain,
    _send_proxy_request,
    _spawn_proxy_with_bind_retry,
    _start_mode_proxy,
    fail,
    find_free_port,
    pass_,
    run_cli,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The pre-round harness the wiring pin's teeth proof must fail against.
PRE_ROUND_HARNESS_REF = "b55d058:tests/_harness.py"

# Startup validation requires all three tiers (config.py), so every
# fixture uses the same three-tier shape the admin tests use.
_TIERS = {
    "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
    "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
    "opus": {"provider": "p", "model": "claude-opus-5"},
}


def _hold_a_port():
    """Occupy a TCP port with a silent listener; returns (server, port)."""
    class Silent(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass
    server = _MockHTTPServer(("127.0.0.1", 0), Silent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def test_bind_fallback_rebinds_and_url_follows():
    """A vendor port held by a foreign listener: the mock rebinds
    ephemeral, the vendor URL follows the bound port, and the request
    path still works end to end."""
    print("\n--- Test: Harness Bind Fallback Rebinds, URL Follows ---")
    holder, held_port = _hold_a_port()
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(held_port),
                     "key": "k"}}
    before_url = vendors["p"]["url"]
    td, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_mode_proxy(_TIERS, vendors)
    if proc is None:
        fail("setup failed entirely (probe never succeeded)")
        holder.shutdown()
        holder.server_close()
        return
    try:
        after_url = vendors["p"]["url"]
        if after_url == before_url:
            fail("vendor URL was not repointed off the held port: "
                 "{!r}".format(after_url))
            return
        bound_port = mock_servers["p"]["server"].server_address[1]
        if str(bound_port) not in after_url:
            fail("URL {!r} does not carry the bound port {}".format(
                after_url, bound_port))
            return
        body = json.dumps({"model": "sonnet",
                           "messages": [{"role": "user", "content": "hi"}]})
        status, resp = _send_proxy_request(proxy_port, body=body)
        if status != 200:
            fail("end-to-end request failed: {} {!r}".format(status, resp[:200]))
            return
        pass_("mock rebound off the held port, URL followed, request OK")
    finally:
        cleanup()
        holder.shutdown()
        holder.server_close()


def test_proxy_port_busy_retries_once():
    """A proxy spawn onto a held port: the connect-only probe success is
    rejected by marker-vs-liveness discrimination, the dead child's
    stderr names the busy port, and one retry on a fresh port comes up
    ready."""
    print("\n--- Test: Harness Proxy Port Busy Retries Once ---")
    holder, held_port = _hold_a_port()
    temp_dir = tempfile.mkdtemp(prefix="harness_hard_")
    trace_fd, trace_file = tempfile.mkstemp(suffix=".jsonl", dir=temp_dir)
    os.close(trace_fd)
    port = held_port
    proc = None
    try:
        config_path = _create_test_config(temp_dir, _TIERS)
        keys_path = _create_test_keys_plain(
            temp_dir, {"p": {"url": "http://127.0.0.1:1", "key": "k"}})
        port, proc, probe_ok = _spawn_proxy_with_bind_retry(
            held_port, config_path=config_path, keys_path=keys_path,
            passphrase=None, trace_file=trace_file)
        if not probe_ok:
            fail("retry did not bring the proxy up on a fresh port")
            return
        if port == held_port:
            fail("returned port {} is the held port".format(port))
            return
        if proc.poll() is not None:
            fail("returned proc is not alive")
            return
        pass_("proxy respawned on fresh port {} after bind collision".format(port))
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        holder.shutdown()
        holder.server_close()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_cleanup_preserves_artifacts_on_failure():
    """With the failure flag set, cleanup() keeps temp_dir, the trace
    file, and a stderr dump, and prints their paths. (The removal branch
    is pinned by the Step 10 suite-level no-residue check, not here.)"""
    print("\n--- Test: Harness Cleanup Preserves Artifacts on Failure ---")
    vendors = {"p": {"url": "http://127.0.0.1:{}".format(find_free_port()),
                     "key": "k"}}
    td, proxy_port, proc, mock_servers, trace_file, cleanup = \
        _start_mode_proxy(_TIERS, vendors)
    if proc is None:
        fail("setup failed")
        return
    _harness._TEST_FAILED = True
    cleanup()
    try:
        if not os.path.isdir(td):
            fail("cleanup() deleted temp_dir despite the failure flag")
            return
        if not os.path.exists(trace_file):
            fail("cleanup() deleted the trace file despite the failure flag")
            return
        if not os.path.exists(os.path.join(td, "proxy-stderr.log")):
            fail("cleanup() wrote no proxy-stderr.log despite the failure flag")
            return
        pass_("failure flag preserves temp_dir, trace file, stderr dump")
    finally:
        _harness._TEST_FAILED = False
        shutil.rmtree(td, ignore_errors=True)


def test_bind_collision_predicate_arms():
    """_bind_collision matches bind collisions on both arms and rejects a
    non-collision OSError: two-arg EADDRINUSE (a single-arg OSError leaves
    .errno None), winerror 10048 independently of the errno arm (attribute
    assignment — the keyword form raises TypeError), and EBADF false."""
    print("\n--- Test: Harness Bind-Collision Predicate Arms ---")
    eaddrinuse = OSError(errno.EADDRINUSE, "address already in use")
    if not _bind_collision(eaddrinuse):
        fail("_bind_collision(EADDRINUSE) is falsy, expected True "
             "(errno={!r})".format(eaddrinuse.errno))
        return
    pass_("two-arg EADDRINUSE matches")

    winerror = OSError(errno.EACCES, "x")
    winerror.winerror = 10048
    if winerror.errno == errno.EADDRINUSE:
        fail("winerror fixture errno equals EADDRINUSE — the winerror arm "
             "would not be independent")
        return
    if not _bind_collision(winerror):
        fail("_bind_collision(EACCES + winerror=10048) is falsy, expected "
             "True via the winerror arm")
        return
    pass_("winerror 10048 matches independently of errno")

    ebadf = OSError(errno.EBADF, "x")
    if _bind_collision(ebadf):
        fail("_bind_collision(EBADF) is truthy, expected False")
        return
    pass_("non-collision errno does not match")


def test_no_reuse_httpserver_contract():
    """_NoReuseHTTPServer refuses reuse on every platform (portable
    class-contract pin): a bind over any in-use port must fail loudly."""
    print("\n--- Test: Harness No-Reuse Server Contract ---")
    if _NoReuseHTTPServer.allow_reuse_address is not False:
        fail("_NoReuseHTTPServer.allow_reuse_address is {!r}, expected "
             "False".format(_NoReuseHTTPServer.allow_reuse_address))
        return
    pass_("_NoReuseHTTPServer.allow_reuse_address is False")


def test_bind_mock_server_fallback_plain_socket_occupier():
    """A plain-socket occupier (no SO_REUSEADDR) on the preferred port makes
    _bind_mock_server land on a different port via the ephemeral fallback;
    teardown is server_close() only (shutdown() deadlocks on a server whose
    serve_forever never started)."""
    print("\n--- Test: Harness Bind Fallback Plain-Socket Occupier ---")
    occupier = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server = None
    try:
        occupier.bind(("127.0.0.1", 0))
        occupier.listen(1)
        preferred_port = occupier.getsockname()[1]
        server = _bind_mock_server(
            http.server.BaseHTTPRequestHandler, preferred_port)
        bound_port = server.server_address[1]
        if bound_port == preferred_port:
            fail("_bind_mock_server bound the occupied preferred port {} "
                 "instead of falling back".format(preferred_port))
            return
        pass_("fallback landed on port {} (preferred {} occupied)".format(
            bound_port, preferred_port))
    finally:
        if server is not None:
            server.server_close()
        occupier.close()


def _wiring_pin_failures(source):
    """Run the no-reuse bind wiring-pin AST predicates over *source*.

    Parses once and matches structural nodes only — never regex over
    unparsed text. Returns a list of failure strings (empty = pinned):
    the spine delegates with server_cls=_NoReuseHTTPServer, the
    caller_owns_ports branch's if body constructs _NoReuseHTTPServer and
    calls _bind_collision, and _bind_mock_server constructs server_cls(...)
    at both its preferred-port and ephemeral-fallback bind sites.
    """
    failures = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return ["syntax error parsing harness source: {}".format(exc)]
    funcs = {n.name: n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef)}

    def executable(func):
        body = func.body
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body = body[1:]
        nodes = []
        for stmt in body:
            nodes.extend(ast.walk(stmt))
        return nodes

    def call_name(call):
        if isinstance(call.func, ast.Name):
            return call.func.id
        if isinstance(call.func, ast.Attribute):
            return call.func.attr
        return None

    spine = funcs.get("_setup_sse_rewrite_case")
    if spine is None:
        failures.append("_setup_sse_rewrite_case not found")
    else:
        spine_ok = False
        for node in executable(spine):
            if (isinstance(node, ast.Call)
                    and call_name(node) == "_bind_mock_server"):
                for kw in node.keywords:
                    if (kw.arg == "server_cls"
                            and isinstance(kw.value, ast.Name)
                            and kw.value.id == "_NoReuseHTTPServer"):
                        spine_ok = True
        if not spine_ok:
            failures.append(
                "_setup_sse_rewrite_case does not call _bind_mock_server("
                "..., server_cls=_NoReuseHTTPServer)")

    tier_setup = funcs.get("_setup_tier_routing_test")
    if tier_setup is None:
        failures.append("_setup_tier_routing_test not found")
    else:
        branch = None
        for node in ast.walk(tier_setup):
            if (isinstance(node, ast.If)
                    and isinstance(node.test, ast.Name)
                    and node.test.id == "caller_owns_ports"):
                branch = node
                break
        if branch is None:
            failures.append(
                "_setup_tier_routing_test has no caller_owns_ports branch")
        else:
            branch_nodes = []
            for stmt in branch.body:
                branch_nodes.extend(ast.walk(stmt))
            if not any(isinstance(n, ast.Call)
                       and call_name(n) == "_NoReuseHTTPServer"
                       for n in branch_nodes):
                failures.append(
                    "caller_owns_ports branch does not construct "
                    "_NoReuseHTTPServer")
            if not any(isinstance(n, ast.Call)
                       and call_name(n) == "_bind_collision"
                       for n in branch_nodes):
                failures.append(
                    "caller_owns_ports branch does not call _bind_collision")

    binder = funcs.get("_bind_mock_server")
    if binder is None:
        failures.append("_bind_mock_server not found")
    else:
        preferred = []
        fallback = []
        for try_node in [n for n in executable(binder)
                         if isinstance(n, ast.Try)]:
            for stmt in try_node.body:
                for n in ast.walk(stmt):
                    if (isinstance(n, ast.Call)
                            and isinstance(n.func, ast.Name)
                            and n.func.id == "server_cls"):
                        preferred.append(n)
            for handler in try_node.handlers:
                for stmt in handler.body:
                    for n in ast.walk(stmt):
                        if (isinstance(n, ast.Call)
                                and isinstance(n.func, ast.Name)
                                and n.func.id == "server_cls"):
                            fallback.append(n)
        if not preferred:
            failures.append(
                "_bind_mock_server preferred-port bind does not call "
                "server_cls(...)")
        if not fallback:
            failures.append(
                "_bind_mock_server ephemeral-fallback bind does not call "
                "server_cls(...)")
    return failures


def test_no_reuse_bind_wiring_pinned():
    """The durable AST wiring pin over tests/_harness.py: the spine
    delegates its bind with server_cls=_NoReuseHTTPServer, the
    caller_owns_ports branch constructs _NoReuseHTTPServer and calls
    _bind_collision inside that branch's if body, and _bind_mock_server
    constructs server_cls(...) at both bind sites. Teeth proof: the same
    predicates must FAIL on the pre-round harness parsed from git (never
    overwriting the worktree) and PASS on the worktree."""
    print("\n--- Test: Harness No-Reuse Bind Wiring Pinned ---")
    harness_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "_harness.py")
    with open(harness_path, "r", encoding="utf-8") as handle:
        worktree_source = handle.read()
    worktree_failures = _wiring_pin_failures(worktree_source)
    if worktree_failures:
        fail("worktree harness FAILs the wiring pin: {}".format(
            "; ".join(worktree_failures)))
        return
    pass_("worktree PASS: spine server_cls=_NoReuseHTTPServer, branch-scoped "
          "no-reuse/_bind_collision, server_cls(...) at both bind sites")

    try:
        result = subprocess.run(
            ["git", "show", PRE_ROUND_HARNESS_REF],
            cwd=REPO_ROOT, capture_output=True, text=True,
            encoding="utf-8", timeout=30)
    except Exception as exc:
        fail("teeth proof could not read the pre-round harness from git: "
             "{}: {}".format(type(exc).__name__, exc))
        return
    if result.returncode != 0 or not result.stdout.strip():
        fail("teeth proof: git show {} failed (rc={}): {}".format(
            PRE_ROUND_HARNESS_REF, result.returncode,
            (result.stderr or "").strip()))
        return
    pre_round_failures = _wiring_pin_failures(result.stdout)
    if not pre_round_failures:
        fail("teeth proof: the pin PASSES the pre-round harness ({}) — it "
             "cannot distinguish the two trees".format(PRE_ROUND_HARNESS_REF))
        return
    pass_("teeth proof: pre-round {} FAILs the pin ({} failures: {}); "
          "worktree PASSes".format(
              PRE_ROUND_HARNESS_REF, len(pre_round_failures),
              "; ".join(pre_round_failures)))


ALL_TESTS = [
    ("harness-bind-fallback-rebinds-and-url-follows",
     test_bind_fallback_rebinds_and_url_follows),
    ("harness-proxy-port-busy-retries-once",
     test_proxy_port_busy_retries_once),
    ("harness-cleanup-preserves-artifacts-on-failure",
     test_cleanup_preserves_artifacts_on_failure),
    ("harness-bind-collision-predicate-arms",
     test_bind_collision_predicate_arms),
    ("harness-no-reuse-server-allow-reuse-false",
     test_no_reuse_httpserver_contract),
    ("harness-bind-fallback-plain-socket-occupier",
     test_bind_mock_server_fallback_plain_socket_occupier),
    ("harness-no-reuse-bind-wiring-pinned",
     test_no_reuse_bind_wiring_pinned),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_harness_hardening")
