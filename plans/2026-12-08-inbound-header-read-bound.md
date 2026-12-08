# Plan: Bound the inbound request-line/header read (rfile read-wrapper); adopt `inbound-header-read-unbounded`
**Plan ID:** 2026-12-08-inbound-header-read-bound
**Researcher session:** researcher-claude-retry-proxy
**Created:** 2026-12-08

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| `inbound-header-read-unbounded` — [record](../reports/defer-issue-inbound-header-read-unbounded.json): the request-line/header read inside stdlib `BaseHTTPRequestHandler.handle_one_request` is unbounded — a bare TCP connect that sends no bytes pins a ThreadingHTTPServer worker before `do_POST` (the body-read bound shipped by plan 2026-12-08-inbound-read-bounds never runs). Scope shaped at adoption per the researcher analysis (`tmp/research/remaining-deferrals-2026-12-08.md`): stdlib's `except TimeoutError` catch verified live on Python 3.14.7 (any arming fails safe); the proxy's `log_message` pass-override makes the stdlib timeout log invisible (the fix needs its own trace event); class-level `timeout` attribute REJECTED with a now-verified mechanism (`TimeoutError` is an `OSError` outside `_DISCONNECT_ERRORS` → misread-retry trap; SSE loop's `except (... OSError): pass` would silently swallow write timeouts). Design: rfile read-wrapper (no stdlib re-implementation). The response-write stall residual is folded into this plan's documentation, not filed separately (user decision 2026-12-08) | Resolved | deferral 2026-12-08 (mega-audit edge-case-explorer + conflict-resolver lenses, pre-implementation audit of plan 2026-12-08-inbound-read-bounds; filed by researcher) | 2026-12-08 | [tester](../reports/2026-12-08-inbound-header-read-bound-tester-2026-12-08.json) |

## Guidance for Coder

**Files to modify:**
- `./src/claude_retry_proxy/inbound_read.py`
- `./src/claude_retry_proxy/server.py`

Source only — the coder's lane is `src/`; every test-side change is the
tester's (see Guidance for Tester). Import-direction rules:
`inbound_read.py` stays a leaf — its import block grows by stdlib `time`
and `from .sinks import log_trace` only (sinks is a leaf; no cycle), and
it must never import `server`/`admin_api`/`forwarder`. `server.py` gains
no new module import — it extends the existing
`from .inbound_read import read_body_bounded` line to also carry
`arm_inbound_reads`. `read_body_bounded` itself is NOT touched (its
arming nests harmlessly inside the wrapper's — same value, LIFO
restores; the docstring and the wrapper's suppression rule document
this).

**Verified caller inventory (2026-12-08, codegraph):** the only
repo-side `rfile` reads are `read_body_bounded`'s
`handler.rfile.read(...)`; every other read on the stream is stdlib —
`handle_one_request`'s `self.rfile.readline(65537)` and
`http.client.parse_headers`' line-by-line `readline`. So arming
`readline` + `read` on the wrapper covers every REACHABLE inbound read
phase: request line, headers, declared body — one read each, exactly
one request per connection (the proxy never sets `protocol_version`, so
stdlib defaults to HTTP/1.0 and stdlib's keep-alive branch requires
`protocol_version >= "HTTP/1.1"`; verified 2026-12-08 — there is no
idle keep-alive read to bound). Two structural facts recorded with it:
`ProxyHandler`'s mixins define no `setup` (grep-verified 2026-12-08
across admin_api.py/chat_sse.py/server.py), so `super().setup()`
resolves to `StreamRequestHandler.setup` which builds `rfile`; and the
inbound socket timeout is armed at exactly one site —
`read_body_bounded` — which is what makes the wrapper's suppression
rule sound (see Step 1's `_trace_timeout` comment). Nothing in the repo
type-checks `rfile` (verified by codegraph — no isinstance/makefile
consumers beyond the two above), so a non-BufferedReader wrapper object
is safe. Direct future reads of `rfile` must go through
`readline`/`read` or the wrapper grows the method — this constraint
goes in the docstring.

**Step-by-step with verification:** each step's checks are tagged `(auto)`;
the coder self-verifies them. The tester owns the `tester verify`
behavioral checks.

## Guidance for Tester

**Tests to create / modify (all tester-owned):**
- **Modify:** `tests/test_inbound_read.py` — extend the existing module
  (already registered in the aggregator; verify by inspection that
  `tests/test_claude_proxy.py` runs it — no aggregator edit expected):
  wrapper unit cases (Step 3, socketpair-based, in-process, fast) plus
  spawn-based stall tests (Step 4). Every new test function is appended
  to the module's `ALL_TESTS` list (Steps 3-4 — a green exit alone
  proves nothing: docs/test-catalog.html, "Adding a test").
  **Import order stays load-bearing:**
  `from _harness import …` must precede any `claude_retry_proxy` import
  (the established module-head rule; `check_spawn_isolation.py` scans
  `tmp/verification`, not `tests/`, so compliance is by inspection).
  Spawn tests run with `PROXY_READ_TIMEOUT=10` (env floor — settings.py
  clamps 10-600), so each stall costs ~10 s.
- **Temporary:** none.

**No forced test-double changes:** the in-process admin drives
(`tests/test_admin_write.py`'s `_drive_post_in_process`) build handlers
via `object.__new__` and never call `setup()` — the wrapper installs
only on real connections, so yesterday's connection stand-in keeps
working unchanged. If any test is found to drive `setup()` directly,
the full-suite gate catches it; fix by mirroring the real
super-then-wrap order there.

**Release-proof note:** the spawn stall tests need no thread counting —
the client observing EOF/connection-close IS the release evidence (the
connection can only close when the pinned worker's `handle_one_request`
woke via the bound). Keep the release assertion as close-within-ceiling;
no `threading.active_count()` polling across a subprocess boundary.

**Tests to investigate for retirement:**
- Planner candidates: none (no behavior removed).
- Tester may identify additional candidates during test work.

**Retirement procedure:** For each candidate, verify the test exercises code
being removed/changed. If obsolete: delete and note in session report. If
still valid: document why in session report.

**Full-suite gate:** `python3 tests/test_claude_proxy.py` green at the end.
The spawn stall tests add ~20-40 s of wall time — expected, not a
regression.

## Summary

**Problem.** The one remaining open deferral,
`inbound-header-read-unbounded` (filed 2026-12-08 by the pre-implementation
mega-audit of the sibling body-read plan): `ProxyHandler` sets no
`timeout`/`protocol_version`/`rbufsize` and `_ProxyHTTPServer` arms none
(re-verified at HEAD 2026-12-08), so stdlib `handle_one_request` blocks in
`self.rfile.readline(65537)` — request line and then headers — with no
timeout armed anywhere on that phase. A client that TCP-connects to the
proxy (main path or admin routes) and sends zero bytes — or a partial
request line — pins one worker thread + one socket for the process
lifetime; `do_POST` and its body-read bound never run. `ThreadingHTTPServer`
spawns an unbounded thread per connection (`daemon_threads=True` —
shutdown unaffected, workers accumulate).

**Approach.** Extend `inbound_read.py` with a read-wrapper:
`arm_inbound_reads(rfile, handler)` returns a delegating proxy that
`ProxyHandler.setup` installs over the stock-built `rfile`. The wrapper
arms `SETTINGS.read_timeout` around `readline`/`read` calls only (the
verified caller inventory covers every reachable inbound read phase —
request line, headers, declared body, one read each per connection),
restores the
previous timeout in every outcome (restore guarded so it cannot mask the
read result; the arming path is guarded too — read unbounded on arming
failure), and emits one `inbound_header_timeout` trace event when the
timeout fires with no inner bounded window active. The `TimeoutError`
itself propagates verbatim into stdlib `handle_one_request`'s `except
TimeoutError`, which logs (suppressed by the proxy's `log_message` pass
override — hence the wrapper's own event) and closes the connection. The
header phase has no HTTP surface to answer with, so the proxy closes
rather than answers — matching the deferral's expected behavior
("answers or closes").

**Why this shape (decided with the user 2026-12-08):**
- **Class-level `timeout` attribute — rejected, now with a verified
  mechanism.** `StreamRequestHandler.setup()` would arm it for the whole
  connection life including response writes. `_DISCONNECT_ERRORS`
  (forwarder.py:64) excludes `TimeoutError`, but `TimeoutError` is an
  `OSError`: the SSE write path's handler is `except _DISCONNECT_ERRORS`
  (chat_sse.py), which does not catch it, so a write-phase timeout
  escapes into forwarder's retry-loop
  `except (httpx2.RequestError, httpx2.StreamError, OSError)` — the
  documented misread-retry trap: the request is re-issued upstream with
  no clean disconnect record.
- **`handle_one_request` re-implementation — rejected.** Duplicates ~15
  stdlib lines (readline cap, 414 path, EOF path, dispatch) with drift
  risk. The wrapper achieves the same arming scope with zero stdlib
  duplication: the wrapper sits ABOVE the BufferedReader, so stdlib's own
  code keeps owning the read/parse split.
- **stdlib already catches `TimeoutError` around the whole request cycle
  (verified on Python 3.14.7)** — readline, header parse, method
  dispatch, `wfile.flush()` — so the arming fails safe: the worker is
  freed and the connection closed, no crash, no traceback storm. The
  same stdlib reading settles the connection model: the proxy never
  sets `protocol_version` (HTTP/1.0 default) and stdlib's keep-alive
  branch requires `protocol_version >= "HTTP/1.1"`, so
  `handle_one_request` runs exactly once per connection — there is no
  idle keep-alive read phase to bound (initial mega-audit correction,
  2026-12-08).
- **Nesting is idempotent:** `read_body_bounded` keeps its own arming;
  inside its window the wrapper sees a non-None previous timeout and
  suppresses its trace event (one stall, one event — the body path's 408
  accounting stays single). Same value armed twice, LIFO restores; the
  wrapper's arming nests inside `read_body_bounded`'s window. The
  suppression rule's precondition — the inbound socket timeout is armed
  at exactly one site — is stated in the wrapper comment and guarded by
  the single-request pin (Step 4.3); under one-request-per-connection
  semantics `prev` non-None can only be the body window. If keep-alive
  or a second arming site ever lands, the inference must be replaced
  with an explicit nesting flag (initial mega-audit, 2026-12-08).
- **`PROXY_READ_TIMEOUT` reuse (no new env var):** the same "a peer may
  not silence longer than this" constant now completes the doctrine on
  every inbound read phase. Buffered `rfile` data is served without
  touching the socket, so arrived bytes can never trip the bound.

**Residual exposures, documented not fixed (deliberate; write-stall
folded per user decision 2026-12-08):**
- **Slow-drip header/body clients:** the per-gap bound does not cap total
  read time — a trickling client delivering one byte per
  (read_timeout − ε) keeps each gap under the bound while pinning the
  thread. Unchanged by this plan; the real structural limit is the
  unbounded thread-per-connection model (no thread cap — separate design
  decision).
- **Response-write stall (folded in, not separately filed):** a client
  that stops READING a large response while holding the connection
  blocks `self.wfile.write`/`sendall` forever — no timeout armed in the
  write direction, and arming writes is exactly what the class-level
  timeout rejection rules out. Discovered during this plan's analysis
  (2026-12-08); documented in Summary/Risks and the doc sync, deliberately
  not fixed.
- **Arm-path guard asymmetry (inherited):** the wrapper guards its
  arming path (read unbounded if arming fails); the shipped
  `read_body_bounded` carries the same unguarded arm — near-unreachable
  (the socket is open while a read on it is in flight; teardown is
  process death), recorded inherited-and-accepted, not fixed here.
- **Close policy on timeout:** the header phase closes without an HTTP
  answer (no request line exists to answer); a still-sending client may
  observe ECONNRESET instead of a clean FIN. Accepted: the bound's
  purpose is thread release, not client notification.

**Out of scope:** a connection or thread cap; total-deadline bounding;
keep-alive support (unreachable today — an HTTP/1.0 `protocol_version`
decision, a scope change needing its own audit); arming response writes
(rejected above); the slow-drip residual.

**Rollback:** the change is additive (wrapper + factory in one leaf, one
`setup()` override, one extended import); a single git revert of the
plan's commit restores HEAD behavior. Smoke check after revert: full
suite green plus one live anthropic-mode request.

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

(Empty — zero tolerance; every documented rule in force.)

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| The wrapper sits on EVERY connection's rfile | A delegation bug breaks all requests, not just stalled ones | Pure delegation by construction: `readline`/`read` armed, everything else via a recursion-guarded `__getattr__`; non-timeout outcomes are byte-identical to the unwrapped read; full-suite gate exercises the wrapper on every spawned-server test; rollback is a single git revert |
| `setup()` override ordering | Wrapping before `rfile` exists → AttributeError on every connection | Step gate pins `super().setup()` BEFORE the wrap (the stock setup builds rfile); every real-spawn test exercises the exact path |
| Trace event double-counting | One stall counted twice (wrapper event + body-window 408), or a suppressed event if another arming site ever appears | The prev-is-None suppression rule with its stated invariant (the inbound timeout is armed at exactly one site); the REAL-caller nesting unit case pins it; the single-request pin guards its no-second-read precondition; body-path 408 accounting unchanged |
| Spawn stall tests rely on timing (10 s floor) | Slow machines could flake close-within-ceiling asserts | Assert EOF/close within a generous ceiling (~30 s), no lower-bound asserts; if the ceiling proves flaky on the host, raise it — the design property is the release, not the exact timing |
| `TimeoutError`/`socket.timeout` alias drift | Except-clause misses on an interpreter without the alias | Both names in the except tuple (identical class on 3.10+, intent-carrying on older); project floor is Python 3.10 |
| Slow-drip / write-stall / thread-model residuals | The stall class is narrowed, not eliminated; docs must not overclaim | Summary + doc sync state the per-gap semantics and all three residuals explicitly; the write-stall member is folded into the documentation per user decision, not fixed |

## Proposed Changes

Owner per step: Steps 1-2 coder (src only); Steps 3-5 tester (tests only).

1. **Step 1 (coder):** Extend `src/claude_retry_proxy/inbound_read.py`
   with the read wrapper — three edits, `read_body_bounded` untouched.

   Edit A — replace the module docstring (lines 1-21) with:

   ```python
   """Bounded inbound reads on the client socket (created 2026-12-08,
   plan 2026-12-08-inbound-read-bounds; read wrapper added 2026-12-08,
   plan 2026-12-08-inbound-header-read-bound).

   read_body_bounded bounds the client-declared body read at its two
   call sites (do_POST in server.py, _admin_handle_switch in
   admin_api.py) — a client that sends complete headers, declares a
   body, and then stalls pins a ThreadingHTTPServer worker thread for
   up to one read gap per byte delivered (deferred issue
   admin-body-read-timeout, found 2026-11-23; sibling on the main path
   found 2026-12-08). arm_inbound_reads wraps the inbound rfile itself
   (installed by ProxyHandler.setup), so the earlier request-line/header
   phase is bounded by the same doctrine (deferred issue
   inbound-header-read-unbounded, found 2026-12-08). One request per
   connection: the proxy never sets protocol_version (HTTP/1.0), and
   stdlib's keep-alive branch requires HTTP/1.1, so the three bounded
   phases — request line, headers, declared body — are the only inbound
   reads a connection ever performs. Both
   mechanisms arm SETTINGS.read_timeout around the read only — a
   per-read-gap bound, never a total deadline — and restore the previous
   socket timeout in every outcome, so response writes and SSE streaming
   on the same connection keep today's blocking behavior. A
   total-deadline bound was deliberately rejected (plan Summaries,
   residual exposures).

   read_body_bounded converts timeouts to a None marker; the wrapper
   lets the timeout propagate verbatim to stdlib handle_one_request's
   `except TimeoutError`, which closes the connection — the header phase
   has no HTTP surface to answer with. Every other socket error
   (ConnectionResetError, BrokenPipeError, ...) propagates verbatim in
   both mechanisms, exactly as the unbounded reads did. A peer FIN
   yields a short read, as before — the caller's body parse rejects it
   downstream. Direct future reads of rfile must go through
   readline/read (the wrapper's armed methods) or the wrapper grows the
   method — the verified caller inventory is stdlib
   handle_one_request/parse_headers readline plus read_body_bounded's
   read, and nothing else.
   """
   ```

   Edit B — replace the import block (lines 22-24) with:

   ```python
   import socket
   import time

   from .settings import SETTINGS
   from .sinks import log_trace
   ```

   Edit C — append after `read_body_bounded` (end of file):

   ```python
   class _BoundedInboundReader:
       """rfile proxy arming SETTINGS.read_timeout around each read call.

       Installed by ProxyHandler.setup (server.py) over the stock-built
       BufferedReader. One mechanism covers every inbound read phase:
       the request line and headers (stdlib handle_one_request and
       parse_headers readline) and the declared body
       (read_body_bounded's window encloses the wrapper's arming —
       same value, harmless LIFO restores). One request per connection
       (the proxy is HTTP/1.0; stdlib's keep-alive branch requires
       HTTP/1.1), so these three reads are the only ones a connection
       performs. Writes never pass through this object, so response
       writes and SSE streaming keep today's blocking behavior
       byte-identically.

       A timeout is NOT converted here: it propagates verbatim to the
       stdlib handle_one_request `except TimeoutError`, which closes the
       connection. The wrapper's only additions are the arming window
       and the trace event; every non-timeout outcome is byte-identical
       to the unwrapped read.
       """

       def __init__(self, inner, handler):
           self._inner = inner
           self._handler = handler

       def _read_bounded(self, name, method, args, kwargs):
           conn = self._handler.connection
           try:
               prev = conn.gettimeout()
               conn.settimeout(SETTINGS.read_timeout)
           except OSError:
               # Socket torn down before the bound could arm (process
               # death mid-teardown): read unbounded — the read fails
               # on its own, exactly as it would without the wrapper.
               # The shipped read_body_bounded carries the same
               # unguarded arm; inherited-and-accepted (plan Summary).
               return method(*args, **kwargs)
           try:
               return method(*args, **kwargs)
           except (TimeoutError, socket.timeout):
               # socket.timeout is TimeoutError since 3.10; both
               # names carried for intent across the alias boundary.
               self._trace_timeout(prev, name)
               raise
           finally:
               try:
                   conn.settimeout(prev)
               except OSError:
                   # A socket torn down mid-read must not convert the
                   # read's outcome into a different exception.
                   pass

       def readline(self, *args, **kwargs):
           return self._read_bounded(
               "readline", self._inner.readline, args, kwargs)

       def read(self, *args, **kwargs):
           return self._read_bounded(
               "read", self._inner.read, args, kwargs)

       def _trace_timeout(self, prev, name):
           # Only the broadest arming reports: prev non-None means an
           # inner bounded window is active. The inbound socket timeout
           # is armed at exactly ONE site — read_body_bounded, whose
           # window encloses the wrapper's arming — and under the
           # one-request-per-connection semantics no inbound read
           # follows a body read, so prev non-None can only be that
           # window, whose caller answers the client; a second event
           # here would double-count one stall. If keep-alive or a
           # second arming site ever lands, replace this inference
           # with an explicit nesting flag (initial mega-audit).
           if prev is not None:
               return
           try:
               peer = self._handler.client_address
               if isinstance(peer, (tuple, list)) and peer:
                   peer_text = "{}:{}".format(
                       peer[0], peer[1] if len(peer) > 1 else 0)
               else:
                   peer_text = "unknown"
           except Exception:
               peer_text = "unknown"
           try:
               log_trace({
                   "timestamp": time.strftime(
                       "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "event": "inbound_header_timeout",
                   "peer": peer_text,
                   "read": name,
                   "timeout_sec": SETTINGS.read_timeout,
               })
           except Exception:
               # Tracing must never convert a timeout into a different
               # failure; the stdlib catch still closes the connection.
               pass

       def __getattr__(self, name):
           # Recursion guard: __getattr__ fires for names the instance
           # does not carry, including the two slots themselves if
           # probed before __init__ assigns them.
           if name in ("_inner", "_handler"):
               raise AttributeError(name)
           # Note: readinto/peek forward UNARMED through here. The
           # verified caller inventory uses readline/read only; a
           # future direct read must go through the armed methods or
           # this wrapper grows the method (module docstring).
           return getattr(self._inner, name)


   def arm_inbound_reads(rfile, handler):
       """Wrap the inbound rfile with the per-read-gap bound.

       Called from ProxyHandler.setup after the stock setup built rfile.
       Returns the wrapper; every later read of handler.rfile (stdlib
       request-line and header reads, read_body_bounded's body read)
       flows through it. No other call site may
       construct the wrapper. See _BoundedInboundReader for the
       semantics.
       """
       return _BoundedInboundReader(rfile, handler)
   ```

   → coder verify (auto): `python3 -c "import claude_retry_proxy.inbound_read as m; print(m.__file__)"` prints this repo's `src/claude_retry_proxy/inbound_read.py` (the documented editable-install check form, no `-I`)
   → coder verify (auto): `grep -nE '^[[:space:]]*(import|from)' src/claude_retry_proxy/inbound_read.py | grep -E 'server|admin_api|forwarder'` prints nothing (import-direction gate, scoped to import statements — the docstring's module mentions are prose, not imports)
   → coder verify (auto): `grep -n 'def read_body_bounded' src/claude_retry_proxy/inbound_read.py` shows exactly one hit and the coder's diff carries no change inside that function (the wrapper is append-only)
   → tester verify: the Step 3 unit cases pass, including the read_body_bounded-nesting case

2. **Step 2 (coder):** Wire the wrapper into the handler. In
   `src/claude_retry_proxy/server.py`:

   Edit A — extend the existing import line
   `from .inbound_read import read_body_bounded` to:

   ```python
   from .inbound_read import arm_inbound_reads, read_body_bounded
   ```

   Edit B — insert the setup override as the FIRST method of
   `ProxyHandler` (immediately after the
   `class ProxyHandler(AdminHandlerMixin, ChatSSEHandlerMixin, http.server.BaseHTTPRequestHandler):`
   line, before `send_response` — connection lifecycle precedes response
   helpers):

   ```python
       def setup(self):
           # The stock setup built rfile; wrap it so every inbound read
           # phase — stdlib request-line/header reads and
           # read_body_bounded's body read — flows through the
           # per-read-gap bound (inbound_read.arm_inbound_reads). The
           # order is load-bearing: super().setup() must run first or
           # there is no rfile to wrap. Writes never pass through the
           # wrapper, so response writes and SSE streaming keep today's
           # blocking behavior.
           super().setup()
           self.rfile = arm_inbound_reads(self.rfile, self)
   ```

   → coder verify (auto): `grep -n 'def setup' src/claude_retry_proxy/server.py` shows the override with `super().setup()` BEFORE the wrap
   → coder verify (auto): `grep -n 'from .inbound_read import' src/claude_retry_proxy/server.py` shows both names on the one line
   → coder verify (auto): `python3 -c "import claude_retry_proxy.server"` succeeds (import-cycle check — inbound_read imports settings+sinks only)
   → tester verify: normal POST still forwards end-to-end (existing suite covers; the wrapper is on every spawned-server request path)

3. **Step 3 (tester):** Extend `tests/test_inbound_read.py` with wrapper
   unit cases (socketpair-based, in-process; the handler duck type is
   built in TWO steps — `stub = types.SimpleNamespace(connection=
   server_side, client_address=("127.0.0.1", 54321))` first, then
   `stub.rfile = arm_inbound_reads(server_side.makefile("rb"), stub)`
   (the wrapper needs the handler reference, so it cannot be assigned
   inside the constructor); `SETTINGS.read_timeout` mutated per the
   established save/restore-in-`finally` contract; `from _harness
   import …` stays first in the import block; cases asserting trace
   events configure the process sink first — `sinks.configure(
   trace_path=<fresh temp file>)` with save/restore in `finally` (the
   tests/test_trace.py / tests/test_sinks.py pattern), each such case
   on its OWN fresh trace file so "exactly one event" and "no event"
   assertions read their own destination — standalone, the sinks start
   unconfigured and `log_trace` fails silently with a stderr warning,
   the shape the sibling plan closed):

   1. silent-peer readline: peer sends nothing → `TimeoutError`
      propagates after the bound; connection timeout restored to `None`;
      exactly one `inbound_header_timeout` event in the trace JSONL
      (fields `peer`, `read="readline"`, `timeout_sec`).
   2. flowing readline: peer sends a full line promptly → the line
      returns; timeout restored to `None`; no timeout event traced.
   3. nesting suppression via the REAL caller: drive
      `read_body_bounded(stub, n)` over the wrapped rfile with a silent
      peer → it returns `None` (its window caught the timeout), NO
      `inbound_header_timeout` event traced, and the connection timeout
      is back to `None` after `read_body_bounded`'s own restore — the
      production nesting shape pinned directly, not a hand-armed
      simulation (initial mega-audit hunch).
   4. buffered-data case: peer sends bytes BEFORE the read call →
      readline returns them; no event (buffered serving never trips the
      bound — mirrors the helper's existing case).
   5. restore-failure never masks: connection stub whose `settimeout`
      raises `OSError` on the restore call → a successful read still
      returns its bytes; a timed-out read still propagates
      `TimeoutError` (the guard is exercised on both outcomes).
   6. delegation: `__getattr__` passthrough reaches the inner reader —
      e.g. `wrapper.closed` is `False` pre-close, `wrapper.close()`
      closes the inner reader, `wrapper.closed` is `True` after; the
      recursion-guard slots raise `AttributeError` when probed via
      `getattr(wrapper, "_inner")` before assignment is impossible to
      arrange post-init, so assert the guard by deleting
      `wrapper._inner` and probing again (or equivalent — tester's
      mechanism, intent is the no-recursion guard).
   7. non-timeout error propagation: peer arms `SO_LINGER(0)` and
      closes mid-read → `ConnectionResetError` (or `BrokenPipeError`)
      propagates unchanged out of `readline`/`read` — no conversion, no
      event (initial mega-audit). The case configures the process sink
      on its own fresh trace file for the no-event assertion and
      restores it in `finally` (`restore_sinks()` — the module's
      per-case restore contract; review 2026-12-08 Warning: the shipped
      form leaked the process-wide sink rebinding and its temp dir),
      and pins `SETTINGS.read_timeout` with save/restore like the
      sibling unit cases (review Suggestion — unpinned, the aggregate
      suite armed the 120 s default on this case).

   Append every new test function to the module's `ALL_TESTS` list.

   → tester verify: all seven cases pass and `--list` prints their slugs (gate formalized in Step 5); the module's existing cases (read_body_bounded) still pass unchanged

4. **Step 4 (tester):** Add spawn-based stall tests to
   `tests/test_inbound_read.py` (harness direct-spawn helper,
   `PROXY_READ_TIMEOUT=10`; assert close/EOF within a generous ceiling
   ~30 s, no lower-bound asserts; the close IS the release proof —
   see Guidance for Tester):

   1. silent connect: raw socket connects, sends NOTHING → recv returns
      EOF (b"") within the ceiling; the trace JSONL carries the
      `inbound_header_timeout` event; then one normal proxy request
      succeeds (health after release).
   2. partial request line: socket sends `POST /v1/messages HT` (no
      CRLF), then stalls → connection closes within the ceiling; health
      request succeeds.
   3. single-request-per-connection pin: socket sends a complete
      minimal POST with `Connection: keep-alive` (a fast-rejecting body,
      e.g. invalid Content-Length → 400), reads the buffered response
      fully → the connection closes PROMPTLY after the response (EOF
      well under the 10 s bound — NOT a stall ceiling) and NO
      `inbound_header_timeout` event is traced. The server is HTTP/1.0
      (`protocol_version` never set) and stdlib's keep-alive branch
      requires HTTP/1.1, so `handle_one_request` runs exactly once per
      connection; this pin guards that semantics — a future keep-alive
      enable is a deliberate, separately audited decision — and with it
      the suppression rule's no-second-read precondition (initial
      mega-audit: the original idle-stall form was vacuous, passing
      identically on HEAD without the wrapper).
   4. concurrent silent connects (release independence): three raw
      sockets connect silently → all three close within the ceiling;
      health request succeeds.

   Append every new test function to the module's `ALL_TESTS` list.

   → tester verify: all spawn tests pass; the trace assertions hold; the flowing control (a normal request on the same server) completes normally

5. **Step 5 (tester):** Full-suite gate. `python3 tests/test_inbound_read.py`
   green standalone; `python3 tests/test_claude_proxy.py --list` prints
   every new slug (a green exit alone proves nothing — an unregistered
   module produces one; docs/test-catalog.html "Adding a test"); one
   targeted `python3 tests/test_claude_proxy.py -t <new-slug>` shows
   `>> <new-slug>: PASSED`; then `python3 tests/test_claude_proxy.py`
   green end-to-end (expect the new ~10 s stall tests inside the run).
   By inspection: the aggregator already runs the module (no edit
   expected) and no test drives `setup()` directly on a hand-built
   handler.

   → tester verify: module green; `--list` shows the new slugs; the targeted run passes; full-suite gate exit 0; pass count recorded in session report

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:**
  - `./CLAUDE.md`
  - `./README.md`
  - `./doc/architecture.html`
  - `./doc/configuration.html`
  - `./doc/trace-log.html`
  - `./doc/test-catalog.html`
- **`.claude/mega-audit-files.json`:** no change — no declared audit
  locations added, renamed, or retired.
- **When:** after coder AND tester finish (the test-catalog rows document
  tester-authored tests; docs describe landed behavior end to end).
- **What to sync:**
  - `./CLAUDE.md` — two places: (1) the `PROXY_READ_TIMEOUT` env-var
    table row gains the header-phase sentence — the bound now covers the
    request-line/header phase via the rfile wrapper (one request per
    connection — the proxy is HTTP/1.0; there is no idle keep-alive
    read), closing without an HTTP answer (no request line to answer
    with), naming the residuals (slow-drip per-gap; response-write stall
    uncovered — writes deliberately unarmed; no thread cap) so the stall
    class is not described as closed; (2) the Structure tree's
    `inbound_read.py` line is updated from "the bounded
    inbound-body-read leaf" to the bounded inbound-read leaf (body bound
    + the `arm_inbound_reads` wrapper installed by `ProxyHandler.setup`;
    imports socket/time/settings/sinks).
  - `./README.md` — the `PROXY_READ_TIMEOUT` env-var row gains the same
    header-phase sentence as configuration.html.
  - `./doc/architecture.html` — request-path section: the request-line/
    header read is bounded (wrapper shape, per-read-gap semantics,
    close-without-answer policy, `TimeoutError` propagation to stdlib's
    catch); the residual-exposures enumeration gains the response-write
    stall member (folded 2026-12-08, deliberately not fixed — arming
    writes is the rejected class-level-timeout shape) alongside the
    existing slow-drip and thread-model residuals. The Overview card
    that labels the 120 s timeout (sibling plan's precedent) relabels
    to cover inbound reads — e.g. "read timeout — upstream stall +
    inbound reads".
  - `./doc/configuration.html` — the authoritative `PROXY_READ_TIMEOUT`
    row gains the header-phase sentence (same residual phrasing).
  - `./doc/trace-log.html` — the event inventory gains
    `inbound_header_timeout` (fields: `peer`, `read`, `timeout_sec`; no
    `request_id` — no request exists yet; state the suppression rule:
    emitted only when no inner bounded window is active, so a
    body-window stall is counted once by the body path's 408 entry, not
    twice). State the privacy properties: emitted regardless of `--all`
    (a standard trace event, like the other lifecycle events); `peer`
    is the socket-derived loopback address — no client-controlled
    content; the event carries no request body, header, or exception
    text.
  - `./doc/test-catalog.html` — the `tests/test_inbound_read.py` module
    entry and its new per-test rows, described behaviorally ("wrapper
    unit cases for the inbound read wrapper, plus spawn-based stall
    tests for the silent-connect, partial-line, single-request-pin, and
    concurrent-connect cases"); update the Category 2 scope sentence and
    the per-test section heading to cover the inbound-read wrapper —
    behavioral wording, NO counts, per the page's own no-count doctrine.
  - Documentation carries no exact counts (test counts, timings) —
    describe behavior and name the measuring commands per repo doctrine.

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-08 | Initial plan | Authored from the remaining-deferrals analysis (`tmp/research/remaining-deferrals-2026-12-08.md`); scope decisions made with the user: adopt now, rfile read-wrapper over the stdlib re-implementation (zero stdlib duplication; the class-level timeout rejection now has a verified mechanism — `TimeoutError` is an `OSError` outside `_DISCONNECT_ERRORS`), `PROXY_READ_TIMEOUT` reuse (one knob), and the response-write stall residual folded into documentation rather than filed as its own deferral | — |
| 2026-12-08 | Mega-audit (pre-implementation) | [27 findings](../reports/2026-12-08-inbound-header-read-bound-mega-audit-2026-12-08.json) (3 High / 6 Medium / 18 Low), 9/9 lenses complete, verdict "plan needs revision"; all accepted or folded, plan revised: the keep-alive idle-read claim was WRONG — the proxy never sets `protocol_version` (HTTP/1.0) and stdlib's keep-alive branch requires HTTP/1.1, so `handle_one_request` runs exactly once per connection and the idle-read phase is unreachable (verified against live 3.14.7 + src grep; 9 findings across 6 lenses converged) — coverage claims, Edit A/C docstrings, the setup comment, and the doc-sync text now state the three reachable phases, and Step 4 test 3 became the single-request-per-connection pin (prompt close + no event; the original idle-stall form would have passed identically on HEAD without the wrapper — a vacuous test); Step 1 gained the arm-path OSError guard (read unbounded on arming failure; `read_body_bounded`'s identical unguarded arm recorded inherited-and-accepted); `_trace_timeout` hardened (peer formatting defensive, `log_trace` moved outside the parse block) and its comment now states the one-arming-site invariant with the escalation note; Step 3 case 3 became the REAL-caller nesting pin (`read_body_bounded` over the wrapped rfile — hunch adopted), the stub construction became two-step (the old single-expression form referenced the handler before it existed), trace-assertion cases configure the process sink on fresh per-case files (sinks start unconfigured standalone), and a non-timeout-propagation case (SO_LINGER(0)) joined; Steps 3-5 gained the ALL_TESTS registration instruction and the `--list`/`-t` gate (docs/test-catalog.html "Adding a test"); Summary bullet 1's citation corrected (SSE write timeouts escape `except _DISCONNECT_ERRORS` into forwarder's retry-loop OSError clause — the misread-retry trap, not a silent swallow); doc sync extended (Overview card relabel, trace-log privacy properties, test-catalog Category 2 scope sentence + heading); stale parse-guards out-of-scope bullet dropped; `(auto)`/`(scripted)` tag mismatch fixed | [oversight-catcher runtime rfile post-condition guard](../reports/2026-12-08-inbound-header-read-bound-mega-audit-2026-12-08.json) (inspection recorded instead — mixins grep-verified setup-free; a broken MRO hard-fails every connection instantly and the suite catches it, so the guard is speculative), [explicit nesting-flag mechanism](../reports/2026-12-08-inbound-header-read-bound-mega-audit-2026-12-08.json) (requires touching shipped `read_body_bounded`; under one-request-per-connection semantics the prev-is-None inference is airtight, its precondition is guarded by the single-request pin, and the invariant + escalation note lives in the wrapper comment), [readinto/peek loud-AttributeError hardening](../reports/2026-12-08-inbound-header-read-bound-mega-audit-2026-12-08.json) (hunch; the un-armed passthrough names are documented at `__getattr__` and the docstring constraint covers future reads) |
| 2026-12-08 | Implementation round (coder) | Steps 1-2 complete, build pass, no issues filed, no pre-existing defects observed; report [coder-2026-12-08](../reports/2026-12-08-inbound-header-read-bound-coder-2026-12-08.json); proceeding to the tester round | — |
| 2026-12-08 | Implementation round (tester) | SUCCESS — full suite 586/586 (0 failed, 0 skipped), 11 new tests pass (7 wrapper units + 4 spawn stalls), src cross-checked byte-for-byte against the plan, no issues filed, no retirement candidates; report [tester-2026-12-08](../reports/2026-12-08-inbound-header-read-bound-tester-2026-12-08.json); the adopted deferral inbound-header-read-unbounded is tester-verified → its Issue Log row flips to Resolved | — |
| 2026-12-08 | Review (Phase 6) | [report](../reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json): verdict "Issues found — non-blocking", 0 Critical / 1 Warning / 1 Suggestion; mega-audit obligations measured as landed (nesting case, arm guard, invariant comment, two-step stub, single-request pin, passthrough docs) and the operations.html dismissal confirmed; Warning + Suggestion fixed-forward in Step 3 case 7 (sink restore + read_timeout pin), tester round follows; planner bumped the test-catalog per-test banner (2026-12-08) | [read-name-production-unreachable](../reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json) (by design — every production `read` flows through `read_body_bounded`'s window, whose suppression keeps prev non-None; the field is diagnostic for future arming sites, covered by the escalation note), [no-request-line-wording](../reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json) (the partial-line case carries a partial line; intent — no complete request to answer with — is clear from context; five doc surfaces would change for a hunch), [arm-restore-hot-path](../reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json) (two syscall pairs per inbound read, negligible) |
| 2026-12-08 | Implementation round (tester, review fix-forward) | SUCCESS — both review findings fixed as prescribed (`restore_sinks()` in the reset case's `finally` — 6 acquisitions / 6 restores; `SETTINGS.read_timeout` pinned to `UNIT_TIMEOUT_SECONDS` with save/restore), no assertions weakened; module 20/20 and full suite 586/586 (0 failed, 0 skipped) green; report [tester-2026-12-08](../reports/2026-12-08-inbound-header-read-bound-tester-2026-12-08.json) (round-2 overwrite of the same day-granular name); proceeding to finalize | — |

## Plan Metadata

```json
{
  "plan_id": "2026-12-08-inbound-header-read-bound",
  "steps": [
    "Step 1: Extend inbound_read.py with arm_inbound_reads + _BoundedInboundReader (coder)",
    "Step 2: ProxyHandler.setup override wrapping rfile (coder)",
    "Step 3: Wrapper unit cases in tests/test_inbound_read.py (tester)",
    "Step 4: Spawn-based stall tests: silent connect, partial line, single-request pin, concurrent connects (tester)",
    "Step 5: Full-suite gate (tester)"
  ],
  "coder_files": [
    "./src/claude_retry_proxy/inbound_read.py",
    "./src/claude_retry_proxy/server.py"
  ],
  "tester_files": [
    "./tests/test_inbound_read.py"
  ],
  "doc_files": [
    "./CLAUDE.md",
    "./README.md",
    "./doc/architecture.html",
    "./doc/configuration.html",
    "./doc/trace-log.html",
    "./doc/test-catalog.html"
  ],
  "verification_scripts": [],
  "retire_inventory": [
    "./tmp/reports/defer-issue-inbound-header-read-unbounded.json",
    "./tmp/reports/2026-12-08-inbound-header-read-bound-coder-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-header-read-bound-tester-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-header-read-bound-mega-audit-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json",
    "./tmp/verification/2026-12-08-inbound-header-read-bound-full-suite.py",
    "./tmp/verification/2026-12-08-inbound-header-read-bound-wait.py"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 1 | 2026-12-08 |
| steps_changed_since_audit | 1 | 2026-12-08 |
| files_changed_since_audit | 0 | 2026-12-08 |

## Documentation

Doc sync is the planner's lane after coder AND tester — see
`## Guidance for Planner` for the six files and the per-file sync list.
No doc changes are assigned to the coder or tester.

## Final Results

**Status: COMPLETED** (2026-12-08)

**What was implemented.** The inbound request-line/header read is now bounded
by the same per-read-gap doctrine as the declared-body read:
`_BoundedInboundReader` + `arm_inbound_reads(rfile, handler)` in
`inbound_read.py` (Step 1), installed by the new `ProxyHandler.setup`
override in `server.py` (Step 2) over the stock-built rfile, so stdlib's
request-line and header reads carry the `PROXY_READ_TIMEOUT` bound. A
header-phase timeout propagates verbatim into stdlib's
`except TimeoutError` (connection closed, no HTTP answer — no request line
to answer with) with one `inbound_header_timeout` trace event, suppressed
inside `read_body_bounded`'s window so a body-window stall is counted once
by the body path's 408 entry. This adopts and resolves the deferral
`inbound-header-read-unbounded`. The wrapper arms around the read only
(per-read-gap, never a total deadline); writes never pass through it, so
response writes and SSE streaming keep their blocking behavior.

**Files changed.** `src/claude_retry_proxy/inbound_read.py`,
`src/claude_retry_proxy/server.py` (coder, Steps 1-2, byte-verbatim per
plan, cross-checked by the tester); `tests/test_inbound_read.py` (tester,
Steps 3-4: 11 new permanent tests — 7 socketpair wrapper units including
the REAL-caller nesting-suppression case, 4 spawn-based stall pins);
planner doc sync (6 files): `CLAUDE.md`, `README.md`,
`doc/architecture.html`, `doc/configuration.html`, `doc/trace-log.html`
(new `inbound_header_timeout` event row + suppression rule + privacy
properties), `doc/test-catalog.html` (module row, Category 2 scope,
per-test rows, banner) — both committed checkers green
(`check_doc_anchors.py`: 284 anchors resolved, no secret shapes;
`doc_structure_check.py`: 9 files, no violations).

**Test results.** Full suite 586 passed / 0 failed / 0 skipped (both
tester rounds; the fix-forward round re-ran the gate after the Step 3
case 7 hardening). Module standalone 20/20. Aggregator `--list` shows all
11 new slugs; targeted `-t` runs pass. No issue reports filed; no
pre-existing failures; no retirement candidates.

**Issues resolved.** `inbound-header-read-unbounded` (adopted deferral,
found 2026-12-08 by the sibling plan's pre-implementation mega-audit) —
Resolved 2026-12-08, Resolved By [tester](../reports/2026-12-08-inbound-header-read-bound-tester-2026-12-08.json).
Its [defer-issue record](../reports/defer-issue-inbound-header-read-unbounded.json)
retires via `/update-and-commit` Step 9.6 (row Resolved; user-executed
hand-off).

**Deferred issues (enumerated).**
- `inbound-header-read-unbounded` — adopted by this plan and **resolved**
  (above); the record file is the row-linked retirement candidate, still
  on disk pending the hand-off.
- No other deferral was adopted, created, or left open by this plan. The
  sibling plan's `parse-guards-stale-test-ref` (verified fixed at HEAD,
  retirement riding the hand-off) is untouched by this plan.

**Review (Phase 6).** [Review report](../reports/2026-12-08-inbound-header-read-bound-review-2026-12-08.json):
verdict "Issues found — non-blocking", 0 Critical / 1 Warning / 1
Suggestion. Per the fix-small-findings-forward preference both were fixed
in Step 3 case 7 and verified by tester round 2 (sink restore +
read_timeout pin). Three reviewer hunches dismissed (History Dismissed
cell, linked slugs): read-name production reachability (by design, covered
by the escalation note), the "no request line exists" wording (intent
clear), the arm/restore hot-path cost (negligible). Mega-audit obligations
measured as landed; the operations.html dismissal confirmed.

**Known caveats.** The stall class is narrowed, not closed — residuals
documented deliberately (Summary/Risks + all six doc surfaces): slow-drip
clients (per-gap bound, not a total cap), concurrent stalled connections
and silent-connect floods (no thread cap — N connections × read_timeout
dwell), and the response-write direction deliberately unarmed (folded
2026-12-08 per user decision; arming writes is the rejected
class-level-timeout shape). Out-of-repo residue: three
`/tmp/proxy_inbound_read_trace_*` directories from pre-fix test runs on
this host — inert, outside the repo, no action.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-12-08-inbound-read-bounds | "the request-line/header read inside `BaseHTTPRequestHandler.handle_one_request` is unbounded — a bare TCP connect that sends no bytes pins a worker before `do_POST`" (its "Deferred issues (enumerated)" section, `inbound-header-read-unbounded`) | This plan adopted the deferral and fixed it: the `arm_inbound_reads` rfile wrapper installed by `ProxyHandler.setup` bounds the request-line/header phase at `PROXY_READ_TIMEOUT` (per-read-gap), closing without an HTTP answer with one `inbound_header_timeout` event; tester-verified (586/586), review clean |
