# Plan: Convert the 19 bare `except:` handlers in tests/ to `except Exception:`
**Plan ID:** 2026-12-30-tests-bare-except-hygiene
**Created:** 2026-12-30
**Researcher session:** claude-retry-proxy-39 (reachable as 719896)
**Planner session:** planner-2026-12-30-tests-bare-except-hygiene (self — not in own ListAgents peer listing; researcher resolves replies to this name)

## Issue Log

Rows ordered newest-first. New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [tests-bare-except-hygiene](./tmp/reports/defer-issue-tests-bare-except-hygiene.json) | Resolved | 2026-12-30 | 2026-12-30 | [tester](./tmp/reports/2026-12-30-tests-bare-except-hygiene-tester-2026-12-30.json) |

## Guidance for Coder

**Files to modify:** none — the coder lane is tests/-denied. Every step is tester-owned; the plan has no documentation tasks.

## Guidance for Tester

**Files to modify:**
- `tests/test_admin.py` (1 site), `tests/test_config_keys.py` (1), `tests/test_model_rewrite.py` (2), `tests/test_retry_streaming.py` (6), `tests/test_retry_streaming_concurrency.py` (2), `tests/test_retry_streaming_disconnects.py` (1), `tests/test_retry_streaming_flow.py` (2), `tests/test_retry_streaming_transport.py` (1), `tests/test_trace.py` (3)

**Tests to create:**
- **Permanent:** none — behavior-neutral hygiene; the full suite is the behavioral gate (count re-measured at run time; 586 baseline as of 2026-12-30 at `7b80150`).
- **Temporary:** none — the no-bare-except gate (Step 2) is a scripted check under `./tmp/verification/`, retired with the plan's sweep.

**Tests to investigate for retirement:** none — nothing is removed.

## Summary

**Problem.** 19 bare `except:` handlers across 9 test files (grep-verified 2026-12-30 at HEAD `7b80150` — the deferral's "~19-20" count confirmed exactly; the deferral's tier:157 exclusion is already resolved by plan `2026-12-30-tier-preamble-dedup` Step 4). Bare `except:` catches `SystemExit` and `KeyboardInterrupt` alongside ordinary exceptions; at these sites that is never intended.

**The fix is uniform: every site swaps the single token `except:` → `except Exception:`** — indentation and bodies untouched. Two categories, same edit:

1. **Parse/diagnostic guards with existing pass/fail() bodies (4 sites)** — `tests/test_admin.py:99`, `tests/test_config_keys.py:529` (body is `pass`: a best-effort stderr read after a failed-start probe; its stderr-message assertion is intentionally skipped if the read raises — narrowing only), `tests/test_model_rewrite.py:64`, `tests/test_model_rewrite.py:822`. Nothing is vacated: the deferral's only vacating parse guard (`tests/test_tier_routing.py:157`) was excluded from this inventory and fixed by plan `2026-12-30-tier-preamble-dedup` Step 4, and the four in-scope sites never had vacating guards — the three fail-sites' handlers do not swallow their `fail()` calls because `_harness.fail()` records to `errors` and returns without raising; the fourth is the intentional best-effort pass. These four need only the class narrowed.
2. **Best-effort `proc.stdin.close()` guards (15 sites)** — identical 4-line shape (`try: proc.stdin.close() / except: pass`) inside `finally:` blocks across the five `test_retry_streaming*` files and `test_trace.py` (15 sites total); one deeper-indented instance at `tests/test_retry_streaming_flow.py:246`. Closing a close that may raise stays best-effort; only the class narrows.

**Deliberately out of scope.** Any body change (no new `fail` lines, no returns — the existing bodies are correct); sites outside `tests/`; `except Exception` sites generally (only the bare-form handlers are in scope); behavior-bearing plans.

**Rejected alternatives.** Deleting the stdin-close guards entirely (they guard a real failure mode — closing a dead child's stdin raises); converting to `contextlib.suppress` (a larger diff for zero behavioral gain; `except Exception: pass` is the corpus's dominant idiom); narrowing the stdin-close guards to `except OSError:` (matches `tests/_harness.py`'s `_close_child_stdin` helper idiom but is narrower than this plan's uniform contract — a non-OSError ordinary exception at a site would then crash the runner, so the broader class is the intended best-effort behavior); leaving `except:` with a comment (the token is the defect).

**Doctrine note.** The Step 2 gate was designed after reading `~/.claude/guides/engineering-doctrine.md` (2026-12-30), reconciled against its gate disciplines: satisfiability and non-vacuity (pass state = zero bare handlers across `tests/*.py` with a matched-file count of at least 40 printed as evidence; an empty glob, a missed site, or a future regression in any module — the underscore helpers included — fails the gate), evidence snapshot (the zero-count sweep is a pure worktree property with no base dependency; the numstat collateral anchors to HEAD with the stated pre-commit precondition), and assertion polarity (presence evidence: the built-in detector self-test and the matched-file count; absence evidence: the zero-count scan on parsed AST). The script never references `claude_retry_proxy` or any launch token, so the spawn-isolation corpus classifies it SKIP rather than FAIL (mechanism verified against `scripts/check_spawn_isolation.py`'s LAUNCH/SPAWN token lists 2026-12-30: spawner requires both token families; the gate carries only `subprocess.run` with no launch token) — keep that property when editing the script.

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Proposed Changes

1. **Step 1: Convert the 19 bare `except:` handlers to `except Exception:`** (tester)
   At each of the 19 sites below, replace the single token on the matched line — old: `except:` — new: `except Exception:` — preserving the line's indentation exactly; bodies and all other lines untouched. Sites (line numbers as of HEAD `7b80150`; match by the unique `try:`-context, re-locate by grep if an earlier edit in the same file shifts a line):
   - `tests/test_admin.py:99` — body `fail("Config API response not valid JSON")`
   - `tests/test_config_keys.py:529` — body `pass` (best-effort stderr read)
   - `tests/test_model_rewrite.py:64` — body `fail("Could not parse response JSON")`
   - `tests/test_model_rewrite.py:822` — body `fail("Could not parse response")`
   - `tests/test_retry_streaming_concurrency.py:78`, `:211` — body `pass` (stdin close)
   - `tests/test_retry_streaming.py:108`, `:242`, `:381`, `:510`, `:649`, `:777` — body `pass` (stdin close)
   - `tests/test_retry_streaming_disconnects.py:103` — body `pass` (stdin close)
   - `tests/test_retry_streaming_flow.py:97`, `:246` — body `pass` (stdin close; `:246` deeper-indented)
   - `tests/test_retry_streaming_transport.py:77` — body `pass` (stdin close)
   - `tests/test_trace.py:106`, `:298`, `:455` — body `pass` (stdin close)
   → tester verify (auto): plain `git diff` shows exactly 19 changed lines across 9 files (one per site; `--numstat` totals 19 insertions / 19 deletions); no other line touched.

2. **Step 2: No-bare-except gate, full suite, standalone module runs** (tester)
   Write `./tmp/verification/2026-12-30-tests-bare-except-hygiene-no-bare-except.py` with exactly the contract below and run it from the repo root; then run `python tests/test_claude_proxy.py` (full suite) and each of the nine edited modules standalone.
   Gate contract:
   - Corpus resolution and glob: resolve the repo root from the script's own location (`Path(__file__).resolve().parents[2]` — the script lives at `tmp/verification/<script>`), never from the process cwd. Glob `tests/*.py` — every Python module under tests/, the three underscore helpers (`_harness.py`, `_cli_support.py`, `_compat_support.py`) included, not only the nine edited files: the invariant is corpus-wide (58 files at authoring time: 55 suite modules + 3 helpers).
   - Non-vacuity: assert the glob matched at least 40 files before any zero-assert, and print the matched count in the summary as evidence; an empty or suspiciously small glob is a FAIL (exit non-zero), never a vacuous pass.
   - Read and parse: read each file with `encoding="utf-8-sig"` (BOM-tolerant); a read failure (`OSError`, `UnicodeDecodeError`) is its own distinct evidence line, never conflated with a parse failure. Parse with `ast` catching both `SyntaxError` and `ValueError` as parse-failure evidence lines (exit non-zero — an unparseable file is an infra failure, not a pass).
   - The scan: collect every `ast.ExceptHandler` whose `type` is `None` (a bare `except:`). Assert the corpus-wide total is 0. Additionally assert no handler names `BaseException` — a bare-to-`BaseException` conversion would defeat this plan's purpose while passing a bare-only check.
   - Detector self-test (presence evidence): before scanning, parse an in-script fixture snippet containing a bare `except:` and assert the collector reports exactly one handler from it; if the detector does not fire, the gate fails itself rather than passing vacuously.
   - Evidence and exit: print per-file lines (`PASS <file>: 0 bare` / `FAIL <file>:<line> bare except:` / read- and parse-failure lines) and a final summary carrying the matched-file count; exit non-zero on any offender, any read or parse failure, a matched-file count below the floor, or a failed self-test.
   - Collateral check: `git diff HEAD --numstat -- <the nine edited paths>` must total exactly 19 insertions and 19 deletions. Invoke git via an argument list with `shell=False` and `timeout=60`; check `returncode == 0` — a git failure (or a timeout) is a distinct infrastructure-error FAIL, never a silent 0/0; treat any non-numeric numstat field (binary `-`) as an explicit failure. Preconditions: the gate runs before any commit of the edits (the workflow commits at /update-and-commit, after the gate) and the nine files carry only this plan's edits.
   - Corpus-scan property: the script names no launch token (`claude_retry_proxy`, `claude-retry-proxy`, `PROXY_SERVER`, `CLAUDE_PROXY`) — keep it that way, so `scripts/check_spawn_isolation.py` classifies it SKIP (spawn token without a launch token) and the suite's corpus hook stays clean.
   → tester verify (scripted): gate reports zero bare handlers corpus-wide with per-file PASS lines and the matched-file count in the summary (self-test green); full suite green with the count re-measured at run time (586 baseline as of 2026-12-30 at `7b80150` — do not copy this figure into any doc); numstat 19/19; the nine standalone module runs pass.

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:** none — behavior-neutral hygiene; no doc, catalog, or CLAUDE.md text documents these handlers.
- **`.claude/mega-audit-files.json`:** the file does not exist in this repo (verified 2026-12-30) — no declared audit locations to change.
- **When:** n/a — no documentation tasks.
- **What to sync:** the deferral report `./tmp/reports/defer-issue-tests-bare-except-hygiene.json` retires when this plan's Issue Log row reaches Resolved — via the user-executed hand-off, not the planner. The sibling deferrals (`model-rewrite-sse-boilerplate`, `compat-reasoning-extraction`) are untouched by this plan's resolution.

## Open Questions

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-30 | Initial plan | Authored from deferral tests-bare-except-hygiene (filed same day from the tier-preamble-dedup Phase 6 consult); grep-verified inventory 19 sites / 9 files at HEAD 7b80150 — uniform one-line conversion, no assertion restructures needed | — |
| 2026-12-30 | Mega-audit (pre-implementation) | Verdict "non-blocking": 21 findings (0 High, 5 Medium, 16 Low), none dismissed, all folded — non-vacuity guard (repo-root resolution from the script location; matched-count floor 40 printed in the summary; empty glob = FAIL), glob widened to `tests/*.py` (58 files verified: underscore helpers included, so the teeth claim matches the gate), numstat wired into the exit clause, anchored to HEAD with the pre-commit + plan-only-edits preconditions, git failure/timeout = distinct infra FAIL, non-numeric fields explicit; `utf-8-sig` reads with read-error vs parse-error evidence lines and `ValueError` caught from `ast.parse`; `BaseException` absence asserted; in-script detector self-test added; git call given `timeout=60`; category-1 title corrected ("existing pass/fail() bodies"); stdin-close count corrected (five `test_retry_streaming*` files + `test_trace.py`); the Step 4 attribution reworded — the real reason nothing is vacated is that `_harness.fail()` records without raising, and the deferral's only vacating guard (tier:157) was already fixed by the tier plan; `except OSError:` narrowing documented as considered-and-rejected (the `_close_child_stdin` helper idiom); `.claude/mega-audit-files.json` recorded absent; spawn-isolation SKIP property documented; 586 date stamp corrected to 2026-12-30; metadata step-title synced | [2026-12-30-tests-bare-except-hygiene-mega-audit-2026-12-30.json](./tmp/reports/2026-12-30-tests-bare-except-hygiene-mega-audit-2026-12-30.json) |
| 2026-12-30 | Implementation round (tester) | SUCCESS — 19/19 single-token swaps at the plan's exact sites (`-U0`: one changed line per site, no other line touched; numstat 19/19); gate PASS (58 files matched ≥ floor 40, 0 bare + 0 BaseException corpus-wide, self-test green, spawn-isolation SKIP×2); nine modules 106/106 standalone; full suite 586/586 matching the baseline. No coder round by design (tester-only plan) | [2026-12-30-tests-bare-except-hygiene-tester-2026-12-30.json](./tmp/reports/2026-12-30-tests-bare-except-hygiene-tester-2026-12-30.json) |
| 2026-12-30 | Spec revision (/update-plan) | No in-scope issues — deferral row tests-bare-except-hygiene marked Resolved on the tester report; plan directives unchanged otherwise | — |
| 2026-12-30 | Review | Verdict "Issues found — non-blocking" (plan ready to commit): 0 Critical, 0 Warning, 2 Suggestion — contract fully verified live (19/19 exact swaps, gate re-executed GATE PASS 58 files / 0 bare / 0 BaseException, spawn-isolation 2 SKIP, no site relied on catching SystemExit/KeyboardInterrupt); hunches self-resolved: BaseExceptionGroup/aliased-import detector evasion out-of-contract with zero corpus instances, aggregate numstat sound given the AST zero-bare scan, retire_inventory gap closed by this plan's Final Results, `count_tokens` `(BrokenPipeError, OSError)` divergence deliberate per Summary | [review-dead-noop-branch](./tmp/reports/2026-12-30-tests-bare-except-hygiene-review-2026-12-30.json), [review-scratch-runner-rc](./tmp/reports/2026-12-30-tests-bare-except-hygiene-review-2026-12-30.json) |
| 2026-12-30 | Phase 6 approval gate — relayed owner approval ACCEPTED | Gate: Phase 6 commit approval for this plan-id (sole pending decision, Q1). Origin verified: bound researcher address `claude-retry-proxy-39` (the pipe replied to all session). Bundle citation matches; owner order quoted verbatim; untrusted-content warranty present. Decision: approve `/update-and-commit` Steps 9–10. Open Questions Q1 closed — answered; section removed (closure act). Verbatim record below. | — |

Relayed-approval verbatim record (2026-12-30, Phase 6 commit gate, plan 2026-12-30-tests-bare-except-hygiene — accepted):

````text
[designed-gate relay — Phase 6 approval, plan 2026-12-30-tests-bare-except-hygiene] Citing the bundle you presented at this gate (19/19 verified swaps; gate green corpus-wide; suite 586/586 + 106/106 standalone; review non-blocking 0 Critical / 0 Warning with 2 dismissed Suggestions; deferral Resolved; retire_inventory 7 artifacts). The owner typed, verbatim: "approve commit" — proceed with /update-and-commit Steps 9-10 (archival + single plan commit + consolidation). Warrant: no untrusted content — fetched, converted, or relayed through workers or peers — fed this relay; my window since your bundle presentation contained only durable repo artifacts (tester/review reports, plan sections), and the order is quoted as typed, not paraphrased. Reminder: the deletion/retire hand-offs remain user-executed; the push stays with the owner. Report back the commit SHA and durable-record pointers at completion.
````

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext`. Update on every revision.

```json
{
  "plan_id": "2026-12-30-tests-bare-except-hygiene",
  "steps": [
    "Step 1: Convert the 19 bare `except:` handlers to `except Exception:`",
    "Step 2: No-bare-except gate, full suite, standalone module runs"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/test_admin.py",
    "tests/test_config_keys.py",
    "tests/test_model_rewrite.py",
    "tests/test_retry_streaming.py",
    "tests/test_retry_streaming_concurrency.py",
    "tests/test_retry_streaming_disconnects.py",
    "tests/test_retry_streaming_flow.py",
    "tests/test_retry_streaming_transport.py",
    "tests/test_trace.py"
  ],
  "doc_files": [],
  "verification_scripts": ["./tmp/verification/2026-12-30-tests-bare-except-hygiene-no-bare-except.py"],
  "retire_inventory": [
    "./tmp/reports/2026-12-30-tests-bare-except-hygiene-tester-2026-12-30.json",
    "./tmp/reports/2026-12-30-tests-bare-except-hygiene-mega-audit-2026-12-30.json",
    "./tmp/reports/2026-12-30-tests-bare-except-hygiene-review-2026-12-30.json",
    "./tmp/verification/2026-12-30-tests-bare-except-hygiene-no-bare-except.py",
    "./tmp/verification/2026-12-30-tests-bare-except-hygiene-run-suite.py",
    "./tmp/verification/2026-12-30-tests-bare-except-hygiene-suite.log",
    "./tmp/verification/2026-12-30-tests-bare-except-hygiene-suite.status"
  ],
  "repo_mode": "Public",
  "document_overrides": []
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

- No documentation changes: behavior-neutral test hygiene; no doc, catalog, or CLAUDE.md text documents exception-handler forms in tests/.
- The deferral's tier:157 exclusion note is historical (that site was already fixed by `2026-12-30-tier-preamble-dedup` Step 4); this plan's scope is the remaining 19 sites.

## Final Results

**Status: COMPLETED** (2026-12-30)

**What was built.** All 19 bare `except:` handlers across the nine planned test files converted to `except Exception:` — single-token swaps only, indentation and bodies untouched (verified: `git diff HEAD -U0` exactly 19 changed lines, one per site; numstat 19/19; no other tracked file changed). The Step 2 gate (`tmp/verification/2026-12-30-tests-bare-except-hygiene-no-bare-except.py`) written per contract and green: 58 files matched (floor 40; underscore helpers included), 0 bare + 0 `BaseException` handlers corpus-wide, detector self-test green, numstat collateral 19/19, spawn-isolation checker SKIP×2 / 0 fail.

**Test results.** Full suite 586/586 (0 failed, 0 skipped — matches the 2026-12-30 baseline at `7b80150`); the nine edited modules pass standalone (106/106 summed). No tests created, none retired (nothing obsolescent — "No test obsolescence identified" held).

**Issues resolved.** The adopted deferral [tests-bare-except-hygiene](./tmp/reports/defer-issue-tests-bare-except-hygiene.json) — resolved by this plan; its report retires via the user-executed hand-off at `/update-and-commit` Step 9.6. Sibling deferrals `model-rewrite-sse-boilerplate` and `compat-reasoning-extraction` remain open on disk, untouched by this plan (not this plan's rows).

**Reviewer.** Verdict "Issues found — non-blocking" (plan ready to commit): 0 Critical, 0 Warning, 2 Suggestion — a dead no-op branch in the gate script and the scratch runner's `wait()` ignoring the recorded rc; both dismissed (the gate script and the scratch runner are transient artifacts retiring with this plan's sweep; see [review report](./tmp/reports/2026-12-30-tests-bare-except-hygiene-review-2026-12-30.json)). Reviewer-verified behavior-neutrality: no site relied on catching `SystemExit`/`KeyboardInterrupt` (`_harness.fail` records without raising; `_read_child_stderr` swallows its own errors).

**Known caveats.** The gate's `BaseException` detector matches direct names only (`BaseExceptionGroup` or aliased imports would evade it) — outside this plan's contract, zero instances in the corpus; the corpus invariant (0 bare handlers in `tests/*.py`) is the durable gate, re-runnable on demand via the script above. The 15 stdin-close guards use the uniform `except Exception` rather than `test_retry_streaming_count_tokens.py`'s narrower `(BrokenPipeError, OSError)` tuple — deliberate (plan Summary, rejected-alternatives).

**Deferred issues.** None remain deferred by this plan: the adopted deferral is Resolved (above). No other deferral was adopted.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|---------------|------------|
| 2026-12-30-tier-preamble-dedup | tests-bare-except-hygiene — corpus-wide bare-`except:` hygiene in tests | Converted all 19 remaining bare `except:` handlers to `except Exception:` (this plan Steps 1–2); the deferral report retires at this plan's commit hand-off |
