# Plan: Raise the PROXY_MAX_BODY_SIZE default from 10 MiB to 32 MiB
**Plan ID:** 2026-12-29-raise-body-size-default
**Created:** 2026-12-29
**Researcher session:** claude-retry-proxy-39 (reachable as 719896)
**Planner session:** planner-2026-12-29-raise-body-size-default (in-process subagent of the researcher; no peer-listing row — the researcher's spawn record holds the address)

<!-- ## Immediate Actions: absent — no role has pending directives; implementation rounds complete, Phase 6 review in progress. -->

## Issue Log

Rows ordered newest-first. New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [remove-10mb-query-size-limit](./tmp/reports/defer-issue-remove-10mb-query-size-limit.json) | Resolved | 2026-12-27 | 2026-12-29 | [tester](./tmp/reports/2026-12-29-raise-body-size-default-tester-2026-12-29.json) |

## Guidance for Coder

**Files to modify:**
- `src/claude_retry_proxy/settings.py`

Lane note: the coder lane is tests/-denied — every `tests/` edit belongs to the tester (Step 2, Step 4), and `./CLAUDE.md` / `./README.md` / `doc/**` belong to the planner (Step 3). The single coder edit is the settings default.

**Step-by-step with verification:** each step below carries checks tagged `(auto)` or `(scripted)`. The coder self-verifies `(auto)` checks and runs provided scripts for `(scripted)` checks. The tester owns the behavioral checks.

## Guidance for Tester

**Tests to create:**
- **Permanent:** a default-value pin for `SETTINGS.max_body_size` in `tests/test_settings.py` — asserts the import-time default is `32 * 1024 * 1024` when `PROXY_MAX_BODY_SIZE` is unset, guarded by a skip when the variable is present in the environment (guards against a developer shell that exports it). Use the file's existing `pass_` / `fail` helpers; place it in the SETTINGS shape test beside the `attr_types` loop. Suggested shape (adapt names to file conventions):
  ```python
  if "PROXY_MAX_BODY_SIZE" not in os.environ:
      if settings.SETTINGS.max_body_size == 32 * 1024 * 1024:
          pass_("max_body_size default is 32 MiB")
      else:
          fail("max_body_size default is not 32 MiB: {!r}".format(
              settings.SETTINGS.max_body_size))
  ```
- **Permanent (modification):** update the 413 envelope test's declared Content-Length bound in `tests/test_error_envelopes.py` (line 164) from `str(10485760 + 1)` to `str(32 * 1024 * 1024 + 1)` — the test advertises a declared length one byte over the cap and relies on the default; under the new default the old value no longer trips the 413 and the request stalls into the inbound read bound instead. No test deletion is involved.
- **Temporary:** none.

**Tests to investigate for retirement:**
- None — the change removes nothing. Three other body-size tests (`tests/test_trace.py:393` area, `tests/test_retry_streaming.py:843`, `tests/test_retry_streaming_concurrency.py:374`) set `PROXY_MAX_BODY_SIZE` explicitly via `extra_env`/env overrides and are unaffected — leave them untouched.

**Retirement procedure:** not applicable (no candidates).

## Summary

**Problem.** The proxy caps request bodies at `PROXY_MAX_BODY_SIZE`, default 10 MiB (`10485760`), answering 413 before contacting upstream. Large Claude Code sessions (big tool results, pasted payloads) legitimately exceed 10 MiB, and the upstream API's documented request limit is 32 MB (owner-stated 2026-12-27 in the deferral; corroborated 2026-12-29 against the claude-api skill's bundled reference, which states the PDF input limit as "32 MB request"). Legitimate requests die at the proxy that upstream would accept.

**Decision (fallback branch of the deferral, settled with the owner 2026-12-29).** Raise the default to `32 * 1024 * 1024` (33554432) and keep the single knob: range stays 1024–100 MiB, the variable stays env-only, no config.json exposure.

**One knob, three semantics (verified against the tree 2026-12-29).** `SETTINGS.max_body_size` feeds: (1) request admission — the 413 sites at `server.py:560` (declared Content-Length) and `forwarder.py:406` (actual body bytes, pre-upstream); (2) the retry-loop error-body discard and the give-up `_read_capped` drain (`forwarder.py:971`, `1009`); (3) the compat 400-complaint matchers (`compat.py:744`, `764`, `879` — an over-cap body is inconclusive, never learned). Raising the default raises all three at once; semantics (2) and (3) are memory/sanity bounds that tolerate the larger value (see Risks).

**Alternatives considered and rejected.**
- Remove the request cap entirely: not a clean delete — the setting must survive for the drain and matcher bounds, so true removal means splitting one setting into a request cap plus an internal bound (a design change touching nine sites across four modules).
- Expose the value in config.json: `/admin/api/switch` writes a tiers-only disk document (`admin_api.py:464`, `disk_config = {"tiers": new_tiers}`), so a config key would be silently dropped on the next hot-switch unless the carry-forward logic (`_CARRIED_MODELS_KEYS` and the disk document) is extended — a design change the owner did not accept for this round.

**Supersession.** This supersedes the decision recorded in the archived plan `plans/2026-10-18-retry-nudge-digest-store.md` ("keep `PROXY_MAX_BODY_SIZE` at its 10 MiB default"): that decision guarded the retry-nudge digest's margin under the cap, which is unaffected (the digest stays far under both values); this change is owner-directed (deferral 2026-12-27). The archived plan is a record and is not edited.

**Out of scope.** config.json exposure (incl. the switch carry-forward change); splitting the setting into request-cap + internal-bound; the compat.py reasoning-learner extraction (separate dormant deferral, `defer-issue-compat-reasoning-extraction.json`, trigger-gated); the stale memory-note link fix (`defer-issue-remove-stale-related-link-policy-memory.json` — routed separately, user-executed out-of-repo edit, no-plan retire path).

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Give-up-path error-body drain memory bound rises 10 → 32 MiB per exhausted retry chain | Transient worker memory on retry exhaustion | The drain stays bounded and finite (`iter_raw` discard + `_read_capped`); accepted as part of the owner decision 2026-12-29 |
| Compat 400-complaint matchers consider bodies up to 32 MiB plausible | Slightly wider matcher window; more bodies parsed | Parsing is total-guarded per the json-ceilings doctrine; over-cap → inconclusive semantics unchanged |
| One test hardcodes the old default (`tests/test_error_envelopes.py:164`) | The 413 test breaks — a declared CL of `10485760 + 1` no longer trips, the request stalls into the inbound read bound | Step 2 re-points the bound to one byte over the new default |
| Nesting slow-path scan CPU scales with the cap (documented 420 ms full-scan at a 9.65 MiB payload; linear → ~1.4 s at 32 MiB), newly reachable for bodies that previously died at the 10 MiB 413 | Per-request worker-thread CPU on max-size bodies | Bounded by the request cap and finite; only bodies about to be parsed are scanned; scaling noted in doc/architecture.html; accepted as part of the owner decision 2026-12-29 (review s2 absorbed) |

## Proposed Changes

1. **Step 1: Raise the PROXY_MAX_BODY_SIZE default to 32 MiB in settings.py** (coder)
   In `src/claude_retry_proxy/settings.py` line 50, exact replacement:
   - old: `        self.max_body_size = _env_int("PROXY_MAX_BODY_SIZE", 10 * 1024 * 1024, 1024, 100 * 1024 * 1024)`
   - new: `        self.max_body_size = _env_int("PROXY_MAX_BODY_SIZE", 32 * 1024 * 1024, 1024, 100 * 1024 * 1024)`
   The accepted range (1024–100 MiB) and the env-var name are unchanged.
   → coder verify (auto): the line at settings.py:50 reads `self.max_body_size = _env_int("PROXY_MAX_BODY_SIZE", 32 * 1024 * 1024, 1024, 100 * 1024 * 1024)`; `git diff` touches no other line of the file.

2. **Step 2: Update the default-pinned 413 test bound and pin the new default** (tester)
   In `tests/test_error_envelopes.py` line 164, exact replacement:
   - old: `        conn.putheader("Content-Length", str(10485760 + 1))`
   - new: `        conn.putheader("Content-Length", str(32 * 1024 * 1024 + 1))`
   Add the permanent default pin to `tests/test_settings.py` per the Guidance for Tester snippet.
   → tester verify: the `payload_too_large (413)` check passes; the new default pin passes when `PROXY_MAX_BODY_SIZE` is unset and skips when set.

3. **Step 3: Sync the three env-var doc rows** (planner)
   - `./CLAUDE.md` line 269 — old: `| \`PROXY_MAX_BODY_SIZE\` | 10485760 | Request body size cap, bytes (1024-100MiB) → 413. Also caps the upstream error body drain on retry exhaustion (give-up path). |` — new: `| \`PROXY_MAX_BODY_SIZE\` | 33554432 | Request body size cap, bytes (1024-100MiB) → 413. Also bounds the upstream error-body drain on retry exhaustion (give-up path) and the compat 400-complaint matchers' over-cap inconclusive bound. |`
   - `./README.md` line 572 — old: `| \`PROXY_MAX_BODY_SIZE\` | \`10485760\` | 1024–100 MiB | Request body size cap (bytes); larger → 413. Also caps the upstream error body drain on retry exhaustion. |` — new: `| \`PROXY_MAX_BODY_SIZE\` | \`33554432\` | 1024–100 MiB | Request body size cap (bytes); larger → 413. Also bounds the upstream error-body drain on retry exhaustion and the compat 400-complaint matchers. |`
   - `doc/configuration.html` lines 419–420 — old: `<tr><td><code>PROXY_MAX_BODY_SIZE</code></td><td class="num">10485760</td><td class="num">1024–104857600</td>` followed by `<td>Request body cap (bytes) → <code>413</code>. Also caps the give-up error-body drain.</td></tr>` — new: same row with `<td class="num">33554432</td>` and the description `<td>Request body cap (bytes) → <code>413</code>. Also bounds the give-up error-body drain and the compat 400-complaint matchers.</td></tr>`
   Archived plans under `plans/` are records — not edited.
   → planner verify (Evidence): a repo grep for `10485760` — excluding the `PROXY_MAX_RESPONSE_SIZE` value `104857600` and archived `plans/` — returns no remaining hit in `./CLAUDE.md`, `./README.md`, `doc/`, or `src/`; the three rows above carry `33554432`.

4. **Step 4: Full suite and spawn-isolation gate** (tester)
   Run `python tests/test_claude_proxy.py` (full suite) and `python scripts/check_spawn_isolation.py`. The doc-anchor checker (`scripts/check_doc_anchors.py`) runs inside the suite and validates the Step 3 HTML edit.
   → tester verify: full suite green with the count re-measured at run time (575 as of the 2026-12-29 baseline; do not copy this figure into any doc); spawn-isolation checker clean; doc-anchor checker clean.

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:**
  - `./CLAUDE.md`
  - `./README.md`
  - `doc/configuration.html`
  - `doc/architecture.html`
- **`.claude/mega-audit-files.json`:** no declared audit locations change in this plan.
- **When:** after the coder finishes Step 1, before the tester round (so the Step 4 suite run validates the final state, doc-anchor gate included). Step 3 has no dependency on tester Step 2; the original "after the tester finishes Step 2" clause would have forced a second tester round.
- **What to sync:** exactly the three rows in Step 3 — the default value and the drain/matcher bound wording. No other doc text carries the 10 MiB body-cap figure (grep-verified 2026-12-29; hits outside the three rows exist only under archived `plans/`, which are records). The deferral report `./tmp/reports/defer-issue-remove-10mb-query-size-limit.json` retires when this plan's Issue Log row reaches Resolved — via the user-executed hand-off, not the planner.

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-29 | Initial plan | Authored from deferral remove-10mb-query-size-limit; analysis in tmp/research/2026-12-29-deferral-analysis.md; fallback branch (32 MiB default, single knob, no config exposure) settled with the owner | — |
| 2026-12-29 | Pre-launch anchor verification + sequencing fix | All cited anchors verified against the tree (settings.py:50, tests/test_error_envelopes.py:164, CLAUDE.md:269, README.md:572, doc/configuration.html:419-420, the nine max_body_size sites, the three env-overriding tests); the 10485760 sweep is clean (three doc rows + one test line; archived plans/ records untouched); Step 3 reordered to run between the coder round and the tester round (no dependency on tester Step 2 — the original clause forced a second tester round) | — |
| 2026-12-29 | Implementation round (coder) | Step 1 landed byte-exact — settings.py:50 default now `32 * 1024 * 1024`, one-hunk diff, no other file touched; report [2026-12-29-raise-body-size-default-coder-2026-12-29.json](./tmp/reports/2026-12-29-raise-body-size-default-coder-2026-12-29.json) build_result: pass, no issues filed, editable install confirmed, fresh ProxySettings() = 33554432 | — |
| 2026-12-29 | Spec revision (/update-plan) + planner Step 3 | No plan-content revision needed (coder report clean, zero issues; report gate PASS); planner Step 3 executed — CLAUDE.md:269, README.md:572, doc/configuration.html:419-420 now carry 33554432 with the drain/matcher wording, residual 10485760 grep clean outside plans/+tmp/; tester round next covering Steps 2+4 | — |
| 2026-12-29 | Implementation round (tester) | SUCCESS — 586/586 passed, 0 failed, 0 skipped (full suite exit 0, spawn-isolation PASS, doc-anchor doc-real-tree-success 11/11); Step 2 landed byte-exact (413 bound → `32 * 1024 * 1024 + 1`; default pin with both env branches verified); report [2026-12-29-raise-body-size-default-tester-2026-12-29.json](./tmp/reports/2026-12-29-raise-body-size-default-tester-2026-12-29.json); Issue Log row remove-10mb-query-size-limit → Resolved | — |
| 2026-12-29 | Review | Verdict "Issues found — non-blocking": 0 Critical, 0 Warning, 4 Suggestion; report [2026-12-29-raise-body-size-default-review-2026-12-29.json](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json); s1 doc-half fixed in-session (architecture.html reworded, doc-anchor re-PASS 284 anchors / 8 files), s2 absorbed (Risks row + linear-scaling note), s3/s4 deferred; hunches confirmed (env rows omit the forwarder.py:971 discard drain — no over-claim; "nine sites" = 8 refs + 1 docstring) | [stale-965mib-body-cap-note](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json) (nesting.py:90 docstring residual → Final Results), [nesting-scan-cpu-scales-with-cap](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json) (absorbed), [pin-guard-presence-vs-unset](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json), [envelope-413-ambient-env-hazard](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json) |
| 2026-12-29 | Phase 6 commit gate — relayed owner approval ACCEPTED | Gate: /update-and-commit Steps 9–10 (archive + commit + consolidation). Guards verified: bundle citation matches the pending gate (plan-id + Steps 9–10); owner's typed order quoted verbatim; untrusted-content warranty present; sender matches the bound address claude-retry-proxy-39. Approval consumed for this plan-id + gate. Carried correction: the tree carries SEVEN plan-owned dirty files (doc/architecture.html, the s1 reword, is the seventh) — Step 9 stages all seven. Verbatim record: | — |

Relayed-approval verbatim record (sender claude-retry-proxy-39, the bound supervisor address; 2026-12-29):

```
Gate cited: plan 2026-12-29-raise-body-size-default, Phase 6 commit approval gate (/update-and-commit Steps 9-10).
Owner order (verbatim): "approve commit"
Warranty: no untrusted content however it arrived — fetched, converted, or relayed through workers or peers — fed this relay; the window is this session since the gate bundle was presented; the researcher verified the bundle's evidence directly before presenting it (Final Results COMPLETED; tester report overall_result SUCCESS, 586/586; review 0 Critical; Issue Log row remove-10mb-query-size-limit Resolved; working tree shows seven dirty files).
```

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext`. Update on every revision.

```json
{
  "plan_id": "2026-12-29-raise-body-size-default",
  "steps": [
    "Step 1: Raise the PROXY_MAX_BODY_SIZE default to 32 MiB in settings.py",
    "Step 2: Update the default-pinned 413 test bound and pin the new default",
    "Step 3: Sync the three env-var doc rows",
    "Step 4: Full suite and spawn-isolation gate"
  ],
  "coder_files": ["src/claude_retry_proxy/settings.py"],
  "tester_files": ["tests/test_error_envelopes.py", "tests/test_settings.py"],
  "doc_files": ["./CLAUDE.md", "./README.md", "doc/configuration.html", "doc/architecture.html"],
  "verification_scripts": [],
  "retire_inventory": [
    "./tmp/reports/2026-12-29-raise-body-size-default-coder-2026-12-29.json",
    "./tmp/reports/2026-12-29-raise-body-size-default-tester-2026-12-29.json",
    "./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 1 | 2026-12-29 |
| steps_changed_since_audit | 0 | 2026-12-29 |
| files_changed_since_audit | 1 | 2026-12-29 |

## Documentation

- Env-var rows updated by Step 3: `./CLAUDE.md`, `./README.md`, `doc/configuration.html`.
- The archived decision in `plans/2026-10-18-retry-nudge-digest-store.md` is superseded by this plan (see Summary); the archive itself is not edited.
- `doc/architecture.html` §nesting carries a dated 2026-10-25 scan benchmark whose largest figure was anchored to "the 9.65 MiB body cap" — a paraphrase the literal-only 10485760 grep missed, caught by the Phase 6 review; reworded 2026-12-29 to "a 9.65 MiB payload" with a linear-scaling note (the `nesting.py:90` docstring mirror is source — residual in Final Results). `doc/trace-log.html` and `doc/operations.html` carry no body-cap mention. The suite's doc-anchor checker validated the Step 3 edit and re-PASSed (284 anchors / 8 files) after the reword.

## Final Results

**Status: COMPLETED** (2026-12-29)

**What was built.** The `PROXY_MAX_BODY_SIZE` default rose from 10 MiB to 32 MiB (`32 * 1024 * 1024`) in `src/claude_retry_proxy/settings.py:50` — one line, range (1024–100 MiB) and env name unchanged, single knob kept. All three knob semantics move together: request admission (413 sites `server.py:560`, `forwarder.py:406`), the give-up error-body drain (`forwarder.py:971`, `1009`), and the compat 400-complaint matchers' over-cap inconclusive bound (`compat.py:744`, `764`, `879`). The default-pinned 413 envelope test was re-pointed to `32 * 1024 * 1024 + 1` and a permanent default pin (env-guarded, both branches verified) landed in `tests/test_settings.py`. Doc rows synced in `./CLAUDE.md`, `./README.md`, `doc/configuration.html`; the Phase 6 review additionally reworded the dated nesting benchmark in `doc/architecture.html` (payload-named referent + linear-scaling note).

**Steps:** all four complete. Step 1 (coder, build pass), Step 2 (tester, byte-exact), Step 3 (planner, executed between rounds — resequenced pre-launch with owner approval), Step 4 (tester: full suite + spawn-isolation + doc-anchor).

**Tests:** full suite **586 passed / 0 failed / 0 skipped** (exit 0); spawn-isolation checker PASS; doc-anchor checker PASS twice (post-Step-3 and post-review-reword: 284 anchors / 8 files). Tester report: [2026-12-29-raise-body-size-default-tester-2026-12-29.json](./tmp/reports/2026-12-29-raise-body-size-default-tester-2026-12-29.json) (overall_result: SUCCESS).

**Review:** verdict "Issues found — non-blocking" — 0 Critical, 0 Warning, 4 Suggestion. Report: [2026-12-29-raise-body-size-default-review-2026-12-29.json](./tmp/reports/2026-12-29-raise-body-size-default-review-2026-12-29.json).

**Issues resolved:** [remove-10mb-query-size-limit](./tmp/reports/defer-issue-remove-10mb-query-size-limit.json) (adopted deferral, Open → Resolved 2026-12-29, tester-verified). Its report retires via the user-executed hand-off (/update-and-commit Step 9.6), not automatically. No other deferred issues belong to this plan; the three unadopted on-disk deferrals (`compat-reasoning-extraction`, `remove-stale-related-link-policy-memory`, `tier-preamble-dedup`) are unrelated and untouched.

**Cross-references to prior plans:** none — the superseded 10 MiB decision in `plans/2026-10-18-retry-nudge-digest-store.md` was a measured decision, not a deferred issue (that plan's deferral, `recursion-guard-residual-sites`, is unrelated nesting-guard work).

**Known caveats (all non-blocking):**
- `src/claude_retry_proxy/nesting.py:90` docstring still reads "420 ms at the 9.65 MiB body cap" — the source-tree mirror of the reworded architecture.html note; the date-stamped measurement itself stays valid. Residual one-line rewording ("at a 9.65 MiB payload") for a future coder touch-up (reviewer s1, doc-half fixed in-session).
- The default pin's env guard tests key presence, not `_env_int`'s unset semantics (`PROXY_MAX_BODY_SIZE=""` takes the skip branch) — reviewer s3, deferred improvement.
- The 413 envelope test's declared bound is subject to an exported `PROXY_MAX_BODY_SIZE` in a dev shell (ambient-env spawn; pre-existing pattern at 10 MiB too) — reviewer s4, deferred improvement.
- Reviewer hunches confirmed: the three env rows omit the between-retry 429/503 discard drain at `forwarder.py:971` (pre-existing wording, no over-claim); the plan's "nine max_body_size sites" counts 8 `SETTINGS.max_body_size` references plus the `compat.py:739` docstring mention.
- Reviewer areas not fully verified (standard limitations): suite/gates taken from the tester report, not re-run; s4 derived by reading, not executed.

**Out of scope (unchanged):** config.json exposure (incl. the switch carry-forward change); splitting the knob into request-cap + internal bound; the dormant compat extraction deferral; the stale memory-note link fix.
