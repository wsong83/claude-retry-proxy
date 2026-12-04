# Plan: Forwarder consolidation — three extractions plus the reuse shape work (F1–F4)

**Plan ID:** 2026-12-04-forwarder-consolidation
**Created:** 2026-12-04

## Issue Log

Rows ordered newest-first (latest issues at top). New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [stale-module-docstrings](./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04-2.json) | Resolved | 2026-12-04 | 2026-12-04 | [tester](./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04-2.json) |
| [stream-helper-missing-actual-model](./tmp/reports/2026-12-04-forwarder-consolidation-stream-helper-missing-actual-model.json) | Resolved | 2026-12-04 | 2026-12-04 | [tester](./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04-2.json) |

## Guidance for Coder

**Files to modify:**
- `src/claude_retry_proxy/forwarder.py`
- `src/claude_retry_proxy/upstream_prep.py` (new)
- `src/claude_retry_proxy/response_handling.py` (new)
- `src/claude_retry_proxy/forward_result.py` (new)
- `src/claude_retry_proxy/swap_drain.py`
- `src/claude_retry_proxy/compat.py` (Step 5 only: the `_compat_merge_retries` `_replace` rewrite — added at intake; the original draft omitted it from this list)

`server.py` is NOT modified: it consumes the forward result by positional unpack (server.py:609) and imports the moved names through forwarder's re-exports, both of which keep working unchanged. `compat.py`'s only change is Step 5's `_compat_merge_retries` body — a `._replace()` method call on the passed object, so the file gains no import; the other steps do not touch it. The compat reasoning-field extraction (`defer-issue-compat-reasoning-extraction`) stays out of scope; only this one-line rewrite is in scope.

**Step-by-step with verification:** each step carries the edit — literal replacement text, pinned parameter lists, and the anchor the gate asserts on — plus coder checks tagged `(auto)`. The coder self-verifies `(auto)` checks. Tester owns the behavioral checks. See coder Prime Directive 4.

**Global gates (every step):** full suite `python tests/test_claude_proxy.py` exits 0 after the step; import-direction gate on every new leaf:
```
grep -n "import" src/claude_retry_proxy/<leaf>.py | grep -E "forwarder|server|chat_sse|admin_api|lifecycle"
```
must return empty (leaves import only stdlib and the pinned repo leaves). Line anchors are at pin `ccdeea209cfd9b6d1ca496ebcf6bc3c35f2a312f`; if HEAD has moved, re-locate by the quoted anchors (function names, first/last body lines), never by line number alone.

**Verbatim-move hash gate (F1 and F2b):** before moving, record
```
python -c "import hashlib,sys; lines=open(sys.argv[1],encoding='utf-8').read().split('\n'); print(hashlib.sha256('\n'.join(lines[int(sys.argv[2])-1:int(sys.argv[3])]).encode('utf-8')).hexdigest())" <file> <first-line> <last-line>
```
for each segment (1-based inclusive **lines** — the corrected form slices `lines[a-1:b]` and joins with `'\n'`; a character-slice `t[a-1:b]` hashes an arbitrary text window and was replaced by the 2026-12-04 mega-audit; line-based hashing mirrors `tmp/verification/_forwarder_gate_common.py`'s segment hasher). After the move, the leaf's corresponding segment must hash identically. Any hash mismatch is a STOP — surface to the planner; never "fix up" the moved body.

**Final-state structural gate (planner-authored, scripted):** `./tmp/verification/2026-12-04-forwarder-consolidation-gate.py` — run as plain `python` from the repo root after the final step (safe to run after any step; it asserts the cumulative end state). RED-calibrated at intake: fails exactly on the not-yet-done conditions, passes the invariants. The coder runs it for every `(scripted)` reference below; the tester re-runs it before the full suite verdict.

## Guidance for Tester

**Tests to create:**
- **Permanent:** one passthrough pin in `tests/test_retry_streaming_disconnects.py` — `forward_request(..., handler=None)` with a 2xx chat-mode JSON response must return the body byte-for-byte untransformed (no `_chat_to_anthropic` mapping, no synthesized `Content-Length` beyond what the upstream sent). The only existing handler=None test (~line 396) uses a 503; this pins the 2xx half of the fall-through route that Step 4's merge must preserve. **Calibrate first:** the pin must PASS against the pre-change tree — it pins today's behavior, not the plan's.
- **Temporary:** none.

**Tests to investigate for retirement:**
- None known. The tester may identify candidates during the work (expected: none — no behavior is removed).

**Retirement procedure:** For each candidate, verify the test exercises code being removed/changed. If obsolete: delete and note in session report. If still valid: document why in session report.

**Contingencies owned by the tester (never the coder):**
- If Step 5's `_compat_merge_retries` calibration grep finds a plain 9-tuple test construction, the tester converts that literal to `ForwardResult(...)` (tests may import the leaf).
- Once Step 4 lands, sync the stale location docstrings in `tests/test_retry_streaming_disconnects.py`: the `response_size_cap_exceeded` docstring (~256) and rationale block (~276–279) name `forwarder` as the firing module — it becomes `response_handling._buffer_capped`.

**Behavioral emphasis per round:** behavior is preserved with ONE sanctioned delta — Step 4 unifies the third cap stderr line with `rid=` (calibration-gated; measured 2026-12-04: zero test assertions of the un-`rid` form). The suites that pin the moved region — `tests/test_retry_streaming.py` (family), `tests/test_swap_drain.py`, `tests/test_compat_retry.py`, `tests/test_admin_swap.py` (swap-eviction paths through the moved response block), `tests/test_unit.py` (`compute_delay`/`compute_jittered_delay` via the re-export) — must be green before the full suite is interpreted; the request-path suites in `tests/test_config_keys.py` exercise the moved `parse_upstream`/`resolve_api_key` bodies through the forward path (they do not import the re-exports directly). Full suite every round regardless.

## Summary

**Problem.** `forwarder.py` is 1,368 lines at pin `ccdeea2` (code threshold 1,000). The 2026-12-03 size survey (verified — handover §5 all green) proposed three moves plus a loop consolidation; the 2026-12-04 decisions (D1, D2) adopted those plus three reuse riders and chose the **shape path** over the survey's marginal trace-pair relocation. This plan is the whole forwarder track.

**Approach (blast-radius ascending, move-then-shape):**
1. **F1** — extract the upstream-prep trio (`parse_upstream`, `resolve_api_key`, `_resolve_extra_request_headers`) verbatim into `upstream_prep.py`; forwarder re-exports (≈ −105).
2. **F2** — the response-handling block of `_forward_core` (1123–1318): shape in place as a module-level `_handle_response` (F2a), then move byte-verbatim into `response_handling.py` (F2b) (≈ −190).
3. **F3** — in the leaf, merge the constant differences: one capped-read loop, one epoch-eviction checkpoint, one stream dispatch, one buffered-transform policy (≈ −60).
4. **F4** — the reuse riders: `ForwardResult` NamedTuple replacing the positional 9-tuple (F4a, contract-compatible: a NamedTuple *is* a tuple — positional unpack at server.py:609, `result[5]` indexing, and equality with plain tuples all keep working), then `_reject`/`_cap_text`/suppressed-event helpers (F4b) (≈ −30–45).

Projected landing ≈ **975–985** lines (projections carry ± slack; only the F1/F2 span sums are exact). Steps 6 and 5 source files trigger the planner's mega-audit (Phase 4.5).

**Alternatives rejected:** the survey's trace-pair relocation (D2: dominated by the shape path — a module with one production consumer); extracting F1+F2+F3 as separate plans (precedent `2026-11-16-extract-forwarder` and `2026-11-23-extract-admin-api`: staged multi-step extraction plans are this repo's shape); converting return sites to keyword construction (minimal-diff positional wrap pinned instead).

**Out of scope:** the test partitions (own plans), R4 timestamp centralization (own plan — its forwarder slice lands later), R2 shared SSE leaf (own plan), the compat reasoning-field extraction (deferred — `defer-issue-compat-reasoning-extraction`; Step 5's one-line `_replace` rewrite IS in scope), any behavior change beyond the one sanctioned delta (Step 4 unifies the third cap stderr line with `rid=`; calibration-gated), any doc-facing semantics change.

## Repo Mode

Public

*Detected at plan creation. Determines: plan archival path, commit-message content, staged files.*

## Document Overrides

If the plan intentionally contradicts a documented rule (in `CLAUDE.md` or `doc/*`), declare the override here. An empty or absent table means zero tolerance — every documented rule is in force.

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| F2a mis-threads one of the 13 parameters | Wrong value reaches the response paths (tier/key/epoch) | Parameter list pinned in Step 2; the block's free-variable set was verified closed (survey C7-B); full suite per step; the epoch/swap suites specifically green |
| NamedTuple breaks a literal-tuple test | Red suite after F4a | NamedTuple equality with plain tuples holds by construction; global grep gate for `isinstance(..., tuple)`/`type(...) is tuple` assertions before the step; `_compat_merge_retries` calibration grep for plain-tuple callers |
| F3's stderr unification changes operator-visible text on the non-2xx cap path | Cosmetic only, but a delta | Calibration grep in Step 4: if any test asserts the un-`rid` form, STOP and keep the third site's text via the pinned flag; default is unify-with-rid |
| Import cycle via the new leaves | Import-time failure | Leaves import only stdlib + pinned repo leaves (global gate); forwarder imports the leaves one direction only; `python -c "import claude_retry_proxy.server"` after every step |
| `_compat_merge_retries` called with plain tuples in tests | AttributeError on `._replace` | Calibration grep in Step 5 (re-measured 2026-12-04: **zero** test constructions exist); if one surfaces, the coder STOPs and the TESTER converts the literal (tests may import the leaf) — the coder never edits tests |
| F3's helpers take type-indistinguishable adjacent parameters (`tier`/`request_id`/`provider_name` all str; `total_start`/`retries` adjacent in `_epoch_evict_or_none`) | A mis-threaded call site silently corrupts the rewritten model, the eviction timestamp, or the streamed return | Step 4 pins every helper signature AND every call-site literal; the tester's handler=None passthrough pin fails loudly on a wrong `route_2xx` flag |
| A mid-round step lands wrong and must be discarded | Lost work or a tangled tree | The coder lane cannot commit: after each step `git add -A src/` makes the index the per-step baseline; to discard the current step, `git checkout-index -f -a` restores the last staged baseline. Every step carries literal edits plus recorded segment hashes, so replay is deterministic. Step 4's route-condition check greps the pinned literals — it needs no git baseline |

## Proposed Changes

Each step includes verification checks tagged with confidence (see Prime Directive 4).
`(auto)` = mechanical, coder self-verifies. Every step must have at least one verification check executable by its owner. Steps MUST use this numbered-list format exactly.

1. **Step 1 (F1): Extract the upstream-prep trio verbatim into `upstream_prep.py`.**
   Create `src/claude_retry_proxy/upstream_prep.py` with:
   - module docstring: `"""Upstream-prep resolution leaf: the target URL, the vendor key, and the config-driven extra headers — everything resolved before the retry loop is entered. Extracted verbatim from forwarder.py (plan 2026-12-04-forwarder-consolidation). Imports leaves only; never its parent."""`
   - imports: `from urllib.parse import urlparse` and `from .keys import vendor_key_entries`;
   - the three functions moved **byte-verbatim** from forwarder.py at pin `ccdeea2`: `parse_upstream` (91–115), `resolve_api_key` (118–132), `_resolve_extra_request_headers` (313–377) — hash gate per segment.
   In `forwarder.py`: delete the three bodies; delete `from urllib.parse import urlparse` (line 23) — verify `grep -n "from urllib.parse import urlparse" src/claude_retry_proxy/forwarder.py` returns nothing after the edit (a bare-token `urlparse` grep is pinned false: the retained `_forward_core` comment at former line 1012 names `urlparse`); delete `from .keys import vendor_key_entries` (line 39) — verify `grep -n "vendor_key_entries" src/claude_retry_proxy/forwarder.py` returns nothing after the edit (no stray mention exists); add to the import block:
   ```python
   from .upstream_prep import (_resolve_extra_request_headers, parse_upstream,
                               resolve_api_key)
   ```
   — the re-export keeps server.py's frozen-surface import (server.py:44–53) and every test import working unchanged.
   Also sync the two module docstrings that name the trio's home (request-path resolution moved with it): `config.py`'s "``parse_upstream`` and ``resolve_api_key`` live in forwarder.py" → "live in ``upstream_prep.py``"; `keys.py`'s "``resolve_api_key`` lives in forwarder.py" → "lives in ``upstream_prep.py``". Nothing else in those docstrings changes (the CLI-consumption sentences stay true: server.py still re-exports `resolve_api_key` through forwarder).
   → coder verify (auto): the three segment hashes match pre/post; `python -c "from claude_retry_proxy.forwarder import parse_upstream, resolve_api_key, _resolve_extra_request_headers"` succeeds; the import-direction gate on `upstream_prep.py` is empty; `grep -c "in forwarder.py" src/claude_retry_proxy/config.py src/claude_retry_proxy/keys.py` returns 0 0; `python -c "import claude_retry_proxy.server"` succeeds; full suite green.
   → tester verify: `tests/test_config_keys.py` green (the `parse_upstream`/`resolve_api_key` suites exercise the moved bodies through the re-export).

2. **Step 2 (F2a): Shape the response block in place as `forwarder._handle_response`.**
   In `forwarder.py`, insert a new module-level function after `_upstream_header_value` (ends at 973), before `_forward_core`:
   ```python
   def _handle_response(handler, resp, mode, tier, provider_name,
                        actual_model, request_id, epoch, total_start,
                        retries, tools_declared, key_name, retry_original_id):
       """The non-retryable response routes of _forward_core: stream,
       buffered+transform, buffered+passthrough. Returns the forward
       9-tuple (ForwardResult from plan step 5). Epoch evictions return
       the swap-abort tuple through the same shape."""
   ```
   Move the block forwarder.py **1123–1318** (from the `# Non-retryable response.` comment through the final return whose head is `resp.status_code`) into this function's body, dedenting from its nested depth to module level — the body's text is otherwise untouched at this step (the consolidation is Step 4, not here). Replace the block's original position inside the `with client.stream(...)` body (indentation 20 spaces) with:
   ```python
                    return _handle_response(
                        handler, resp, mode, tier, provider_name,
                        actual_model, request_id, epoch, total_start,
                        retries, tools_declared, key_name, retry_original_id)
   ```
   The parameter list is closed over the block's free names (survey C7-B): exactly these 13, no more, no fewer. `resp_headers` and `content_type` (built at 1130–1140) are block-local and move inside.
   → coder verify (auto): `grep -c "_handle_response" src/claude_retry_proxy/forwarder.py` returns 2 (one `def` line, one call line — the docstring does not name the function); no other free name from the old block remains referenced at the call site; `python -c "import claude_retry_proxy.server"` succeeds; full suite green (the swap/streaming suites especially — see Behavioral emphasis).

3. **Step 3 (F2b): Move `_handle_response` byte-verbatim into `response_handling.py`.**
   Create `src/claude_retry_proxy/response_handling.py` with:
   - module docstring: `"""Response-handling leaf: the non-retryable response routes moved verbatim from forwarder.py's _forward_core (plan 2026-12-04-forwarder-consolidation, step F2b; consolidation follows in step F3). Imports leaves only; never its parent."""`
   - imports:
     ```python
     import sys
     import time

     from .model_rewrite import _rewrite_json_response
     from .settings import SETTINGS
     from .sinks import log_trace
     from .swap_drain import _drain, _swap_abort_tuple
     from .transforms_chat import _chat_to_anthropic
     from .transforms_common import _transform_and_guard
     from .transforms_response import _response_to_anthropic
     ```
   - `_handle_response` moved byte-verbatim from forwarder.py — hash gate on the segment as it stands after Step 2.
   In `forwarder.py`: delete the function; add `from .response_handling import _handle_response` to the import block. Three forwarder imports go dead with the move (their only uses — former lines 1201–1205 and 1253–1255 — sit inside the moved block): narrow line 50 to `from .transforms_chat import _anthropic_to_chat` (drop `_chat_to_anthropic`; its sibling stays — used at 724), line 51 to `from .transforms_common import _sanitize_body_tools` (drop `_transform_and_guard`; its sibling stays — used at 748), and line 52 to `from .transforms_response import _anthropic_to_response` (drop `_response_to_anthropic`; its sibling stays — used at 744). Verify each dropped name is gone: `grep -c "_chat_to_anthropic\|_response_to_anthropic\|_transform_and_guard" src/claude_retry_proxy/forwarder.py` returns 0 (no comment or docstring mentions them — verified 2026-12-04). **`from .model_rewrite import (_rewrite_json_response, _rewrite_sse_event)` STAYS** — server.py's frozen surface (server.py:44–53) imports both names from forwarder; do not "clean it up" (server.py imports the transforms directly from the transforms modules, so nothing needs those three re-exported through forwarder — verified 2026-12-04).
   → coder verify (auto): hash gate matches; `grep -n "def _handle_response" src/claude_retry_proxy/forwarder.py` returns nothing; the dropped-name grep returns 0; `from .model_rewrite import` still present in forwarder.py; the import-direction gate on `response_handling.py` is empty; full suite green.

4. **Step 4 (F3): Merge the constant differences inside `response_handling.py`.**
   All edits in the leaf. The five route CONDITION lines keep their exact text — only the route BODIES collapse. Pinned condition literals (Step 4's check greps each in the leaf; none may change; the fifth moves with its route tail into `_transform_buffered`'s fall-through arm):
   - `if handler is not None and 200 <= resp.status_code < 300:` (the A/B-C route guard)
   - `if "text/event-stream" in content_type:` (route A-SSE)
   - `elif "application/json" in content_type:` (route A-JSON)
   - `if mode in ("chat", "response"):` (route A-other-CT)
   - `if "application/json" in content_type and mode == "anthropic":` (the fall-through's rewrite-only branch)
   - Add `_buffer_capped(resp, request_id)` — the shared capped-read loop (touch, first-byte timing, slice-before-append, one `response_size_cap_exceeded` event + stderr line), returning `(body, first_byte_elapsed)`. The stderr line unifies **with** `rid=` at all three former sites. **Calibration measured 2026-12-04:** `grep -rn "Response size limit exceeded" tests/` returns zero — no test asserts the un-`rid` form, so the unify proceeds (the `omit_rid` fallback stays available only if a future assertion surfaces).
   - Add `_epoch_evict_or_none(epoch, request_id, tier, provider_name, actual_model, total_start, retries)` — the shared buffered-eviction checkpoint returning `_swap_abort_tuple(...)` or `None`; the three former epoch-triplet bodies (former lines 1193–1198, 1247–1252, 1303–1307) become `evicted = _epoch_evict_or_none(epoch, request_id, tier, provider_name, actual_model, total_start, retries)` + `if evicted is not None: return evicted`.
   - Add `_stream_via_handler(handler, resp, resp_status, resp_headers, request_id, retries, epoch, total_start, content_type, tier, mode, tools_declared, provider_name, actual_model, key_name, retry_original_id)` — 16 parameters (the draft's 14 plus `total_start` and `actual_model`, which the owned streamed return needs; the mega-audit revision's first pin missed `actual_model` — issue `stream-helper-missing-actual-model`, fixed 2026-12-04). The two identical `handler._stream_upstream_response(...)` bodies (former 1147–1152 and 1260–1265) collapse into it, and it **owns the streamed return** — pinned at this step as the PLAIN 9-tuple (the leaf gains no import here; Step 5 wraps it into `ForwardResult(...)` in place): `return (resp_status, resp_headers, b"", first_byte_ms, time.time() - total_start, retries, tier, provider_name, actual_model)`. Routes A-SSE and A-other-CT-anthropic each become one pinned line:
     `return _stream_via_handler(handler, resp, resp.status_code, resp_headers, request_id, retries, epoch, total_start, content_type, tier, mode, tools_declared, provider_name, actual_model, key_name, retry_original_id)`
   - Add `_transform_buffered(resp_body, resp_headers, mode, route_2xx, content_type, tier, request_id, provider_name)` — ONE buffered-transform policy replacing the three tails (former 1200–1209, 1253–1256, 1312–1315; the survey's C4 constant-difference claim is its basis). **The dispatch keys on the ROUTE, never on the status alone** — the fall-through route (former 1269) serves both non-2xx bodies AND handler-None 2xx bodies, and a status-keyed merge would transform a handler-None 2xx chat/response body that today passes through byte-for-byte (the 2026-12-04 mega-audit's finding; `forward_request(..., handler=None)` is a documented public default, server.py:66). `route_2xx` is True on the two handler+2xx buffered routes, False on the fall-through. It owns `Content-Length` branch-for-branch identical to today: after the 2xx dispatch on the two handler+2xx buffered routes; inside the json+anthropic branch on the fall-through:
     ```python
     def _transform_buffered(resp_body, resp_headers, mode, route_2xx,
                             content_type, tier, request_id, provider_name):
         if route_2xx:
             if mode == "chat":
                 resp_body = _transform_and_guard(
                     resp_body, tier, _chat_to_anthropic, request_id, mode, provider_name)
             elif mode == "response":
                 resp_body = _transform_and_guard(
                     resp_body, tier, _response_to_anthropic, request_id, mode, provider_name)
             else:
                 resp_body = _rewrite_json_response(resp_body, tier, request_id)
             resp_headers["Content-Length"] = str(len(resp_body))
         elif "application/json" in content_type and mode == "anthropic":
             resp_body = _rewrite_json_response(resp_body, tier, request_id)
             resp_headers["Content-Length"] = str(len(resp_body))
         return resp_body
     ```
   - Pinned call-site literals (each route body reduces to these; a mis-thread between the type-indistinguishable adjacent parameters fails the tester's pins loudly):
     - A-JSON and A-other-CT: `resp_body = _transform_buffered(resp_body, resp_headers, mode, True, content_type, tier, request_id, provider_name)`
     - Fall-through (former 1269 route): `resp_body = _transform_buffered(resp_body, resp_headers, mode, False, content_type, tier, request_id, provider_name)`
     - Each buffered route: `resp_body, first_byte_elapsed = _buffer_capped(resp, request_id)`
     - Each epoch checkpoint: the `_epoch_evict_or_none(...)` pair pinned above
     - A-SSE and A-other-CT-anthropic: the `_stream_via_handler(...)` one-liner pinned above
   → coder verify (auto): code-form occurrence checks, each exactly once in the leaf: `resp.iter_raw()` (one capped-read loop — bare-token `iter_raw` counting is pinned false: the moved loops carry "Slice before appending: iter_raw chunks…" comments that must survive), `_drain.epoch_changed(` (one eviction checkpoint), `handler._stream_upstream_response(` (one stream dispatch), and the quoted event literal `"response_size_cap_exceeded"` (one cap site — comments cannot inflate a quoted count); each of the five pinned condition literals greps in the leaf byte-identical; each pinned call-site literal greps in the leaf; `resp.status_code` does not appear inside `_transform_buffered` (the dispatch never reads the status); calibration result recorded; full suite green.
   → tester verify: the new handler=None passthrough pin green (see Guidance for Tester); `tests/test_retry_streaming.py` family + `tests/test_admin_swap.py` green (the swap-eviction and truncation paths exercise all three buffered routes and the epoch checkpoint).

5. **Step 5 (F4a): Introduce `ForwardResult` — the tuple-compatible contract type.**
   Create `src/claude_retry_proxy/forward_result.py` (stdlib-only):
   ```python
   """The forward-path result contract (extracted 2026-12-04, plan
   2026-12-04-forwarder-consolidation step F4a). A NamedTuple IS a tuple:
   every positional unpack, index access, and plain-tuple equality in
   consumers keeps working unchanged."""

   from typing import NamedTuple


   class ForwardResult(NamedTuple):
       status: int
       headers: dict
       body: bytes
       first_byte_ms: float | None
       total_sec: float
       retries: int
       tier: str
       provider: str | None
       actual_model: str | None
   ```
   Then, mechanically (minimal diff — positional wrap, no keyword conversion):
   - `swap_drain.py`: add `from .forward_result import ForwardResult`; `_swap_abort_tuple` returns `ForwardResult(503, {}, _error_body(...), None, time.time() - total_start, retries, tier, provider_name, actual_model)`; update its docstring's "nine elements" sentence to name the type instead of mirroring it.
   - `forwarder.py`: add the import; wrap **`_forward_core`'s three residue returns** — the 429/503 give-up (former 1120–1121), the connection give-up (former 1353–1360), and the loop-exhaustion return (former 1362–1366) — with `ForwardResult(...)`. The nine early-reject sites in `_forward_request_impl` are NOT wrapped here — Step 6 replaces them with `_reject(...)` directly (the intermediate bare-tuple state is expected at this step's boundary). The epoch-eviction returns are calls to `_swap_abort_tuple`, which this step itself converts, so their sites need no edit. **`_read_capped` is NOT wrapped** (intake correction): its returns are body bytes (`b""`, an `_error_body(...)` envelope, joined chunks) — the give-up caller at `_forward_core` builds the 9-tuple itself around them; wrapping would turn `err_body` into a NamedTuple.
   - `response_handling.py`: add the import; wrap every return tuple — `_handle_response`'s buffered route returns (A-JSON, A-other-CT, fall-through) and the streamed return inside `_stream_via_handler` (which owns it after Step 4's fold — Step 4 pinned it as the plain 9-tuple; wrap it into `ForwardResult(...)` in place).
   - `compat.py` `_compat_merge_retries` (900–904) becomes:
     ```python
     def _compat_merge_retries(original_result, retry_result):
         """Sum the original forwarding loop's retries with the retry's own."""
         return retry_result._replace(
             retries=(retry_result.retries or 0) + (original_result.retries or 0))
     ```
     (no import needed — method call on the passed object). **Calibration first:** `grep -rn "_compat_merge_retries" tests/` — re-measured 2026-12-04 at HEAD cc291cc: zero test constructions exist. If the grep finds a plain 9-tuple test construction, STOP and surface to the planner — the TESTER converts test literals (the coder never edits tests; tests may import the leaf).
   **Pre-step gate (calibrated — the raw pattern false-fires):** `grep -rn "isinstance(.*result.*, tuple)\|type(.*result.*) is tuple" tests/ src/` re-measured 2026-12-04 at HEAD cc291cc: returns exactly TWO benign hits, unrelated to the forward result: `tests/test_docs.py:111` (the doc-checker's own 4-tuple) and `src/claude_retry_proxy/chat_sse.py:722` (an SSE-frame tuple). Those two are the expected baseline; **any hit beyond them is a STOP** (surface to the planner).
   → coder verify (auto): the pinned wrap inventory holds — `return ForwardResult(` occurs exactly 3 in `forwarder.py` at this step's end (the three residue returns; Step 6 brings it to 4), exactly 4 in `response_handling.py` (A-JSON, A-other-CT, fall-through, and the streamed return inside `_stream_via_handler`), and `ForwardResult(503` appears once in `swap_drain.py`; the pre-step grep gate is empty; full suite green — positional unpack at server.py:609 and every `result[5]`/literal-equality test pass unchanged.
   → tester verify: full suite green; specifically the compat merge tests (`tests/test_compat_retry.py`, `tests/test_compat.py`) and the swap-abort tests.

7. **Step 7: Sync the two module docstrings the moves staled.** (Added at the post-Step-6 revision, 2026-12-04 — the coder's round-3 report flagged both; prose-flagged gaps are plan-owned.)
   - `response_handling.py` line 1 — replace the module docstring with exactly:
     `"""Response-handling leaf: the non-retryable response routes of _forward_core (plan 2026-12-04-forwarder-consolidation, steps F2b-F3: moved verbatim from forwarder.py, then the constant differences merged into the four route helpers). Imports leaves only; never its parent."""`
   - `forwarder.py` module docstring, the re-export sentence (currently "Re-exported here: the drain singleton and its two retry-loop collaborators (swap_drain.py), the error-envelope builder (error_body.py), the nudge store (chat_nudge.py), the model projection (model_rewrite.py), the tier pair (tier_resolution.py).") — replace with:
     `Re-exported here: the upstream-prep trio (upstream_prep.py), _handle_response (response_handling.py), the drain singleton and its two retry-loop collaborators (swap_drain.py), the error-envelope builder (error_body.py), the nudge store (chat_nudge.py), the model projection (model_rewrite.py), the tier pair (tier_resolution.py), and the forward-path result contract ForwardResult (forward_result.py).`
   → coder verify (auto): `grep -c "consolidation follows in step F3" src/claude_retry_proxy/response_handling.py` returns 0; `grep -c "upstream_prep.py" src/claude_retry_proxy/forwarder.py` returns ≥1 (the docstring names it); `python -c "import claude_retry_proxy.server"` succeeds; full suite green (docstrings only — no code change).
   → tester verify: full suite green.

6. **Step 6 (F4b): The shape riders — `_reject`, `_cap_text`, suppressed-event helper.**
   All in `forwarder.py` (these helpers serve forwarder-only call sites and stay there):
   - `_reject`:
     ```python
     def _reject(status, err_type, code, message, request_id,
                 tier="unknown", provider=None, actual_model=None):
         """One rejection shape, single-sourced: the early-return tuple."""
         return ForwardResult(status, {}, _error_body(err_type, code, message,
                                 request_id), 0, 0, 0, tier, provider,
                              actual_model)
     ```
     Replace the **nine** early-return sites in `_forward_request_impl` (intake correction: the draft's enumeration missed the count_tokens site and mis-typified the 413). Sites in `<status> / <err_type> / <code>` order — matching `_reject`'s parameter order; message strings move verbatim:
     - 484–487: 400 / `invalid_request_error` / `method_not_allowed` (tier defaults)
     - 489–492: 400 / `invalid_request_error` / `path_not_allowed` (tier defaults)
     - 494–497: 413 / `request_too_large` / `payload_too_large` (tier defaults)
     - 500–510: 400 / `invalid_request_error` / `invalid_json`|`invalid_body_type` (tier defaults; the code is the `body_error` variable and the message is computed above the return and passed in)
     - 513–521: 400 / `invalid_request_error` / `unrecognized_model` (tier defaults; `valid_tiers` computed above)
     - 531–538: 500 / `api_error` / `invalid_provider_key` (tier/provider/model passed)
     - 542–547: 500 / `api_error` / `invalid_provider_mode` (tier/provider/model passed)
     - 562–566: 500 / `api_error` / `invalid_provider_url` (tier/provider/model passed)
     - 574–578: 400 / `invalid_request_error` / `count_tokens_unsupported` (tier/provider/model passed)
   - `_cap_text`:
     ```python
     def _cap_text(value, cap, marker):
         """Head-keep truncation with a visible marker, single-sourced."""
         if len(value) <= cap:
             return value
         return value[:cap - len(marker)] + marker
     ```
     The tails of `_client_user_agent` (former 430–433) and `_trace_model` (former 447–450) become single `return _cap_text(...)` calls; the cap/marker constants stay. (Both call sites are bounded — cap 512, markers 28–30 chars — so per the bounded-ranges doctrine the helper carries no `cap < len(marker)` guard; a future tighter-cap caller must add its own.)
   - `_log_suppressed_confirmation(request_id, tier, provider_name, mode, actual_model, feature_name)` — the twin `compatibility_failed_confirmation_suppressed` event dicts (former 913–922 and 945–954) collapse into it. The dicts carry no `key` field, so `key` is not a parameter; the `_compat_note_suppressed_request(key)` / `_compat_record_failed_confirmation(key)` calls stay at the call sites.
   → coder verify (auto): after the rewrite, `grep -c '_error_body("invalid_request_error"' src/claude_retry_proxy/forwarder.py` returns 0 (the literal moves into `_reject` call-site arguments — `_reject` itself passes `err_type` as a variable); `_cap_text` defined once, used exactly twice; the quoted event literal occurs exactly once (`grep -c '"compatibility_failed_confirmation_suppressed"' src/claude_retry_proxy/forwarder.py` returns 1 — the helper's dict; quoted-form counting cannot be inflated by comments or docstrings naming the event; the call sites invoke by helper name and carry no event string — intake correction: the draft's "returns 3" claim was wrong); full suite green.
   → coder verify (scripted): `python ./tmp/verification/2026-12-04-forwarder-consolidation-gate.py` exits 0 — the final-state structural gate (leaves exist with pinned imports, re-exports present, occurrence counts, ForwardResult shape, compat body form).
   → tester verify: full suite green — the early-rejection tests (unknown model 400s, 413, count_tokens 400s in `tests/test_tier_routing.py`) and the suppression tests (`tests/test_compat.py` family) are the behavioral pins.

**Projected landing:** 1,368 − ~105 (F1) − ~190 (F2, net of the `_handle_response` call site) − ~60 (F3) − ~35 (F4) ≈ **978**, range **970–985**. Projections, not promises — only the segment hashes are exact.

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:**
  - `./CLAUDE.md` — Structure section: rewrite the `forwarder.py` row (the response block and upstream-prep trio moved out; the re-export surface gains `_handle_response`), add rows for `upstream_prep.py`, `response_handling.py`, `forward_result.py` (one line each, in the established style: role, extraction date/plan, import direction), update the `swap_drain.py` row's `_swap_abort_tuple` mention to name `ForwardResult` AND add `forward_result` to its imports list ("imports leaves only (threading/time/error_body/settings/sinks)" → "…/error_body/forward_result/settings/sinks"), update the `model_rewrite.py` row's re-export sentence (`response_handling.py` now imports `_rewrite_json_response` directly, so "production callers reach it through forwarder's re-export" is no longer the only path), and append a Future Work — TODO paragraph naming this plan's extractions (the ledger records every extraction by plan id; no per-step line counts — they rot).
  - `doc/architecture.html` — sync every statement naming the moved names' locations or the 9-tuple ("nine-element tuple" wording → `ForwardResult`); **rewrite the #size-caps sentence** ("the response cap is enforced at seven read loops: … and three in `_forward_core` for buffered reads") to describe one shared buffered capped-read helper in `response_handling.py` with no exact loop count (the documentation-counts rule); **refresh the "Last updated" stamps** (header and footer, currently 2026-11-17). The request-path and retry sections' semantics are unchanged.
  - `doc/test-catalog.html` — the per-test index of `tests/test_retry_streaming_disconnects.py` gains one entry for the tester's permanent pin (flagged by the tester round, 2026-12-04), in the catalog's established style: `test_handler_none_2xx_chat_passthrough` (added 2026-12-04): `forward_request(..., handler=None)` with a 2xx chat-mode JSON response returns the body byte-for-byte untransformed with the upstream Content-Length — pins the route-keyed (not status-keyed) buffered-transform dispatch.
- **`.claude/mega-audit-files.json`:** no declared list exists in this repo; nothing to update.
- **When:** after coder and tester finish (Phase 6 reconciliation), before Final Results.
- **What to sync:** every statement naming the moved functions' location or the positional 9-tuple, the #size-caps loop-count sentence, the two "Last updated" stamps, the test-catalog pin entry, and the `swap_drain`/`model_rewrite`/Future-Work updates above; nothing else — the wire behavior, trace schema, env vars, and admin surface are untouched by this plan.

## History

One row per event (spec revision / mega-audit / review / implementation round). Conclusion = one-sentence outcome or what changed. Dismissed = compact dismissed-findings list for the reviewer — verbatim issue slugs linked as `[<slug>](<report-path>)`, no prose-only entries. Link to report files; never restate findings inline.

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-04 | Initial plan | Drafted by the researcher session per 2026-12-04 decisions D1 (riders adopted) and D2 (shape path over trace relocation), from the verified 2026-12-03 size survey (C3–C7, C9, C10 all green at pin `ccdeea2`) | — |
| 2026-12-04 | Intake revision (planner) | AST-proven the F2a 13-parameter free-variable closure exact (block 1130–1318; extras were builtins only); verified src/ unchanged since pin, server.py 609 9-name unpack, `_swap_abort_tuple`/`_compat_merge_retries` bodies, zero test tuple constructions, no cap-text assertions. Fixed five defects: Step 5 no longer wraps `_read_capped` (returns body bytes, not the tuple — the draft would have corrupted the give-up path); the pre-step tuple gate re-pinned as a calibrated two-hit allowlist (the raw pattern false-fired on `test_docs.py:111` and `chat_sse.py:722`); `compat.py` added to coder Files-to-modify and metadata (Step 5 edits it); "six"→nine early-return sites; Step 2 grep-count check corrected to 2. Authored the final-state structural gate (RED-calibrated) and pinned it as Step 6's scripted check | — |
| 2026-12-04 | Mega-audit (pre-implementation, iteration 1) | 48 findings (5 High, 19 Medium, 24 Low) from 9/9 successful lenses; all 5 High and all 19 Medium fixed in this revision. Core corrections: `_transform_buffered` re-pinned from status-keyed to route-keyed (`route_2xx` discriminator — the fall-through route serves non-2xx AND handler-None 2xx bodies; a status-keyed merge would have silently transformed a handler-None 2xx chat/response body, so the helper now also owns Content-Length branch-for-branch); `_stream_via_handler` owns the streamed return (+`total_start`, 15 params); the structural gate's `response_handling` import whitelist gained `forward_result` (exact-equality → required set — the old gate was unsatisfiable at the end state) and its token counts re-pinned to code forms (`resp.iter_raw()` / `_drain.epoch_changed(` / `handler._stream_upstream_response(` / quoted event literals — comments inflated the bare tokens); the verbatim-move hash one-liner corrected from character- to line-slicing; the test-literal conversion contingency moved from coder to tester (agent boundary); per-step index baselines + `git checkout-index` rollback pinned (the coder lane cannot commit); compat.py NOT-modified contradiction reworded; urlparse grep re-pinned to the import statement (a retained `_forward_core` comment names the token); doc-sync expanded (size-caps loop-count sentence, CLAUDE.md `swap_drain`/`model_rewrite` rows + Future Work ledger, Last-updated stamps, config/keys docstring refs → Step 1); engineering-doctrine read recorded. Report: [mega-audit](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json); hunches (35) and areas_not_fully_verified (37) are Phase 6 reviewer obligations verbatim | [history-nine-vs-eight](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [suppressed-helper-dead-key](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [forwarder-dead-transform-imports](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [compat-merge-input-narrowing](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [resolve-api-key-empty-entries](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [compat-line-25-reality](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [gate-red-calibration-claim](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [model-rewrite-row-reexport](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [config-keys-reexport-claim](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [projected-landing-arithmetic](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [config-keys-docstring-refs](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [size-caps-loop-count](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [streamed-return-wrap-scope](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [route-condition-git-diff](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [urlparse-grep-check](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [compat-not-modified-line](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [nine-site-notation-order](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [cap-text-no-guard](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [cap-event-docstring-stale](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [harness-third-module-comment](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) [architecture-last-updated](./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json) — 24 Low findings, 21 unique slugs (3 duplicates); 17 folded into the fixes above or the fresh RED re-calibration, 4 dismissed-no-fix: compat-merge-input-narrowing (F4a's type contract is exact by construction — every `_compat_merge_retries` input is a ForwardResult after Step 5), resolve-api-key-empty-entries (pre-existing; `validate_config` is the strict gate and the verbatim move preserves behavior), cap-text-no-guard (bounded-ranges doctrine — precondition now stated in Step 6), harness-third-module-comment (the statement remains true post-plan) |
| 2026-12-04 | Implementation round (coder) — failed round; retry used (1) | Launcher default cap (3600 s; no `--timeout` passed) killed the round mid-Step-3 suite wait. Tree assessed against the prestate: Steps 1–3 landed (Step 1 staged; Step 3's `response_handling.py` present but untracked), Steps 4–6 not started; the structural gate at 16:33 confirms every Step-1–3 check PASS and every Step-4–6 check FAIL as expected. Brief written to `## Immediate Actions`; relaunching with `--timeout 7200` | — |
| 2026-12-04 | Spec revision (/update-plan, post-coder) | Fixed the coder-filed Plan Error [stream-helper-missing-actual-model](./tmp/reports/2026-12-04-forwarder-consolidation-stream-helper-missing-actual-model.json): Step 4's `_stream_via_handler` gained `actual_model` (16 parameters, after `provider_name`) in the pinned signature AND both pinned call literals; its owned return is now pinned as the plain 9-tuple at Step 4, with Step 5 wrapping it in place (settles the Step-4/Step-5 ordering wrinkle the coder flagged). Structural gate rev 3: asserts all five pinned helper signatures exactly (13/2/7/16/8 params, order-pinned) — the defect class is now caught mechanically; RED re-verified. Coder round 2 otherwise: Steps 1–3 re-verified green (gate 12 PASS/16 FAIL as expected; suite 565 passed; Step-3 hash byte-verbatim `37671d3a…`, 196 lines, independently reconstructed), halted at Step 4 on the filed issue; only staging + one verification script written | — |
| 2026-12-04 | Implementation round (tester) — SUCCESS | [Tester report](./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04.json): full suite 566 passed / 0 failed; all behavioral-emphasis suites green; the permanent handler-None passthrough pin created in `tests/test_retry_streaming_disconnects.py`, calibrated PASS against the pre-Step-4 tree and proven to have teeth (a `_chat_to_anthropic` mapping yields 241 bytes vs the raw 272 — both the byte-equality and Content-Length assertions fail); structural gate re-run confirms the round boundary (13 PASS / 20 FAIL, RED as expected). Tester flagged a doc gap — `doc/test-catalog.html`'s per-test index lacks the new pin — adopted in this revision: `doc/test-catalog.html` added to Guidance for Planner and `doc_files` metadata with the one-line catalog entry. `stream-helper-missing-actual-model` stays Fix Planned (fix is in revised plan text and gate rev 3; verifiable only after Steps 4–6 land). No issue reports filed | — |
| 2026-12-04 | Spec revision (/update-plan, post-tester) | Non-substantive to the steps: `doc/test-catalog.html` added to the planner's doc-sync scope (Files-to-modify, What-to-sync, `doc_files` metadata) with the tester's suggested one-line catalog entry; Immediate Actions regenerated (coder-only — resume at Step 4); re-entering Phase 4.6 for the Step-4–6 coder round (iteration 2) | — |
| 2026-12-04 | Implementation round (coder) — SUCCESS, plan complete through Step 6 | [Coder report](./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04-2.json): Steps 4–6 landed; suite 566/566 exit 0 at every step boundary; scripted gate exit 0 (34 PASS / 0 FAIL); no issues filed. Line-count outcome measured: forwarder.py 1,064 total / **775 code lines** (pre-plan: 1,368 / 1,019) — under the 1,000 code threshold; raw length stays above it (the projection's 978 was raw-length arithmetic; noted, not a defect — neither the plan nor the gate asserts a count). `stream-helper-missing-actual-model`'s fix implemented and mechanically verified (16-param signature in signature + both call literals); resolution awaits tester verification. Two stale source docstrings prose-flagged (response_handling's "consolidation follows" note; forwarder's re-export list without the new leaves) → adopted as Issue row `stale-module-docstrings` with pinned replacement text as **Step 7**. One immaterial timing delta reported and accepted: `total_elapsed` reads at the call site after `_buffer_capped` returns (same clock, sub-millisecond, no assertion touches it) | — |
| 2026-12-04 | Spec revision (/update-plan, post-coder) | Added **Step 7** (pinned two-docstring sync), Issue row `stale-module-docstrings` (Fix Planned), metadata steps updated, counters +1 step; Immediate Actions regenerated (coder: Step 7 → stage → gate; tester round follows) | — |
| 2026-12-04 | Implementation round (coder, Step 7 micro-round) — SUCCESS | [Coder report](./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04-3.json): both pinned docstring replacements applied verbatim; Step-7 auto checks pass; structural gate 34/34; full suite 566/566 exit 0 (backgrounded past the 600 s tool cap; the 11 WARNING lines are test-injected sink diagnostics, 0 FAIL assertions); src/ staged. `stream-helper-missing-actual-model` and `stale-module-docstrings` fixes are implemented and mechanically verified; both rows await tester verification for `Resolved` | — |
| 2026-12-04 | Implementation round (tester, final verification) — SUCCESS | [Tester report](./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04-2.json): full suite 566 passed / 0 failed; structural gate 34/34 both before and after the round's test-file edits; the handler-None pin passes against the POST-merge tree; the dedicated non-2xx fall-through spot-check (11/11) mechanically confirms the route-keyed `_transform_buffered` — chat/response 400 bodies byte-for-byte, anthropic 400 JSON model-rewrite only; the queued cap-event docstring sync executed in `tests/test_retry_streaming_disconnects.py`; both Issue Log rows verified fixed and marked Resolved (by tester). Three planner doc-sync items remain for Phase 6 (test-catalog entry, architecture.html size-caps + 9-tuple + stamps, CLAUDE.md rows + ledger). No issues filed, no retirements, no skips | — |
| 2026-12-04 | Review (Phase 6) | Verdict: **Issues found — non-blocking** — no Critical, no Warning, ready to commit; 2 Suggestions dismissed below. Behavior preservation verified against the pre-move diff deletions: route-keyed `_transform_buffered` reproduces all three buffered tails including Content-Length branch placement and never reads `resp.status_code`; `_stream_via_handler` (16 params) reproduces both streamed tails; `_buffer_capped` reproduces first-byte timing, touch-per-chunk, slice-before-append (the only stderr delta is the sanctioned `rid=` unification — no test asserts the un-rid form); epoch checkpoints fire at the same points; ForwardResult tuple compatibility intact (server.py:609 unpack, `[0]`/`[2]`/`[5]` indexing, zero surviving plain `return (` tuples, all six `_compat_merge_retries` callers pass ForwardResult, `._replace` exactly equivalent to the old body); frozen surface intact, no import cycle. All 35 hunches and 37 areas_not_fully_verified dispositioned with measurement (74 dispositions in the report); second accepted delta confirmed (total_sec now includes the join time — immaterial, unasserted). Report: [review](./tmp/reports/2026-12-04-forwarder-consolidation-review-2026-12-04.json). Doc sync executed the same session: CLAUDE.md rows + Future Work ledger, architecture.html size-caps rewrite + stamps, test-catalog.html pin entry | [pin-non2xx-half-coverage](./tmp/reports/2026-12-04-forwarder-consolidation-review-2026-12-04.json) [handle-response-docstring-9-tuple](./tmp/reports/2026-12-04-forwarder-consolidation-review-2026-12-04.json) — 2 Suggestions, deferred improvements (the dominant production entry — non-2xx with handler=self — is pinned only by the temporary spot-check swept post-commit; the `_handle_response` docstring keeps a plan-referential "9-tuple" phrase). Also noted as cosmetic observations, no action: tests/_harness.py's "third settings-importing module" comment is now literally a fourth (response_handling imports SETTINGS; the ordering guarantee holds), and test_admin_swap.py has no phase assertion on the buffered `note_eviction("buffered")` path |

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext` (JSON-first, regex fallback). **Update it on every revision.**

```json
{
  "plan_id": "2026-12-04-forwarder-consolidation",
  "steps": ["Step 1 (F1): Extract the upstream-prep trio verbatim into upstream_prep.py", "Step 2 (F2a): Shape the response block in place as forwarder._handle_response", "Step 3 (F2b): Move _handle_response byte-verbatim into response_handling.py", "Step 4 (F3): Merge the constant differences inside response_handling.py", "Step 5 (F4a): Introduce ForwardResult — the tuple-compatible contract type", "Step 6 (F4b): The shape riders — _reject, _cap_text, suppressed-event helper", "Step 7: Sync the two module docstrings the moves staled"],
  "coder_files": ["src/claude_retry_proxy/forwarder.py", "src/claude_retry_proxy/upstream_prep.py", "src/claude_retry_proxy/response_handling.py", "src/claude_retry_proxy/forward_result.py", "src/claude_retry_proxy/swap_drain.py", "src/claude_retry_proxy/compat.py"],
  "tester_files": ["tests/test_retry_streaming_disconnects.py"],
  "doc_files": ["./CLAUDE.md", "doc/architecture.html", "doc/test-catalog.html"],
  "verification_scripts": ["./tmp/verification/2026-12-04-forwarder-consolidation-gate.py"],
  "retire_inventory": ["./tmp/reports/2026-12-04-forwarder-consolidation-mega-audit-2026-12-04.json", "./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04.json", "./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04-2.json", "./tmp/reports/2026-12-04-forwarder-consolidation-coder-2026-12-04-3.json", "./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04.json", "./tmp/reports/2026-12-04-forwarder-consolidation-tester-2026-12-04-2.json", "./tmp/reports/2026-12-04-forwarder-consolidation-stream-helper-missing-actual-model.json", "./tmp/reports/2026-12-04-forwarder-consolidation-review-2026-12-04.json", "./tmp/reports/2026-12-04-forwarder-consolidation-full-suite-transcript.log", "./tmp/reports/2026-12-04-forwarder-consolidation-full-suite-transcript.log.done", "./tmp/verification/2026-12-04-forwarder-consolidation-gate.py", "./tmp/verification/2026-12-04-forwarder-consolidation-gate-probe.py", "./tmp/verification/2026-12-04-forwarder-consolidation-coder-step1.py", "./tmp/verification/2026-12-04-forwarder-consolidation-coder-step2.py", "./tmp/verification/2026-12-04-forwarder-consolidation-coder-step3.py", "./tmp/verification/2026-12-04-forwarder-consolidation-step3-hashcheck.py", "./tmp/verification/2026-12-04-forwarder-consolidation-fallthrough-spotcheck.py", "./tmp/verification/2026-12-04-forwarder-consolidation-run-full-suite.py", "./tmp/verification/2026-12-04-forwarder-consolidation-poll.py"],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 2 | 2026-12-04 |
| steps_changed_since_audit | 2 | 2026-12-04 |
| files_changed_since_audit | 0 | 2026-12-04 |

## Documentation

Consumed from the project during drafting: `tmp/reports/2026-12-03-size-survey-handover.md` (claims C3–C7, C9, C10 — all verified; J1–J6 with D1/D2 amendments), `tmp/research/2026-12-03-proxy-track-split-reuse-research.md` (R3/R5/R6 findings, §2/§5), `src/claude_retry_proxy/forwarder.py` read in full at pin `ccdeea2` (all spans, the block's free-variable closure, and every return site verified), `src/claude_retry_proxy/swap_drain.py` `_swap_abort_tuple` (298–310), `src/claude_retry_proxy/compat.py` `_compat_merge_retries` (900–904), `src/claude_retry_proxy/server.py` (frozen surface 44–53; positional unpack 609), `~/.claude/guides/refactor-split-guidance.md` doctrine via `/refactor-split` (move-then-shape, verbatim byte-lock, blast-radius ordering), and `~/.claude/guides/engineering-doctrine.md` (gate-design doctrine, read 2026-12-04 at the mega-audit revision: the structural gate counts code forms rather than bare tokens — match the principle, not the gate; asserts import shape as a required set — satisfiability over teeth; is RED-re-calibrated after every gate edit — evidence on disk is a snapshot; and states `_cap_text`'s input bound as a precondition instead of a defensive guard — bounded ranges over defensive guards).

## Final Results

**Status: COMPLETED — 2026-12-04.**

**What was built.** All seven steps landed and staged: F1 extracted the upstream-prep trio (`parse_upstream` / `resolve_api_key` / `_resolve_extra_request_headers`) verbatim into `upstream_prep.py`; F2a/F2b shaped the response block of `_forward_core` into `_handle_response` and moved it byte-verbatim (hash-verified, 196 lines, `37671d3a…`) into `response_handling.py`; F3 merged the constant differences into four route helpers — `_buffer_capped`, `_epoch_evict_or_none`, `_stream_via_handler` (owns the streamed return), and `_transform_buffered` (keyed on the route via `route_2xx`, never on the status alone, owning Content-Length branch-for-branch); F4a introduced the `ForwardResult` NamedTuple contract in `forward_result.py` (tuple-compatible: positional unpack, indexing, and plain-tuple equality all intact) and converted `_swap_abort_tuple` and `_compat_merge_retries` (`. _replace()`); F4b applied the shape riders (`_reject` at all nine early-return sites, `_cap_text`, the suppressed-event helper); Step 7 synced the two module docstrings. `server.py` is untouched — its frozen-surface import and positional unpack keep working unchanged.

**Size outcome.** `forwarder.py`: 1,368 → 1,065 raw lines; 1,019 → **775 code lines** (non-blank, non-comment) — under the 1,000 code threshold. Raw file length stays above the draft's raw-length projection (≈978); the operative refactor-split metric is code lines, and neither the plan nor the gate asserts a count.

**Verification.** Full suite 566 passed / 0 failed at every step boundary and in both final tester rounds; structural gate exit 0 (34 checks) at the end state, re-confirmed twice; the permanent handler-None passthrough pin calibrated pre-merge with proven teeth and green POST-merge; the non-2xx fall-through spot-check 11/11 mechanically excludes the status-keyed dispatch; every behavioral-emphasis suite green; `stream-helper-missing-actual-model` and `stale-module-docstrings` tester-verified Resolved.

**Review.** [Review report](./tmp/reports/2026-12-04-forwarder-consolidation-review-2026-12-04.json): no Critical, no Warning — ready to commit. 2 Suggestions (deferred improvements, recorded in the review's History row): the non-2xx fall-through half is permanently pinned only via the temporary spot-check (swept post-commit), and `_handle_response`'s docstring keeps a plan-referential "9-tuple" phrase. Cosmetic observations, no action: the `_harness.py` "third settings-importing module" comment is now literally a fourth (ordering guarantee holds), and `test_admin_swap.py` has no phase assertion on the buffered `note_eviction("buffered")` path. All 35 mega-audit hunches and 37 areas_not_fully_verified dispositioned with measurement.

**Documentation synced (planner).** `CLAUDE.md` (forwarder row rewrite, three new leaf rows, `model_rewrite` re-export note, `swap_drain` imports + `ForwardResult` mention, Future Work ledger paragraph), `doc/architecture.html` (size-caps sentence rewritten without exact loop counts, attributing the shared buffered capped-read helper to `response_handling.py`; both Last-updated stamps refreshed), `doc/test-catalog.html` (permanent-pin catalog entry + summary line).

**Issues resolved.** `stream-helper-missing-actual-model` (Plan Error found by coder round 2 — the mega-audit revision's own-the-return pin omitted `actual_model`; fixed in-plan, gate rev 3 asserts all five helper signatures, tester-verified) and `stale-module-docstrings` (Step 7, tester-verified).

**Deferred issues.** None in this plan's Issue Log. Three standalone deferral reports remain open on disk, untouched — this plan adopts none: `compat-reasoning-extraction` (explicitly out of scope; trigger conditions live in its report), `psutil-cli-pid-liveness-kill` (waits on the test_cli partition), `remove-stale-related-link-policy-memory` (unadopted; out-of-repo write needs user approval per its report).

**Cross-references to prior plans:** none — this implementation resolves no deferred issue from any prior plan.

**Transient artifacts** are recorded in `retire_inventory` (Plan Metadata) for the post-commit sweep: 9 evidence reports under `./tmp/reports/` and 8 verification scripts under `./tmp/verification/`.
