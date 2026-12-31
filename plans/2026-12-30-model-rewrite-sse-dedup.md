# Plan: Dedup the SSE-rewrite test spine in test_model_rewrite.py into _harness helpers
**Plan ID:** 2026-12-30-model-rewrite-sse-dedup
**Created:** 2026-12-30
**Researcher session:** claude-retry-proxy-39 (reachable as 719896)
**Planner session:** planner-2026-12-30-model-rewrite-sse-dedup (researcher binding verified via ListAgents: claude-retry-proxy-39 [719896])

## Issue Log

Rows ordered newest-first. New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [model-rewrite-sse-boilerplate](./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json) | Resolved | 2026-12-30 | 2026-12-30 | [tester](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-tester-2026-12-30.json) |

## Guidance for Coder

**Files to modify:** none — both target files live under `tests/`, the tester lane. The plan has no documentation tasks.

## Guidance for Tester

**Files to modify:**
- `tests/_harness.py` (one new helper in Step 1; one new helper in Step 2 — two total)
- `tests/test_model_rewrite.py` (5 spine conversions, Step 1; 4 request-block conversions + import prune, Step 2)

**Tests to create:**
- **Permanent:** none — behavior-neutral test-hygiene dedup; the full suite is the behavioral gate (count re-measured at run time; 586 baseline as of 2026-12-30 at `ec26953` — do not copy this figure into any doc).
- **Temporary:** none — the dedup gate (Step 3) is a scripted check under `./tmp/verification/`, retired with the plan's sweep.

**Tests to investigate for retirement:** none — nothing is removed.

## Summary

**Problem.** Five tests in `tests/test_model_rewrite.py` (`test_response_model_rewrite_streaming`, `_streaming_non_message_start`, `_streaming_ping_first`, `_malformed_leading_event`, `_upstream_model`) each repeat an identical mechanical spine around their divergent mock-upstream handler classes: port pick, mock-server startup (4 lines), the default three-tier `tiers`/`vendors` literals (7 lines), and the `_setup_tier_routing_test(..., caller_owns_ports=True)` call — byte-identical across all five (the pinned spans below are the sole length reference), plus a 7-line byte-identical hand-rolled streaming-request block in the four streaming tests. Measured 2026-12-30 at HEAD `ec26953` with a k-gram longest-common-window scan (`tmp/scratch/model_rewrite_window_scan.py`, W=15): **19 distinct duplicated ≥15-line windows in 4 maximal groups, owners exactly these 5 tests** (19–33 shared lines each, ~130 shared lines total); whole preamble-to-guard windows hash distinct (the deferral's 2026-12-30 md5 survey), so only the byte-identical sub-windows are extractable.

**The fix.** Extract ONLY the byte-identical mechanics into `_harness.py` as byte-verbatim moves (move-then-shape: moved first, return tuple shaped), then replace each site's span with one helper call. The divergent nested `do_POST` bodies, per-test fixtures, event payloads, assertions, the `if proc is None:` guard, and the `try/finally` teardown all stay at the test sites — the parent deferral's own rule, unchanged.

1. **Step 1 — spine helper, 5 sites.** New `_harness` helper `_setup_sse_rewrite_case(handler_class)` owning, verbatim and in order: `find_free_port()`, the `ThreadingHTTPServer` construction, the daemon `mock_thread` start, `time.sleep(0.2)`, the default three-tier `tiers` dict, the `vendors` literal, and the `_setup_tier_routing_test(tiers, vendors, caller_owns_ports=True)` call; returns `(mock_server, proxy_port, proc, cleanup)` — `temp_dir`/`mock_servers`/`upstream_port` are unused by every call site and are dropped from the return. Each of the 5 tests replaces its span (port line + startup + tiers/vendors/setup call, currently L79+L102-105+L107-115, L163+L182-185+L187-195, L257+L280-283+L285-293, L356+L377-380+L382-390, L772+L788-791+L793-801 at `ec26953`; re-locate by grep if shifted) with `mock_server, proxy_port, proc, cleanup = _setup_sse_rewrite_case(<HandlerClass>)`. Guard, `try/finally`, and handler classes untouched. The move is byte-verbatim except two declared shapings: the `ThreadingHTTPServer` construction line is parameterized (`handler_class` — each site passes its own class name; the containment gate normalizes that one token, the only normalized line), and the return tuple is reshaped. Step 1 also adds `_setup_sse_rewrite_case` to the test file's `from _harness import (...)` block — the file imports helpers by explicit name, so an un-added name is a NameError at the first converted call.
2. **Step 2 — stream-request helper, 4 sites + import adjustments.** New `_harness` helper `_send_sse_rewrite_stream_request(proxy_port)` owning the 7-line hand-rolled block verbatim (the `json.dumps` body — identical in all four sites — the local `import http.client as _hc`, the `HTTPConnection(..., timeout=10)`, request/getresponse/read/decode/close) and returning `resp_data`; its docstring states that the block's unguarded socket operations (no try/except; `conn.close()` skipped on error) are a deliberate verbatim-move preservation of today's behavior — the same reason `_send_proxy_request_stream` is rejected below. The four streaming tests (currently L123-129, L202-208, L300-306, L397-403) replace the block with `resp_data = _send_sse_rewrite_stream_request(proxy_port)`. Import adjustments, verified token-aware after the conversions: **prune `_setup_tier_routing_test`** (its five call sites are exactly the Step 1 conversions — zero residual uses); **add `_send_sse_rewrite_stream_request`** to the `from _harness import (...)` block; **keep `threading` and `time`** — the out-of-scope collision test is their sole residual user (`mock_thread = threading.Thread` L668, `time.sleep(0.2)` L670), so a file-wide prune would NameError it (audit High, five corroborating lenses). `find_free_port` stays (three residual callers outside the conversion set: the nonobject test L480, the scan-budget test L566, and the collision test L627); `json`/`http` stay (bodies and handler base classes remain).
3. **Step 3 — gates.** No-bloat survey gate + byte-verbatim containment + behavioral runs, per the gate contract below.

**Deliberately out of scope.** Unifying the divergent `do_POST` bodies or handler variants; `test_response_model_rewrite_nonobject_message_start` and `_scan_budget_exhausted` (already `_start_mode_proxy`-based, no spine); `test_two_tiers_same_model_same_provider` (different proxy-start path; its `conn` blocks are 5-line near-matches, below the window threshold and outside the evidence base; after the conversions it is also the sole residual user of `threading`/`time`, which is why those imports stay); other test files; any behavior change; catalog/doc edits.

**Rejected alternatives.** Reusing the existing `_send_proxy_request_stream` for the streaming block (different contract: timeout 30 vs 10, chunked-bytes return vs full-read str — a behavior-shaping change, not a verbatim move); a `body_fn`-closure runner owning the `try/finally` (moves control flow into the helper — over-invasive for the AST-equivalence gate and the guard's `fail()`/`return` shape); unifying the collision test's 5-line `conn` blocks (below threshold, different bodies, not in the evidence base); extracting the tiers dict alone (leaves the startup and setup call duplicated — half the win for most of the churn); rebuilding the spine on `_harness`'s `_MockHTTPServer`/`_bind_mock_server` (would fix the two pre-existing bind hazards all five tests carry today — the find_free_port-then-bind TOCTOU, and on Windows the `http.server` default `allow_reuse_address=1` that can let the caller_owns_ports redundant bind succeed over the test's own live listener — but changes bind behavior; this plan is a behavior-neutral verbatim move, hardening is a follow-up, per both audits' security notes). Reusing `_harness`'s `_setup_default_three_tier_test` for the tiers/vendors literal (it already holds an identical copy, added by the sibling plan): reuse is not a verbatim move — it would need a `caller_owns_ports` parameter and a wider return — so this plan leaves the residual two-copy state inside `_harness.py` as a named follow-up; the survey gate stays scoped to the test file.

**Doctrine note.** Gates designed after `~/.claude/guides/engineering-doctrine.md`: non-vacuity (the survey gate pins a matched-file check and a window count — the dedup gate fails if the survey reports zero scanned functions or the file is missing), teeth (any reintroduced ≥15-line shared window in the target file fails the gate; the verbatim-containment check fails if a helper body drifts from the moved lines), evidence snapshot (per-check printed lines, exit-code wired), and byte-verbatim move mechanics per the global refactor-split guidance (helper bodies are the moved lines, order preserved; the only shaping is the return tuple and parameter naming). The survey numbers' provenance is the plan-time scan at `tmp/scratch/model_rewrite_window_scan.py` (session scratch — the gate never depends on it); the Step 3 gate embeds the scan logic as a single artifact, so nothing extra is copied into `tmp/verification/` and nothing beyond the gate itself needs sweep enumeration. The gate names no proxy launch token and spawns nothing, so the spawn-isolation corpus classifies it SKIP.

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|
| Plan Metadata tester_files sync | tester_files read from the Tests-to-create / Verification-scripts / Retirement markers | This plan's tester file list lives under Guidance for Tester **Files to modify:** — the marker `parsePlanContext` actually consumes (measured: plans 2026-12-30-tier-preamble-dedup and 2026-12-30-tests-bare-except-hygiene drove tester rounds from exactly this shape); the JSON mirrors it unchanged |

## Proposed Changes

1. **Step 1: `_setup_sse_rewrite_case` helper + 5 spine conversions** (tester)
   - Add to `tests/_harness.py` (near `_setup_tier_routing_test`): `_setup_sse_rewrite_case(handler_class)` — the byte-verbatim spine (find_free_port → ThreadingHTTPServer → daemon thread start → sleep 0.2 → default tiers dict → vendors literal → `_setup_tier_routing_test(..., caller_owns_ports=True)`), returning `(mock_server, proxy_port, proc, cleanup)`; docstring states the provenance, the two declared shapings (the `handler_class` parameter on the construction line; the reshaped return tuple), the dropped return fields, and the failure shape: on setup failure `_setup_tier_routing_test` returns `(None,)*5`, so the helper returns `(mock_server, None, None, None)` — `cleanup` is None and every caller MUST keep the `if proc is None: mock_server.shutdown(); fail(...); return` guard (all five sites keep it verbatim).
   - Convert the 5 sites (spans listed in Summary §1) to the single-call form; guard/try/finally/handler classes untouched; `temp_dir`/`mock_servers`/`upstream_port` names disappear from the sites (verify none is referenced later in any of the 5 function bodies before dropping — grep each).
   - Add `_setup_sse_rewrite_case` to the test file's `from _harness import (...)` block (alphabetical position).
   → tester verify (scripted): per-file diff shows exactly the 5 spine spans replaced by the pinned call lines plus the pinned Step-1 import-block addition, and nothing else (boundary blank-line asymmetry is expected: L106 survives outside the pinned span, L113 inside it is consumed); `python -c "import ast; ast.parse(open('tests/_harness.py', encoding='utf-8').read())"` clean; helper body containment check passes (gate script, Step 3).

2. **Step 2: `_send_sse_rewrite_stream_request` helper + 4 request-block conversions + import adjustments** (tester)
   - Add to `tests/_harness.py`: `_send_sse_rewrite_stream_request(proxy_port)` — the byte-verbatim 7-line block returning `resp_data`.
   - Convert the 4 streaming sites (spans in Summary §2) to `resp_data = _send_sse_rewrite_stream_request(proxy_port)`.
   - Import adjustments in the test file, token-verified after the conversions: prune `_setup_tier_routing_test` (zero residual uses — its five call sites are exactly the Step 1 conversions); add `_send_sse_rewrite_stream_request` to the `from _harness import (...)` block; keep `threading` and `time` (the out-of-scope collision test is their sole residual user — L668/L670; a file-wide prune would NameError it). Every other import stays.
   → tester verify (scripted): diff shape as pinned — the 4 request-block replacements plus the pinned import adjustments (add `_send_sse_rewrite_stream_request`, prune `_setup_tier_routing_test`) and nothing else; `python -m py_compile tests/test_model_rewrite.py` clean; the token-aware check prints zero `time.`/`threading.` references outside the collision test (a naive substring grep would false-hit `timeout=10` and `subprocess.TimeoutExpired` — the Step 3 exact-count checks are authoritative).

3. **Step 3: dedup gate, standalone run, full suite** (tester)
   Write `./tmp/verification/2026-12-30-model-rewrite-sse-dedup-gate.py` implementing exactly this contract and run it from the repo root; then `python tests/test_model_rewrite.py` standalone and `python tests/test_claude_proxy.py` (full suite).
   Gate contract:
   - Resolve the repo root from the script's own location (`parents[2]`), never from cwd. Every file read — the test file, the `_harness` helper bodies, any embedded source — opens with `encoding="utf-8"` explicitly (this host's ANSI codepage is not UTF-8; a default-locale read crashes on the corpus's em dashes), and any read or parse failure is a per-check FAIL line, never an uncaught traceback.
   - **Survey gate — embedded scanner:** the gate embeds the k-gram scan logic itself (a single artifact — no copied scanner file, nothing extra under `tmp/verification/` to enumerate or retire). Algorithm: parse `tests/test_model_rewrite.py` with `ast`, resolved from the repo root via the script's own location (never cwd, never an argv default); collect the top-level `FunctionDef`s; over each function's body lines take all stripped-line windows of width W=15 (blank-only and all-comment windows skipped); a window is duplicated when ≥ 2 distinct functions own it; merge consecutive duplicated window starts per function into maximal blocks. Non-vacuity: assert the scanned top-level-function count equals exactly **9** (the file's count at authoring — a different count is a FAIL; this is the scanned-function count, NOT the window-participant count, which is legitimately 0 post-conversion). Central assertion: the duplicated ≥15-line window count is **0** — print the scanned count, the duplicated count, and the per-function shared-line table; any reintroduced shared window is a FAIL with its spans. **Detector self-test (presence evidence):** before the real scan, the gate parses an embedded synthetic two-function fixture carrying a known ≥15-line shared window and asserts the scan reports ≥ 1 duplicated window on it — a scanner bug that yields zero windows unconditionally fails the gate instead of passing vacuously. (Measured: 19 duplicated windows at `ec26953`; a simulated conversion of all 9 spans scores 0 — the gate must reproduce the 0.)
   - **Verbatim containment:** for each of the 2 helper bodies in `tests/_harness.py`, compare the helper's code body against an embedded pinned list of the moved lines — **the line literals are embedded in the gate script itself, captured from `tests/test_model_rewrite.py` at `ec26953` before the conversions; they are never read from the working tree at gate time** (Steps 1-2 delete exactly those spans, so the file no longer contains them). Non-vacuity: the embedded expectation lists are asserted non-empty before comparing (spine: 13 moved lines; stream block: 7) — an empty list is a FAIL naming the load source. Semantics: whitespace-stripped comparison; comments AND the helper docstring excluded from the match pool (a docstring quoting moved code must never satisfy an expectation); the moved lines required as a contiguous run equal to the pinned move set plus exactly the declared additions (the `def` line, the parameterized construction line, the `return` statement) — not a free-standing subsequence; any drift, insertion, or reorder is a FAIL naming the line. The single parameterized line — the `ThreadingHTTPServer` construction — is compared after normalizing the handler-class token to `handler_class` as a whole-token substitution at the argument position (the five sites carry five spellings: `SSEHandler` ×2, `PingFirstHandler`, `MalformedLeadingHandler`, `Handler` — a naive substring replace of `Handler` would mangle the other four); it is the only normalized line in either helper.
   - **Site shape:** assert `tests/test_model_rewrite.py` contains exactly 5 occurrences of `_setup_sse_rewrite_case(` and exactly 4 of `_send_sse_rewrite_stream_request(` (excluding the `_harness` definitions; counted in code tokens only — a comment or docstring mention of a helper name does not count), both new names present in the `from _harness import (...)` block, `_setup_tier_routing_test` absent from both the import block and the file body, and — the known, deliberate residuals — exactly 1 occurrence each of `mock_thread = threading.Thread` and `time.sleep(0.2)` (the out-of-scope collision test's startup, L668/L670 at `ec26953`) with the `threading` and `time` imports retained. A file-wide zero-occurrence assertion here was the audit's High: unsatisfiable while the collision test stays out of scope.
   - Exit non-zero on any failed check; print per-check PASS/FAIL lines and a final summary.
   → tester verify (scripted): gate PASS (0 shared ≥15-line windows, containment green, site counts exact); standalone module run green (9 tests); full suite green with the count re-measured at run time (586 baseline as of 2026-12-30 at `ec26953` — do not copy into any doc).

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:** none — test names and module structure are unchanged. Catalog nuances, acknowledged rather than edited: `doc/test-catalog.html` (~L127) attributes the `caller_owns_ports=True` pre-binding to "the model-rewrite tests that pre-bind their own listener on the vendor port" — after this plan those tests pre-bind via `_setup_sse_rewrite_case`, so the sentence describes an indirect call, but its substantive mechanism claim (a pre-bound listener) stays true. Likewise ~L124-126's "raw test-local ThreadingHTTPServer mocks": for these five sites the listener construction moves into `_harness`, so only the word "test-local" drifts ("never pass through a builder" and "hold their ports for a single test" stay true; the class stays populated by the ~15 other raw mock sites in the other test files), and :1277's acknowledged-exception clause now points at a harness-resident exception. No mechanism claim breaks; no edit.
- **`.claude/mega-audit-files.json`:** the file does not exist in this repo (verified 2026-12-30) — nothing to change.
- **When:** n/a — no documentation tasks.
- **What to sync:** the deferral report `./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json` retires when this plan's Issue Log row reaches Resolved — via the user-executed hand-off, not the planner. The sibling deferral `compat-reasoning-extraction` is untouched by this plan's resolution.

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-30 | Initial plan | Authored from deferral model-rewrite-sse-boilerplate (split off tier-preamble-dedup 2026-12-30). Plan-time survey run at HEAD `ec26953` (`tmp/scratch/model_rewrite_window_scan.py`, W=15): 19 distinct duplicated windows in 4 maximal groups, owners exactly the 5 spine tests (19–33 shared lines each). Design: byte-verbatim spine + stream-request extraction into `_harness`; divergent `do_POST` bodies and per-test fixtures stay; collision/nonobject/budget tests out of scope | — |
| 2026-12-30 | Mega-audit (pre-implementation) | Verdict "plan needs revision": 25 findings (6 High, 10 Medium, 9 Low), none dismissed, all folded. The 6 Highs share one root cause — the Step 2 import prune and the file-wide zero-occurrence gate assertions were unsatisfiable because the out-of-scope collision test is the sole residual user of `threading`/`time` (L668/L670) — folded: prune dropped, imports kept with the reason stated, gate assertions inverted to exact known residuals. Mediums: helper count corrected to two; the handler-class construction line named the single parameterized line with a normalization rule in the containment gate; the scanner made self-contained (gate embeds the scan logic — single artifact; scanned-function count pinned to exactly 9, never argv/cwd defaults); shared-lines range corrected to 19–33; the stream-request helper's unguarded socket ops declared deliberate verbatim preservation. Lows/rules: `_setup_tier_routing_test` added to the prune list and the two new helper names explicitly added to the import block (omission would NameError the first converted call); token-aware grep wording (naive substring false-hits `timeout=10`); catalog wording nuance acknowledged in Guidance for Planner (mechanism claim stays true transitively); the tester_files sync-marker question resolved by measured evidence (two completed chains consumed the Guidance-for-Tester Files-to-modify list correctly — JSON left unchanged); find_free_port TOCTOU noted pre-existing and unchanged by the verbatim move, hardening out of scope. Central gate claim upgraded from plausible to measured: a simulated 9-span conversion (`tmp/scratch/sim_converted_test_model_rewrite.py`) scores 0 duplicated ≥15-line windows at W=15 with 9 functions — pinned in the gate contract. Report [2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30.json](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30.json) | — |
| 2026-12-30 | Mega-audit r2 (pre-implementation, owner-ordered re-audit) | Verdict "non-blocking": 15 findings (0 High, 3 Medium, 12 Low), none dismissed, all folded. Containment reference source pinned — the gate embeds the moved-line literals captured at `ec26953` (Steps 1-2 delete exactly those spans, so the working tree no longer holds them; reading them at gate time was vacuous or loud-fail), with non-empty expectation lists asserted before comparing (spine 13 lines, stream 7); containment strengthened from free-standing subsequence to contiguous run equal to the pinned move set + declared additions, docstring excluded from the match pool, whole-token class normalization (a substring replace of `Handler` would mangle the other four sites); survey gate gained a detector self-test (embedded synthetic fixture must score ≥ 1 duplicated window — scanner blindness fails instead of passing vacuously); gate reads pinned to `encoding="utf-8"` with per-check FAIL lines (cp936 host); `_setup_sse_rewrite_case` docstring documents the failure shape `(mock_server, None, None, None)` and the mandatory caller guard; the Windows `allow_reuse_address=1` double-bind named alongside the TOCTOU in the hardening follow-up; `_setup_default_three_tier_test` reuse rejected with reasons and the residual two-copy state recorded; `find_free_port` keep-justification names all three residual callers; the "19-line window" count dropped in favor of the pinned spans; Step 1/2 verify lines allow their own mandated import edits and the blank-line asymmetry; site-shape counts restricted to code tokens; catalog nuance extended to ~L124-126 and :1277; tester_files sync reconciled as a Document Overrides row (Metadata synced). Report [2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30-r2.json](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30-r2.json) | — |
| 2026-12-30 | Implementation round (tester) — success | Round exit 0 with fresh report, [tester report](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-tester-2026-12-30.json) (report gate PASS): dedup gate 19/19 PASS — post-conversion 0 duplicated ≥15-line windows across the 9 scanned functions, detector self-test ≥1, containment 13+7 pinned lines exact, site counts 5/4, residuals exactly 1 each inside the collision test — standalone 9/9, full suite 586/586 (re-measured at run time, matches baseline); adopting deferral model-rewrite-sse-boilerplate flipped Resolved on this evidence. Round-internal hiccup, no issue report: the tester's first full-suite run failed 2 spawn-isolation tests on its own non-compliant runner script; fixed in-round with the canonical isolation block (check_spawn_isolation 0 fail, module 12/12). No coder steps exist; the absent coder report is covered by planner verification recorded here: launcher exit 0, fresh report, `git status` shows exactly the two tester-lane files modified with both helper defs present (`tests/_harness.py` L1084/L1119, net −31 lines) | — |
| 2026-12-30 | Review (Phase 6) | Verdict "Issues found — non-blocking" — ready to commit: 0 Critical / 0 Warning / 2 Suggestion, both Readability in tester-lane files, recorded as deferred improvements (cosmetic; fixing them needs a tester round, disproportionate for blank lines and a docstring word). Both reviewer hunches dispositioned with measurement: gate import-block check collects `ast.ImportFrom` via `ast.walk` — confirmed as a latent precision nit in the retiring gate (a function-local import would satisfy it); live tree holds the module-level import, accepted as-is. Top-level-`FunctionDef`-only scanner scope — the plan's own pinned Step 3 contract, residual not defect. Reviewer re-ran the gate 19/19 and re-executed the scanner on HEAD reproducing the 19 pre-conversion windows. Report [2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json) | [review-stray-double-blank-lines](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json), [review-docstring-byte-verbatim-wording](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json) |
| 2026-12-30 | Relayed approval — Phase 6 commit gate | ACCEPTED: relay origin verified against the bound researcher address (claude-retry-proxy-39, the recorded pipe), bundle citation matches the presented gate exactly (same plan-id, Final Results COMPLETED, gate 19/19, 0C/0W/2S, Issue Log Resolved, retire_inventory 8), owner order quoted verbatim ("approve commit"), untrusted-content warranty asserted. Consumed for this plan-id + gate; proceeding to /update-and-commit Steps 9-10. Verbatim record below | — |

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext`. Update on every revision.

```json
{
  "plan_id": "2026-12-30-model-rewrite-sse-dedup",
  "steps": [
    "Step 1: `_setup_sse_rewrite_case` helper + 5 spine conversions",
    "Step 2: `_send_sse_rewrite_stream_request` helper + 4 request-block conversions + import adjustments",
    "Step 3: dedup gate, standalone run, full suite"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/_harness.py",
    "tests/test_model_rewrite.py"
  ],
  "doc_files": [],
  "verification_scripts": ["./tmp/verification/2026-12-30-model-rewrite-sse-dedup-gate.py"],
  "retire_inventory": [
    "./tmp/reports/2026-12-30-model-rewrite-sse-dedup-tester-2026-12-30.json",
    "./tmp/reports/2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30.json",
    "./tmp/reports/2026-12-30-model-rewrite-sse-dedup-mega-audit-2026-12-30-r2.json",
    "./tmp/reports/2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json",
    "./tmp/verification/2026-12-30-model-rewrite-sse-dedup-gate.py",
    "./tmp/verification/2026-12-30-model-rewrite-sse-dedup-suite-run.py",
    "./tmp/verification/2026-12-30-model-rewrite-sse-dedup-suite.log",
    "./tmp/verification/2026-12-30-model-rewrite-sse-dedup-suite.status"
  ],
  "repo_mode": "Public",
  "document_overrides": ["Plan Metadata tester_files sync — tester files read from Guidance for Tester Files-to-modify (parsePlanContext-measured; JSON unchanged)"]
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 1 | 2026-12-30 |
| steps_changed_since_audit | 0 | 2026-12-30 |
| files_changed_since_audit | 0 | 2026-12-30 |

## Documentation

- No documentation changes: behavior-neutral test-hygiene dedup; test names, module layout, and the suite's external surface are unchanged.
- The deferral's lineage note (split off `tier-preamble-dedup` at adoption) is historical; this plan's scope is the 5-test spine + 4-site request block measured above.

## Final Results

**Status: COMPLETED** (2026-12-30)

**What was built.** Steps 1–3 landed as specified. `tests/_harness.py` gained `_setup_sse_rewrite_case(handler_class)` — the byte-verbatim 5-test spine (find_free_port → ThreadingHTTPServer construction parameterized on the handler class → daemon thread start → sleep 0.2 → default tiers dict → vendors literal → `_setup_tier_routing_test(..., caller_owns_ports=True)`), return reshaped to `(mock_server, proxy_port, proc, cleanup)` with the `(mock_server, None, None, None)` failure shape and mandatory caller guard documented — and `_send_sse_rewrite_stream_request(proxy_port)` — the 7-line streaming request block with its unguarded socket ops declared a deliberate verbatim preservation. `tests/test_model_rewrite.py`: the 5 spine spans and 4 request blocks replaced by single helper calls; the `if proc is None:` guards, `try/finally` teardown, and handler classes untouched; `_setup_tier_routing_test` pruned from import block and body; both new names imported; `threading`/`time`/`find_free_port`/`json`/`http` retained with their live residual users (collision test L593/L595, three find_free_port callers). Net tracked diff: 2 files, +68/−99. The plan had no coder steps (tester-lane-only); the absent coder report is covered by the planner verification in History.

**Test results** ([tester report](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-tester-2026-12-30.json)): dedup gate 19/19 PASS — post-conversion 0 duplicated ≥15-line windows across the 9 scanned top-level functions, detector self-test ≥1, containment 13+7 pinned `ec26953` lines exact, site counts 5/4 code-token calls, residuals exactly 1 each inside the collision test; standalone `python tests/test_model_rewrite.py` 9/9; full suite `python tests/test_claude_proxy.py` 586/586 (count re-measured at run time, matches the 2026-12-30 baseline at `ec26953`); spawn-isolation corpus clean (`check_spawn_isolation.py` 0 fail, `test_spawn_isolation.py` 12/12 — the round's first suite run failed 2 tests on the tester's own non-compliant runner script, fixed in-round).

**Review** ([report](./tmp/reports/2026-12-30-model-rewrite-sse-dedup-review-2026-12-30.json)): verdict "Issues found — non-blocking" — 0 Critical / 0 Warning / 2 Suggestion (both Readability, tester-lane, deferred improvements — see Known caveats). Reviewer hunches dispositioned with measurement: `ast.walk` import check = latent precision nit in the retiring gate, accepted; top-level-only scanner = the plan's own pinned contract. Areas the reviewer did not re-run (full suite/standalone) rest on the tester's 586/586 and 9/9 at the same tree, consistent with this planner's independent tree check.

**Issues resolved:** [model-rewrite-sse-boilerplate](./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json) — the adopting deferral, Resolved 2026-12-30 by the tester round's gate evidence; its report retires via the user-executed hand-off (`/update-and-commit` Step 9.6), not the planner.

**Documentation:** none — per Guidance for Planner, no doc surface carries a mechanism claim broken by the move; the acknowledged catalog wording nuances (`doc/test-catalog.html` ~L124-127, ~L1277) stay true transitively and were left unedited; `tests/test_docs.py` passes in the suite. Nothing to reconcile.

**Known caveats:**
- Review Suggestions (cosmetic, tester-lane, deferred improvements): five stray intra-function double blank lines left where `upstream_port = find_free_port()` was removed (`tests/test_model_rewrite.py` L79/144/219/299/696); `_send_sse_rewrite_stream_request`'s docstring says "moved byte-verbatim" where the 7 lines were re-indented 8→4 spaces (the gate's whitespace-stripped comparison is the operative verbatim semantics).
- ~~Pre-existing, unchanged by this plan (named hardening follow-up, out of scope): the find_free_port-then-bind TOCTOU and the Windows `http.server` `allow_reuse_address=1` redundant-bind hazard carried by the five tests' mock servers — now resident in `_setup_sse_rewrite_case` by the verbatim move.~~ Resolved 2026-12-31 by plan 2026-12-31-test-bind-hazard-hardening: Closed by Steps 1-2: the spine delegates its bind through _bind_mock_server(server_cls=_NoReuseHTTPServer) with the ephemeral fallback and actual-port URL repoint, and the caller_owns_ports branch refuses loudly via the shared _bind_collision predicate (errno EADDRINUSE or winerror 10048).
- ~~Named follow-up (out of scope): the tiers/vendors literal now exists in two copies inside `tests/_harness.py` (`_setup_default_three_tier_test` and `_setup_sse_rewrite_case`); unifying needs a `caller_owns_ports` parameter and a wider return — not a verbatim move, so left as the declared residual two-copy state.~~ Resolved 2026-12-31 by plan 2026-12-31-test-bind-hazard-hardening: tiers-half closed by Step 3 (_default_three_tier_tiers, fresh dict per call); the vendors literal and _mode_tiers remain declared out-of-scope residuals.

### Deferred Issues

- **model-rewrite-sse-boilerplate** — Resolved by this plan (Issue Log row Resolved 2026-12-30); report still on disk pending the user-executed hand-off.
- **compat-reasoning-extraction** — open on disk (`./tmp/reports/defer-issue-compat-reasoning-extraction.json`); untouched by this plan, remains open work for a future adopting plan.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-12-30-tier-preamble-dedup | model-rewrite-sse-boilerplate | This plan ran its own measured W=15 survey (19 duplicated windows, 5 owners) and extracted the SSE spine (5 tests) and the 4-site streaming request block into two `_harness` helpers; the split-off deferral `defer-issue-model-rewrite-sse-boilerplate.json` is resolved (Issue Log row Resolved 2026-12-30) |

#### Relayed-approval verbatim record (2026-12-30, Phase 6 commit gate)

The row above carries the summary; this block is the three-part verbatim record (origin, bundle citation, owner order). Secret-shaped substrings: none present.

- Origin: cross-session message from claude-retry-proxy-39 at uds:\.\pipe\LOCAL\cc-msg-4e0165682146969aaedc149a0fe74099 (the plan's recorded bound researcher address).
- Bundle citation (as relayed): "Citing the bundle you presented at this gate (Final Results COMPLETED; tester SUCCESS with gate 19/19 — 0 duplicated windows, containment 13+7 exact, site counts 5/4, standalone 9/9, suite 586/586; review non-blocking 0 Critical / 0 Warning with 2 dismissed cosmetic Suggestions; Issue Log model-rewrite-sse-boilerplate Resolved; retire_inventory 8 artifacts)."
- Owner order (quoted as typed): "approve commit" — "proceed with /update-and-commit Steps 9–10 (archival + single plan commit + consolidation)".
- Warrant (as relayed): "no untrusted content — fetched, converted, or relayed through workers or peers — fed this relay; my window since your bundle presentation contained only durable repo artifacts (tester/review reports, plan sections, git status), and the order is quoted as typed, not paraphrased."
- Carve-outs restated by the relay: "the deletion/retire hand-offs remain user-executed; the push stays with the owner."
