# Plan: Extract the duplicated three-tier test preamble into _harness
**Plan ID:** 2026-12-30-tier-preamble-dedup
**Created:** 2026-12-30
**Researcher session:** claude-retry-proxy-39 (reachable as 719896)
**Planner session:** planner-2026-12-30-tier-preamble-dedup (self is excluded from the peer listing, so no self-verified address is available; the researcher re-binds from this record on resume — announce delivered to 719896, verified 2026-12-30)

## Issue Log

Rows ordered newest-first. New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [catalog-caller-owns-ports-count](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30.json) | Resolved | 2026-12-30 | 2026-12-30 | planner |
| [step4-wrong-function-name](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json) | Resolved | 2026-12-30 | 2026-12-30 | planner |
| [partition-suggestion-dead-loop-var](plans/2026-12-05-partition-tier-routing.md) | Resolved | 2026-12-05 | 2026-12-30 | [tester](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json) |
| [partition-suggestion-vacated-assertion](plans/2026-12-05-partition-tier-routing.md) | Resolved | 2026-12-05 | 2026-12-30 | [tester](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json) |
| [tier-preamble-dedup](./tmp/reports/defer-issue-tier-preamble-dedup.json) | Resolved | 2026-12-05 | 2026-12-30 | [tester](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30.json) |

## Guidance for Coder

**Files to modify:** none — the coder lane is tests/-denied. Every step in this plan is tester-owned; the plan has no planner documentation tasks (behavior-neutral test refactor, no doc or catalog text carries these fixtures).

## Guidance for Tester

**Files to modify:**
- `tests/_harness.py` — add the shared fixture helper (Step 1)
- `tests/test_tier_routing.py` — rewrite 4 sites + extend the harness import (Step 2); Step 4's two pinned body edits
- `tests/test_model_rewrite.py` — rewrite 1 site + extend the harness import (Step 2)
- `tests/test_error_envelopes.py` — rewrite 4 sites + extend the harness import (Step 2)
- `tests/test_admin.py` — rewrite 2 sites + extend the harness import (Step 2)
- `tmp/verification/2026-12-30-tier-preamble-dedup-ast-equivalence.py` — extend with the Step 4 sanctioned BASE carve (Step 4; already created in Step 3)

**Tests to create:**
- **Permanent:** none — Steps 1-3 are behavior-neutral (the full suite is the behavioral gate; count re-measured at run time; 586 baseline as of 2026-12-29). Step 4 modifies two existing tests (no tests added or removed).
- **Temporary:** none — the AST-equivalence gate (Step 3, extended in Step 4) is a scripted check under `./tmp/verification/`, retired with the plan's sweep, not a suite test.

**Tests to investigate for retirement:** none — nothing is removed.

## Summary

**Re-analysis corrections to the deferral (2026-12-30, this plan's basis).** The deferral (filed 2026-12-05, from the pre-partition survey) claimed nine byte-verbatim preamble sites across three tier test files, pinned at partition commit `cddfcc1`, with the suite at 566. The hash-grade re-survey at current HEAD (`2447053`) corrects all three: the identical 12-line window (md5 `4ce8981451`, from the `find_free_port()` assign through the `proc is None` fail/return guard) appears at **eleven sites across four files** — the deferral's nine plus two byte-identical sites in `tests/test_admin.py` (`test_admin_page_served`, `test_admin_api_config`) that the pre-partition survey missed; the line-number baselines moved; and the suite is now 586. All nine deferral-named sites are confirmed present.

**What is extracted.** One `_harness` helper, `_setup_default_three_tier_test()`, owning the standard one-provider three-tier fixture (provider `"p"`, key `"k"`; haiku/sonnet/opus → `claude-haiku-4-5`/`claude-sonnet-5`/`claude-opus-5`) and returning the `_setup_tier_routing_test` result tuple. The `proc is None` fail/return guard stays in every test — it uses the test-local `fail`/`return` idiom the helper cannot perform; folding it was considered and rejected. Eleven call sites collapse from 12 lines to 4 (the call plus the kept guard): ≈ −88 lines across the four test files, +15 in the harness, repo-wide net ≈ −73.

**Doctrine lineage.** This plan is the recorded shape half of the 2026-12-05 partition (`plans/2026-12-05-partition-tier-routing.md`), which ran under `/refactor-split` and the refactor-split guidance's move-then-shape discipline; the split itself is terminal and this plan only completes its prescribed shape follow-up. The Step 3 gate was designed after reading `~/.claude/guides/engineering-doctrine.md` (2026-12-30), reconciled against its gate disciplines: satisfiability (the mirrored drop spans give the gate a passing state while every deviation — leftover preamble names, a wrong window, collateral edits — still fails it: teeth), evidence snapshot (the base revision is pinned, never the moving HEAD), and assertion polarity (presence checks on the removed window and the helper call; absence checks on parsed AST, not raw text).

**Deliberately out of scope.** (1) The SSE mock-upstream handler + stream-consumption boilerplate in `tests/test_model_rewrite.py` — the deferral's "optionally, as a measured second step" item — is split off to `defer-issue-model-rewrite-sse-boilerplate.json`: the 2026-12-30 re-survey shows the streaming tests' whole windows are hash-distinct (per-test fixtures live inside the blocks), so its extraction targets shared sub-windows and needs its own measured survey; whole-block identity does not hold. (2) The variant preambles (`test_tier_routing_basic`, `test_tier_routing_all_tiers`, `test_response_model_rewrite_upstream_model`, `test_api_key_from_keys_index`) — different literals or fixture shapes; unifying semi-identical variants is out of scope per the deferral. (3) Any behavior change, catalog or doc edit.

**Rejected alternatives.** Folding the None-guard into the helper (the helper cannot `fail`/`return` for its caller; the guard is the idiom). Parameterizing the helper over tiers/vendors (that is `_setup_tier_routing_test` itself — the helper exists precisely to own the standard fixture). Byte-identity gates (this is a shape plan; the gate is AST-equivalence modulo the extracted call).

**Scope extension (Step 4, supervisor ruling 2026-12-30).** The plan adopts the two review Suggestions the 2026-12-05 partition plan filed to this follow-up (its Final Results names this plan as adopter): a dead loop variable removed from `test_tier_routing_all_tiers`, and `test_model_resolution_reverse_lookup`'s response assertion made load-bearing (corpus parse-guard idiom replacing the vacating `except: pass`). The preamble dedup itself stays behavior-neutral; Step 4 makes two tests safer/more honest — one dead-data removal, one vacated assertion un-vacated. The AST gate carries a pinned BASE-residue carve for the two sites. The corpus-wide bare-`except:` pattern beyond these two sites is deferred standalone (`defer-issue-tests-bare-except-hygiene.json`, filed 2026-12-30; tier:157 excluded — Step 4 owns it).

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Proposed Changes

1. **Step 1: Add the shared three-tier fixture helper to tests/_harness.py** (tester)
   In `tests/_harness.py`, immediately after the `_setup_tier_routing_test` definition, add exactly:
   ```python
   def _setup_default_three_tier_test():
       """The standard one-provider three-tier fixture (provider "p", key "k").

       Returns the _setup_tier_routing_test result tuple
       (temp_dir, proxy_port, proc, mock_servers, cleanup). Callers keep the
       proc-is-None guard: fail-and-return is the test-local idiom.
       """
       upstream_port = find_free_port()
       tiers = {
           "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
           "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
           "opus": {"provider": "p", "model": "claude-opus-5"},
       }
       vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}
       return _setup_tier_routing_test(tiers, vendors)
   ```
   → tester verify (auto): the name is defined exactly once in `tests/_harness.py` (grep count 1); each of the four test files still imports cleanly standalone after Step 2's import extension.

2. **Step 2: Rewrite the eleven preamble sites to the helper call** (tester)
   In each of the eleven sites below, replace the exact 12-line window
   ```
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
   ```
   with
   ```
       temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_default_three_tier_test()
       if proc is None:
           fail("Failed to set up test")
           return
   ```
   (indentation exactly as shown — four spaces at function level). Sites, pinned by the 2026-12-30 survey at HEAD `2447053` (line ranges are pre-rewrite positions; the gate matches by test name, not line):
   - `tests/test_tier_routing.py`: `test_model_resolution_reverse_lookup` (L134–145), `test_model_resolution_pattern_match` (L179–190), `test_model_resolution_unknown_rejected` (L223–234), `test_model_resolution_none_rejected` (L281–292)
   - `tests/test_model_rewrite.py`: `test_response_model_rewrite` (L42–53)
   - `tests/test_error_envelopes.py`: `test_non_object_body_rejected` (L46–57), `test_error_envelope_shape` (L101–112), `test_unrecognized_model_injection_safe` (L235–246), `test_get_v1_models_404_envelope` (L290–301)
   - `tests/test_admin.py`: `test_admin_page_served` (L33–44), `test_admin_api_config` (L83–94)
   Then extend each file's parenthesized `from _harness import (` list with `_setup_default_three_tier_test` (four files, alphabetical position per each list's existing convention). In `tests/test_admin.py` and `tests/test_error_envelopes.py` every `_setup_tier_routing_test` call site is one of the rewritten sites, so REMOVE `_setup_tier_routing_test` from those two files' import lists (it becomes unused there); `tests/test_tier_routing.py` and `tests/test_model_rewrite.py` keep the name (their variant sites still call it).
   → tester verify (auto): plain `git diff` (count `@@` hunk headers — `--stat` reports line totals, not hunks) shows exactly the expected hunks per file (five in test_tier_routing.py counting the import, two in test_model_rewrite.py, five in test_error_envelopes.py, three in test_admin.py); no reference to `upstream_port` remains inside the eleven rewritten functions (it is undefined there — the Step 3 gate asserts this mechanically). A rewritten function may legitimately still call `find_free_port()` — e.g. `test_error_envelope_shape`'s dead-port 502 branch keeps two such calls; those stay.

3. **Step 3: AST-equivalence gate, full suite, and standalone module runs** (tester)
   Write `./tmp/verification/2026-12-30-tier-preamble-dedup-ast-equivalence.py` with exactly the contract below and run it from the repo root; then run `python tests/test_claude_proxy.py` (full suite) and each edited module standalone (`python tests/test_tier_routing.py`, `python tests/test_model_rewrite.py`, `python tests/test_error_envelopes.py`, `python tests/test_admin.py`).
   Gate contract (all eleven sites must pass; exit non-zero on any failure). Spans are mirrored so the gate has a passing state on a correct rewrite while every deviation still fails it:
   - For each site (file, test): load the BASE source via `git show 2447053:tests/<file>` — the pinned pre-rewrite revision, never `HEAD` (which moves if any step commits) — and the worktree source. Invoke git with an argument list and `shell=False` (e.g. `subprocess.run(["git", "show", "2447053:tests/" + file], capture_output=True)`); locate the test `FunctionDef` by name in both.
   - Old side: drop the preamble statements — from the statement whose first line contains `upstream_port = find_free_port()` through the `proc`/`None` guard `If` inclusive (same span finder as the 2026-12-30 survey). Assert the removed window hashes to md5 prefix `4ce8981451`, hashing the raw line slice exactly as the survey did: the 12 lines each newline-terminated (joined with `\n` plus a trailing `\n`; the no-trailing-newline framing hashes `34a50ed6b8` — treat it as a failure, never normalize to it).
   - New side: drop the assignment whose source contains `_setup_default_three_tier_test()` AND the following `proc`/`None` guard `If` (mirrored span — the rewrite keeps the guard, so both sides must exclude it); assert exactly one such assignment exists. Assert no `ast.Name` with id `upstream_port`, `tiers`, or `vendors` survives anywhere in the rewritten function (all three are undefined there).
   - Equivalence: `ast.dump` of the surviving statement lists must be equal, old vs new.
   - Whole-file guard: comparing BASE vs worktree module bodies with EVERY target function of the file replaced by its residue dump (all replacements applied before the comparison), every other top-level statement must be dump-identical, with one sanctioned carve-out: the `from _harness import (...)` statement may differ only by the alias delta Step 2 prescribes (added `_setup_default_three_tier_test` everywhere; in the two files also pruning `_setup_tier_routing_test`, minus that name) — its alias set must equal the BASE alias set plus/minus exactly those names, and any other delta to it or any other non-target difference fails.
   - Print one `PASS <file>::<test>` or `FAIL <file>::<test> -- <reason>` line per site and a final summary line.
   → tester verify (scripted): gate reports 11/11 PASS; full suite green with the count re-measured at run time (586 baseline as of 2026-12-29 — do not copy this figure into any doc); the four standalone module runs pass.

4. **Step 4: Adopt the two partition-plan review Suggestions in tests/test_tier_routing.py** (tester)
   Supervisor ruling 2026-12-30 (consult routed and answered on the bound researcher thread; see History): ADOPT — the 2026-12-05 partition plan's Final Results filed both Suggestions naming this follow-up as adopter. Two pinned edits:
   (a) `test_tier_routing_all_tiers` (a non-target function; its preamble is untouched — still the sanctioned variant) — delete the dead `expected_model` column entirely; the `claude-haudit-4-5` typo dies with the dead data. Do NOT start using the variable — that would expand the test's assertions beyond the filing's intent. (Name corrected 2026-12-30: the round-1 prose said `test_tier_routing_basic`; the round-2 tester confirmed the unique pinned line lives in `test_tier_routing_all_tiers` — the fragment's exactly-once assertion made the site unambiguous either way. Issue Log: step4-wrong-function-name.)
   replace
   ```
        for tier, expected_model in [("haiku", "claude-haudit-4-5"), ("sonnet", "claude-sonnet-5"), ("opus", "claude-opus-5")]:
   ```
   with
   ```
        for tier in ("haiku", "sonnet", "opus"):
   ```
   (b) `test_model_resolution_reverse_lookup` (a rewritten target site) — replace the vacating guard with the corpus parse-guard idiom (mirrors `test_admin_providers_detail`, tests/test_admin.py L402-406: tight parse-only try, `except Exception` + informative fail + return, assertions unguarded); the stale "may not be implemented yet" comment dies with the guard — response rewriting is implemented and asserted here:
   replace
   ```
        # Verify response has tier name
        try:
            resp_data = json.loads(resp_body)
            if resp_data.get("model") == "sonnet":
                pass_("Response model rewritten to tier name: sonnet")
            else:
                fail(f"Response model not rewritten: {resp_data.get('model')}")
        except:
            pass  # Response parsing may not be implemented yet
   ```
   with
   ```
        # Verify response has tier name
        try:
            resp_data = json.loads(resp_body)
        except Exception:
            fail("Response not JSON: {!r}".format(resp_body[:200]))
            return
        if resp_data.get("model") == "sonnet":
            pass_("Response model rewritten to tier name: sonnet")
        else:
            fail(f"Response model not rewritten: {resp_data.get('model')}")
   ```
   Then extend the Step 3 gate with the sanctioned BASE carve: at load, apply the two pinned old→new text replacements above to the BASE (`git show 2447053:tests/test_tier_routing.py`) source before any parsing, asserting each old fragment occurs exactly once in BASE and each new fragment exactly once in the worktree (teeth — a missing worktree edit, a drifted BASE, or an unapplied carve all fail the gate); every other gate mechanic (per-site residue equivalence, whole-file guard, window md5 pins) then runs unchanged against the transformed BASE.
   → tester verify (scripted): gate re-run reports 11/11 sites PASS + 4/4 whole-file guards PASS under the carve, exit 0; `python tests/test_tier_routing.py` standalone green; full suite green with the count re-measured at run time (no tests added or removed).

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:**
  - `doc/test-catalog.html` — reviewer-found pre-existing count drift fixed 2026-12-30 (planner, Phase 6): the `caller_owns_ports=True` mode description said "exactly the three SSE-rewrite tests"; 5 measured sites → reworded count-free per the doc-count doctrine, both `Last updated` stamps bumped. The original claim that no catalog text carries these fixtures remains true — this fix is drift in unrelated catalog prose, surfaced by the review.
- **`.claude/mega-audit-files.json`:** no declared audit locations change in this plan.
- **When:** done (2026-12-30, during Phase 6).
- **What to sync:** the deferral report `./tmp/reports/defer-issue-tier-preamble-dedup.json` retires when this plan's Issue Log row reaches Resolved — via the user-executed hand-off, not the planner. The split-off SSE item already has its own record (`./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json`, filed 2026-12-30) and must not be retired by this plan's resolution.
- **`.claude/mega-audit-files.json`:** no declared audit locations change in this plan.
- **When:** n/a — no documentation tasks.
- **What to sync:** the deferral report `./tmp/reports/defer-issue-tier-preamble-dedup.json` retires when this plan's Issue Log row reaches Resolved — via the user-executed hand-off, not the planner. The split-off SSE item already has its own record (`./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json`, filed 2026-12-30) and must not be retired by this plan's resolution.

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-30 | Initial plan | Authored from the owner's re-analysis order on deferral tier-preamble-dedup; hash-grade survey at HEAD `2447053` corrected 9 → 11 sites (adds two byte-identical test_admin.py sites), re-pinned the 12-line window (md5 4ce8981451), and split the SSE boilerplate item off to defer-issue-model-rewrite-sse-boilerplate.json. Resolved 2026-12-30 by plan 2026-12-30-model-rewrite-sse-dedup: extracted the SSE spine (5 tests) and the 4-site streaming request block into tests/_harness.py helpers. | — |
| 2026-12-30 | Mega-audit (pre-implementation) | Verdict "plan needs revision" — 19 findings (4 High, 9 Medium, 6 Low), all folded: Step 3 spans mirrored (new side drops call + guard), harness-ImportFrom carve-out in the whole-file guard, md5 framing pinned (trailing-LF; no-LF variant 34a50ed6b8 is a failure), base revision pinned to 2447053 instead of HEAD, Step 2 verify reworded to the upstream_port invariant (find_free_port legitimately survives in test_error_envelope_shape's 502 branch), unused-import pruning added for test_admin.py and test_error_envelopes.py, engineering-doctrine reading recorded and reconciled, Summary arithmetic corrected (repo-wide net ≈ −73), git-diff hunk phrasing fixed, planner no-op coverage added; report [2026-12-30-tier-preamble-dedup-mega-audit-2026-12-30.json](./tmp/reports/2026-12-30-tier-preamble-dedup-mega-audit-2026-12-30.json) | — |
| 2026-12-30 | Implementation round (tester) | SUCCESS — helper added to _harness, 11 sites rewritten with the sanctioned import deltas, AST gate 11/11 sites + 4/4 whole-file guards PASS against pinned base 2447053 (teeth check fails 0/11 on an un-rewritten tree), standalone module runs green (13/4/26/9), full suite 586/586 exit 0 (798.8 s); no issues filed; report [2026-12-30-tier-preamble-dedup-tester-2026-12-30.json](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30.json) | — |
| 2026-12-30 | Phase 6 review | Verdict "Issues found — non-blocking" — ready to commit: 0 Critical / 0 Warning / 2 Suggestion, both gate-hardening blind spots in the transient AST gate (guard body never compared; import delta checked as a set, not an ordered list) — dismissed below; reviewer re-ran the gate 11/11 sites + 4/4 guards and independently confirmed 11 base windows → 0 worktree windows; hunches measured and closed: caller_owns_ports count drift CONFIRMED (5 sites vs "exactly the three") and fixed planner-side (see Issue Log), "const lists" row accurate-as-is (tier sub-modules genuinely use non-`ALL_TESTS` names), cat-1 h3 already reads "Routing and Configuration", standalone order-independence now evidenced by this round's full module runs; the two partition-plan Suggestions and the corpus bare-`except:` pattern routed to the supervisor for disposition (adoption decision pending); report [2026-12-30-tier-preamble-dedup-review-2026-12-30.json](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30.json) | [review-guard-body-blind-spot](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30.json), [review-import-order-set-diff](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30.json) |
| 2026-12-30 | Spec revision (/update-plan) — supervisor consult answered | Ruling relayed on the bound researcher thread: Q1 ADOPT — Step 4 drafted per its four constraints (dead column deleted, never used; parse-guard idiom mirroring test_admin_providers_detail L402-406; gate carve = pinned BASE-residue transformations with exactly-once teeth; scope extension named in the Summary); Q2 DEFER — researcher filed [defer-issue-tests-bare-except-hygiene.json](./tmp/reports/defer-issue-tests-bare-except-hygiene.json) (~20 sites; tier:157 excluded, Step 4 owns it); Issue Log gains two Fix Planned rows linked to the archived partition plan (its review report was swept at that plan's completion — the plan's History row L377 is the durable record); Open Questions entries recorded decided and the section removed | — |
| 2026-12-30 | Implementation round 2 (tester) | SUCCESS — Step 4 applied (dead column removed from `test_tier_routing_all_tiers` — the plan's prose had said `test_tier_routing_basic`; the unique pinned fragment made the site unambiguous; prose corrected this revision), gate extended with the BASE carve (11/11 sites + 4/4 guards exit 0; teeth demonstrated live: reverting both edits fails exit 1 with both carve assertions), standalones green (26/9/4/13), full suite 586/586 exit 0 (798.7 s, count re-measured); no issues filed by the round; report [2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json](./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json) | — |
| 2026-12-30 | Spec revision (/update-plan) | Step 4(a) prose corrected (`test_tier_routing_basic` → `test_tier_routing_all_tiers`, tester-found — Issue Log row step4-wrong-function-name, Resolved by planner); both partition suggestions verified against the round-2 report and marked Resolved; counters updated (4 issues resolved, 2 steps changed, 1 file changed since audit — below the ≥3-issues AND ≥3-steps/≥3-files re-audit trigger); Immediate Actions cleared (zero directives — implementation complete, Phase 6 re-entry next) | — |
| 2026-12-30 | Final-diff review (Phase 6 re-entry) | Verdict "Issues found — non-blocking" — ready to commit: 0 Critical / 0 Warning / 2 Suggestion, both fixed in-place by the planner (gate docstring name `test_tier_routing_basic` → `test_tier_routing_all_tiers`; catalog "SSE-rewrite" → "model-rewrite" qualifier — 1 of the 5 caller sites is the buffered rewrite test), gate re-run green post-fix (11/11 sites + 4/4 guards, exit 0); the BASE carve verified sound (cannot mask a non-sanctioned delta); predecessor's two dismissed gate-blind-spot Suggestions re-confirmed standing as accepted residuals; Step 4(b)'s non-object-JSON AttributeError edge caught cleanly by run_cli's wrapper (cosmetic residual inherited from the mirrored idiom); report [2026-12-30-tier-preamble-dedup-review-2026-12-30-2.json](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30-2.json) | [review2-gate-docstring-name](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30-2.json), [review2-catalog-sse-qualifier](./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30-2.json) |
| 2026-12-30 | Commit gate — relayed owner approval ACCEPTED | Gate: Phase 6 commit approval (/update-and-commit Steps 9-10) for plan 2026-12-30-tier-preamble-dedup. Origin verified against the bound supervisor address (claude-retry-proxy-39, pipe uds:\\.\pipe\LOCAL\cc-msg-4e0165682146969aaedc149a0fe74099 — the verified 719896 binding). Bundle citation matched the presented evidence (plan-id, gate, Final Results COMPLETED, both tester reports, final-diff review, five Resolved rows, retire_inventory). Owner order quoted verbatim; untrusted-content warranty present. Steps 9-10 executed on this basis | — |

<details>
<summary>Relayed-approval verbatim record (2026-12-30, commit gate)</summary>

```
Owner ruling — plan 2026-12-30-tier-preamble-dedup, Phase 6 commit approval gate (/update-and-commit Steps 9–10). The owner's typed order, verbatim: "approve commit". Warrant: no untrusted content however it arrived — fetched, converted, or relayed through workers or peers — fed this relay; the window is this session since the gate bundle was presented, and the researcher verified the bundle's evidence directly before presenting it (Final Results COMPLETED; both tester reports SUCCESS with gate 11/11 + 4/4 under the carve and live teeth both directions; final-diff review 0 Critical / 0 Warning with both Suggestions fixed in-place; all five Issue Log rows Resolved; retire_inventory = 10 artifacts with both live deferrals excluded). Proceed with Steps 9–10 on that basis. Expected commit shape: the 6 changed files plus the published plan archive and content.json entry. After the commit, send the closure-confirmation request (commit SHA + durable-record pointer + explicit verdict ask).
```

</details>

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext`. Update on every revision.

```json
{
  "plan_id": "2026-12-30-tier-preamble-dedup",
  "steps": [
    "Step 1: Add the shared three-tier fixture helper to tests/_harness.py",
    "Step 2: Rewrite the eleven preamble sites to the helper call",
    "Step 3: AST-equivalence gate, full suite, and standalone module runs",
    "Step 4: Adopt the two partition-plan review Suggestions in tests/test_tier_routing.py"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/_harness.py",
    "tests/test_tier_routing.py",
    "tests/test_model_rewrite.py",
    "tests/test_error_envelopes.py",
    "tests/test_admin.py"
  ],
  "doc_files": ["doc/test-catalog.html"],
  "verification_scripts": ["./tmp/verification/2026-12-30-tier-preamble-dedup-ast-equivalence.py"],
  "retire_inventory": [
    "./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30.json",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-tester-2026-12-30-2.json",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-mega-audit-2026-12-30.json",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30.json",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-review-2026-12-30-2.json",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-full-suite.log",
    "./tmp/reports/2026-12-30-tier-preamble-dedup-full-suite-step4.log",
    "./tmp/verification/2026-12-30-tier-preamble-dedup-ast-equivalence.py",
    "./tmp/verification/2026-12-30-tier-preamble-dedup-run-suite.py",
    "./tmp/verification/2026-12-30-tier-preamble-dedup-wait-suite.py"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 4 | 2026-12-30 |
| steps_changed_since_audit | 2 | 2026-12-30 |
| files_changed_since_audit | 1 | 2026-12-30 |

## Documentation

- `doc/test-catalog.html` updated 2026-12-30 (planner, Phase 6): the `caller_owns_ports=True` description reworded count-free and qualifier-accurate ("model-rewrite tests"; the original "exactly the three SSE-rewrite tests" had both a stale count and an under-inclusive qualifier — 5 measured sites, 4 SSE + 1 buffered); both `Last updated` stamps bumped. `doc_structure_check.py` PASS (9 files). No other doc surface carries these fixtures.
- The parent deferral's stale references (nine sites; `cddfcc1` pin; suite 566) are superseded by this plan's Summary — the deferral report itself is not edited and retires at resolution.
- The split-off SSE item lives at `./tmp/reports/defer-issue-model-rewrite-sse-boilerplate.json`.

## Final Results

**Status: COMPLETED** (2026-12-30)

**What was built.** Steps 1-3: `_setup_default_three_tier_test()` added to `tests/_harness.py`; the eleven duplicated 12-line three-tier preambles across `tests/test_tier_routing.py` (4), `tests/test_model_rewrite.py` (1), `tests/test_error_envelopes.py` (4), `tests/test_admin.py` (2) rewritten to the helper call plus the kept proc-is-None guard; harness imports adjusted per file (the now-unused `_setup_tier_routing_test` import pruned from test_admin.py and test_error_envelopes.py). Step 4 (supervisor-ruled scope extension, adopted from the 2026-12-05 partition plan's filed Suggestions): dead `expected_model` loop column deleted from `test_tier_routing_all_tiers`; `test_model_resolution_reverse_lookup`'s vacating `except: pass` replaced by the corpus parse-guard idiom (tight parse-only try, `except Exception` + fail + return, mirroring `test_admin_providers_detail`). The AST-equivalence gate (pinned BASE `2447053`, mirrored spans, window-md5 pins, whole-file guard) carries a sanctioned BASE carve for the two Step 4 sites with exactly-once teeth on both sides. Planner-lane: `doc/test-catalog.html`'s caller_owns_ports description reworded count-free and qualifier-accurate ("model-rewrite tests" — 5 measured sites: 4 SSE + 1 buffered), both Last updated stamps bumped. Net tracked diff: 6 files, +42/−112.

**Test results.** Round 1 (Steps 1-3): full suite 586 passed / 0 failed (798.8 s), standalones green (13/4/26/9), gate 11/11 sites + 4/4 whole-file guards (teeth: 0/11 on an un-rewritten tree). Round 2 (Step 4): full suite 586/586 (798.7 s, count re-measured at run time; no tests added or removed), standalones green (26/9/4/13), gate 11/11 + 4/4 under the carve (teeth demonstrated live: reverting both edits fails exit 1). Both tester reports SUCCESS.

**Review.** Pre-Step-4 review: non-blocking — 0 Critical / 0 Warning / 2 Suggestion (gate-hardening blind spots, dismissed as accepted residuals; re-confirmed standing by the final review). Final-diff review: non-blocking, ready to commit — 0 Critical / 0 Warning / 2 Suggestion, both fixed in-place by the planner (gate docstring name; catalog qualifier), gate re-run green post-fix (11/11 + 4/4, exit 0). The carve verified sound: it cannot mask a non-sanctioned delta. Reviewer hunches measured: all 11 guard bodies standard (independent AST check); the new parse guard's valid-JSON-non-object AttributeError edge is caught cleanly by run_cli's wrapper (cosmetic residual inherited from the mirrored idiom).

**Issues resolved.** All five Issue Log rows Resolved: tier-preamble-dedup (the parent deferral, adopted — its report retires via the user-executed hand-off at commit time, never the sweep), partition-suggestion-dead-loop-var, partition-suggestion-vacated-assertion, catalog-caller-owns-ports-count, step4-wrong-function-name.

### Deferred Issues

- ~~**tests-bare-except-hygiene** — corpus-wide bare-`except:` hygiene in tests (~20 sites: stdin-close guards across `test_retry_streaming*`/`test_trace`, parse guards in test_admin.py:99, test_model_rewrite.py:64/:822, test_config_keys.py:529), filed standalone 2026-12-30 by the researcher (`defer-issue-tests-bare-except-hygiene.json`); tier:157 excluded (Step 4 owns it). Open on disk; no adopting plan yet.~~ Resolved 2026-12-30 by plan 2026-12-30-tests-bare-except-hygiene: converted all 19 remaining bare `except:` handlers to `except Exception:` (tester-verified, numstat 19/19, gate + suite 586/586 green); the deferral report retires at that plan's commit hand-off.
- ~~**model-rewrite-sse-boilerplate** — SSE mock-upstream handler + stream-consumption boilerplate shared as sub-windows across test_model_rewrite.py streaming tests (whole blocks hash-distinct; needs its own measured survey), split off from this plan's scope at authoring (`defer-issue-model-rewrite-sse-boilerplate.json`, 2026-12-30). Open on disk; must NOT be retired by this plan's resolution.~~ Resolved 2026-12-30 by plan 2026-12-30-model-rewrite-sse-dedup: extracted the SSE spine (5 tests) and the 4-site streaming request block into tests/_harness.py helpers (_setup_sse_rewrite_case, _send_sse_rewrite_stream_request); the deferral report retires via the Step 9.6 hand-off.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-12-05-partition-tier-routing | "the shared-inline-code deduplication / shape plan proposed in the Summary (53 duplicated ≥5-line blocks; headline: the 15-line tier-config preamble verbatim in 9 tests across 3 clusters)" | This plan is that follow-up shape plan: the tier-config preamble extracted (re-surveyed 9 → 11 sites at HEAD `2447053`) as Steps 1-3; the same note's "should also adopt the two review suggestions above" satisfied by Step 4 (both adopted and verified); its three hunches weighed — const-lists row accurate-as-is, cat-1 h3 already reworded, standalone order-independence evidenced by both rounds' full module runs |
