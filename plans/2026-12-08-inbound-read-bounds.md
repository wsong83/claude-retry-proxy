# Plan: Bound the inbound request-body read on both sites; adopt three deferred issues
**Plan ID:** 2026-12-08-inbound-read-bounds
**Researcher session:** claude-retry-proxy-fc
**Created:** 2026-12-08

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [review-admin-408-trace-lost-on-disconnect](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json) — the admin 408 branch sent before it traced; the unguarded send raising on a disconnect loses the DoS-visibility entry (reviewer hunch, confirmed by inspection) | Resolved | 2026-12-08 (Phase 6 review) | 2026-12-08 | tester (Step 8b: scripted gate re-run PASS unedited — C3 trace@10912 < send@11197; test_inbound_read.py 9/9; [tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json)) |
| [review-408-trace-total-latency-unrounded](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json) — both 408 trace entries write `total_latency_sec` unrounded, deviating from the documented "Rounded to 3 decimals" contract and the main path's own `round(total_sec, 3)` convention (reviewer Warning, Correctness) | Resolved | 2026-12-08 (Phase 6 review) | 2026-12-08 | tester (Step 8b: scripted gate re-run PASS unedited — A1/A2 rounded count=1 each, B zero unrounded writes; full suite 575/575 exit 0; [tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json)) |
| `root-scratch-stderr-captures` — two untracked scratch files at repo root: `stderr_compat.txt` (socketserver crash capture from `tests/test_compat_retry.py`'s mock upstream) and `stderr_nesting.txt` (the one-line sink-warning reproduction the 2026-12-08 mega-audit used to correct the `sink-warning-in-process-unit-tests` cause). Stale evidence, superseded by the mega-audit report; flagged in coder `out_of_scope` prose ("Planner to dispose"). Not needed by any plan step (Step 7 re-captures to `tmp/nesting-stderr.txt`). Resolution is a user act: hand-delete, or keep with an explicit won't-fix confirmation (agents never delete; the `./tmp/` hand-off does not cover repo-root files). Dispositioned DELETE by user via researcher relay 2026-12-08 | Resolved | 2026-12-08 (files created 10:10, pre-session; surfaced by coder round 2026-12-08-inbound-read-bounds-coder-2026-12-08.json) | 2026-12-08 | user (hand-deleted both; planner verified absent via `ls`) |
| `hanging-proxy-probe-failure-process-leak` — `_start_hanging_chat_proxy`'s `if not probe_ok:` branch never terminates the live proxy subprocess (orphaned server per occurrence) | Resolved | deferral 2026-11-26 (mega-audit oversight-catcher lens, plan 2026-11-26-partition-chat-sse) | 2026-12-08 | tester (Step 6 teardown trio, byte-shaped from `cleanup()`; branch inspection + suite green per the plan's no-regression-test trigger analysis; [tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json)) |
| `admin-body-read-timeout` — unbounded inbound body read pins a worker thread indefinitely; scope extended at adoption to BOTH read sites (admin switch branch AND main `do_POST` path; HEAD check 2026-12-08 confirmed both live) | Resolved | deferral 2026-11-23 (coder, plan 2026-11-23-extract-admin-api); sibling found by researcher 2026-12-08 | 2026-12-08 | tester (Steps 1-3 landed byte-identical, coder report + tester mechanical re-verification; Step 5 spawn stall tests pin both 408 paths — main envelope + admin flat pair + trace entries — and the flowing-body control proves honest clients untripped; [tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json)) |
| `sink-warning-in-process-unit-tests` — nesting half live: `test_nesting.py` guard test emits one TraceSink stderr warning. Cause CORRECTED by the 2026-12-08 mega-audit (3-lens convergence, empirically reproduced): the test's blanket `json.dumps` patch breaks the sink's own serialization inside `log_trace` — not an unconfigured sink; the deferral record's original premise is superseded (server.py:59 configures sinks at import) | Resolved | deferral 2026-11-22 (tester, plan 2026-11-22-sse-scan-ping-first) | 2026-12-08 | tester (Step 7 sentinel-scoped double; gate: full-module run 24/24 with zero `trace sink write failed` lines; recorded residual — a fresh-interpreter SELECTED `-t` run still warns once, different cause: server.py never imported so the sink path is None, i.e. the deferral's original unconfigured-sink shape, deliberate no-fix per plan Summary; [tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json) documentation_discrepancies) |

Related, NOT adopted here (own deferral record
`defer-issue-inbound-header-read-unbounded.json`, filed 2026-12-08): the
request-line/header read inside `BaseHTTPRequestHandler.handle_one_request`
is unbounded — a bare TCP connect that sends no bytes pins a worker before
`do_POST` ever runs. Distinct arming window; deferred, not fixed in this plan.

Note: the deferral `parse-guards-stale-test-ref` is verified-fixed at HEAD
(partition commit cddfcc1 rewrote both stale references) and is NOT adopted
here — its record disposition (verified-fixed retirement) rides the
user-executed hand-off, not this plan.

## Guidance for Coder

**Files to modify:**
- `./src/claude_retry_proxy/inbound_read.py` (new leaf)
- `./src/claude_retry_proxy/server.py`
- `./src/claude_retry_proxy/admin_api.py`

Source only — the coder's lane is `src/`; every test-side change is the
tester's (see Guidance for Tester). The import-direction rule holds
throughout: `inbound_read.py` is a leaf importing `settings` only;
`admin_api.py` imports leaves and never `server.py`; `server.py` gains one
more leaf import alongside its existing `error_body`/`nesting` leaf imports.

**Step-by-step with verification:** each step's checks are tagged `(auto)` or
`(scripted)`. The coder self-verifies `(auto)` checks and runs the provided
command for `(scripted)` checks. The tester owns behavioral checks.

## Guidance for Tester

**Tests to create / modify (all tester-owned):**
- **Permanent:** `tests/test_inbound_read.py` (new, tester-authored whole) —
  unit module for the helper (Step 1's six cases, socketpair-based,
  in-process, fast) plus two spawn-based stall tests and a flowing-body
  control (Step 5). **Import order is load-bearing:** `from _harness import
  …` must precede any `claude_retry_proxy` import (mirroring
  test_nesting.py's head) — `settings.py` binds `PROXY_*_FILE` env paths at
  import, so a standalone module run without that order binds the live
  `~/.claude` paths. Note `scripts/check_spawn_isolation.py` scans
  `tmp/verification`, not `tests/` — it cannot substitute for this ordering;
  compliance is verified by inspection (Step 5).
  Spawn tests run with `PROXY_READ_TIMEOUT=10` (env floor is 10 —
  settings.py:52 clamps 10-600), so each stall costs ~10 s; both stalls may
  live in one test function or two, tester's call.
- **Modify:** `tests/test_claude_proxy.py` — aggregator registration for the
  new module (Step 5).
- **Modify:** `tests/test_admin_write.py` — connection stand-in for
  `_drive_post_in_process` (Step 4; forced by the Step 3 src change).
- **Modify:** `tests/test_chat_sse_drain.py` — probe-failure subprocess-leak
  branch fix (Step 6).
- **Modify:** `tests/test_nesting.py` — scope the guard test's `json.dumps`
  fault (Step 7).
- **Temporary:** none.

**Verification by inspection (Step 6):** the probe-leak fix is verified by
branch inspection plus suite green — NOT by a regression test. Deterministic
triggering is infeasible at sane cost: a child that errors after bind EXITS
(no live orphan — the test would pass vacuously), and the only live-child
`probe_ok=False` path is a child that never binds and outlives both 30 s
readiness windows (~60 s per run). The fix is a byte-shaped mirror of the
proven `cleanup()` teardown; inspection is the honest gate.

**Tests to investigate for retirement:**
- Planner candidates: none (no behavior removed).
- Tester may identify additional candidates during test work.

**Retirement procedure:** For each candidate, verify the test exercises code
being removed/changed. If obsolete: delete and note in session report. If
still valid: document why in session report.

**Full-suite gate:** `python3 tests/test_claude_proxy.py` green at the end.
The two spawn stall tests add ~20-25 s of wall time — expected, not a
regression.

## Summary

**Problem.** Three deferred issues, all re-verified live at HEAD 2026-12-08:

1. `admin-body-read-timeout` (deferred 2026-11-23): the admin switch branch
   reads a client-declared Content-Length with `rfile.read` behind only the
   64 KB cap — a client that sends complete headers, declares ≤64 KB, and
   then stalls pins a worker thread indefinitely. The byte-locked-move reason
   for deferring expired when plan 2026-11-23-extract-admin-api landed.
   Researcher re-scope: the identical unbounded read sits on the **main
   request path** (`server.py` `do_POST`, after only Content-Length parse
   and the 10 MB cap, before nesting check / model extraction / tier
   resolution / any auth) — any local process can pin a worker there with
   complete headers and a stalled declared body, no forged headers needed.
2. `hanging-proxy-probe-failure-process-leak` (deferred 2026-11-26): the
   readiness-probe failure branch in `tests/test_chat_sse_drain.py` shuts
   down the mock upstream and rmtrees the temp dir but never terminates the
   live proxy subprocess. The record's precondition — fix only AFTER the
   partition move, as a separate change — is satisfied.
3. `sink-warning-in-process-unit-tests` (deferred 2026-11-22), nesting half:
   `test_nesting.py`'s guard test emits one
   `[proxy] WARNING: trace sink write failed: …` line per run. **Cause
   corrected by the 2026-12-08 mega-audit:** the sink is already configured
   (server.py:59 configures at import; earlier tests in the module import
   server); the warning comes from the test's blanket
   `unittest.mock.patch("json.dumps", side_effect=RecursionError)` — the
   sink's own `json.dumps` inside `log_trace` raises under the same patch.
   The fix scopes the fault to the transform payload, exactly the pattern
   `test_nesting_guard_sse_event_encode` already uses.

**Approach.** One new leaf, `inbound_read.py`, owning
`read_body_bounded(handler, content_length)`: arm `SETTINGS.read_timeout`
around the read only (per-read-gap bound — never a total deadline), restore
the previous socket timeout in `finally` for every outcome (restore itself
guarded so it cannot mask the read result), return the body bytes or `None`
on timeout. Both read sites call it and render their own 408 per their
surface's documented convention: main path → Anthropic envelope
(`api_error` / `inbound_body_timeout` — `api_error` because the documented
taxonomy table carries no timeout type and proxy-specific detail lives in
`error.code`, the `config_swap_restart` precedent) with a tier-less trace
entry mirroring the pre-routing 413 shape (measured elapsed time); admin
surface → flat `{"error", "code"}` pair per its documented flat-shape
exclusion, plus a metadata-light `request` trace entry for parity and
DoS-visibility (the request_id mint moves above the read so the timeout path
can trace).

**Why this shape (decided with the user 2026-12-08):**
- Socket timeouts are per-operation: armed only during the body read, so
  response writes and SSE streaming keep today's blocking behavior
  byte-identically.
- The read fires before `forward_request` — the retry loop does not exist
  yet — so a timeout cannot be misrouted into a re-POST, and
  `_DISCONNECT_ERRORS` stays untouched.
- No keep-alive complications: `ProxyHandler` overrides neither
  `protocol_version` nor `timeout` nor `rbufsize` (verified 2026-12-08) —
  HTTP/1.0, one request per connection. A class-level `timeout` attribute
  was rejected because it would arm every socket op for the connection's
  life, including SSE-response writes next to the disconnect-misread trap.
- `PROXY_READ_TIMEOUT` reuse (no new env var): it is already the proxy's
  "a peer may not silence longer than this" constant for the upstream side;
  this completes the doctrine inbound. 120 s default is far beyond any
  legitimate loopback body send.
- Buffered `rfile` cannot false-positive: buffered bytes are served without
  touching the socket.

**Residual exposures, documented not fixed (deliberate):**
- **Slow-drip clients:** the per-gap bound does not cap TOTAL body-read
  time — a trickling client delivering one byte per (read_timeout − ε)
  keeps each gap under the bound while pinning the thread up to
  content_length × read_timeout. The real structural limit is the
  unbounded thread-per-connection model, which this plan does not change.
  The change bounds the read per read gap; it does not eliminate the stall
  DoS class. (Concurrent stalled connections are also uncapped — a thread
  cap is a separate design decision.)
- **Close policy on timeout:** the 408 branch sends and returns without
  draining the declared body. With unread inbound data at HTTP/1.0 close
  the kernel may RST, so a still-sending client may observe ECONNRESET
  instead of the 408. Accepted: the connection dies either way; the bound's
  purpose is thread release, not client notification. Documented in
  architecture.html, not tested (RST-vs-408 delivery is timing-flaky).
- **Header/request-line read:** unbounded, before `do_POST` — filed as its
  own deferral (`inbound-header-read-unbounded`), not fixed here.

**Out of scope:** `parse-guards-stale-test-ref` disposition (rides the
user-executed hand-off); the header-read bound (own deferral); a connection
or thread cap; total-deadline body bounding (rejected — per-gap doctrine
chosen with the user, residual documented above); HTTP/1.1 keep-alive
semantics; the sink-configure pattern in other test modules (they already
configure sinks); other probe-leak-class helpers in the test corpus
(e.g. test_config_keys.py's refused-start asserts — same class, separate
scope).

**Rollback:** the change is additive (new leaf + two call-site swaps); a
single git revert of the plan's commit restores HEAD behavior. Smoke check
after revert: full suite green plus one live anthropic-mode request.

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

(Empty — zero tolerance; every documented rule in force.)

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Main-path wiring touches the core request path | A subtle regression breaks every forwarded request | Arm-restore confines the change to the read; the 408 branch returns before any forwarding; full-suite gate plus new stall tests prove both the bounded and the unaffected paths. Rollback is a single git revert (additive change); smoke = full suite + one live request |
| Spawn stall tests rely on timing (10 s floor) | Slow machines could flake the 408-arrives-in-window assertion | Assert 408 arrived within a generous ceiling; if the lower bound ("not before ~8 s") proves flaky on the host, drop it and keep only the ceiling — the design property is the release, not the exact timing |
| Slow-drip / header-read residuals | The stall DoS class is narrowed, not eliminated; docs must not overclaim | Summary + doc sync state the per-gap semantics and the residuals explicitly; header read carries its own deferral record |
| `TimeoutError`/`socket.timeout` alias drift | Except-clause misses on an interpreter without the alias | Both names in the except tuple (identical class on 3.10+, intent-carrying on older); project floor is Python 3.10 |

## Proposed Changes

Owner per step: Steps 1-3 coder (src only); Steps 4-8 tester (tests only).

1. **Step 1 (coder):** Create the leaf `src/claude_retry_proxy/inbound_read.py`
   with exactly this content:

   ```python
   """Bounded inbound request-body read (created 2026-12-08, plan
   2026-12-08-inbound-read-bounds).

   Two sites read a client-declared Content-Length off the inbound socket:
   the main request path (do_POST in server.py) and the admin switch
   branch (_admin_handle_switch in admin_api.py). With no read bound, a
   client that sends complete headers, declares a body, and then stalls
   pins a ThreadingHTTPServer worker thread for up to one read gap per
   byte delivered (deferred issue admin-body-read-timeout, found
   2026-11-23; sibling on the main path found 2026-12-08).
   read_body_bounded arms SETTINGS.read_timeout around the read only — a
   per-read-gap bound, never a total deadline — and restores the previous
   socket timeout in every outcome, so response writes and SSE streaming
   on the same connection keep today's blocking behavior. A total-deadline
   bound was deliberately rejected (plan Summary, residual exposures).

   Timeouts are converted to a None marker; every other socket error
   (ConnectionResetError, BrokenPipeError, ...) propagates verbatim,
   exactly as the unbounded read did. A peer FIN yields a short read, as
   before — the caller's body parse rejects it downstream.
   """
   import socket

   from .settings import SETTINGS


   def read_body_bounded(handler, content_length):
       """Read the request body under the inbound read bound.

       Returns the body bytes on success (b"" when content_length <= 0, no
       timeout armed), or None when the peer delivered no byte within
       SETTINGS.read_timeout — the caller answers 408 per its own surface
       convention. The socket timeout is armed only for the duration of
       the read; the previous value (None, blocking) is always restored,
       and a failed restore never masks the read result. Buffered rfile
       data is served without touching the socket, so an already-arrived
       body can never trip the bound.
       """
       if content_length <= 0:
           return b""
       prev = handler.connection.gettimeout()
       try:
           handler.connection.settimeout(SETTINGS.read_timeout)
           try:
               return handler.rfile.read(content_length)
           except (TimeoutError, socket.timeout):
               # socket.timeout is TimeoutError since 3.10; both names
               # carried for intent across the alias boundary.
               return None
       finally:
           try:
               handler.connection.settimeout(prev)
           except OSError:
               # A socket torn down mid-read must not convert the read's
               # outcome (bytes or None) into an exception.
               pass
   ```

   The unit cases for this helper (six socketpair cases listed in Step 5)
   are tester-authored — the coder creates no test files.

   → coder verify (auto): `python3 -c "import claude_retry_proxy.inbound_read as m; print(m.__file__)"` prints this repo's `src/claude_retry_proxy/inbound_read.py` (the documented editable-install check form, no `-I`)
   → coder verify (auto): `grep -nE '^[[:space:]]*(import|from)' src/claude_retry_proxy/inbound_read.py | grep -E 'server|admin_api'` prints nothing (import-direction gate, scoped to import statements — the docstring's module mentions are prose, not imports)
   → tester verify: the six unit cases (Step 5) pass and leave no socket-timeout residue on the shared pair

2. **Step 2 (coder):** Wire the main path. In `src/claude_retry_proxy/server.py`,
   add the leaf import alongside the existing leaf-import block, then replace
   the unbounded read (L569) — old:

   ```python
           body = self.rfile.read(content_length) if content_length > 0 else b""
   ```

   new:

   ```python
           read_start = time.time()
           body = read_body_bounded(self, content_length)
           if body is None:
               error_msg = "inbound body read timed out"
               try:
                   self._send_response(408, _error_body(
                       "api_error", "inbound_body_timeout",
                       error_msg, request_id))
               except _DISCONNECT_ERRORS:
                   self._log_client_disconnect(request_id, 408, 0)
               log_trace({
                   "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "event": "request",
                   "request_id": request_id,
                   "method": self.command,
                   "path": self.path,
                   "model": "unknown",
                   "status": "failure",
                   "http_status": 408,
                   "retries": 0,
                   "total_latency_sec": time.time() - read_start,
                   "first_byte_latency_ms": None,
                   "error": error_msg
               })
               return
   ```

   (`api_error` is the type — the documented envelope taxonomy table
   enumerates no timeout type, and proxy-specific detail lives in
   `error.code`, the `config_swap_restart` precedent. The trace entry
   mirrors the tier-less pre-routing 413/400 shapes; `_log_client_disconnect`
   mirrors the 413 branch's disconnect-guarded send. `time` is already
   imported.)

   → coder verify (auto): `grep -n 'rfile.read' src/claude_retry_proxy/server.py` returns nothing (the body read routes through the helper; the import block contains no such call)
   → coder verify (auto): `python3 -c "import claude_retry_proxy.server"` succeeds (import cycle check — inbound_read imports settings only)
   → tester verify: normal POST still forwards end-to-end (existing suite covers; spot-check one anthropic-mode request test)

3. **Step 3 (coder):** Wire the admin switch branch. In
   `src/claude_retry_proxy/admin_api.py`, add the leaf import (and `import
   time` if absent), then replace the unbounded read plus the request_id
   mint that follows it (L244-248) — old:

   ```python
           body = self.rfile.read(content_length) if content_length > 0 else b""
           # The admin surface keeps its documented exclusion from the
           # Anthropic envelope, so this branch owns its own request_id (the
           # shared one is only assigned further down, on the client path).
           request_id = str(uuid.uuid4())
   ```

   new:

   ```python
           # The admin surface keeps its documented exclusion from the
           # Anthropic envelope, so this branch owns its own request_id (the
           # shared one is only assigned further down, on the client path);
           # minted before the read so the timeout path can trace too.
           request_id = str(uuid.uuid4())
           read_start = time.time()
           body = read_body_bounded(self, content_length)
           if body is None:
               error_msg = "inbound body read timed out"
               # Unguarded send, matching the admin surface's send convention
               # (the 400/403/413 branches are likewise unguarded); a client
               # still sending at close may observe ECONNRESET instead — the
               # connection dies either way, and the bound's purpose is
               # thread release, not client notification.
               self._send_response(
                   408,
                   b'{"error":"inbound body read timed out",'
                   b'"code":"inbound_body_timeout"}')
               log_trace({
                   "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "event": "request",
                   "request_id": request_id,
                   "method": self.command,
                   "path": self.path,
                   "model": "unknown",
                   "status": "failure",
                   "http_status": 408,
                   "retries": 0,
                   "total_latency_sec": time.time() - read_start,
                   "first_byte_latency_ms": None,
                   "error": error_msg
               })
               return
   ```

   (Flat `{"error", "code"}` pair — the documented admin flat shape, same
   discriminator the nesting rejection carries. The send stays unguarded by
   surface convention — a stated choice, recorded here and in
   doc/operations.html. The following nesting gate at L249+ keeps using
   `request_id`, still in scope.)

   → coder verify (auto): `grep -n 'rfile.read' src/claude_retry_proxy/admin_api.py` returns nothing; the import block gains `inbound_read` and still imports no `server`
   → tester verify: a valid `POST /admin/api/switch` still swaps (existing admin tests cover; suite green — Step 4 makes the in-process doubles survive this change)

3b. **Step 3b (coder, fix-forward from the Phase 6 review):** Two edits to the
   landed 408 branches.

   Edit 1 — `src/claude_retry_proxy/server.py`, the 408 branch's trace entry
   (the only occurrence of this line in the file) — old:

   ```python
                   "total_latency_sec": time.time() - read_start,
   ```

   new:

   ```python
                   "total_latency_sec": round(time.time() - read_start, 3),
   ```

   (The documented field contract is "Rounded to 3 decimals"; the main path's
   own total elsewhere in the file already rounds. The reviewer's Warning.)

   Edit 2 — `src/claude_retry_proxy/admin_api.py`: move the `log_trace` call
   ABOVE the unguarded send and round the latency — replace the whole
   `if body is None:` block (the text landed by Step 3) with:

   ```python
           if body is None:
               error_msg = "inbound body read timed out"
               # Traced BEFORE the send: the send below is deliberately
               # unguarded (the admin surface's 400/403/413 convention), so a
               # client that stalls and then disconnects would otherwise lose
               # this entry — the DoS-visibility record must not depend on the
               # client reading the answer. The send itself stays unguarded; a
               # client still sending at close may observe ECONNRESET instead —
               # the connection dies either way, and the bound's purpose is
               # thread release, not client notification.
               log_trace({
                   "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "event": "request",
                   "request_id": request_id,
                   "method": self.command,
                   "path": self.path,
                   "model": "unknown",
                   "status": "failure",
                   "http_status": 408,
                   "retries": 0,
                   "total_latency_sec": round(time.time() - read_start, 3),
                   "first_byte_latency_ms": None,
                   "error": error_msg
               })
               self._send_response(
                   408,
                   b'{"error":"inbound body read timed out",'
                   b'"code":"inbound_body_timeout"}')
               return
   ```

   (Reviewer hunch confirmed by inspection: the previous order sent first, so
   a disconnecting client skipped the trace. The main path keeps its
   trace-after-send order — its send is disconnect-guarded, so the entry lands
   either way. Doc impact: none — operations.html records the send as
   unguarded, which stays true; trace-log.html's "written when the bound
   fires" stays true.)

   → coder verify (auto): `python3 tmp/verification/2026-12-08-inbound-read-bounds-step3b.py` prints `RESULT: PASS` (proven RED against the pre-Step-3b tree: A1/A2/B/C1/C3 failed, C2 anchor-passed; script unedited between the runs)
   → tester verify: Step 8b green — both spawn tests still pass; trace entries carry all documented fields with now-rounded latency

4. **Step 4 (tester):** Extend `_drive_post_in_process` in
   `tests/test_admin_write.py` so the in-process handler double survives the
   Step 3 change: after `handler = object.__new__(srv.ProxyHandler)` (L26),
   insert

   ```python
       handler.connection = types.SimpleNamespace(
           gettimeout=lambda: None, settimeout=lambda t: None)
   ```

   and add `import types` to the module's import block if absent. Without
   this, every non-empty-body switch drive raises AttributeError out of
   `read_body_bounded`'s `handler.connection.gettimeout()` — five call sites
   (L267, L296, L654, L777, L820) break. The other in-process admin double
   (test_admin_swap.py) sends Content-Length 0, which short-circuits before
   touching the connection — safe, no change.

   → tester verify: `python3 tests/test_admin_write.py` passes (including `test_switch_nesting_gate_precedes_key_echo`, `test_admin_switch_apply_rewrites_tier_map`, `test_admin_switch_rechecks_catalog_after_epoch_move`)

5. **Step 5 (tester):** Author `tests/test_inbound_read.py` (whole module,
   tester-owned) and register it in `tests/test_claude_proxy.py`.

   Unit cases (socketpair-based, in-process; handler duck-typed as
   `types.SimpleNamespace(connection=server_side,
   rfile=server_side.makefile("rb"))`; `from _harness import …` FIRST in the
   import block, before any `claude_retry_proxy` import — the load-bearing
   order):
   1. zero-length: `read_body_bounded(h, 0)` returns `b""`; connection
      timeout unchanged (still `None`).
   2. success: peer sends the declared bytes promptly → returns them;
      connection timeout restored to `None`.
   3. timeout: mutate `SETTINGS.read_timeout = 0.3` (save/restore in
      `finally`, per the ProxySettings "tests may write attributes in place"
      contract), peer sends nothing → returns `None` well under 1 s;
      connection timeout restored to `None`.
   4. prev-timeout preservation: pre-set `connection.settimeout(7)` → after
      a successful read, `gettimeout()` is `7` again.
   5. partial-then-stall: peer sends 2 of 10 declared bytes then stalls →
      `None` after the bound (partial data discarded; caller answers 408).
   6. FIN short-read: peer sends 3 of 10 bytes then closes → returns the 3
      bytes (NOT `None`) — documenting that FIN stays a short read, rejected
      downstream by the body parse, unchanged from today.

   Export `ALL_TESTS` and the `__main__` runner mirroring
   `tests/test_nesting.py`'s tail (`run_cli(ALL_TESTS, "claude-retry-proxy
   tests: test_inbound_read")`).

   Spawn-based stall tests (see Guidance for Tester): spawn the proxy with
   `PROXY_READ_TIMEOUT=10` via the harness's direct-spawn helper; open a raw
   socket; send `POST` headers with a legal `Content-Length` (main path: a
   `/v1/messages` path; admin path: `/admin/api/switch` with
   `Origin: http://localhost:<port>` and a body length under 64 KB); send no
   body bytes; assert a 408 arrives within a generous ceiling (~30 s); then
   assert the proxy is healthy (one normal request succeeds; for admin, one
   valid switch succeeds). Teardown mirrors the harness cleanup shape
   (terminate → wait(5) → kill). Plus the flowing-body control (chunks inside
   the window complete normally), proving the bound does not trip honest
   clients.

   → tester verify (inspection): `from _harness import` precedes every `claude_retry_proxy` import in the module (check_spawn_isolation.py scans tmp/verification, not tests/ — it cannot check this file)
   → tester verify: the unit cases pass; the spawn stall tests pass; the flowing control completes normally
   → tester verify: `python3 tests/test_claude_proxy.py` runs the new module's tests (aggregator registration)

6. **Step 6 (tester):** Fix the probe-failure subprocess leak in
   `tests/test_chat_sse_drain.py` (deferral
   `hanging-proxy-probe-failure-process-leak`; the byte-verbatim move it
   waited for has landed). Replace L116-119 — old:

   ```python
       if not probe_ok:
           server.shutdown()
           shutil.rmtree(temp_dir, ignore_errors=True)
           return None, None, None
   ```

   new:

   ```python
       if not probe_ok:
           proc.terminate()
           try:
               proc.wait(timeout=5)
           except subprocess.TimeoutExpired:
               proc.kill()
           server.shutdown()
           shutil.rmtree(temp_dir, ignore_errors=True)
           return None, None, None
   ```

   (Teardown trio byte-shaped from the success path's `cleanup()` at
   L121-128; `subprocess` is already imported at module top, L12. The
   missing `wait()` after `kill()` is inherited with the byte-shape mandate
   — the same shape the proven cleanup uses; the killed child is reaped at
   Popen collection.)

   → tester verify (inspection, per Guidance for Tester): the failure branch's teardown trio matches `cleanup()`'s; the defect branch can no longer return with a live unreferenced `proc`
   → tester verify: suite green

7. **Step 7 (tester):** Scope the guard test's encoder fault in
   `tests/test_nesting.py` (deferral `sink-warning-in-process-unit-tests`,
   nesting half; mega-audit-corrected cause). In
   `test_nesting_guard_transform_and_guard_encode`, replace the blanket
   patch (L874-878) — old:

   ```python
       raw = b'{"id":"msg_1","content":[]}'
       with unittest.mock.patch("json.dumps", side_effect=RecursionError):
           out = _transform_and_guard(
               raw, "sonnet", lambda parsed, tier, **kw: parsed,
               "req-nesting-guard-transform", "chat", "p")
   ```

   new:

   ```python
       raw = b'{"id":"msg_1","content":[]}'
       real_dumps = json.dumps
       poisoned = object()

       def dumps_for_test(obj, *args, **kwargs):
           if obj is poisoned:
               raise RecursionError("simulated encoder fault")
           return real_dumps(obj, *args, **kwargs)

       with unittest.mock.patch("json.dumps", side_effect=dumps_for_test):
           out = _transform_and_guard(
               raw, "sonnet", lambda parsed, tier, **kw: poisoned,
               "req-nesting-guard-transform", "chat", "p")
   ```

   (Byte-pattern from the proven `test_nesting_guard_sse_event_encode`
   scoped-double at L918-928: the fault raises only for the sentinel the
   transform returns, so the sink's own `json.dumps` inside `log_trace`
   serializes with the real encoder and stays silent. The blanket patch made
   the sink's serialization fail too — that was the warning. No
   `sinks.configure` call: the sink is already configured at HEAD
   (server.py:59), configuring cannot silence a patched-`dumps` failure, and
   it would reset counters and leak a temp dir. The existing assertion
   (`out == raw`) still holds: the encode fault returns the raw bytes.)

   → tester verify: `python3 tests/test_nesting.py 2>tmp/nesting-stderr.txt >/dev/null; grep -c WARNING tmp/nesting-stderr.txt` prints `0` (was `1`)
   → tester verify: the test still asserts the encode-fault fence (raw bytes returned on fault)

8. **Step 8 (tester):** Full-suite gate. `python3 tests/test_claude_proxy.py`
   green end-to-end (expect the two new ~10 s stall tests inside the run);
   the suite's stderr carries no `trace sink write failed` line.

   → tester verify: full suite exits 0; pass count recorded in session report

8b. **Step 8b (tester, fix-forward verification):** Re-run the touched surface
   and the standing gate: `python3 tests/test_inbound_read.py` (all unit +
   spawn cases), then `python3 tests/test_claude_proxy.py` end to end. The
   admin-path spawn test's stall client reads the 408 normally, so the
   trace-before-send reorder is behaviorally invisible to it — the scripted
   Step 3b gate carries the ordering proof (same inspection philosophy as
   Step 6: a disconnect-before-send regression test would be timing-flaky).
   Confirm the two 408 trace entries still carry every documented field and
   the latency is now 3-decimal rounded; the existing assertions already pin
   field presence and need no edits.

   → tester verify: module green; full-suite gate exit 0; the session report notes both

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:**
  - `./CLAUDE.md`
  - `./README.md`
  - `./doc/architecture.html`
  - `./doc/configuration.html`
  - `./doc/operations.html`
  - `./doc/test-catalog.html`
  - `./doc/trace-log.html`
- **`.claude/mega-audit-files.json`:** no change — no declared audit
  locations added, renamed, or retired.
- **When:** after coder AND tester finish (the test-catalog rows document
  tester-authored tests; docs describe landed behavior end to end).
- **What to sync:**
  - `./CLAUDE.md` — two places: (1) the `PROXY_READ_TIMEOUT` env-var table
    row gains the inbound-body-read sentence — phrased as *bounding the read
    per read gap*, naming the 408, and noting the residuals (slow-drip
    clients; concurrent stalled connections uncapped) so the stall class is
    not described as closed; (2) the Structure tree gains the new module
    entry (`inbound_read.py` — the bounded inbound-read leaf, imports
    settings only) alongside its siblings.
  - `./README.md` — the "Two pre-routing rejections" sentence in the trace
    log section is restated without a count, naming the 408 inbound-body
    timeout alongside the 413 and nesting-400; the `PROXY_READ_TIMEOUT`
    env-var row gains the same inbound sentence as configuration.html.
  - `./doc/architecture.html` — request-path section: the inbound body read
    is bounded (arm-restore shape, per-read-gap semantics, FIN short-read
    unchanged; residuals as above); error-envelope section: the 408
    `api_error`/`inbound_body_timeout` row joins the table (no new type —
    the taxonomy is unchanged); the Overview "120s upstream stall timeout"
    card is relabeled to cover the widened scope (e.g. "read timeout —
    upstream stall + inbound body read").
  - `./doc/configuration.html` — the authoritative `PROXY_READ_TIMEOUT` row
    gains the inbound-body-read sentence (same residual phrasing).
  - `./doc/operations.html` — admin API section: the switch endpoint answers
    a flat `{"error", "code"}` 408 on a stalled declared body; update the
    endpoint table row if it enumerates statuses AND the refusal paragraph
    that says "Both refusals keep the admin surface's flat body shape" (the
    408 is a third flat-shape refusal); note the unguarded-send choice.
  - `./doc/test-catalog.html` — `tests/test_inbound_read.py` module entry
    and per-test rows, described behaviorally ("unit cases for the
    bounded-read helper, plus spawn-based stall tests for the main and admin
    paths") — NO counts, per the page's own no-count doctrine.
  - `./doc/trace-log.html` — the rejection enumeration gains the body-read
    timeout (decided *during* the read, not after it); the every-field
    invariant's exceptions box extends from two to three (the 408 carries no
    tier/provider/client_user_agent, literal error text, measured — not
    literal-zero — `total_latency_sec`); the `http_status` row's
    "Upstream status" typing is qualified for proxy-generated statuses.
  - Documentation carries no exact counts (test counts, timings) — describe
    behavior and name the measuring commands per repo doctrine.

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-08 | Initial plan | Authored from the 2026-12-08 deferrals analysis (`tmp/research/deferrals-analysis-2026-12-08.md`); scope pick (both read sites, one leaf, `PROXY_READ_TIMEOUT` reuse) made with the user | — |
| 2026-12-08 | Mega-audit (pre-implementation) | [41 findings](../reports/2026-12-08-inbound-read-bounds-mega-audit-2026-12-08.json) (10 High/19 Medium/12 Low), all accepted or folded, plan revised: Step 7 re-rooted — warning cause is the blanket `json.dumps` patch breaking the sink's own serialization, not an unconfigured sink (3-lens convergence, empirically reproduced; configure recipe deleted); all test files moved to coder→tester lane (4 boundary findings); new tester Step 4 fixes the `test_admin_write.py` double that Step 3 would have broken suite-wide; header-read + slow-drip residuals documented and the header read filed as its own deferral; doc-sync extended (README.md, trace-log.html, CLAUDE.md structure tree, no-counts wording, refusal paragraph); `error.type` → `api_error` (documented taxonomy has no timeout type); admin 408 gains the `code` discriminator and a trace entry; import gate scoped to import statements; relative import form; restore-in-finally guarded; leak-regression test replaced by inspection (trigger analysis: post-bind errors exit, live-child path costs ~60 s); aggregator -I dropped from the import check | — |
| 2026-12-08 | Spec revision (/update-plan) | Coder round exit 0 ([coder report](../reports/2026-12-08-inbound-read-bounds-coder-2026-12-08.json)): Steps 1-3 landed byte-identical to the plan (leaf, both call-site wirings verified in diff), build pass, no issues filed; report validity gate pass; coder prose-flagged root scratch captures structured as Issue Log row `root-scratch-stderr-captures` (user disposition pending — delete or won't-fix); tester round next (Steps 4-8 as written) | — |
| 2026-12-08 | Spec revision (/update-plan) | Tester round exit 0 ([tester report](../reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json)): SUCCESS, 575/575 passed, full-suite gate green including both ~10 s spawn stall tests (main + admin) and the flowing-body control; all Steps 4-8 landed as specified; coder Steps 1-3 mechanically re-verified byte-identical; three adopted deferral rows resolved (probe leak, both read sites, sink-warning nesting half); no issues filed; selected-run sink nuance recorded in the sink row text; no in-scope issues remain — finalize path | — |
| 2026-12-08 | Review | [Report](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json): verdict "Issues found — non-blocking" (0 Critical / 1 Warning / 4 Suggestions, reviewer confidence High, diff coverage complete); arm/restore discipline, envelope/flat shapes, import directions, and test-side changes all confirmed; plan Evidence lines sampled and re-run — all matched; the Warning (unrounded 408 latency) and the confirmed disconnect hunch fix-forwarded as Steps 3b/8b per the operator small-findings preference | [review-pre-routing-trace-dict-quadruplication](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json) (local precedent is duplication; a shared builder is a separate refactor scope), [review-restore-guard-untested](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json), [review-read-body-docstring-understates-partial-stall](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json), [review-zero-length-timeout-assert-weak](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json), [review-stalled-exchange-socket-timeout-equals-ceiling](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json) (inspected: a no-answer regression still fails the test via the transport exception — teeth present, diagnostic less clean; acceptable) |
| 2026-12-08 | Supervisor confirmation (relay on researcher thread) | Fix-forward disposition ruled on the bound thread: "Disposition confirmed: fix-forward agreed on both counts, do NOT downgrade to acknowledged-only … Proceed to Step 3b/8b and Final Results; the standing evidence bundle (Final Results COMPLETED + this review verdict already verified + tester SUCCESS already verified) completes the chain gate when you reach it." Researcher also verified the review report independently (1 Warning + 4 Suggestions, 0 Critical) and claimed the Step 3 trace-after-send ordering as their own miss, now corrected by Step 3b | — |
| 2026-12-08 | Spec revision (/update-plan) | Coder round 2 exit 0 (report revised in place per the same-date dedup convention): Step 3b landed — both 408 latencies rounded to 3 decimals, admin branch now traces before its unguarded send; scripted gate GREEN on all six assertions (RED-proven pre-change, script unedited); build pass, no issues filed; the two review rows stay Fix Planned pending Step 8b verification | — |
| 2026-12-08 | Spec revision (/update-plan) | Tester round 2 exit 0 (report revised in place): Step 8b green — `tests/test_inbound_read.py` 9/9, full suite 575/575 exit 0, Step 3b scripted gate re-run PASS unedited, spawn-test field-presence assertions unchanged, doc-sync cross-checked against tested behavior with no doc-test discrepancy; both review rows Resolved; no in-scope issues remain — Final Results written | — |

## Plan Metadata

```json
{
  "plan_id": "2026-12-08-inbound-read-bounds",
  "steps": [
    "Step 1: Create inbound_read.py leaf (coder)",
    "Step 2: Wire the main path body read + 408 (coder)",
    "Step 3: Wire the admin switch branch + flat 408 + trace entry (coder)",
    "Step 3b: Round both 408 trace latencies + trace-before-send on the admin branch (coder)",
    "Step 4: Connection stand-in for _drive_post_in_process (tester)",
    "Step 5: Author tests/test_inbound_read.py: unit + spawn stall tests (tester)",
    "Step 6: Fix the probe-failure subprocess leak (tester)",
    "Step 7: Scope the guard test's json.dumps fault (tester)",
    "Step 8: Full-suite gate (tester)",
    "Step 8b: Re-run inbound module + full-suite gate after Step 3b (tester)"
  ],
  "coder_files": [
    "./src/claude_retry_proxy/inbound_read.py",
    "./src/claude_retry_proxy/server.py",
    "./src/claude_retry_proxy/admin_api.py"
  ],
  "tester_files": [
    "./tests/test_inbound_read.py",
    "./tests/test_claude_proxy.py",
    "./tests/test_admin_write.py",
    "./tests/test_chat_sse_drain.py",
    "./tests/test_nesting.py"
  ],
  "doc_files": [
    "./CLAUDE.md",
    "./README.md",
    "./doc/architecture.html",
    "./doc/configuration.html",
    "./doc/operations.html",
    "./doc/test-catalog.html",
    "./doc/trace-log.html"
  ],
  "verification_scripts": ["./tmp/verification/2026-12-08-inbound-read-bounds-step3b.py"],
  "retire_inventory": [
    "./tmp/reports/2026-12-08-inbound-read-bounds-coder-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-read-bounds-tester-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-read-bounds-mega-audit-2026-12-08.json",
    "./tmp/reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json",
    "./tmp/verification/2026-12-08-inbound-read-bounds-step3b.py"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 5 | 2026-12-08 |
| steps_changed_since_audit | 2 | 2026-12-08 |
| files_changed_since_audit | 0 | 2026-12-08 |

## Documentation

Doc sync is the planner's lane after coder AND tester — see
`## Guidance for Planner` for the seven files and the per-file sync list.
No doc changes are assigned to the coder or tester.

## Final Results

**Status: COMPLETED** (2026-12-08)

### What was implemented

- **Steps 1–3 (coder):** new leaf `src/claude_retry_proxy/inbound_read.py` — `read_body_bounded(handler, content_length)` arms `SETTINGS.read_timeout` around the inbound body read only (per-read-gap bound, never a total deadline), restores the previous socket timeout in every outcome, returns `None` on timeout; wired into both unbounded read sites — the main `do_POST` path (`server.py`, Anthropic-envelope 408 `inbound_body_timeout` with disconnect-guarded send + tier-less trace entry) and the admin switch branch (`admin_api.py`, flat `{"error","code"}` 408, request_id minted above the read, metadata-light trace entry, unguarded send per surface convention).
- **Steps 4–8 (tester):** connection stand-in for `_drive_post_in_process`; new `tests/test_inbound_read.py` (six socketpair unit cases, main-path and admin-path spawn stall tests at the env floor, flowing-body control) + aggregator registration; probe-failure subprocess-leak teardown trio in `tests/test_chat_sse_drain.py`; sentinel-scoped `json.dumps` double in `tests/test_nesting.py`.
- **Steps 3b/8b (fix-forward from the Phase 6 review):** both 408 trace latencies rounded to 3 decimals per the documented field contract; the admin branch now traces before its unguarded send so a disconnecting client cannot lose the DoS-visibility entry.

### Files changed

- Source: `src/claude_retry_proxy/inbound_read.py` (new), `src/claude_retry_proxy/server.py`, `src/claude_retry_proxy/admin_api.py`
- Tests: `tests/test_inbound_read.py` (new), `tests/test_claude_proxy.py`, `tests/test_admin_write.py`, `tests/test_chat_sse_drain.py`, `tests/test_nesting.py`
- Docs (planner lane): `CLAUDE.md`, `README.md`, `doc/architecture.html`, `doc/configuration.html`, `doc/operations.html`, `doc/test-catalog.html`, `doc/trace-log.html`

### Test results

Full suite **575 passed / 0 failed / 575 total, exit 0** (re-run after Step 3b); `tests/test_inbound_read.py` 9/9 standalone; Step 3b scripted gate PASS on all six assertions (RED-proven pre-change, script unedited); sink-warning gate clean on full-module runs; doc-anchor checker PASS (282 anchors, no secret shapes).

### Review

[Phase 6 review](../reports/2026-12-08-inbound-read-bounds-review-2026-12-08.json): verdict "Issues found — non-blocking", 0 Critical / 1 Warning / 4 Suggestions, confidence High. The Warning and the confirmed disconnect hunch were fixed-forward (Steps 3b/8b) and verified by the tester round; the 4 Suggestions and 1 inspected hunch are dismissed in the History (linked slugs). Disposition confirmed on the researcher thread (see History, Supervisor confirmation row).

### Issues resolved

All six Issue Log rows: `hanging-proxy-probe-failure-process-leak`, `admin-body-read-timeout`, `sink-warning-in-process-unit-tests` (nesting half; selected-run standalone artifact remains, documented in its row), `root-scratch-stderr-captures` (user hand-delete), `review-408-trace-total-latency-unrounded`, `review-admin-408-trace-lost-on-disconnect`. The three adopted deferral reports retire via `/update-and-commit` Step 9.6 (rows are Resolved); the terminal sweep covers `retire_inventory`.

### Deferred issues (enumerated — not this plan's rows, still open by design)

- **`inbound-header-read-unbounded`** ([defer-issue record](../reports/defer-issue-inbound-header-read-unbounded.json), filed 2026-12-08): ~~the request-line/header read inside `BaseHTTPRequestHandler.handle_one_request` is unbounded — a bare TCP connect that sends no bytes pins a worker before `do_POST`~~. Resolved 2026-12-08 by plan 2026-12-08-inbound-header-read-bound: the `arm_inbound_reads` rfile wrapper installed by `ProxyHandler.setup` bounds the request-line/header phase at `PROXY_READ_TIMEOUT` (per-read-gap), closing without an HTTP answer with one `inbound_header_timeout` event; tester-verified (586/586), review 0 Critical. Distinct arming window; related to this plan's subject, deliberately not adopted.
- **`parse-guards-stale-test-ref`** ([defer-issue record](../reports/defer-issue-parse-guards-stale-test-ref.json)): verified FIXED at HEAD (partition commit cddfcc1 rewrote both stale references); NOT adopted here — its verified-fixed retirement rides the user-executed hand-off.

### Known caveats

- Residual exposures documented in CLAUDE.md/README/doc, not fixed (deliberate): slow-drip clients (per-gap bound, not a total cap), concurrent stalled connections (no thread cap), the unbounded header read (own deferral above), RST-vs-408 delivery on timeout close.
- Review Suggestions dismissed (History Dismissed cell): trace-dict quadruplication (shared builder = separate refactor scope), restore-guard unit case, docstring partial-stall wording, zero-length assert strength, spawn-test ceiling diagnostic shape.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-11-23-extract-admin-api | `defer-issue-admin-body-read-timeout.json` | This plan Steps 1–3 bound both read sites (admin switch branch included); Step 5's admin-path spawn stall test pins the 408 flat pair; row Resolved 2026-12-08 |
| 2026-11-26-partition-chat-sse | `defer-issue-hanging-proxy-probe-failure-process-leak.json` | This plan Step 6 adds the teardown trio to `_start_hanging_chat_proxy`'s probe-failure branch after the waited-for partition move landed; row Resolved 2026-12-08 |
| 2026-11-22-sse-scan-ping-first | `sink-warning-in-process-unit-tests` | This plan Step 7 scopes the guard test's `json.dumps` fault to its sentinel (mega-audit-corrected cause); full-module runs are warning-free; nesting half Resolved 2026-12-08 |

Status: **COMPLETED** — awaiting user approval, then `/update-and-commit`.
