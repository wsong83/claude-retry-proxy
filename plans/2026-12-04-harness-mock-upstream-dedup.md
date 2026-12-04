# Plan: Consolidate the four mock-upstream builders in tests/_harness.py into one parameterized builder

**Plan ID:** 2026-12-04-harness-mock-upstream-dedup
**Created:** 2026-12-04

<!-- ## Immediate Actions: absent from initial plans. Populated by /update-plan for revised plans, replaced (not accumulated) on each revision. Contains per-role action-only directives (no rationale) telling agents what to do next. Agents read the full plan for context. -->

## Issue Log

Rows ordered newest-first (latest issues at top). New issues are prepended; resolved issues stay in place with updated status.

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [doc-catalog-guidance-claim-stale](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-tester-2026-12-04.json) | Resolved | 2026-12-04 | 2026-12-04 | planner |

## Guidance for Coder

None. Test-file changes are tester-lane exclusively; no coder steps.

## Guidance for Tester

**Files to modify:**
- `tests/_harness.py` — all edits land here

No consumer file is edited: the three public builder names and signatures are preserved (frozen surface, verified at pin `ccdeea2`). Verified consumers: `_start_mock_upstream` ← `tests/test_admin_switch.py:16`, `tests/test_cli.py:33`; `_start_mode_mock_upstream` ← `tests/test_retry_streaming_disconnects.py:15`; `_start_streaming_mock_upstream` has no external importers (reached only through `_start_admin_proxy` / `_start_mode_proxy`).

**Tests to create:**
- **Permanent:** none — this plan moves and deduplicates harness machinery; no test's coverage changes.
- **Temporary:** none.

**Tests to investigate for retirement:**
- None known. Tester may identify candidates during the work.

**Retirement procedure:** For each candidate, verify the test exercises code being removed/changed. If obsolete: delete and note in session report. If still valid: document why in session report.

**Step-by-step with verification:** the step below carries the literal replacement text; run the planner-authored gate script for the `(scripted)` check and the full suite for the behavioral check.

## Summary

**Problem.** `tests/_harness.py` (2,045 lines, over the 1,500 test threshold) contains four mock-upstream server builders that repeat the same record-and-serve skeleton:

| Builder | Lines (at pin `ccdeea2`) | Response policy | Recorded `info` keys |
|---|---|---|---|
| `make_handler` (inline in the proxy-startup helper) | 962–988 | canned echo-model 200 JSON | body, api_key, headers |
| `_start_mock_upstream` | 1136–1166 | **the same canned echo JSON, near-verbatim** (differs only in bare `except:` vs `except Exception:`) | body, api_key, headers |
| `_start_streaming_mock_upstream` | 1171–1204 | fixture-driven `handler_fn(handler, info)`, HTTP/1.0 close-delimited | + path, authorization |
| `_start_mode_mock_upstream` | 1400–1433 | responder-driven `responder(info) -> (status, content_type, body)` | + path, authorization, anthropic_beta |

Two of the four are byte-level duplicates of the same ~27 lines. Every future mock variant forks another copy.

**Approach.** One parameterized handler builder (`_mock_upstream_handler`) plus one extracted echo responder (`_echo_model_responder`); the four public builders remain as thin wrappers so every consumer import keeps working unchanged. This is the same test-side-consolidation genus as plan `2026-11-26-consolidate-trace-helpers` (parity gate + verbatim move), applied to the mock-server family.

**Accepted deltas (pinned):**
1. The two echo sites' recorded `info` dicts gain `path`, `authorization`, `anthropic_beta` keys, and the streaming site's `info` gains `anthropic_beta` (additive; consumers index keys, never compare whole dicts — gated in Step 3).
2. The echo sites' responses gain an explicit `Content-Length` header (the mode site already sent one). Invisible to assertions: the proxy's buffered paths synthesize their own `Content-Length`, and no test reads upstream-sent response headers (gated in Step 3).
3. The echo sites' bare `except:` becomes `except Exception:` (behavioral corner: SystemExit/KeyboardInterrupt during the echo `json.loads` — not a real path; `json.loads` raises only ValueError-family/RecursionError).
4. Zero-length request bodies record `b""` instead of `b"{}"` at the two echo sites (both parse to "unknown" model downstream; gated in Step 3).

**Out of scope:** the four canned-response bodies stay as they are (the simple echo at the two echo sites, `_mode_default_responder` at the mode site — they differ deliberately and each is now defined exactly once); no production code; no test moves; the admin seam (`test_admin_html_status.py` importing JS-extraction helpers from `test_admin_html.py`) is a different, unrelated seam (same exclusion as the trace-helpers plan).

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
| A consumer asserts a whole recorded-request dict (not individual keys) | Red test after the additive info keys land | Step 3's gate greps for whole-dict assertions before the suite runs; any hit is re-pointed to key indexing in the same round |
| A test pins the echo response's missing `Content-Length` or the `b"{}"` empty-body record | Red test after the unified builder lands | Step 3's gate greps for both; a hit means the delta is NOT acceptable — stop and surface to the planner instead of weakening the test |
| The inline `make_handler` site has closure semantics the unified builder breaks | Requests recorded into the wrong list | The builder receives `requests_received` as an argument, preserving the per-vendor closure exactly; suite green is the check |

## Proposed Changes

Each step includes verification checks tagged with confidence (see Prime Directive 4).
`(auto)` = mechanical, coder self-verifies. `(scripted)` = deterministic multi-step, coder runs provided script.
Every step must have at least one verification check executable by its owner. Steps MUST use this numbered-list format exactly.

All line anchors are at pin `ccdeea209cfd9b6d1ca496ebcf6bc3c35f2a312f`. If HEAD has moved, re-locate by the quoted anchors (function names and first/last body lines), never by line number alone.

1. **Step 1 (tester): Add the unified builder and the shared echo responder to `tests/_harness.py`.**
   Insert the two new top-level defs immediately before `_start_mock_upstream`'s `def` line (1136 at pin), with two blank lines separating them from `_bind_mock_server`'s tail above, from each other, and from `_start_mock_upstream` below:

   ```python
   def _echo_model_responder(info):
       """Default canned response: 200 JSON echoing the request's model."""
       try:
           model = json.loads(info["body"]).get("model", "unknown")
       except Exception:
           model = "unknown"
       body = json.dumps({
           "id": "ok",
           "type": "message",
           "model": model,
           "content": [{"text": "response"}]
       }).encode()
       return 200, "application/json", body


   def _mock_upstream_handler(req_list, responder=None, streamer=None):
       """The one mock-upstream handler class for every harness server.

       Exactly one of responder/streamer may be given; both None selects the
       canned echo (`_echo_model_responder`). Every request is appended to
       req_list with the unified info dict (path, body, api_key,
       authorization, anthropic_beta, headers) and served over HTTP/1.0 —
       the protocol all four predecessor builders used.
       """
       class MockHandler(http.server.BaseHTTPRequestHandler):
           protocol_version = "HTTP/1.0"

           def do_POST(self):
               content_len = int(self.headers.get("Content-Length", 0))
               body = self.rfile.read(content_len) if content_len > 0 else b""
               info = {
                   "path": self.path,
                   "body": body,
                   "api_key": self.headers.get("x-api-key", ""),
                   "authorization": self.headers.get("authorization", ""),
                   "anthropic_beta": self.headers.get("anthropic-beta", ""),
                   "headers": _record_request_headers(self.headers),
               }
               req_list.append(info)
               if streamer is not None:
                   streamer(self, info)
                   return
               if responder is None:
                   status, content_type, resp_body = _echo_model_responder(info)
               else:
                   status, content_type, resp_body = responder(info)
               self.send_response(status)
               self.send_header("Content-Type", content_type)
               self.send_header("Content-Length", str(len(resp_body)))
               self.end_headers()
               self.wfile.write(resp_body)

           def log_message(self, format, *args):
               pass
       return MockHandler
   ```

   → tester verify (auto): `_echo_model_responder` and `_mock_upstream_handler` are defined once each in `tests/_harness.py`; the builder's `do_POST` carries exactly one `req_list.append`.
   → tester verify (scripted): gate script step-1 section passes (see Step 3 for the script contract).

2. **Step 2 (tester): Re-point the four sites and delete the duplicated bodies.**
   All edits in `tests/_harness.py`, anchors at pin `ccdeea2`:

   - **Site 1 — inline `make_handler` (962–990).** Delete the whole `def make_handler(req_list): ...` block (from its `def` line through `return MockHandler`, 962–988) and replace line 990's `MockHandler = make_handler(requests_received)` with:
     ```python
     MockHandler = _mock_upstream_handler(requests_received)
     ```
   - **Site 2 — `_start_mock_upstream` (1136–1166).** Replace lines 1138–1166 (the whole nested class through `return server`) with:
     ```python
     server = _bind_mock_server(_mock_upstream_handler(req_list), port)
     thread = threading.Thread(target=server.serve_forever, daemon=True)
     thread.start()
     time.sleep(0.1)
     return server
     ```
     The public name and signature are unchanged (verified consumers: `tests/test_admin_switch.py:16`, `tests/test_cli.py:33` — the disconnects file imports the mode builder, not this one).
   - **Site 3 — `_start_streaming_mock_upstream` (1171–1204).** Replace lines 1182–1204 (the whole nested class through `return server`) with:
     ```python
     server = _bind_mock_server(_mock_upstream_handler(req_list, streamer=handler_fn), port)
     thread = threading.Thread(target=server.serve_forever, daemon=True)
     thread.start()
     time.sleep(0.1)
     return server
     ```
     (`handler_fn` keeps receiving `(handler, info)`; its `info` gains the additive `anthropic_beta` key.)
   - **Site 4 — `_start_mode_mock_upstream` (1400–1433).** Replace lines 1407–1433 (the whole nested class through `return server`) with:
     ```python
     server = _bind_mock_server(_mock_upstream_handler(req_list, responder=responder), port)
     thread = threading.Thread(target=server.serve_forever, daemon=True)
     thread.start()
     time.sleep(0.1)
     return server
     ```
     Pre-check resolved at intake (pin `ccdeea2`): `_start_mode_proxy:1496` resolves missing vendors via `responders.get(vendor_name, _mode_default_responder)` — the default applies to missing keys, not to `None` values — and no test passes an explicit `None` responder (grep-verified), so `None` never reaches this builder. Pass `responder` through unchanged; the unified builder's `responder=None` → echo path stays unreachable from this site. Sole external caller: `tests/test_retry_streaming_disconnects.py:359` passes an explicit responder.

   → tester verify (auto): `grep -c "def make_handler" tests/_harness.py` returns 0; the three `_start_*` names are still defined with unchanged signatures; `grep -c "def log_message" tests/_harness.py` returns 1 (was 4 — all four were mock copies; no non-mock copy exists at pin).
   → tester verify (scripted): gate script step-2 section passes.

3. **Step 3 (tester): Run the parity gate, then the full suite.**
   The planner authors `./tmp/verification/2026-12-04-harness-mock-upstream-dedup-gate.py` (stdlib-only, run as plain `python` from the repo root — never `-I`, per the gate-scripts memory). The gate asserts, printing one line per check:
   - the echo JSON literal (`"id": "ok"`) occurs exactly once in `tests/_harness.py` (was 2);
   - `def make_handler` occurs 0 times; `_start_mock_upstream`, `_start_streaming_mock_upstream`, `_start_mode_mock_upstream` each occur exactly once as a `def`;
   - `def log_message` occurs exactly 1 time inside mock handlers (was 4);
   - no whole-dict assertion on recorded requests: `grep -n '== {"body"\|== {\'body\'' tests/*.py` is empty;
   - no test pins the unified deltas: `grep -rn "Content-Length" tests/*.py` shows no assertion on *upstream-sent* response headers, and `grep -rn 'b"{}"' tests/*.py` shows no assertion on recorded empty bodies — any hit is a STOP condition (surface to the planner; do not weaken the test).
   → tester verify (scripted): `python ./tmp/verification/2026-12-04-harness-mock-upstream-dedup-gate.py` exits 0.
   → tester verify: `python tests/test_claude_proxy.py` exits 0 (full suite green — this is the behavioral check that the consolidation changed nothing observable).

## Guidance for Planner

Documentation tasks you will execute yourself (not the coder):

- **Files to modify:** none. <!-- UPDATED 2026-12-04: tester found the catalog DOES list the two public wrappers (test-catalog.html harness table, `_start_mock_upstream(port, req_list)` and `_start_mode_mock_upstream(port, req_list, responder)`) — the original "lists none" claim was wrong. Both signatures are preserved by this plan, so the entries remain accurate and no doc edit is required; the three renamed/deduplicated internals (`make_handler`, the two new `_echo_model_responder`/`_mock_upstream_handler`) are absent from the catalog as originally claimed. --> The catalog's harness table in `doc/test-catalog.html` lists the two public wrappers — their signatures are preserved, so those entries stay accurate as-is; CLAUDE.md and README do not enumerate harness helpers. Verify with a grep for the four builder names across `doc/` and `CLAUDE.md` before closing.
- **`.claude/mega-audit-files.json`:** no declared list exists in this repo; nothing to update.
- **When:** after the tester round completes (Phase 6 reconciliation).
- **What to sync:** nothing expected; if the grep in Files-to-modify finds a hit, sync that mention and note it in History.

## History

One row per event (spec revision / mega-audit / review / implementation round). Conclusion = one-sentence outcome or what changed. Dismissed = compact dismissed-findings list for the reviewer — verbatim issue slugs linked as `[<slug>](<report-path>)`, no prose-only entries. Link to report files; never restate findings inline.

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-04 | Initial plan | Drafted by the researcher session per 2026-12-04 decision D1 (R1 harness mock-upstream dedup), from the verified 2026-12-03 size survey (C4-consistent duplication evidence at pin `ccdeea2`) | — |
| 2026-12-04 | Intake revision (planner) | Consumer-set error fixed (the disconnects file imports the mode builder, not `_start_mock_upstream`); Files to modify narrowed to `tests/_harness.py` (signatures preserved — verified); Site-4 `responder=None` pre-check resolved by measurement (no explicit-`None` caller); insertion anchor and deletion ranges pinned to measured lines; gate script authored and RED-calibrated (7 FAIL on not-yet conditions, 6 PASS on invariants, exit 1 at pin `ccdeea2`) | — |
| 2026-12-04 | Tester round (exit 0) | SUCCESS — 565/565 passed, 0 skipped; parity gate 13/13 (RED→GREEN confirmed, script unedited); `tests/_harness.py` +58/−93; steps executed byte-for-byte plus one in-file docstring sync (streaming wrapper's info-key list now names `anthropic_beta`, matching accepted delta 1); [report](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-tester-2026-12-04.json). No coder round in this plan — substitute build evidence: gate GREEN + full suite exit 0 | — |
| 2026-12-04 | Spec revision (/update-plan) | `documentation_discrepancies` prose mention converted to Issue Log row `doc-catalog-guidance-claim-stale` and fixed in place (Guidance for Planner corrected — catalog does list the two public wrappers; signatures preserved so entries stay accurate, no doc edit); counters updated (issues_resolved_since_audit 1) | — |
| 2026-12-04 | Review (Phase 6) | 0 Critical / 0 Warning / 4 Suggestions — verdict "Ready to commit"; parity assessment found no defect (every functional difference vs. the four deleted bodies is accounted for by the four pinned deltas); [report](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json) | [suggestion-design-docstring-one-of-claim](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json), [suggestion-correctness-none-responder-echo](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json), [suggestion-readability-mode-docstring-stale](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json), [suggestion-readability-blank-line-stacks](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json) |

## Plan Metadata

Fenced ```json block — the machine contract read by `parsePlanContext` (JSON-first, regex fallback). **Update it on every revision.**

```json
{
  "plan_id": "2026-12-04-harness-mock-upstream-dedup",
  "steps": ["Step 1 (tester): Add the unified builder and the shared echo responder to tests/_harness.py", "Step 2 (tester): Re-point the four sites and delete the duplicated bodies", "Step 3 (tester): Run the parity gate, then the full suite"],
  "coder_files": [],
  "tester_files": ["tests/_harness.py"],
  "doc_files": [],
  "verification_scripts": ["./tmp/verification/2026-12-04-harness-mock-upstream-dedup-gate.py"],
  "retire_inventory": ["./tmp/reports/2026-12-04-harness-mock-upstream-dedup-tester-2026-12-04.json", "./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json", "./tmp/verification/2026-12-04-harness-mock-upstream-dedup-gate.py"],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 1 | 2026-12-04 |
| steps_changed_since_audit | 0 | 2026-12-04 |
| files_changed_since_audit | 0 | 2026-12-04 |

## Documentation

Consumed from the project during drafting: `tmp/reports/2026-12-03-size-survey-handover.md` (survey claims C1–C10, verified), `tmp/research/2026-12-03-proxy-track-split-reuse-research.md` (R1 findings, §2), `tests/_harness.py` at pin `ccdeea2` (all four builder bodies read verbatim), `plans/2026-11-26-consolidate-trace-helpers.md` (the precedent this plan mirrors), and the refactor-split guidance's test-side consolidation rules.

## Final Results

**Status: COMPLETED (2026-12-04).**

### What was implemented

The four mock-upstream handler builders in `tests/_harness.py` consolidated into one parameterized builder `_mock_upstream_handler(req_list, responder=None, streamer=None)` plus the shared `_echo_model_responder(info)`; the three public builders remain as thin wrappers with byte-identical signatures (frozen surface verified: `test_admin_switch.py:16`, `test_cli.py:33` → `_start_mock_upstream`; `test_retry_streaming_disconnects.py:15` → `_start_mode_mock_upstream`; streaming wrapper internal-only). Net diff `tests/_harness.py` +58/−93. All four behavior deltas landed exactly as pinned in Summary; the tester additionally synced the streaming wrapper's docstring info-key list (accepted delta 1). Steps executed byte-for-byte per the plan's literal replacement text.

### Verification

- **Parity gate** `./tmp/verification/2026-12-04-harness-mock-upstream-dedup-gate.py`: RED→GREEN confirmed with the script unedited between runs (pre-change 7 FAIL / 6 PASS at pin `ccdeea2`; post-change 13/13, exit 0).
- **Full suite:** `python tests/test_claude_proxy.py` — 565 passed / 0 failed / 0 skipped, exit 0 (the behavioral check that the consolidation changed nothing observable).
- **Phase 6 review:** 0 Critical / 0 Warning / 4 Suggestions — verdict "Ready to commit"; the reviewer's parity assessment found no defect (all four deleted bodies compared verbatim against the unified builder). [Review report](./tmp/reports/2026-12-04-harness-mock-upstream-dedup-review-2026-12-04.json).
- No coder round exists (tester-only plan); substitute build evidence (gate GREEN + suite exit 0) is recorded in the History row per the Phase 6 tolerance.

### Issues resolved

- `doc-catalog-guidance-claim-stale` — Resolved (planner, 2026-12-04): Guidance for Planner corrected in place; `doc/test-catalog.html`'s entries for the two public wrappers remain accurate because both signatures are preserved — no doc edit required.

### Documentation reconciliation

Doc sweep (changed identifiers × doc surfaces, docstrings, archived plans): the catalog's two wrapper entries are signature-accurate; `make_handler` appears only inside an archived plan quoting the then-current code (historical record, untouched); the two new names appear in no doc surface; CLAUDE.md and README enumerate no harness helpers. **No doc changes required.**

### Deferred issues

None adopt into this plan — no deferred rows exist in the Issue Log. Four standalone deferral envelopes filed 2026-12-04 by the researcher session remain open on disk (presence = open), none linked to this plan: `defer-issue-psutil-cli-pid-liveness-kill.json`, `defer-issue-compat-reasoning-extraction.json`, `defer-issue-remove-stale-related-link-policy-memory.json`, plus pending cross-repo delivery `pending-defer-add-dedup-check-to-refactor-split-survey.json` (target: refactor-split survey tooling — delivered by `/update-and-commit` Step 9.9a).

### Known caveats (non-blocking)

Reviewer Suggestions (deferred improvements, Dismissed cell of the History row): the unified builder's "exactly one of responder/streamer" docstring claim is unenforced (streamer wins silently); an explicit `None` responder (`responders={'p': None}`) would now serve a 200 echo where it used to raise TypeError — latent only, no current caller; `_start_mode_mock_upstream`'s docstring still lists four info keys while recording six — staleness predates this plan (already stale at pin), highlighted by this round's streaming-docstring sync; pre-existing 3–4 blank-line stacks near the edited defs left as found. Reviewer hunches (unverified, recorded): codebase-wide consolidation remains partial (test-local echo handlers in `test_retry_streaming_concurrency.py`, `test_tier_routing.py`, `test_response_headers.py`, `test_retry_streaming.py`, `test_trace.py` — the pending survey-check delivery addresses the detection gap); pre-existing Windows SO_REUSEADDR risk at the `caller_owns_ports` branch (raw `ThreadingHTTPServer` instead of `_MockHTTPServer`; line unchanged by this diff — unverified, out of scope); `_echo_model_responder`/`_mode_default_responder` near-duplication is plan-declared; the silent-preference/silent-None paths lack direct test coverage. Coverage limit: recorded-info consumers were checked by targeted greps, not read site-by-site (~560 sites).
