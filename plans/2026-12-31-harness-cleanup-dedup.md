# Plan: Harness spawn-teardown closure dedup (three `_harness.py` cleanup bodies → one factory)

**Plan ID:** 2026-12-31-harness-cleanup-dedup
**Created:** 2026-12-31
**Researcher session:** claude-retry-proxy-39 — reachable as 719896 (harness listing address; message addressing keys on this address)
**Planner session:** planner-2026-12-31-harness-cleanup-dedup — verified in ListAgents (session_id bca82727; registry-listed in `~/.claude/session-registry.jsonl`)

## Issue Log

| Issue | Description | Evidence | Status |
|---|---|---|---|
| — | No defects at drafting. Originates from the 2026-12-31 /refactor-split survey (dup_block_survey): 3 _harness-internal duplicate pairs, all the same spawn-teardown `cleanup()` closure re-embedded in three spawn helpers (two exact 21-line cores, one near 0.884 with the site-1 None-guard difference). | survey output 2026-12-31 (`dup_block_survey.py`: `_harness.py:1403-1432 vs 1634-1663` exact; `1036-1066 vs` both near 0.884) | — |
| [probe-failure-blocks-residual](./tmp/reports/defer-issue-probe-failure-blocks-residual.json) | The three inline `if not probe_ok:` setup-failure blocks (`_harness.py` ~L1013-1034, ~L1381-1401, ~L1612-1632) carry the same eviction + evidence-printing policy triplicated — invisible to `dup_block_survey` (inline statements, not FunctionDef bodies). Out of this plan's cluster-A scope; the consolidation must not be read as leaving the harness with zero duplicated failure policy. | survey regions + audit hunch (post-change simulation: survey still 0 internal pairs) | Deferred — report filed 2026-12-31 (link in Issue cell; trigger: fourth spawn helper or next harness-cleanup plan); user ruling "option a" relayed by researcher; this row is the adopting link |

## Summary

The 2026-12-31 refactor-split survey found zero oversized files (all ten >1,000-code-line files are tests under the 1,500 test threshold) but ten duplicate pairs. This plan resolves **cluster A**: the spawn-teardown `cleanup()` closure defined inline in three harness spawn helpers — `_setup_tier_routing_test` (closure at ~L1036-1066), `_start_admin_proxy` (~L1403-1432), `_start_mode_proxy` (~L1634-1663). All three bodies are the same teardown: terminate the child (terminate → timed wait → kill), shut down the mock servers, the failure-evidence preservation policy (trace + child stderr + artifacts kept on failure, including the load-bearing `sys.exc_info` rationale comment), `rmtree` on success, `_remove_test_state_file()`. The textual differences are one `if ms["server"] is not None:` guard (site 1 only — strictly safer; a no-op where servers are always set) and the surrounding return-tuple shapes. §7 merge rule: collapse the duplicated closure policy into exactly one place (the closures; the probe-failure blocks above remain out-of-scope residue, Issue Log row). Tester-only plan (tests/ lane); no src/ changes; suite count grows by exactly one permanent AST pin.

## Repo Mode

Public. Tracked root `CLAUDE.md` ⇒ public per `detect_repo_mode.py`. Normal commit messages; no AI-term scrub.

## Plan Cross-References

| Plan | Relationship |
|---|---|
| 2026-12-31-flaky-upstream-stub-dedup | MUST land after this plan — both edit `tests/_harness.py`; its baseline (suite count, ALL_TESTS entries, pre-round ref) is measured on this plan's landed state |
| 2026-12-31-test-bind-hazard-hardening | This plan's pin precedent (`test_no_reuse_bind_wiring_pinned`, `PRE_ROUND_HARNESS_REF`) and gate structure derive from that plan's landed state |

## Guidance for Coder

No coder rounds — every step is tester-lane (`tests/**`); coder is tests/-denied in this repo's lane split.

## Guidance for Tester

**Tests to create:**
- tests/test_harness_hardening.py *(one permanent pin added; file already exists)*

**Files to modify:**
- tests/_harness.py
- tests/test_harness_hardening.py

- **Verification follows `~/.claude/guides/engineering-doctrine.md`**: the gate needs teeth (negative-test against the pre-change tree via a git-parsed baseline), calibrated counts (re-measure the three region line ranges at execution; the plan's numbers are from the 2026-12-31 survey and drift if any earlier step moved lines), and total guards per the json-ceilings doctrine where JSON is touched (none is here).
- **No import pruning.** The consolidation deletes no import consumer — the closures read module-level `_read_child_stderr`, `_remove_test_state_file`, `shutil`, `os`, `sys`, `subprocess` (the `except subprocess.TimeoutExpired:` arm), and the module global `_TEST_FAILED` — all stay. Add nothing except the factory itself. If any import becomes provably unused file-wide, leave it and record the observation (SSE-dedup-chain lesson).
- **Variable capture:** the three closures close over `proc`, `mock_servers`, `temp_dir`, `trace_file` from their enclosing helpers. The factory takes all four as parameters in that order; each call site passes its helper's own bindings **in exactly that positional order** (a swapped positional pair would silently mis-bind teardown — the AST pin asserts call-site argument order against the factory signature). The return tuples of all three helpers are unchanged, byte for byte.
- **The mock-server loop guard:** the merged body uses site 1's guarded form (`if ms["server"] is not None:`) — a no-op at sites 2/3, strictly safer at site 1. Record this choice in the gate's evidence output.
- **Both policy comments move once, into the factory:** the `sys.exc_info` rationale (the "covers crash-shaped failures" block) AND the state-file removal comment ("Shared removal for the per-run state file — see `_remove_test_state_file` …") — the one-copy assertion covers both signatures (see gate check 3).
- **The `sys.exc_info()[0] is not None` branch stays INSIDE the returned closure** — `exc_info()` is thread-global state read at call time; hoisting the branch into the factory body would change semantics and nothing in the suite would catch it. The pin asserts the branch lives in the returned closure, not at factory level.
- **Teeth-proof discipline (permanent pin):** the git invocation is argument-list `subprocess.run(["git", "show", <REF>], cwd=REPO_ROOT, …)` with a **hardcoded literal ref constant — never HEAD, a branch, or a rev-parse expression** (a moving ref passes at execution and fails every subsequent suite run after the commit lands). Never `shell=True` or a composed shell string. The same discipline applies to the gate's survey invocation (argument list, resolved path).
- **Pre-round ref constants (one per pin, never shared or reassigned):** the existing `PRE_ROUND_HARNESS_REF = "b55d058:tests/_harness.py"` (consumed by `test_no_reuse_bind_wiring_pinned`) stays UNTOUCHED; the new pin adds its own `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP = "d44564c:tests/_harness.py"` (the execution-time HEAD at plan authoring; still contains the three inline closures and lacks the factory). The gate asserts both constants exist with distinct values. A future third pin adds a third constant — settle the `_REF_<feature>` naming convention here.
- **Suite-runner hygiene:** the full suite takes ~30 minutes on this host; if a bash-captured runner helper is used, the helper AND its log/status outputs go into the plan's retire_inventory (the bind-hazard chain missed this — do not repeat).

### Verification gate (transient, `./tmp/verification/2026-12-31-harness-cleanup-dedup-gate.py`)

Gate self-constraints: derive the repo root from `__file__` (never spell `claude-retry-proxy`/`claude_retry_proxy`/`PROXY_SERVER`/`CLAUDE_PROXY` as literals in the gate source — the spawn-isolation checker is a bare-substring matcher, and the gate subprocess-runs the survey, so a repo-name literal would classify it a spawner and break check 7); all subprocess calls in argument-list form.

Checks (each printing a per-check PASS/FAIL line, exit non-zero on any FAIL):
1. **factory-definition** — `_make_spawn_cleanup` is defined exactly once in `tests/_harness.py`; its returned closure contains the terminate/wait/kill sequence, the guarded mock-server shutdown, the evidence-preservation branch (`if _TEST_FAILED or sys.exc_info()[0] is not None:` — inside the closure, not hoisted), `shutil.rmtree`, and `_remove_test_state_file()`.
2. **delegation-wiring** — AST over `_setup_tier_routing_test`, `_start_admin_proxy`, `_start_mode_proxy`: each helper constructs its cleanup via the factory with the four arguments **in the factory's parameter order** (asserted against the factory signature); **no nested `def cleanup()` remains in any of the three helpers**.
3. **comment-once (two anchors, never the bare token)** — the comment-only phrase `covers crash-shaped failures` appears exactly once in `tests/_harness.py`, and the comment-only phrase `Shared removal for the per-run state file` appears exactly once; separately the executable condition `sys.exc_info()[0] is not None` appears exactly once. Counting the bare `sys.exc_info` token is forbidden by construction (it appears twice post-change: condition + comment).
4. **return-tuples-verbatim** — the three helpers' return statements are byte-identical to the pre-change shapes (`temp_dir, proxy_port, proc, mock_servers, cleanup` / `proxy_port, proc, mock_servers, temp_dir, cleanup` / `temp_dir, proxy_port, proc, mock_servers, trace_file, cleanup`).
5. **dup-survey-clean** — `python ~/.claude/scripts/dup_block_survey.py <repo-root>` (argument list; a missing/non-zero survey run is FAIL-with-message, never a reimplemented fallback) reports **zero pairs with both sides in `tests/_harness.py`** (pre-change baseline: exactly the 3 pairs this plan removes; no new internal pair may appear — audit simulation of the post-change tree measured 0).
6. **suite** — one full-suite run on the post-Step-2 tree: **591 passed / 0 failed** (baseline 590 at `d44564c` is context, not a gate measurement — the pre-pin count is derived mechanically: AST-count `ALL_TESTS` entries in the git-parsed pre-round `tests/test_harness_hardening.py` (7) vs the worktree (8), arithmetically certifying 590+1=591 without a second 30-minute run). No drift.
7. **isolation** — `python scripts/check_spawn_isolation.py` PASS with the gate SKIPping — a planned property per the self-constraints above, not an assumption.
8. **ref-constants** — `tests/test_harness_hardening.py` defines both `PRE_ROUND_HARNESS_REF` (still `"b55d058:tests/_harness.py"`) and `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP = "d44564c:tests/_harness.py"` with distinct values.

## Document Overrides

None.

## Risks

- Low: the three closures are byte-identical in behavior up to the one guard; the merged factory is a pure consolidation. The real hazard is drift between survey-time line numbers and execution-time state — the gate re-measures rather than trusting this plan's ranges.
- The three spawn helpers are exercised by a large share of the suite (tier-routing, admin, mode tests all spawn through them) — any teardown regression is loud in the suite, which is the desired teeth.

## Proposed Changes

1. **Step 1:** Add `_make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)` to `tests/_harness.py` — placed after the section banner block ending `# ===... New tests for plan 2026-08-23-cc-switch-mode ...` and BEFORE the `# Helper: standard test setup with mock upstreams and config` banner, so that banner stays heading `_setup_tier_routing_test` (seam/banner doctrine: banners move by decision, never by accident). The factory returns the merged teardown closure with the guarded mock-server shutdown and both policy comments moved in verbatim. Replace the three inline `def cleanup():` bodies in `_setup_tier_routing_test`, `_start_admin_proxy`, and `_start_mode_proxy` with `cleanup = _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)` one-liners. Helper return tuples untouched.

   **Files to modify:**
   - tests/_harness.py

2. **Step 2:** Add one permanent AST pin to `tests/test_harness_hardening.py` — `test_spawn_cleanup_wiring_pinned` (registered in `ALL_TESTS` as `harness-spawn-cleanup-wiring-pinned`): parses `tests/_harness.py` and asserts exactly one `_make_spawn_cleanup` definition, the branch-inside-closure property, the three helpers' factory delegations with argument order pinned (no nested `def cleanup` in them), and the one-copy property for both comment anchors; teeth proof parses `git show` via **argument-list subprocess** against the hardcoded `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP` literal into a temp string and asserts the pre-round tree FAILs the pin while the worktree PASSes (same structure as `test_no_reuse_bind_wiring_pinned`, its own constant, argument-list form, no shell).

   **Files to modify:**
   - tests/test_harness_hardening.py

3. **Step 3:** Write and run the transient gate (the 8 checks above), run the new pin standalone first (`python tests/test_harness_hardening.py` then the catalog's `-t harness-spawn-cleanup-wiring-pinned` check), run the full suite (expected 591/591), `python scripts/check_spawn_isolation.py`, `ast.parse` over both edited files, `git diff --check` clean, `git status --porcelain` showing only the two tracked files; write the session tester report with per-check evidence and record the retire_inventory (gate + any suite-runner helper and outputs).

   **Files to modify:**
   - ./tmp/verification/2026-12-31-harness-cleanup-dedup-gate.py *(transient)*
   - ./tmp/reports/2026-12-31-harness-cleanup-dedup-tester-2026-12-31.json

## Guidance for Planner

- Rounds: one tester round covering Steps 1–3 (single lane, tightly coupled), then the Phase 6 reviewer.
- **Sequence strictly before `2026-12-31-flaky-upstream-stub-dedup`** — both plans edit `tests/_harness.py`; parallel or reversed order collides. The sibling plan's harness insertion point is described relative to named neighbors, not line numbers, so it survives this plan's edits.
- **Files to modify:**
  - doc/test-catalog.html
- Commit: public mode, single commit; stage exactly `tests/_harness.py`, `tests/test_harness_hardening.py`, `doc/test-catalog.html`, `plans/2026-12-31-harness-cleanup-dedup.md`, and the `plans/content.json` entry (the per-plan publish convention). Transient gate retires per retire_inventory.
- `deploy-claude` NOT required (no `root/scripts/` or deployed-file change).
- At Final Results, record retire_inventory for the gate and any suite-runner artifacts; planner adds anything the tester's report names.
- Doc sync (planner-owned, same commit): add the new permanent test to the `doc/test-catalog.html` per-test inventory for `tests/test_harness_hardening.py` (the per-plan inventory rows at ~L256-265) AND note the consolidation on the `_harness.py` module row (~L303-304); bump the page's `Last updated` dates (header ~L13, footer ~L1494). Re-measure any quoted count before writing.
- Chain supervision per the header: launch with `claude-planner --new-window 2026-12-31-harness-cleanup-dedup` after user confirmation; announce addressing keys on the researcher's listing address.

## History

| Date | Event | Conclusion | Dismissed |
|---|---|---|---|
| 2026-12-31 | Drafted by researcher claude-retry-proxy-39 from the 2026-12-31 /refactor-split survey (zero oversized files; 10 dup pairs; cluster A named after reading all three regions) | Plan filed; pre-audit pending user instruction | — |
| 2026-12-31 | Pre-implementation mega-audit (report `./tmp/reports/2026-12-31-harness-cleanup-dedup-mega-audit-2026-12-31.json`, run wf_fb78f68a-c38, 9/9 lenses): 19 findings, 0 High / 7 Medium / 12 Low, verdict non-blocking | All 19 folded: pre-round-ref family consolidated (distinct per-pin literal constants, `d44564c` named, never HEAD/branch, argument-list subprocess, constants-distinct gate check); comment-once re-anchored to two comment-only phrases + condition-once (bare token unsatisfiable); suite check pinned to single 591 run + mechanical ALL_TESTS delta; gate isolation self-constraints stated (planned SKIP); metadata scripts/files sync fixed (verification_scripts filled, `./` prefixes, lane file markers added); commit staging list corrected (5 paths incl. content.json); banner-relative insertion point; probe-failure residual recorded as out-of-scope Issue Log row; import-consumer list completed (subprocess, _TEST_FAILED); arg-order pin strengthened; branch-not-hoisted guidance; standalone pin run added; catalog rows + date bumps named | — |
| 2026-12-31 | Decision relay: probe-failure-blocks-residual disposition | Accepted — user ruling "option a" (formal deferral) via bound researcher claude-retry-proxy-39; row re-linked to the filed `defer-issue-probe-failure-blocks-residual.json` (verified on disk: issue_id/status Open/deferred 2026-12-31/originating_plan match); relay guards present (cites plan-id + the consult, verbatim owner order, provenance warranty). Verbatim record below the table | — |
| 2026-12-31 | Review (Phase 6) | Verdict "Issues found — non-blocking" — ready to commit: 0 Critical / 0 Warning / 4 Suggestion (2 Design, 2 Readability, all tester-lane test-file polish, deferred improvements). Reviewer measured all six audit obligations: exc_info branch inside the returned closure (hoist check present in pin), call-site arg order matches the factory signature 3/3, phrase counts 1/1/1 vs 3/3/3 pre-round, guarded ms["server"] loop load-bearing on the caller_owns_ports None path, teeth proof FAILs d44564c with 10 predicates while worktree PASSes 8/8, dup survey 7 pairs with 0 in either changed file. Full suite not re-run by the reviewer (rests on the tester's 591/591 at the same tree). Report [2026-12-31-harness-cleanup-dedup-review-2026-12-31](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json) | [review-pin-predicate-monolith](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json), [review-pin-scaffold-duplication](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json), [review-hardening-docstring-stale](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json), [review-factory-banner-seam](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json) |

Relayed-ruling verbatim record (gate: issue-disposition consult, probe-failure-blocks-residual; sender claude-retry-proxy-39 at its verified listing address; accepted):

````text
[consult answer — your Issue Log disposition consult on probe-failure-blocks-residual] The user's typed order, verbatim: "option a" — formal deferral, your recommendation branch. The deferral report is filed at ./tmp/reports/defer-issue-probe-failure-blocks-residual.json (issue_id probe-failure-blocks-residual, status Open, found_by researcher, deferred 2026-12-31, trigger: fourth spawn helper or next harness-cleanup plan, design-change consolidation specified with the pin-as-only-backstop caveat). Record the row as formally deferred with that report path as the adopting link. Relay warrant: the ruling traces to the user's typed message in this session answering your consult as I presented it; no fetched, converted, or peer-relayed content entered the relay.
````

## Plan Metadata

```json
{
  "plan_id": "2026-12-31-harness-cleanup-dedup",
  "steps": [
    "Add _make_spawn_cleanup factory to tests/_harness.py (banner-relative placement) and delegate the three spawn helpers' cleanup closures to it, return tuples verbatim",
    "Add permanent AST pin test_spawn_cleanup_wiring_pinned to tests/test_harness_hardening.py with its own literal pre-round ref constant and argument-list git teeth",
    "Run the 8-check transient gate, standalone pin run, full suite (591 expected via mechanical delta), spawn-isolation corpus, and write the tester report with retire_inventory"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/_harness.py",
    "tests/test_harness_hardening.py"
  ],
  "doc_files": [
    "doc/test-catalog.html"
  ],
  "verification_scripts": [
    "./tmp/verification/2026-12-31-harness-cleanup-dedup-gate.py"
  ],
  "retire_inventory": [
    "./tmp/reports/2026-12-31-harness-cleanup-dedup-tester-2026-12-31.json",
    "./tmp/reports/2026-12-31-harness-cleanup-dedup-mega-audit-2026-12-31.json",
    "./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json",
    "./tmp/verification/2026-12-31-harness-cleanup-dedup-gate.py",
    "./tmp/verification/2026-12-31-harness-cleanup-dedup-gate.log",
    "./tmp/verification/2026-12-31-harness-cleanup-dedup-full-suite.log"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

Pre-implementation mega-audit complete (2026-12-31, run wf_fb78f68a-c38): 19 findings, 0 High, all folded — see History. No High findings remain; audit-loop cap not engaged.

## Documentation

`doc/test-catalog.html` gains the new pin test's inventory row (per-test rows ~L256-265) and the consolidation note on the `_harness.py` module row (~L303-304), with the header/footer `Last updated` dates bumped (planner-owned, same commit). No CLAUDE.md change — the structure list describes `tests/` at directory granularity and names no harness symbol, so no stale reference exists.

## Final Results

**Status: COMPLETED** (2026-12-31 — pending user approval and `/update-and-commit`).

**What was built.** Step 1: `_make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)` added to `tests/_harness.py` between the cc-switch-mode section banner and the "Helper: standard test setup" banner; the merged teardown carries site 1's guarded mock-server loop (strictly safer at sites 2/3), both policy comments verbatim, and the `sys.exc_info` failure-evidence branch inside the returned closure. The three spawn helpers (`_setup_tier_routing_test`, `_start_admin_proxy`, `_start_mode_proxy`) now assign `cleanup = _make_spawn_cleanup(proc, mock_servers, temp_dir, trace_file)` in matching positional order; their return tuples are byte-verbatim. Step 2: permanent pin `test_spawn_cleanup_wiring_pinned` (ALL_TESTS `harness-spawn-cleanup-wiring-pinned`) added to `tests/test_harness_hardening.py` with its own literal `PRE_ROUND_HARNESS_REF_SPAWN_CLEANUP = "d44564c:tests/_harness.py"`, argument-list git-show teeth proof (pre-round tree FAILs with 10 named predicate failures; worktree PASSes), and the untouched `PRE_ROUND_HARNESS_REF`. Step 3: 8-check transient gate PASS 8/8.

**Test results** (tester report [2026-12-31-harness-cleanup-dedup-tester-2026-12-31](./tmp/reports/2026-12-31-harness-cleanup-dedup-tester-2026-12-31.json)): full suite **591 passed / 0 failed** in 808 s with a live proxy running (baseline 590 at `d44564c` + the one new pin, certified by the mechanical ALL_TESTS delta 7→8); standalone module run 8/8; targeted aggregator run `-t harness-spawn-cleanup-wiring-pinned` PASS; `scripts/check_spawn_isolation.py` PASS with the gate SKIPped as planned; `git diff --check` clean; working tree = exactly the two planned files; dup survey 10 → 7 pairs with **0** pairs inside `tests/_harness.py` (the 7 remaining are the sibling plan's cluster B plus the recorded admin-swap exemption).

**Review verdict** ([report](./tmp/reports/2026-12-31-harness-cleanup-dedup-review-2026-12-31.json)): "Issues found — non-blocking" — ready to commit. **0 Critical / 0 Warning / 4 Suggestion** (2 Design, 2 Readability), all tester-lane test-file polish, recorded as deferred improvements in the History Dismissed cell. The reviewer measured all six audit obligations: exc_info branch inside the returned closure, call-site argument order 3/3 vs the factory signature, one-copy anchors 1/1/1 (vs 3/3/3 pre-round), guarded mock-server loop load-bearing on the `caller_owns_ports` None path, teeth proof FAIL/PASS as designed, dup survey 7 pairs with 0 in either changed file.

**Deferred issues** (enumerated per the deferral doctrine):
- **probe-failure-blocks-residual** — formally deferred 2026-12-31 by user ruling ("option a", relayed via the researcher; verbatim record in History): [defer-issue-probe-failure-blocks-residual.json](./tmp/reports/defer-issue-probe-failure-blocks-residual.json). Trigger: a fourth spawn helper, or the next harness-cleanup plan. This plan's Issue Log row is the adopting link.
- **compat-reasoning-extraction** — the pre-existing open deferral on disk; unrelated to this plan (different module), not adopted, untouched.

**Known caveats (all non-blocking):**
- Reviewer Suggestions, deferred (cosmetic/structural polish, each needing a tester round disproportionate to the gain): the pin's `_spawn_cleanup_pin_failures` predicate is 310 lines (sibling: 113) and could decompose into per-property helpers; `call_name` is duplicated verbatim and the git-show teeth scaffold near-duplicated (survey: 0 pairs in the changed files) — a shared teeth helper would prevent a third copy if the sibling plan adds another wiring pin; the module docstring does not yet mention the new pin; `_make_spawn_cleanup` sits under the cc-switch-mode banner (plan-mandated seam).
- The reviewer did not re-run the ~30-minute full suite (rests on the tester's 591/591 at the same tree, consistent with this planner's independent diff verification) and reviewed the transient gate via its logged per-check evidence.
- The exc_info branch remains exercised by no direct test (pre-existing policy carried forward verbatim; the pin asserts its placement, the behavior rides the suite's failure paths).

**Cross-references to prior plans:** none — no prior plan's deferred item is resolved by this plan (checked: bind-hazard chain, model-rewrite, tier-preamble, bare-except, raise-body-size archives).

**Docs:** `doc/test-catalog.html` synced in this plan's commit (planner-owned): new per-test inventory entry, module-row and `_harness.py` row notes, `Last updated` bumps.

**Retire inventory** (Plan Metadata `retire_inventory`, swept post-commit via the user-executed hand-off): the three evidence reports (tester, mega-audit, review), the transient gate, and its two log outputs. No `operator_tools` — nothing owner-run depends on plan-authored scripts.
