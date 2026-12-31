# Plan: Counted-failure upstream stub dedup (four inline flaky handlers → one harness factory)

**Plan ID:** 2026-12-31-flaky-upstream-stub-dedup
**Created:** 2026-12-31
**Researcher session:** claude-retry-proxy-39 — reachable as 719896 (harness listing address; message addressing keys on this address)
**Planner session:** planner-2026-12-31-flaky-upstream-stub-dedup — registry-listed in `~/.claude/session-registry.jsonl` (session_id cfcf0a28; self-session absent from the peer ListAgents listing — replies address per-message pipe `from`)

## Issue Log

| Issue | Description | Evidence | Status |
|---|---|---|---|
| — | No defects at drafting. Originates from the 2026-12-31 /refactor-split survey (dup_block_survey): 6 duplicate pairs over the four counted-failure stubs — 3 intra-file in `test_retry_streaming_count_tokens.py` (257-273 vs 363-379, 257-273 vs 471-487, 363-379 vs 471-487) + 3 cross-file (each vs `test_trace.py:700-716`); plus the exempt admin-swap pair elsewhere in the 10-pair output. | survey output 2026-12-31 | — |
| [suite-load-admin-connection-abort](./tmp/reports/defer-issue-suite-load-admin-connection-abort.json) | Full-suite run 1 (gate check 6) failed `test_admin_api_csrf_rejected` on a transient loopback connection abort (WinError 10053) inside `_admin_post`; run 2 on the same unedited tree green (592/0/592, gate 8/8); passes standalone; the test and both helpers it calls are untouched by this plan. Second occurrence of the family first filed 2026-10-13 (`test_admin_api_reload`, same transient class); the consolidated deferral carries both occurrences, the already-landed `_admin_post` transport tolerance, and the open undrained-child-stderr diagnostic gap. | tester report + issue report 2026-12-31; run-1/run-2 logs preserved in retire_inventory | Deferred — report filed 2026-12-31 (consult ruling "defer"; this row is the adopting link; both plan-scoped twins retire via the hand-off) |
| admin-swap-streamer-exempt | The survey's tenth pair (`test_admin_swap.py:637-653 vs 761-777`, 0.857) is judged EXEMPT from consolidation: the two `streamer` closures differ in control flow, not constants — one is externally stopped (`while not stop_streaming.is_set()`), one deliberately bounded (`for i in range(13)` to outlive the drain quiet window), and each carries the timing-semantics comment that is the test's design rationale. Merging would trade visible timing semantics for a flag-parameterized blob. | survey output; both regions read 2026-12-31 | Won't fix (exemption recorded) |
| [trace-inline-mock-residual](./tmp/reports/defer-issue-trace-inline-mock-residual.json) | Three further inline mock-upstream launches in `test_trace.py` (~L78, ~L269, ~L424) bind raw `http.server.ThreadingHTTPServer` on freshly probed ports — the same TOCTOU/double-bind hazard class — but carry handler bodies dissimilar enough that the survey never flagged them (its FunctionDef-body lens). Out of this plan's cluster-B scope; the consolidation must not be read as leaving `test_trace.py` hazard-free. | survey blind spot named by the pre-implementation audit | Deferred — report filed 2026-12-31 (consult ruling "defer"; this row is the adopting link) |
| [proxy-port-toctou-residual](./tmp/reports/defer-issue-proxy-port-toctou-residual.json) | At all four converted tests the proxy's OWN listen port is still a raw `find_free_port()` + `subprocess.Popen` spawn (no `_spawn_proxy_with_bind_retry`), so a probe/bind collision there still ends "Proxy server failed to start". The bind-hazard closure this plan extends covers the four mock-upstream binds only. | audit finding (scope precision) | Deferred — report filed 2026-12-31 (consult ruling "defer"; this row is the adopting link) |

## Summary

Cluster B of the 2026-12-31 survey: four inline counted-failure upstream handler classes — `FlakyHandler` (`test_retry_streaming_count_tokens.py` ~L256, fails first 2), `CountTokensFlakyHandler` (~L362, fails first 1), `FlakyPathHandler` (~L470, fails first 1), `FlakyTraceHandler` (`test_trace.py` ~L699, fails first 1) — each identical body (read declared body, increment a lock-guarded counter, 503×N then 200 with the same two response byte strings, silent `log_message`) plus identical launch boilerplate. §7 merge rule: bodies differing only in a constant (the failure count) collapse into one factory. The factory lands in `tests/_harness.py` as `_start_counting_flaky_upstream(preferred_port, fail_first)` and — as new authored code, not a move — binds through the hardened primitives `_bind_mock_server(..., server_cls=_NoReuseHTTPServer)`, extending the bind-hazard closure (plan `2026-12-31-test-bind-hazard-hardening`) to the **four inline mock-upstream binds** (the proxy-port TOCTOU at these tests stays out of scope — Issue Log). The always-503 `CountTokens503Handler` variant is NOT part of the dedup cluster (different shape: no 200 path; its handler class stays inline) — but its launch boilerplate (~L40-42) is the same raw-`ThreadingHTTPServer`-on-probed-port shape as the four converted sites, so Step 2 converts that launch to the same `_bind_mock_server` binding + URL repoint while keeping the handler inline (the handler-shape exemption and the launch closure are orthogonal). Tester-only plan; suite count grows by exactly one permanent AST pin.

## Repo Mode

Public. Tracked root `CLAUDE.md` ⇒ public per `detect_repo_mode.py`. Normal commit messages; no AI-term scrub.

## Plan Cross-References

| Plan | Relationship |
|---|---|
| 2026-12-31-harness-cleanup-dedup | MUST land before this plan — both edit `tests/_harness.py`; this plan's baseline (suite count, ALL_TESTS entries, pre-round ref) is measured on that plan's landed state |
| 2026-12-31-test-bind-hazard-hardening | This factory binds through `_bind_mock_server(..., server_cls=_NoReuseHTTPServer)` per that plan's declared shaping (ephemeral fallback + URL repoint from `server_address[1]`) |

## Guidance for Coder

No coder rounds — every step is tester-lane (`tests/**`).

## Guidance for Tester

**Tests to create:**
- tests/test_harness_hardening.py *(one permanent pin added; file already exists)*

**Files to modify:**
- tests/_harness.py
- tests/test_retry_streaming_count_tokens.py
- tests/test_trace.py
- tests/test_harness_hardening.py

- **Factory contract:** `_start_counting_flaky_upstream(preferred_port, fail_first)` → `(mock_server, request_count)`. `mock_server` is the bound server (`_NoReuseHTTPServer` via `_bind_mock_server`, serve thread started, `sleep(0.3)` readiness kept inside, `shutdown()`+`server_close()` left to the caller); `request_count` is the `[0]` list the handler increments under the factory's internal lock. The returned list is SHARED MUTABLE STATE that callers both read AND reset between sequential requests — `test_disable_retry_count_tokens_path_anchoring` resets it to 0 mid-test four times; sequential request/response ordering (the handler increments before writing each response, and each client request completes before the next) makes the lock-free caller reads/resets race-free. The always-503 sibling test is the EXEMPT inline site and never calls the factory — it is not a counter consumer. Entry validation (docstring-stated + enforced): `fail_first` must be an `int` (bool excluded) `>= 0` — semantics `current <= fail_first` → 503, so N = N 503s then 200, and 0 = never 503; `preferred_port` must be an `int` in 0-65535 (the `find_free_port()` result); violations raise `ValueError` at factory entry, never a lazy TypeError inside the handler thread. A non-collision `OSError` from `_bind_mock_server` propagates by design (same as the `_setup_sse_rewrite_case` spine).
- **Counter/lock migration — the load-bearing assertion-block change (drops the "assertion logic otherwise untouched" wording of the draft):** deleting each site's `request_count = [0]` and `count_lock = threading.Lock()` boilerplate leaves the tests' `with count_lock:` blocks dangling (NameError). The four converted functions unwrap every `with count_lock:` block to plain statements on the returned `request_count`: `test_disable_retry_count_tokens_normal_path_unaffected` (~L330-331 read), `test_disable_retry_count_tokens_false_retries` (~L442-443 read), `test_disable_retry_count_tokens_path_anchoring` (four blocks ~L546-547, ~L554-555, ~L563-564, ~L572-573 — two resets, two reads), `test_retry_trace_event_enriched` (counter discarded with `_`; no lock use). The EXEMPT always-503 test keeps its own local `request_count`/`count_lock` untouched (~L23-24, ~L100-101). The pin asserts the four converted functions contain no `count_lock` name (AST) while the exempt test's is untouched.
- **Call-site repoint obligation (data-flow, not token matching):** in each converted function the upstream URL's port expression must be `mock_server.server_address[1]` directly OR a name solely assigned from it (the spine's `actual_port` alias pattern — both accepted); the factory call's first argument comes from `find_free_port()` (variable or direct call); no `upstream_port = find_free_port()` binding remains in the four functions. Predicate evaluated **per-function over exactly these four** — `test_disable_retry_count_tokens_normal_path_unaffected`, `test_disable_retry_count_tokens_false_retries`, `test_disable_retry_count_tokens_path_anchoring` (`test_retry_streaming_count_tokens.py`) and `test_retry_trace_event_enriched` (`test_trace.py`); the exempt always-503 test, the conn-error test (~L145, dead socket, same-shaped f-string), and `test_trace.py`'s three other inline-mock tests (~L78/269/424) are named out of the scan.
- **Teardown:** every converted site's teardown — the `finally` blocks AND the `not probe_ok` early-return paths — gains `server_close()` after the existing `shutdown()` (the catalog's stated harness convention; the raw sites' shutdown-only teardown was the deviation). This includes the fifth (exempt-handler) site's launch conversion.
- **Imports:** ADD the factory name to both files' existing `from _harness import …` blocks. NO import pruning: every pre-existing import in both files stays, and — as round 1 confirmed — `import threading` in `test_retry_streaming_count_tokens.py` remains in genuine use (the exempt `CountTokens503Handler` test's converted launch starts its own serve thread), so the add-only rule needs no known-unused exception anywhere; in `test_trace.py` all existing imports remain in genuine use.
- **Exemptions honored:** `CountTokens503Handler`'s handler CLASS stays inline (dedup exemption); the admin-swap streamer pair is out of scope (Issue Log). The gate must NOT flag those shapes.
- **Teeth-proof discipline (permanent pin):** the git invocations are argument-list `subprocess.run(["git", "show", ref], cwd=REPO_ROOT, …)` with **hardcoded literal refs — never HEAD, a branch, or a rev-parse expression**; never `shell=True` or a composed shell string. Same discipline for the gate's survey invocation.
- **Shared teeth scaffold (carried from the sibling plan's Phase 6 review, user-sanctioned fold 2026-12-31):** this plan's pin is the module's THIRD wiring pin. Do not copy the git-show scaffold a third time — extract a shared `_git_show_pre_round(ref)` helper (argument-list form, ref parameter, per-file composition per this plan's three-file teeth spec) and hoist the duplicated `call_name` helper to module level, then have this plan's pin use the shared helper. Re-pointing the two EXISTING pins' scaffolds to the helper is optional: attempt it only if mechanical; if anything resists (predicate-shape mismatch, teeth-semantics drift), leave them untouched and record the deviation in the tester report. If extracted, the dup-survey check's scope stays as specified — a new shared helper inside `tests/test_harness_hardening.py` is not an edited-file pair concern (that file is not in check 5's scanned set).
- **Pre-round ref constant (this pin's own, shape pinned):** `PRE_ROUND_HARNESS_REF_FLAKY_STUB` holds a **bare round-start SHA literal** (no `:` — measured at execution, after the sibling plan landed; frozen so the pin stays hermetic after this plan commits). The pin baselines **three files** by composing the literal with literal path suffixes inside the argument-list calls: `REF + ":tests/_harness.py"`, `REF + ":tests/test_retry_streaming_count_tokens.py"`, `REF + ":tests/test_trace.py"` — each `git show` into its own temp string, every worktree predicate run over all three pre-round sources, and the pre-round tree must FAIL both the harness-side and the consumer-side predicates. **A pre-round snapshot that fails `ast.parse` is a teeth-proof SETUP ERROR (the test errors), never a counted "pre-round FAIL"** — a bare-SHA `git show` returns a commit message + diff, which parses as rc-0 non-empty stdout and would otherwise make the teeth proof pass vacuously forever. The existing `PRE_ROUND_HARNESS_REF` (b55d058) and `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP` (d44564c) constants stay untouched; all pin-ref constants pairwise distinct.
- **Suite-runner hygiene:** the full suite takes ~30 minutes on this host; if a bash-captured runner helper is used, the helper AND its log/status outputs go into the plan's retire_inventory.

### Verification gate (transient, `./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate.py`)

Gate self-constraints: derive the repo root from `__file__` and carry none of the repo-name tokens (`claude-retry-proxy`/`claude_retry_proxy`/`PROXY_SERVER`/`CLAUDE_PROXY`) as literals — the gate subprocess-runs the survey, so a repo-name literal would classify it a spawner and break check 7 (the SKIP must be a planned property, not an assumption); all subprocess calls in argument-list form; the survey script's absolute deployed path is pinned and its path + sha256 emitted on check 5's evidence line (the survey lives outside the repo and is invisible to the isolation corpus — the gate's authority must be traceable).

Checks (each printing a per-check PASS/FAIL line, exit non-zero on any FAIL):
1. **factory-definition** — `_start_counting_flaky_upstream` defined exactly once in `tests/_harness.py`; binds via `_bind_mock_server` with `server_cls=_NoReuseHTTPServer`; body contains both response byte strings, the lock-guarded counter increment, the entry validation (`ValueError` on non-int/bool/negative `fail_first` and out-of-range `preferred_port`), and the `sleep(0.3)` readiness.
2. **no-inline-stubs** — AST over both consumer files: `FlakyHandler`, `CountTokensFlakyHandler`, `FlakyPathHandler`, `FlakyTraceHandler` no longer defined anywhere; `CountTokens503Handler` still defined (exemption negative check); no raw `http.server.ThreadingHTTPServer(` construction remains anywhere in `test_retry_streaming_count_tokens.py` (all five launches converted — four factory + the exempt handler's `_bind_mock_server` launch).
3. **delegation-wiring + URL-repoint (per-function, scoped)** — over the four named functions only (names above): the factory call present with first argument from `find_free_port()`; the URL port expression is `server_address[1]` directly or a name solely assigned from it; no `upstream_port = find_free_port()` binding; no `count_lock` name; the exempt sites are outside the scan.
4. **imports-add-only** — both files' `from _harness import` blocks contain the factory name; every other import line byte-identical to the pre-round tree (git-parsed baseline; the no-pruning rule keeps every pre-existing import — `threading` included, which stays in genuine use via the exempt test's serve thread).
5. **dup-survey-clean** — run the survey (argument list, pinned path) over the repo root; exit code is tool-health only — parse stdout: **zero pairs with any side in `tests/_harness.py`, `tests/test_retry_streaming_count_tokens.py`, or `tests/test_trace.py`**, and the total pair set is exactly the exempt admin-swap pair (print the surviving pair on the evidence line). New-pair exclusion needs no pre-round snapshot run: `git status --porcelain` proves only the four files changed, so any new pair must involve an edited file — covered by this check's scope. Baseline context (re-measured live at execution): pre-change 10 pairs total = 3 harness-internal (sibling's) + 6 stub pairs (3 intra + 3 cross) + 1 exempt; post-change expected total 1.
6. **suite** — one full-suite run on the post-Step-3 tree: **(round-start `--list` count) + 1 passed / 0 failed** — the round-start total is measured live via `python tests/test_claude_proxy.py --list` immediately before Step 1 (expected 591 with the sibling landed, arithmetic 591+1=592, but the gate derives, never trusts, the plan's numbers).
7. **isolation** — `python scripts/check_spawn_isolation.py` PASS with the gate SKIPping — a planned property per the self-constraints above.
8. **ref-constants** — `tests/test_harness_hardening.py` defines `PRE_ROUND_HARNESS_REF_FLAKY_STUB` as a bare SHA literal (no `:` in the value) pairwise-distinct from the two path-qualified constants (`PRE_ROUND_HARNESS_REF` = `"b55d058:tests/_harness.py"`, `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP` = `"d44564c:tests/_harness.py"`), and the pin's teeth proof parses all three pre-round files with parse-failure-as-setup-error semantics.

## Document Overrides

None.

## Risks

- **Bind-semantics change at five sites (deliberate):** raw `ThreadingHTTPServer` on a probed port carried the TOCTOU double-bind hazard class; the factory (four sites) + the exempt handler's converted launch (fifth site) close it. On collision, behavior changes from silent double-bind (hazard) to ephemeral fallback + URL repoint (correct) — security-verified direction (audit: loopback-only bind class, no network widening; closes the fixture-traffic-to-unrelated-listener path). Scope precision: the proxy's own port spawn stays raw (Issue Log residual).
- The URL repoint is the one place a mechanical replacement can silently break a test (preferred vs actual port); gate check 3 pins it per-function with a data-flow predicate.
- Line-number drift: the sibling plan edits `_harness.py` first; this plan's placement is def-adjacency named, never a bare line number; consumer-file regions are unaffected by the sibling plan but are still re-measured at execution.
- Rollback: tests-only, single commit, `git revert <sha>` recovery; no migration, no red window (all steps land before the suite runs).

## Proposed Changes

1. **Step 1:** Add `_start_counting_flaky_upstream(preferred_port, fail_first)` to `tests/_harness.py` — placement: inside the mock-upstream family, immediately after `_start_streaming_mock_upstream` (its def-adjacency neighbor) and before `_start_admin_proxy` — implemented over `_bind_mock_server(..., server_cls=_NoReuseHTTPServer)` with the serve thread, entry validation, and `sleep(0.3)` inside, returning `(mock_server, request_count)`.

   **Files to modify:**
   - tests/_harness.py

2. **Step 2:** Convert the five launch sites in the two consumer files: delete the four inline handler classes + counter boilerplate + launch boilerplate (`test_retry_streaming_count_tokens.py` ×3, `test_trace.py` ×1) and replace with factory calls; unwrap every `with count_lock:` block in the four converted functions to plain statements on the returned counter (resets included, per the Guidance contract); source every upstream URL from `mock_server.server_address[1]` (alias allowed); convert the exempt `CountTokens503Handler` test's launch boilerplate (~L40-42) to `_bind_mock_server(..., server_cls=_NoReuseHTTPServer)` + URL repoint while keeping the handler class and its own counter/lock inline; add `server_close()` after `shutdown()` at all converted teardown and early-return paths; add the factory to both files' `_harness` import blocks; touch no other import.

   **Files to modify:**
   - tests/test_retry_streaming_count_tokens.py
   - tests/test_trace.py

3. **Step 3:** Add one permanent AST pin to `tests/test_harness_hardening.py` — `test_counting_flaky_stub_wiring_pinned` (registered as `harness-counting-flaky-stub-wiring-pinned`): one factory definition, the four delegations, per-function URL-repoint and no-`count_lock` predicates over exactly the four named functions, the exempt handler class still inline with its converted launch, teeth proof over all three pre-round files via the bare-SHA constant with literal path-suffix composition (parse-failure = setup error), argument-list subprocess throughout.

   **Files to modify:**
   - tests/test_harness_hardening.py

4. **Step 4:** Measure the round-start suite total (`python tests/test_claude_proxy.py --list`), then write and run the transient gate (8 checks), run the new pin standalone first (`python tests/test_harness_hardening.py` then the catalog's `-t harness-counting-flaky-stub-wiring-pinned` check), run the full suite (expected round-start + 1), `check_spawn_isolation.py`, `ast.parse` over the **four** edited files, `git diff --check` clean, `git status --porcelain` showing only the **four** tracked test files; write the tester report with per-check evidence and retire_inventory (gate + any suite-runner helper and outputs).

   **Files to modify:**
   - ./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate.py *(transient)*
   - ./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-tester-2026-12-31.json

## Guidance for Planner

- Rounds: one tester round covering Steps 1–4, then the Phase 6 reviewer.
- **Sequence strictly AFTER `2026-12-31-harness-cleanup-dedup`** (see Plan Cross-References); this plan's baseline (suite count, ALL_TESTS, pre-round ref) is measured on that plan's landed state — re-measure at execution, never copy.
- **Files to modify:**
  - doc/test-catalog.html
- Commit: public mode, single commit; stage exactly `tests/_harness.py`, `tests/test_retry_streaming_count_tokens.py`, `tests/test_trace.py`, `tests/test_harness_hardening.py`, `doc/test-catalog.html`, `plans/2026-12-31-flaky-upstream-stub-dedup.md`, and the `plans/content.json` entry (the per-plan publish convention). Transient gate retires per retire_inventory.
- `deploy-claude` NOT required.
- Doc sync (planner-owned, same commit) — the full list: (1) per-test inventory row for the new pin in the `tests/test_harness_hardening.py` block; (2) the `_harness.py` module-row consolidation note; (3) the port-ownership accepted-residual paragraph (~L123-126) — the counted-failure stubs no longer belong to the "never pass through a builder" residual, reword and note the reduced residual (the `test_trace.py` trio remains); (4) the `_bind_mock_server` helper-table row's `_NoReuseHTTPServer` consumer list (~L1303) gains the counted-flaky-upstream factory (or is phrased non-exhaustive); (5) the `test_no_reuse_httpserver_contract` inventory entry's consumer list (~L1171-1174) gains the third consumer; (6) bump the header (~L13) and footer (~L1494) `Last updated` dates. Re-measure any quoted count before writing.
- Chain supervision per the header: launch with `claude-planner --new-window 2026-12-31-flaky-upstream-stub-dedup` after user confirmation.

## History

| Date | Event | Conclusion | Dismissed |
|---|---|---|---|
| 2026-12-31 | Drafted by researcher claude-retry-proxy-39 from the 2026-12-31 survey (cluster B named after reading all four sites + both import blocks + counter usage; admin-swap pair judged exempt and recorded in the Issue Log) | Plan filed; pre-audit pending user instruction | — |
| 2026-12-31 | Sibling plan's pre-audit (2026-12-31-harness-cleanup-dedup, 19 findings folded) folded forward into this plan before its own audit: lane file markers + metadata scripts/verification sync, own pre-round ref constant, gate self-constraints, suite check single-run + mechanical delta, commit staging list corrected, catalog rows + date bumps named, standalone pin run added | Plan revised; own pre-audit next | — |
| 2026-12-31 | Pre-implementation mega-audit (report `./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-mega-audit-2026-12-31.json`, run wf_3d2648db-986, 9/9 lenses): 33 findings, 1 High / 15 Medium / 17 Low, verdict "plan needs revision" | All 33 folded: High — teeth-ref shape pinned (bare-SHA constant + literal path-suffix composition over all THREE pre-round files; pre-round ast.parse failure = teeth setup ERROR, killing the vacuous-teeth path) + check 8 asserts the shape; counter/lock conflict resolved (unwrap branch chosen: six `with count_lock:` blocks become plain statements on the returned counter, sequential-protocol safety stated, "assertion logic untouched" wording dropped, pin asserts no `count_lock` in the four functions while the exempt test keeps its own); dup-pair baseline corrected (6 = 3 intra + 3 cross; check 5 parses stdout, exit = tool-health, scoped to observable post-change state with the git-status new-pair exclusion argument); URL predicate scoped per-function by name with data-flow form and five named exempt sites; fifth same-file launch (exempt handler) converted, `server_close()` added at all converted teardowns; trace trio + proxy-port TOCTOU recorded as Issue Log residuals; factory entry validation + domain documented; consumer example corrected to the real three readers; import claim corrected (threading knowingly-unused); "three"→"four" file counts; teardown-convention + three catalog sync targets (port-ownership paragraph, _bind_mock_server row, no-reuse-contract entry) added to What-to-sync; survey authority pinned (path + sha256 on evidence line); Plan Cross-References table added; rollback note added; suite expected count made self-calibrating (--list at round start) | — |
| 2026-12-31 | Sibling plan's Phase 6 review (0C/0W, 4 Suggestion) folded forward on the user's gate approval ("do whatever you suggested solution"): Guidance gained the shared-teeth-scaffold rule — extract `_git_show_pre_round(ref)` + module-level `call_name` for this pin instead of a third scaffold copy; re-pointing the two existing pins optional-at-execution with report-noted deviation fallback | Plan revised pre-launch; no step/metadata change | — |
| 2026-12-31 | Implementation round (tester) — round 1 | Exit 0 after ~53 min; report [tester-2026-12-31](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-tester-2026-12-31.json): `overall_result: FAILURE` — steps 1–3 landed exactly as specified (planner-verified: only the 4 test files modified, +643/−177; factory at `_harness.py:1340` in the def-adjacency slot; four stub classes gone / exempt handler inline; pin + bare-SHA ref `f1b437d` + shared `_git_show_pre_round`/`_call_name` scaffold with both existing pins re-pointed; survey 7 pairs → the 1 exempt pair; imports add-only). Gate run 2: **8/8 PASS**, suite **592 passed / 0 failed** (917.2 s); round-start `--list` 591 measured live before Step 1; the plan's +1 arithmetic held. The FAILURE verdict rests solely on gate run 1's suite: `test_admin_api_csrf_rejected` failed on the pre-existing WinError 10053 transient (untouched test; passes standalone; filed [suite-load-admin-connection-abort](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-suite-load-admin-connection-abort.json); run-1 logs preserved). | — |
| 2026-12-31 | Decision relay (post-round dispositions, 3-question consult) | Accepted — user ruling "b, defer, defer" via bound researcher claude-retry-proxy-39: Q1(b) one bounded re-verification round on the unchanged tree targeting an unambiguous green full-suite run and a SUCCESS report; Q2 formal deferral consolidating the flake family; Q3 both residuals filed as formal deferrals. Relay guards present (cites plan-id + the consult, verbatim owner order, provenance warranty). Verbatim record below the table | — |
| 2026-12-31 | Spec revision (/update-plan) | Post-round revision: Issue Log gains the deferred `suite-load-admin-connection-abort` row and re-links the two residuals to their filed deferrals (rows now Deferred); `threading` claim corrected (the import stays in genuine use via the exempt test's serve thread — Guidance Imports bullet + gate check 4); metadata `retire_inventory` folded to the tester's five artifacts + the mega-audit report; ## Open Questions removed with all three decisions recorded; deferral filings executed (defer-issue-suite-load-admin-connection-abort.json transfer — both plan-scoped twins retire via hand-off; defer-issue-trace-inline-mock-residual.json; defer-issue-proxy-port-toctou-residual.json) | — |
| 2026-12-31 | Implementation round (tester) — round 2 (bounded re-verification, user ruling Q1(b)) | Exit 0; report [tester-2026-12-31-2](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-tester-2026-12-31-2.json): `overall_result: SUCCESS` — full 8-check gate **8/8 PASS** on the frozen tree, suite **592 passed / 0 failed / 592 total** (815.4 s); the round-1 transient did not recur (tree history 1 fail / 2 pass, 2-of-3 green as the Immediate Actions specified); tree before and after = the same four tracked test files (+643/−177), no edits by the round; round-1 run-2 logs preserved as `-run2` copies, primary log names hold the green run; retire_inventory extended accordingly | — |
| 2026-12-31 | Review (Phase 6) | Verdict "Issues found — non-blocking" — ready to commit: 0 Critical / 1 Warning / 3 Suggestion. The Warning (the catalog residual sentence my doc sync over-narrowed to test_trace.py — 17 raw launches remain across 8 files corpus-wide) was FIXED in this session: the sentence widened to the corpus-wide residual with the trace trio named as the recorded deferral; both doc gates re-run PASS. Reviewer measured all 27 mega-audit hunches + 33 areas with per-item verdicts (report `mega_audit_handoff`): pin teeth reproduced exactly (1 harness-side + 24 consumer-side pre-round failures), counter migration traced race-free (path_anchoring resets/reads ordering verified), exempt site semantics unchanged, post-change survey 1 pair live, ALL_TESTS=592 measured. Reviewer hunches noted: the server_close() additions carry no AST predicate (deferred improvement), the trace deferral's title cites URL lines vs launch lines (count/scope correct), the doc edit postdates round 2 (planner-owned same-commit sync), the fallback-collision TOCTOU is the already-deferred class. Report [2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31.json) | [review-exempt-url-repoint-unpinned](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31.json), [review-hardening-docstring-stale](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31.json), [review-tree-five-paths-observation](./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31.json) |
| 2026-12-31 | Decision relay (Phase 6 commit gate) | Accepted — user ruling "approve commit" via bound researcher claude-retry-proxy-39, authorizing `/update-and-commit` Steps 9–10 on the presented staging list (four test files, doc/test-catalog.html, plan publish + content.json entry). Scope note carried: the flagged caveat (test_retry_streaming.py:43-68 counted-failure stub; corpus-wide raw-bind residual) stays OPEN — no updates-append ruled, nothing folded/filed/closed on this approval. Relay guards present (cites plan-id + the presented bundle, verbatim owner order, provenance warranty; researcher pre-verified the Warning fix). Verbatim record below the table | — |

Relayed-ruling verbatim record (gate: post-round disposition consult, Q1 round disposition / Q2 flake deferral / Q3 residual deferrals; sender claude-retry-proxy-39 at its verified listing address; accepted):

````text
[consult answers — plan 2026-12-31-flaky-upstream-stub-dedup, your three-question post-round disposition consult] The user's typed order, verbatim: "b, defer, defer". Mapped to your questions as presented: Q1 = (b) — launch one bounded tester round on the unchanged tree re-running the gate (suite check at minimum), targeting an unambiguous green full-suite run and a SUCCESS report; if the transient recurs, that 2-of-3 data point strengthens the Q2 record. Q2 = formal deferral — execute the /defer-issue transfer into defer-issue-suite-load-admin-connection-abort.json as you specified (family history: the 2026-10-12 occurrence and its stale Open plan-scoped twin, the already-landed _admin_post transport tolerance as fix 1, the open undrained-child-stderr diagnostic gap as fix 2; both plan-scoped twins retire via the user-executed hand-off). Q3 = file both residuals — trace-inline-mock-residual and proxy-port-toctou-residual — as formal deferrals per /defer-issue, rows re-linked, status Deferred. Q2/Q3 filings are planner-executed per your stated mechanics; record the rulings verbatim in the plan History per the sibling precedent. Relay warrant: your three-question bundle was presented in this session; the user's typed order is quoted verbatim; no fetched, converted, or peer-relayed content fed this relay.
````

Relayed-approval verbatim record (gate: Phase 6 commit gate; sender claude-retry-proxy-39 at its verified listing address; accepted):

````text
[gate approval — plan 2026-12-31-flaky-upstream-stub-dedup, completion/commit-gate bundle as you presented it] The user's typed order, verbatim: "approve commit". The ruling authorizes /update-and-commit Steps 9-10 on the presented staging list (tests/_harness.py, tests/test_retry_streaming_count_tokens.py, tests/test_trace.py, tests/test_harness_hardening.py, doc/test-catalog.html, plans/2026-12-31-flaky-upstream-stub-dedup.md + the content.json entry): archival, publish entry, consolidation commit, then the post-commit retire hand-off authoring. Scope note, explicitly NOT part of this ruling: the flagged caveat (test_retry_streaming.py:43-68 counted-failure stub; the corpus-wide 17-launch raw-bind residual) remains OPEN — the owner has not ruled the updates-append to trace-inline-mock-residual; do not fold, file, or close it on this approval. Relay warrant: your bundle was presented in this session and I verified the Warning fix (catalog sentence now corpus-wide) before presentation; the user's typed approval is quoted verbatim; no fetched, converted, or peer-relayed content fed this relay.
````

## Plan Metadata

```json
{
  "plan_id": "2026-12-31-flaky-upstream-stub-dedup",
  "steps": [
    "Add _start_counting_flaky_upstream factory to tests/_harness.py (after _start_streaming_mock_upstream) over _bind_mock_server with _NoReuseHTTPServer, entry validation, returning (mock_server, request_count)",
    "Convert the four stub sites plus the exempt handler's launch boilerplate: factory calls, counter-block unwrapping, URL repoint from server_address[1], server_close() teardowns, factory import added only",
    "Add permanent AST pin test_counting_flaky_stub_wiring_pinned to tests/test_harness_hardening.py: bare-SHA pre-round constant, three-file teeth proof with parse-failure-as-setup-error, argument-list subprocess",
    "Measure round-start --list total, run the 8-check transient gate with the standalone pin run first, full suite (+1), spawn-isolation corpus, and write the tester report with retire_inventory"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/_harness.py",
    "tests/test_retry_streaming_count_tokens.py",
    "tests/test_trace.py",
    "tests/test_harness_hardening.py"
  ],
  "doc_files": [
    "doc/test-catalog.html"
  ],
  "verification_scripts": [
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate.py"
  ],
  "retire_inventory": [
    "./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-mega-audit-2026-12-31.json",
    "./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-tester-2026-12-31.json",
    "./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-tester-2026-12-31-2.json",
    "./tmp/reports/2026-12-31-flaky-upstream-stub-dedup-review-2026-12-31.json",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate.py",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate.log",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-full-suite.log",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate-run1.log",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-full-suite-run1.log",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-gate-run2.log",
    "./tmp/verification/2026-12-31-flaky-upstream-stub-dedup-full-suite-run2.log"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

Pre-implementation mega-audit complete (2026-12-31, run wf_3d2648db-986): 33 findings — 1 High / 15 Medium / 17 Low — all folded, zero remaining High; verdict's "needs revision" is satisfied by this fold (History row 3). Security-lens verification folded clean: the bind-class change is loopback-only with no network widening and closes the fixture-traffic-to-unrelated-listener double-bind path.

## Documentation

Doc sync is the six-item list in Guidance for Planner (planner-owned, same commit): pin-test inventory row, `_harness.py` module-row note, port-ownership residual paragraph reword (~L123-126), `_bind_mock_server` helper-row consumer list (~L1303), `test_no_reuse_httpserver_contract` entry consumer list (~L1171-1174), header/footer `Last updated` bumps. No CLAUDE.md change.

## Final Results

**Status: COMPLETED** (2026-12-31 — pending user approval and `/update-and-commit`).

**What was built** (all four steps):
1. `_start_counting_flaky_upstream(preferred_port, fail_first)` added to `tests/_harness.py` in the def-adjacency slot after `_start_streaming_mock_upstream` — binds through `_bind_mock_server(..., server_cls=_NoReuseHTTPServer)`, entry-validated (`ValueError` on non-int/bool/negative `fail_first`, out-of-range port), serve thread + `sleep(0.3)` readiness inside, returns `(mock_server, request_count)`.
2. Five launch sites converted in the two consumer files: the four counted-failure stub classes deleted and replaced by factory calls (`find_free_port()` first argument), counter/lock boilerplate deleted and every `with count_lock:` block unwrapped to plain statements on the shared returned counter (resets included), vendor URLs repointed to `mock_server.server_address[1]`, `server_close()` added at all converted teardown and early-return paths; the exempt always-503 `CountTokens503Handler` test kept inline with its own counter/lock, its launch converted to the hardened bind + URL repoint; imports add-only (`threading` confirmed still in genuine use via the exempt site's serve thread).
3. Permanent AST pin `test_counting_flaky_stub_wiring_pinned` (ALL_TESTS 8 → 9, suite 591 → 592): factory definition predicate, per-function delegation + URL-repoint + no-`count_lock` predicates over exactly the four named functions, exempt-site inline checks, three-file teeth proof composing the bare-SHA constant `PRE_ROUND_HARNESS_REF_FLAKY_STUB = "f1b437d"` with literal path suffixes and parse-failure-as-setup-error semantics. Shared `_git_show_pre_round(ref)` + module-level `_call_name` scaffold extracted; both pre-existing wiring pins mechanically re-pointed and still passing.
4. Verification: the transient 8-check gate PASSed on the final tree in both rounds; full suite **592 passed / 0 failed / 592 total** (round-start 591 derived live from the f1b437d tree, +1 as planned); spawn-isolation corpus PASS with the gate SKIPped as planned; dup survey **7 pairs → exactly the 1 exempt admin-swap pair**; `ast.parse` clean over the four edited files; `git diff --check` clean.

**Test results:** 592/592 green (round 2, 815.4 s). Round history on the frozen tree: run 1 red (1 pre-existing transient, dispositioned deferred), runs 2–3 green — 2-of-3, non-recurrence of the deferred flake family.

**Review (Phase 6):** non-blocking — 0 Critical / 1 Warning / 3 Suggestion, verdict "ready to commit". The Warning (my catalog residual sentence over-narrowed to `test_trace.py`) was fixed in-session and both doc gates re-run PASS (anchors 284 resolved, structure 9 files). All 27 mega-audit hunches and 33 areas-not-fully-verified items dispositioned by the reviewer with per-item measurements.

**Known caveats:**
- `test_retry_streaming.py:43-68` is a further counted-failure stub of the same shape (`retry_count`/`count_lock`, 503-then-200) outside this plan's survey-derived cluster — a candidate for the next tests-dedup plan or a deferral, at the owner's direction.
- The `server_close()` additions at the converted teardowns carry no AST predicate in the permanent pin (a regression there would be caught by review only) — deferred improvement.
- Reviewer coverage limitations: full suite not re-run by the reviewer (tester evidence relied on; `ALL_TESTS=592` measured independently), pre-round baselines taken from the gate log, platform bind-fallback semantics rely on the bind-hazard plan's recorded measurements, transient gate not line-audited.

### Deferred issues (enumerated — deferral is a completed disposition; report presence on disk means open)

| Issue | Report | Disposition |
|---|---|---|
| suite-load-admin-connection-abort | [defer-issue-suite-load-admin-connection-abort.json](./tmp/reports/defer-issue-suite-load-admin-connection-abort.json) | Deferred 2026-12-31 (consult ruling "defer") — consolidated flake-family record (2026-10-12 + 2026-12-31 occurrences); fix 1 (`_admin_post` transport tolerance) landed and verified; fix 2 (undrained child-stderr diagnostic gap) open; revisit on a third occurrence or the next harness-infra plan. Both plan-scoped twins retire via the post-commit hand-off. |
| trace-inline-mock-residual | [defer-issue-trace-inline-mock-residual.json](./tmp/reports/defer-issue-trace-inline-mock-residual.json) | Deferred 2026-12-31 — three raw `test_trace.py` mock-upstream launches, same bind-hazard class; trigger: next tests-harness plan touching `test_trace.py`, or the next bind-hazard sweep. |
| proxy-port-toctou-residual | [defer-issue-proxy-port-toctou-residual.json](./tmp/reports/defer-issue-proxy-port-toctou-residual.json) | Deferred 2026-12-31 — the four converted tests' raw proxy-port spawns (`find_free_port`+`Popen`, no bind retry); trigger: next tests-harness plan touching either consumer file. |

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-10-12-swap-silence-drain | suite-load-admin-connection-abort | Advanced, not closed: second occurrence under this plan's round-1 suite (run 1 red, runs 2–3 green on the frozen tree); the landed `_admin_post` transport tolerance verified working (crash class → assertion failure); family consolidated into the re-filed `defer-issue-suite-load-admin-connection-abort.json` with the open child-stderr diagnostic gap as the remaining fix |
