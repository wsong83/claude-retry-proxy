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
# The pre-round harness the spawn-cleanup pin's teeth proof must fail
# against: a fixed commit — never HEAD, a branch, or a rev-parse expression.
PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP = "d44564c:tests/_harness.py"
# The round-start commit the counting-flaky-stub pin's teeth proof baselines
# against: a bare SHA literal (no ':'), composed with literal path suffixes
# inside the argument-list git calls for the three pre-round files (the
# harness plus both consumer files). Never HEAD, a branch, or a rev-parse
# expression.
PRE_ROUND_HARNESS_REF_FLAKY_STUB = "f1b437d"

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


def _call_name(call):
    """attr/id name of a Call's func, else None."""
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _git_show_pre_round(ref):
    """Read a pre-round file from git without touching the worktree.

    Argument-list form (never shell=True, never a composed shell string);
    `ref` is a frozen literal the caller supplies — a bare round-start SHA
    composed with a literal path suffix, or a path-qualified literal.
    Returns (source, error): source is the git-show stdout on success,
    error is a failure message (None on success).
    """
    try:
        result = subprocess.run(
            ["git", "show", ref],
            cwd=REPO_ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30)
    except Exception as exc:
        return None, ("teeth proof could not read the pre-round file from "
                      "git: {}: {}".format(type(exc).__name__, exc))
    if result.returncode != 0 or not result.stdout.strip():
        return None, "teeth proof: git show {} failed (rc={}): {}".format(
            ref, result.returncode, (result.stderr or "").strip())
    return result.stdout, None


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

    spine = funcs.get("_setup_sse_rewrite_case")
    if spine is None:
        failures.append("_setup_sse_rewrite_case not found")
    else:
        spine_ok = False
        for node in executable(spine):
            if (isinstance(node, ast.Call)
                    and _call_name(node) == "_bind_mock_server"):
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
                       and _call_name(n) == "_NoReuseHTTPServer"
                       for n in branch_nodes):
                failures.append(
                    "caller_owns_ports branch does not construct "
                    "_NoReuseHTTPServer")
            if not any(isinstance(n, ast.Call)
                       and _call_name(n) == "_bind_collision"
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

    pre_round_source, error = _git_show_pre_round(PRE_ROUND_HARNESS_REF)
    if error is not None:
        fail(error)
        return
    pre_round_failures = _wiring_pin_failures(pre_round_source)
    if not pre_round_failures:
        fail("teeth proof: the pin PASSES the pre-round harness ({}) — it "
             "cannot distinguish the two trees".format(PRE_ROUND_HARNESS_REF))
        return
    pass_("teeth proof: pre-round {} FAILs the pin ({} failures: {}); "
          "worktree PASSes".format(
              PRE_ROUND_HARNESS_REF, len(pre_round_failures),
              "; ".join(pre_round_failures)))


def _spawn_cleanup_pin_failures(source):
    """Run the spawn-cleanup wiring-pin AST predicates over *source*.

    Parses once and matches structural nodes only — never regex over
    unparsed text. Returns a list of failure strings (empty = pinned):
    _make_spawn_cleanup is defined exactly once with the four parameters
    (proc, mock_servers, temp_dir, trace_file); its returned closure
    carries the terminate/wait/kill sequence, the guarded mock-server
    shutdown, the evidence-preservation branch (inside the closure, never
    hoisted into the factory body), shutil.rmtree, and
    _remove_test_state_file(); each of the three spawn helpers delegates
    to the factory with its arguments in the factory's parameter order,
    keeps no nested def cleanup, and returns its unchanged tuple shape;
    and both policy-comment anchors and the exc_info condition appear
    exactly once in the file.
    """
    failures = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return ["syntax error parsing harness source: {}".format(exc)]
    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    expected_params = ["proc", "mock_servers", "temp_dir", "trace_file"]

    def body_nodes(func, exclude_nested=True):
        nodes = []
        for stmt in func.body:
            if exclude_nested and isinstance(stmt, (ast.FunctionDef,
                                                    ast.AsyncFunctionDef)):
                continue
            nodes.extend(ast.walk(stmt))
        return nodes

    def is_ms_server_call(call):
        """attr name for `ms["server"].<attr>(...)`, else None."""
        if not (isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)):
            return None
        sub = call.func.value
        if (isinstance(sub, ast.Subscript)
                and isinstance(sub.value, ast.Name)
                and sub.value.id == "ms"
                and isinstance(sub.slice, ast.Constant)
                and sub.slice.value == "server"):
            return call.func.attr
        return None

    def is_exc_info_cond(expr):
        """True for `_TEST_FAILED or sys.exc_info()[0] is not None`."""
        if not (isinstance(expr, ast.BoolOp)
                and isinstance(expr.op, ast.Or)
                and len(expr.values) == 2):
            return False
        if not any(isinstance(v, ast.Name) and v.id == "_TEST_FAILED"
                   for v in expr.values):
            return False
        for v in expr.values:
            if not (isinstance(v, ast.Compare)
                    and len(v.ops) == 1
                    and isinstance(v.ops[0], ast.IsNot)
                    and len(v.comparators) == 1
                    and isinstance(v.comparators[0], ast.Constant)
                    and v.comparators[0].value is None):
                continue
            left = v.left
            if not (isinstance(left, ast.Subscript)
                    and isinstance(left.slice, ast.Constant)
                    and left.slice.value == 0
                    and isinstance(left.value, ast.Call)):
                continue
            fn = left.value.func
            if (isinstance(fn, ast.Attribute) and fn.attr == "exc_info"
                    and isinstance(fn.value, ast.Name)
                    and fn.value.id == "sys"):
                return True
        return False

    factories = [f for f in funcs if f.name == "_make_spawn_cleanup"]
    factory = None
    if len(factories) != 1:
        failures.append(
            "_make_spawn_cleanup must be defined exactly once (found {})"
            .format(len(factories)))
    else:
        factory = factories[0]
        params = [a.arg for a in factory.args.args]
        if params != expected_params:
            failures.append(
                "_make_spawn_cleanup parameters are {} (expected {})".format(
                    params, expected_params))

        closure = None
        for stmt in factory.body:
            if (isinstance(stmt, ast.Return)
                    and isinstance(stmt.value, ast.Name)):
                for inner in factory.body:
                    if (isinstance(inner, ast.FunctionDef)
                            and inner.name == stmt.value.id):
                        closure = inner
        if closure is None:
            failures.append("_make_spawn_cleanup returns no nested closure")
        else:
            cnodes = body_nodes(closure)
            if not any(isinstance(n, ast.Call)
                       and isinstance(n.func, ast.Attribute)
                       and isinstance(n.func.value, ast.Name)
                       and n.func.value.id == "proc"
                       and n.func.attr == "terminate"
                       for n in cnodes):
                failures.append(
                    "cleanup closure does not call proc.terminate()")
            wait_ok = False
            for n in cnodes:
                if not isinstance(n, ast.Try):
                    continue
                has_wait = any(
                    isinstance(m, ast.Call)
                    and isinstance(m.func, ast.Attribute)
                    and isinstance(m.func.value, ast.Name)
                    and m.func.value.id == "proc"
                    and m.func.attr == "wait"
                    and any(k.arg == "timeout"
                            and isinstance(k.value, ast.Constant)
                            and k.value.value == 5
                            for k in m.keywords)
                    for s in n.body for m in ast.walk(s))
                has_kill = any(
                    isinstance(handler.type, ast.Attribute)
                    and isinstance(handler.type.value, ast.Name)
                    and handler.type.value.id == "subprocess"
                    and handler.type.attr == "TimeoutExpired"
                    and any(isinstance(m, ast.Call)
                            and isinstance(m.func, ast.Attribute)
                            and isinstance(m.func.value, ast.Name)
                            and m.func.value.id == "proc"
                            and m.func.attr == "kill"
                            for s in handler.body for m in ast.walk(s))
                    for handler in n.handlers)
                if has_wait and has_kill:
                    wait_ok = True
            if not wait_ok:
                failures.append(
                    "cleanup closure lacks the wait(timeout=5)/"
                    "TimeoutExpired->kill sequence")

            shutdown_calls = [(is_ms_server_call(n), n) for n in cnodes
                              if is_ms_server_call(n) is not None]
            guarded_ids = set()
            guard_ok = False
            for n in cnodes:
                if not (isinstance(n, ast.For)
                        and isinstance(n.iter, ast.Call)
                        and isinstance(n.iter.func, ast.Attribute)
                        and isinstance(n.iter.func.value, ast.Name)
                        and n.iter.func.value.id == "mock_servers"
                        and n.iter.func.attr == "values"):
                    continue
                for stmt in n.body:
                    if not (isinstance(stmt, ast.If)
                            and isinstance(stmt.test, ast.Compare)
                            and isinstance(stmt.test.left, ast.Subscript)
                            and isinstance(stmt.test.left.value, ast.Name)
                            and stmt.test.left.value.id == "ms"
                            and isinstance(stmt.test.left.slice,
                                           ast.Constant)
                            and stmt.test.left.slice.value == "server"
                            and len(stmt.test.ops) == 1
                            and isinstance(stmt.test.ops[0], ast.IsNot)
                            and len(stmt.test.comparators) == 1
                            and isinstance(stmt.test.comparators[0],
                                           ast.Constant)
                            and stmt.test.comparators[0].value is None):
                        continue
                    found = set()
                    for s in stmt.body:
                        for m in ast.walk(s):
                            guarded_ids.add(id(m))
                            attr = is_ms_server_call(m)
                            if attr is not None:
                                found.add(attr)
                    if {"shutdown", "server_close"} <= found:
                        guard_ok = True
            if not guard_ok:
                failures.append(
                    "cleanup closure lacks the guarded mock-server shutdown "
                    "(if ms[\"server\"] is not None: -> shutdown + "
                    "server_close)")
            for attr, node in shutdown_calls:
                if attr in ("shutdown", "server_close") \
                        and id(node) not in guarded_ids:
                    failures.append(
                        "cleanup closure has an unguarded mock-server "
                        "{}() call".format(attr))
                    break

            ev_if = None
            for n in cnodes:
                if isinstance(n, ast.If) and is_exc_info_cond(n.test):
                    ev_if = n
                    break
            if ev_if is None:
                failures.append(
                    "cleanup closure lacks the `if _TEST_FAILED or "
                    "sys.exc_info()[0] is not None:` evidence branch")
            else:
                rmtree_ok = any(
                    isinstance(m, ast.Call)
                    and isinstance(m.func, ast.Attribute)
                    and isinstance(m.func.value, ast.Name)
                    and m.func.value.id == "shutil"
                    and m.func.attr == "rmtree"
                    for s in ev_if.orelse for m in ast.walk(s))
                if not rmtree_ok:
                    failures.append(
                        "cleanup closure's evidence else branch lacks "
                        "shutil.rmtree")
            if not any(isinstance(n, ast.Call)
                       and _call_name(n) == "_remove_test_state_file"
                       for n in cnodes):
                failures.append(
                    "cleanup closure does not call _remove_test_state_file()")

            outer = body_nodes(factory)
            hoisted = any(
                (isinstance(n, ast.Attribute) and n.attr == "exc_info")
                or (isinstance(n, ast.Name) and n.id == "_TEST_FAILED")
                for n in outer)
            if hoisted:
                failures.append(
                    "the evidence branch is hoisted into the factory body "
                    "instead of staying inside the returned closure")

    helper_shapes = [
        ("_setup_tier_routing_test",
         ["temp_dir", "proxy_port", "proc", "mock_servers", "cleanup"]),
        ("_start_admin_proxy",
         ["proxy_port", "proc", "mock_servers", "temp_dir", "cleanup"]),
        ("_start_mode_proxy",
         ["temp_dir", "proxy_port", "proc", "mock_servers", "trace_file",
          "cleanup"]),
    ]
    for helper_name, expected_return in helper_shapes:
        matches = [f for f in funcs if f.name == helper_name]
        if len(matches) != 1:
            failures.append(
                "{} must be defined exactly once (found {})".format(
                    helper_name, len(matches)))
            continue
        helper = matches[0]
        if any(isinstance(n, ast.FunctionDef) and n.name == "cleanup"
               for n in ast.walk(helper)):
            failures.append(
                "{} still defines a nested def cleanup".format(helper_name))
        delegations = []
        for n in ast.walk(helper):
            if (isinstance(n, ast.Assign)
                    and len(n.targets) == 1
                    and isinstance(n.targets[0], ast.Name)
                    and n.targets[0].id == "cleanup"
                    and isinstance(n.value, ast.Call)
                    and isinstance(n.value.func, ast.Name)
                    and n.value.func.id == "_make_spawn_cleanup"):
                delegations.append(n.value)
        if len(delegations) != 1:
            failures.append(
                "{} must delegate cleanup to _make_spawn_cleanup exactly "
                "once (found {})".format(helper_name, len(delegations)))
            continue
        call = delegations[0]
        arg_names = [a.id if isinstance(a, ast.Name) else None
                     for a in call.args]
        if arg_names != expected_params or call.keywords:
            failures.append(
                "{} constructs cleanup with arguments {} (expected the "
                "factory's parameter order {})".format(
                    helper_name, arg_names, expected_params))
        top_returns = [s for s in helper.body if isinstance(s, ast.Return)]
        if not top_returns:
            failures.append("{} has no top-level return".format(helper_name))
        else:
            last = top_returns[-1].value
            if not isinstance(last, ast.Tuple):
                failures.append(
                    "{}'s final return is not a tuple".format(helper_name))
            else:
                names = [e.id if isinstance(e, ast.Name) else None
                         for e in last.elts]
                if names != expected_return:
                    failures.append(
                        "{}'s final return is {} (expected {})".format(
                            helper_name, names, expected_return))

    for phrase, label in [
            ("covers crash-shaped failures", "sys.exc_info rationale comment"),
            ("Shared removal for the per-run state file",
             "state-file removal comment"),
            ("sys.exc_info()[0] is not None", "executable exc_info condition")]:
        count = source.count(phrase)
        if count != 1:
            failures.append(
                "{} must appear exactly once in the harness source "
                "(found {})".format(label, count))
    return failures


def test_spawn_cleanup_wiring_pinned():
    """The durable AST wiring pin over tests/_harness.py: the spawn-teardown
    cleanup closure lives once, in _make_spawn_cleanup, and the three spawn
    helpers delegate to it with the factory's argument order; the failure
    branch stays inside the returned closure; both policy comments and the
    exc_info condition appear exactly once; the helpers' return tuples are
    unchanged. Teeth proof: the same predicates must FAIL on the pre-round
    harness parsed from git (never overwriting the worktree) and PASS on the
    worktree."""
    print("\n--- Test: Harness Spawn-Cleanup Wiring Pinned ---")
    harness_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "_harness.py")
    with open(harness_path, "r", encoding="utf-8") as handle:
        worktree_source = handle.read()
    worktree_failures = _spawn_cleanup_pin_failures(worktree_source)
    if worktree_failures:
        fail("worktree harness FAILs the spawn-cleanup pin: {}".format(
            "; ".join(worktree_failures)))
        return
    pass_("worktree PASS: single _make_spawn_cleanup, closure-scoped "
          "failure branch, three ordered delegations, one-copy policy "
          "anchors, unchanged return tuples")

    pre_round_source, error = _git_show_pre_round(
        PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP)
    if error is not None:
        fail(error)
        return
    pre_round_failures = _spawn_cleanup_pin_failures(pre_round_source)
    if not pre_round_failures:
        fail("teeth proof: the pin PASSES the pre-round harness ({}) — it "
             "cannot distinguish the two trees".format(
                 PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP))
        return
    pass_("teeth proof: pre-round {} FAILs the pin ({} failures: {}); "
          "worktree PASSes".format(
              PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP, len(pre_round_failures),
              "; ".join(pre_round_failures)))


_STUB_HANDLER_CLASSES = (
    "FlakyHandler",
    "CountTokensFlakyHandler",
    "FlakyPathHandler",
    "FlakyTraceHandler",
)
_COUNT_TOKENS_FLAKY_FUNCTIONS = (
    "test_disable_retry_count_tokens_normal_path_unaffected",
    "test_disable_retry_count_tokens_false_retries",
    "test_disable_retry_count_tokens_path_anchoring",
)


def _counting_flaky_factory_failures(source):
    """Run the counting-flaky-upstream factory AST predicates over *source*.

    Parses once and matches structural nodes only — never regex over
    unparsed text. Returns a list of failure strings (empty = pinned):
    _start_counting_flaky_upstream is defined exactly once with parameters
    (preferred_port, fail_first); it binds through _bind_mock_server(...,
    server_cls=_NoReuseHTTPServer); its body carries both response byte
    strings, the lock-guarded request_count[0] += 1 increment, the entry
    validation (ValueError on non-int/bool/negative fail_first and
    out-of-range preferred_port), the serve thread, the sleep(0.3)
    readiness, and returns (mock_server, request_count).
    """
    failures = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return ["syntax error parsing harness source: {}".format(exc)]
    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    factories = [f for f in funcs
                 if f.name == "_start_counting_flaky_upstream"]
    if len(factories) != 1:
        failures.append(
            "_start_counting_flaky_upstream must be defined exactly once "
            "(found {})".format(len(factories)))
        return failures
    factory = factories[0]
    params = [a.arg for a in factory.args.args]
    if params != ["preferred_port", "fail_first"]:
        failures.append(
            "_start_counting_flaky_upstream parameters are {} (expected "
            "['preferred_port', 'fail_first'])".format(params))
    nodes = list(ast.walk(factory))

    bind_ok = False
    for n in nodes:
        if (isinstance(n, ast.Call)
                and _call_name(n) == "_bind_mock_server"):
            for kw in n.keywords:
                if (kw.arg == "server_cls"
                        and isinstance(kw.value, ast.Name)
                        and kw.value.id == "_NoReuseHTTPServer"):
                    bind_ok = True
    if not bind_ok:
        failures.append(
            "_start_counting_flaky_upstream does not call _bind_mock_server("
            "..., server_cls=_NoReuseHTTPServer)")

    byte_strings = set()
    for n in nodes:
        if isinstance(n, ast.Constant) and isinstance(n.value, bytes):
            byte_strings.add(n.value)
    for wanted in (b'{"error":"Service Unavailable"}',
                   b'{"id":"ok","type":"message"}'):
        if wanted not in byte_strings:
            failures.append(
                "factory body lacks the response byte string {!r}".format(
                    wanted))

    increment_ok = False
    for n in nodes:
        if not isinstance(n, ast.With):
            continue
        for item in n.items:
            if not isinstance(item.context_expr, ast.Name):
                continue
            for stmt in n.body:
                for m in ast.walk(stmt):
                    if (isinstance(m, ast.AugAssign)
                            and isinstance(m.op, ast.Add)
                            and isinstance(m.target, ast.Subscript)
                            and isinstance(m.target.value, ast.Name)
                            and m.target.value.id == "request_count"
                            and isinstance(m.target.slice, ast.Constant)
                            and m.target.slice.value == 0
                            and isinstance(m.value, ast.Constant)
                            and m.value.value == 1):
                        increment_ok = True
    if not increment_ok:
        failures.append(
            "factory body lacks the lock-guarded request_count[0] += 1 "
            "increment")

    value_errors = 0
    has_bool_guard = False
    has_isinstance = False
    has_65535 = False
    has_negative_check = False
    for n in nodes:
        if (isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
                and _call_name(n.exc) == "ValueError"):
            value_errors += 1
        if isinstance(n, ast.Name) and n.id == "bool":
            has_bool_guard = True
        if isinstance(n, ast.Call) and _call_name(n) == "isinstance":
            has_isinstance = True
        if isinstance(n, ast.Constant) and n.value == 65535:
            has_65535 = True
        if (isinstance(n, ast.Compare)
                and any(isinstance(op, ast.Lt) for op in n.ops)
                and any(isinstance(c, ast.Constant) and c.value == 0
                        for c in n.comparators)):
            has_negative_check = True
    if value_errors < 2:
        failures.append(
            "factory body raises ValueError {} time(s) (expected >= 2 entry "
            "validations)".format(value_errors))
    if not has_bool_guard:
        failures.append("factory entry validation does not exclude bool")
    if not has_isinstance:
        failures.append("factory entry validation does not use isinstance")
    if not has_65535:
        failures.append(
            "factory entry validation lacks the 0-65535 preferred_port bound")
    if not has_negative_check:
        failures.append(
            "factory entry validation lacks the negative fail_first check")

    sleep_ok = False
    for n in nodes:
        if (isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "sleep"
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "time"
                and n.args
                and isinstance(n.args[0], ast.Constant)
                and n.args[0].value == 0.3):
            sleep_ok = True
    if not sleep_ok:
        failures.append("factory body lacks the time.sleep(0.3) readiness")

    thread_ok = False
    for n in nodes:
        if isinstance(n, ast.Call) and _call_name(n) == "Thread":
            thread_ok = True
    if not thread_ok:
        failures.append("factory body does not start the serve thread")

    return_ok = False
    for stmt in factory.body:
        if (isinstance(stmt, ast.Return)
                and isinstance(stmt.value, ast.Tuple)):
            names = [e.id if isinstance(e, ast.Name) else None
                     for e in stmt.value.elts]
            if names == ["mock_server", "request_count"]:
                return_ok = True
    if not return_ok:
        failures.append(
            "factory does not return (mock_server, request_count)")
    return failures


def _harness_imported_names(tree):
    """Names imported from _harness at module level."""
    names = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "_harness":
            for alias in node.names:
                names.add(alias.name)
    return names


def _is_server_address_port(expr):
    """True for `mock_server.server_address[1]`."""
    return (isinstance(expr, ast.Subscript)
            and isinstance(expr.value, ast.Attribute)
            and expr.value.attr == "server_address"
            and isinstance(expr.value.value, ast.Name)
            and expr.value.value.id == "mock_server"
            and isinstance(expr.slice, ast.Constant)
            and expr.slice.value == 1)


def _port_aliases(func):
    """Names assigned solely from mock_server.server_address[1]."""
    from_port = set()
    otherwise = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Assign):
            for target in n.targets:
                if isinstance(target, ast.Name):
                    if _is_server_address_port(n.value):
                        from_port.add(target.id)
                    else:
                        otherwise.add(target.id)
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            otherwise.add(n.target.id)
    return from_port - otherwise


def _url_port_expressions(func):
    """FormattedValue exprs of f-strings building http://127.0.0.1:<port>."""
    exprs = []
    for n in ast.walk(func):
        if not isinstance(n, ast.JoinedStr):
            continue
        text = "".join(v.value for v in n.values
                       if isinstance(v, ast.Constant)
                       and isinstance(v.value, str))
        if "http://127.0.0.1:" not in text:
            continue
        for v in n.values:
            if isinstance(v, ast.FormattedValue):
                exprs.append(v.value)
    return exprs


def _counting_flaky_function_failures(label, name, func):
    """Per-function predicates for one converted consumer function.

    Scoped to the function node only: the factory call's first argument
    comes from find_free_port(); every http://127.0.0.1:<port> URL port
    expression is mock_server.server_address[1] or a name solely assigned
    from it; no `upstream_port = find_free_port()` binding remains; no
    count_lock name remains.
    """
    failures = []
    nodes = list(ast.walk(func))

    factory_calls = []
    for n in nodes:
        if (isinstance(n, ast.Call)
                and _call_name(n) == "_start_counting_flaky_upstream"):
            factory_calls.append(n)
    if len(factory_calls) != 1:
        failures.append(
            "{}.{} calls _start_counting_flaky_upstream {} time(s) "
            "(expected 1)".format(label, name, len(factory_calls)))
    else:
        call = factory_calls[0]
        first = call.args[0] if call.args else None
        direct = (isinstance(first, ast.Call)
                  and isinstance(first.func, ast.Name)
                  and first.func.id == "find_free_port")
        via_name = False
        if isinstance(first, ast.Name):
            for n in nodes:
                if (isinstance(n, ast.Assign)
                        and len(n.targets) == 1
                        and isinstance(n.targets[0], ast.Name)
                        and n.targets[0].id == first.id
                        and isinstance(n.value, ast.Call)
                        and isinstance(n.value.func, ast.Name)
                        and n.value.func.id == "find_free_port"):
                    via_name = True
        if not (direct or via_name):
            failures.append(
                "{}.{}: factory call's first argument does not come from "
                "find_free_port()".format(label, name))

    aliases = _port_aliases(func)
    port_exprs = _url_port_expressions(func)
    if not port_exprs:
        failures.append(
            "{}.{}: no http://127.0.0.1:<port> URL found".format(label, name))
    for expr in port_exprs:
        if _is_server_address_port(expr):
            continue
        if isinstance(expr, ast.Name) and expr.id in aliases:
            continue
        failures.append(
            "{}.{}: upstream URL port expression is not "
            "mock_server.server_address[1] (or an alias solely assigned "
            "from it)".format(label, name))

    for n in nodes:
        if (isinstance(n, ast.Assign)
                and len(n.targets) == 1
                and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id == "upstream_port"
                and isinstance(n.value, ast.Call)
                and isinstance(n.value.func, ast.Name)
                and n.value.func.id == "find_free_port"):
            failures.append(
                "{}.{}: still binds upstream_port = find_free_port()".format(
                    label, name))
            break

    if any(isinstance(n, ast.Name) and n.id == "count_lock" for n in nodes):
        failures.append(
            "{}.{}: still references count_lock (the factory owns the "
            "lock)".format(label, name))
    return failures


def _counting_flaky_consumer_failures(count_tokens_source, trace_source):
    """Run the counting-flaky-stub consumer AST predicates over both sources.

    Returns a list of failure strings (empty = pinned): neither file defines
    the four retired inline stub classes; both import
    _start_counting_flaky_upstream from _harness; the exempt
    CountTokens503Handler stays inline in test_retry_streaming_count_tokens.py
    and its test binds it through _bind_mock_server(...,
    server_cls=_NoReuseHTTPServer) with its own count_lock; no raw
    ThreadingHTTPServer construction remains in that file; and the four
    named converted functions pass the per-function predicates.
    """
    failures = []
    sources = {}
    for label, source in (("test_retry_streaming_count_tokens.py",
                           count_tokens_source),
                          ("test_trace.py", trace_source)):
        try:
            sources[label] = ast.parse(source)
        except SyntaxError as exc:
            failures.append("syntax error parsing {}: {}".format(label, exc))
    if failures:
        return failures
    ct_tree = sources["test_retry_streaming_count_tokens.py"]
    tr_tree = sources["test_trace.py"]

    for label, tree in (("test_retry_streaming_count_tokens.py", ct_tree),
                        ("test_trace.py", tr_tree)):
        defined = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.ClassDef, ast.FunctionDef)):
                defined.add(n.name)
        for stub in _STUB_HANDLER_CLASSES:
            if stub in defined:
                failures.append(
                    "{} still defines the inline stub {}".format(label, stub))
        if "_start_counting_flaky_upstream" not in _harness_imported_names(
                tree):
            failures.append(
                "{} does not import _start_counting_flaky_upstream from "
                "_harness".format(label))

    if not any(isinstance(n, ast.ClassDef) and n.name == "CountTokens503Handler"
               for n in ast.walk(ct_tree)):
        failures.append(
            "test_retry_streaming_count_tokens.py no longer defines the "
            "exempt inline CountTokens503Handler")
    for n in ast.walk(ct_tree):
        if (isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "ThreadingHTTPServer"):
            failures.append(
                "test_retry_streaming_count_tokens.py still constructs a raw "
                "ThreadingHTTPServer (all five launches must be converted)")
            break

    ct_funcs = {n.name: n for n in ct_tree.body
                if isinstance(n, ast.FunctionDef)}
    tr_funcs = {n.name: n for n in tr_tree.body
                if isinstance(n, ast.FunctionDef)}
    targets = [
        ("test_retry_streaming_count_tokens.py", ct_funcs, name)
        for name in _COUNT_TOKENS_FLAKY_FUNCTIONS
    ] + [("test_trace.py", tr_funcs, "test_retry_trace_event_enriched")]
    for label, funcs, name in targets:
        func = funcs.get(name)
        if func is None:
            failures.append("{} does not define {}".format(label, name))
            continue
        failures.extend(_counting_flaky_function_failures(label, name, func))

    exempt = ct_funcs.get("test_disable_retry_count_tokens_503")
    if exempt is None:
        failures.append(
            "test_retry_streaming_count_tokens.py does not define "
            "test_disable_retry_count_tokens_503")
    else:
        bind_ok = False
        for n in ast.walk(exempt):
            if (isinstance(n, ast.Call)
                    and _call_name(n) == "_bind_mock_server"):
                for kw in n.keywords:
                    if (kw.arg == "server_cls"
                            and isinstance(kw.value, ast.Name)
                            and kw.value.id == "_NoReuseHTTPServer"):
                        bind_ok = True
        if not bind_ok:
            failures.append(
                "test_disable_retry_count_tokens_503 does not bind its "
                "exempt handler through _bind_mock_server(..., "
                "server_cls=_NoReuseHTTPServer)")
        if not any(isinstance(n, ast.Name) and n.id == "count_lock"
                   for n in ast.walk(exempt)):
            failures.append(
                "test_disable_retry_count_tokens_503 lost its own inline "
                "count_lock")
    return failures


def test_counting_flaky_stub_wiring_pinned():
    """The durable AST wiring pin over the counting-flaky-upstream
    consolidation (plan 2026-12-31-flaky-upstream-stub-dedup): one
    _start_counting_flaky_upstream factory in tests/_harness.py over
    _bind_mock_server(..., server_cls=_NoReuseHTTPServer), the four converted
    consumer functions delegating to it with the URL repointed from
    mock_server.server_address[1] and no count_lock left, the exempt
    CountTokens503Handler still inline with its converted launch, and both
    consumer files importing the factory add-only. Teeth proof: the same
    predicates must FAIL on all three pre-round files parsed from git at the
    bare-SHA constant (composed with literal path suffixes, never HEAD or a
    rev-parse expression), and a pre-round snapshot that does not parse is a
    teeth-proof SETUP ERROR, never a successful pre-round pin failure."""
    print("\n--- Test: Harness Counting Flaky Stub Wiring Pinned ---")
    harness_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "_harness.py")
    count_tokens_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "test_retry_streaming_count_tokens.py")
    trace_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "test_trace.py")
    with open(harness_path, "r", encoding="utf-8") as handle:
        harness_source = handle.read()
    with open(count_tokens_path, "r", encoding="utf-8") as handle:
        count_tokens_source = handle.read()
    with open(trace_path, "r", encoding="utf-8") as handle:
        trace_source = handle.read()

    worktree_failures = (
        _counting_flaky_factory_failures(harness_source)
        + _counting_flaky_consumer_failures(
            count_tokens_source, trace_source))
    if worktree_failures:
        fail("worktree FAILs the counting-flaky-stub wiring pin: {}".format(
            "; ".join(worktree_failures)))
        return
    pass_("worktree PASS: one counting-flaky-upstream factory, four "
          "delegations with URL repoint and no count_lock, exempt handler "
          "inline with its converted launch")

    pre_sources = {}
    for rel, ref in (
            ("tests/_harness.py",
             PRE_ROUND_HARNESS_REF_FLAKY_STUB + ":tests/_harness.py"),
            ("tests/test_retry_streaming_count_tokens.py",
             PRE_ROUND_HARNESS_REF_FLAKY_STUB
             + ":tests/test_retry_streaming_count_tokens.py"),
            ("tests/test_trace.py",
             PRE_ROUND_HARNESS_REF_FLAKY_STUB + ":tests/test_trace.py")):
        source, error = _git_show_pre_round(ref)
        if error is not None:
            fail(error)
            return
        try:
            ast.parse(source)
        except SyntaxError as exc:
            raise RuntimeError(
                "teeth proof SETUP ERROR: pre-round {} ({}) does not parse: "
                "{}".format(rel, ref, exc)) from exc
        pre_sources[rel] = source

    pre_harness_failures = _counting_flaky_factory_failures(
        pre_sources["tests/_harness.py"])
    pre_consumer_failures = _counting_flaky_consumer_failures(
        pre_sources["tests/test_retry_streaming_count_tokens.py"],
        pre_sources["tests/test_trace.py"])
    if not pre_harness_failures:
        fail("teeth proof: the harness predicate PASSES the pre-round "
             "harness ({}:{}) — it cannot distinguish the two trees".format(
                 PRE_ROUND_HARNESS_REF_FLAKY_STUB, "tests/_harness.py"))
        return
    if not pre_consumer_failures:
        fail("teeth proof: the consumer predicate PASSES the pre-round "
             "consumer files ({}:{}) — it cannot distinguish the two "
             "trees".format(PRE_ROUND_HARNESS_REF_FLAKY_STUB,
                            "tests/test_retry_streaming_count_tokens.py"))
        return
    pass_("teeth proof: pre-round {} FAILs both the harness-side ({} "
          "failures: {}) and the consumer-side ({} failures: {}); worktree "
          "PASSes".format(
              PRE_ROUND_HARNESS_REF_FLAKY_STUB,
              len(pre_harness_failures), "; ".join(pre_harness_failures),
              len(pre_consumer_failures), "; ".join(pre_consumer_failures)))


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
    ("harness-spawn-cleanup-wiring-pinned",
     test_spawn_cleanup_wiring_pinned),
    ("harness-counting-flaky-stub-wiring-pinned",
     test_counting_flaky_stub_wiring_pinned),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_harness_hardening")
