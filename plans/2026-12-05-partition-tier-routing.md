# Plan: Partition tests/test_tier_routing.py into feature-area test files

**Plan ID:** 2026-12-05-partition-tier-routing
**Created:** 2026-12-05

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [step2-lane-boundary-denied](./tmp/reports/2026-12-05-partition-tier-routing-step2-lane-boundary-denied.json) — Step 2 (coder round) unexecutable: the coder lane is denied all writes under `tests/` (`Edit(./tests/**)` in `coder.settings.json`) | Resolved | 2026-12-05 | 2026-12-05 | [tester](./tmp/reports/2026-12-05-partition-tier-routing-tester-2026-12-05-2.json) |
| 2026-12-30-tier-preamble-dedup cross-reference — the shared-inline-code deduplication / shape plan proposed in the Summary (53 duplicated ≥5-line blocks; headline: the 15-line tier-config preamble verbatim in 9 tests across 3 clusters) | Resolved | 2026-12-30 | 2026-12-30 | plan 2026-12-30-tier-preamble-dedup — the follow-up shape plan itself: preamble extracted as Steps 1-3 (re-surveyed 9 to 11 sites at HEAD 2447053); both filed review suggestions adopted as Step 4 and verified; the three hunches weighed (const-lists row accurate-as-is; cat-1 h3 already reworded; standalone order-independence evidenced by full module runs) |

Resolved by tester round 2 after the 2026-12-05 spec revision (History row 3)
re-routed Step 2 coder → tester follow-up round: the three re-points applied
verbatim (3-line / 3-hunk docstring-only diff), post-Step-2 suite 566/566 at
exit 0, gate 54/54.

## Guidance for Coder

No coder round in this plan. Step 1 is tester-executed (the partition is a
sim-route move, the five-partition precedent), and Step 2's three docstring-only
re-points (in two other test modules, folded into this plan by user decision
2026-12-05 — the mega-audit's three-lens corroboration extended the original two
to three) execute in a **tester follow-up round**: the round-1 coder round proved
the coder lane settings-denied on `tests/` writes (Issue Log row 1; History row
3), so the re-points route to the tester lane, which owns `tests/**`. The
byte-verbatim discipline below governs the tester's move and the machinery.
Byte-verbatim discipline: every moved member is moved
byte-for-byte — no reformatting, no docstring edits inside moved bodies, no
import hoisting. The only shape edits anywhere are: the four import blocks
(derived, pinned), the kept file's `ALL_TESTS` restructure (chained), the kept
file's module docstring reword (partition-induced staleness — declared
override), the three new files' docstrings/consts/footers (new-file text,
pinned), and Step 2's three one-substring docstring re-points.

### Move Inventory

Source: `tests/test_tier_routing.py` at HEAD `618912e` — 2,087 raw lines,
**26 tests, zero top-level helpers** (all sharing routes through `_harness`;
18 names imported), plain-List `ALL_TESTS` (26 pairs, L2056–2083), `__main__`
footer (L2086–2087), docstring L1–5, import block L7–38.

**Kept — `tests/test_tier_routing.py`** (6 tests, def order, member spans
HEAD-exact): `test_tier_routing_basic` L47–96, `test_tier_routing_all_tiers`
L105–148, `test_model_resolution_reverse_lookup` L157–195,
`test_model_resolution_pattern_match` L204–241,
`test_model_resolution_unknown_rejected` L250–301,
`test_model_resolution_none_rejected` L310–340. Riding banners above each
(pinned by HEAD span, extracted from HEAD by gate and generator — never
transcribed): L43–45, L101–103, L153–155, L200–202, L246–248, L306–308.

**New — `tests/test_model_rewrite.py`** (9 tests, def order):
`test_response_model_rewrite` L349–386,
`test_response_model_rewrite_streaming` L395–465,
`test_response_model_rewrite_streaming_non_message_start` L474–561,
`test_response_model_rewrite_streaming_ping_first` L570–663,
`test_response_model_rewrite_malformed_leading_event` L672–757,
`test_response_model_rewrite_nonobject_message_start` L766–866,
`test_response_model_rewrite_scan_budget_exhausted` L875–944,
`test_two_tiers_same_model_same_provider` L953–1093,
`test_response_model_rewrite_upstream_model` L1102–1161. Riding banners:
L345–347, L391–393, L470–472, L566–568, L668–670, L762–764, L871–873,
L949–951, L1098–1100. Internal comment runs inside member spans
(L401, L410, L414, L442, L451, L457, L495, L532, L539–540, L632, L854–855,
L888–889, L1028, L1051, L1060, L1116, L1149) ride verbatim with their
enclosing members — no separate pinning.

**New — `tests/test_error_envelopes.py`** (4 tests, def order):
`test_non_object_body_rejected` L1174–1228 (riding **composite block**
L1164–1172: 9 contiguous comment lines, banner+prose — pinned as one block;
blank L1173; def L1174), `test_error_envelope_shape` L1428–1558 (internal
runs L1483–1487, L1490–1491, L1496, L1510–1513, L1545–1548 ride inside),
`test_unrecognized_model_injection_safe` L1561–1615,
`test_get_v1_models_404_envelope` L1618–1675. **No riding blocks** above the
last three (verified — nothing between the spans).

**New — `tests/test_nesting_limit.py`** (7 tests, def order):
`test_nesting_limit_client_body` L1231–1371,
`test_nesting_limit_leading_close_body` L1374–1425,
`test_nesting_limit_buffered_response_body` L1678–1736,
`test_nesting_limit_admin_body` L1739–1813,
`test_nesting_limit_sse_first_event_forwarded` L1816–1899,
`test_nesting_limit_response_transform` L1902–1966,
`test_nesting_limit_response_body_capture` L1969–2053. Internal run L1252
rides inside the first. **No riding blocks** above any of the seven (the
source has no banner separators after L1172).

### Derived Imports (gate-pinned, exact — both directions)

Derivation rule: per-file union of member-body name references against the
HEAD `_harness` import set (18 names), plus stdlib/`claude_retry_proxy.nesting`
references, **plus `run_cli` for the footer in all four files** (zero test
bodies call it — the footer-only trap; the derivation is footer-aware and
keyed on file kind). Style: stdlib imports single-line alphabetical
(`http, json, os, ...` as used), then `from _harness import (` parenthesized
one-name-per-line in sorted (ASCII) order — underscore names sort before
lowercase — then `from claude_retry_proxy.nesting import
MAX_JSON_NESTING_DEPTH` (nesting file only), then the kept file's three
chained-const imports.

- **kept:** harness `fail, find_free_port, pass_, run_cli,
  _send_proxy_request, _setup_tier_routing_test`; stdlib `json`; chained
  `from test_model_rewrite import MODEL_REWRITE_TESTS` /
  `from test_error_envelopes import ERROR_ENVELOPE_TESTS` /
  `from test_nesting_limit import NESTING_LIMIT_TESTS` (placed after the
  `_harness` block, in chain order).
- **test_model_rewrite.py:** harness `_create_test_config, _create_test_keys,
  _mode_tiers, _parse_sse_frames, _send_proxy_request,
  _send_proxy_request_stream, _setup_tier_routing_test, _sse_frames_with_type,
  _start_mode_proxy, _start_proxy_server_directly, _trace_events_named,
  _wait_for_trace_events, fail, find_free_port, pass_, run_cli`; stdlib
  `http, json, os, shutil, subprocess, tempfile, threading, time`.
- **test_error_envelopes.py:** harness `_create_test_config,
  _create_test_keys_plain, _send_proxy_request, _setup_tier_routing_test,
  _start_proxy_server_directly, fail, find_free_port, pass_, run_cli`;
  stdlib `json, shutil, socket, subprocess, tempfile`.
- **test_nesting_limit.py:** harness `_admin_post, _mode_tiers,
  _send_proxy_request, _send_proxy_request_stream, _start_mode_proxy,
  _trace_events_named, _wait_for_trace_events, fail, find_free_port, pass_,
  run_cli`; stdlib `json`; `claude_retry_proxy.nesting`
  `MAX_JSON_NESTING_DEPTH`.

### ALL_TESTS restructure

- **kept** — own 6 pairs byte-verbatim from HEAD L2057–2062, then chained:
  `ALL_TESTS = [ ...6 own pairs... ] + MODEL_REWRITE_TESTS +
  ERROR_ENVELOPE_TESTS + NESTING_LIMIT_TESTS`.
- **new consts, each module's own pairs in that file's def order** (pair
  slug↔function mapping byte-verbatim from HEAD):
  `MODEL_REWRITE_TESTS` = rewrite, streaming, streaming-non-message-start,
  streaming-ping-first, malformed-leading-event, nonobject-message-start,
  scan-budget-exhausted, two-tiers-same-model-same-provider,
  upstream-model (9); `ERROR_ENVELOPE_TESTS` = non-object-body-rejected,
  error-envelope-shape, unrecognized-model-injection-safe,
  get-v1-models-404-envelope (4); `NESTING_LIMIT_TESTS` =
  nesting-limit-client-body, nesting-limit-leading-close-body,
  nesting-limit-buffered-response-body, nesting-limit-admin-body,
  nesting-limit-sse-first-event-forwarded, nesting-limit-response-transform,
  nesting-limit-response-body-capture (7).
- **Registration order changes deliberately.** HEAD's `ALL_TESTS` interleaves
  the clusters (non-object before the nesting block; the envelope trio after
  it) and deviates from def order in **three** ways (mega-audit r1 corrected
  the count): scan-budget before nonobject, upstream-model before
  two-tiers, and `nesting-limit-admin-body` moved from def-order fourth to
  ALL_TESTS-last. No chaining order reproduces HEAD exactly — the trio
  straddles the nesting block. Pinned deliberate: chained kept-then-
  siblings in file order (the sixth committed kept-then-siblings reorder;
  the four per-module standalone verifies are the order-independence
  evidence). The gate pins each per-file const as the file's tests in def
  order (slug-set equality + def-order sequence equality against HEAD's
  pair bindings), never the global order.
- **Aggregator untouched:** `tests/test_claude_proxy.py` stays byte-identical
  to HEAD — its `from test_tier_routing import ALL_TESTS as
  TIER_ROUTING_TESTS` resolves through the kept module's chained list.
  `tests/_harness.py` untouched.
- Kept footer text unchanged (`run_cli(ALL_TESTS, "claude-retry-proxy tests:
  test_tier_routing")`). New footers name their own modules.

### Pinned file docstrings

- kept — reworded (declared override; the HEAD text names moved topics):
  `"""Tier routing and model resolution tests.` + unchanged second paragraph
  (`Part of the claude-retry-proxy suite; runnable standalone.`).
- `test_model_rewrite.py`: `"""Response model rewriting tests: buffered and
  SSE rewrite, leading-event and scan-budget degradation, and the
  two-tiers-same-model collision.` + the same `Part of...` paragraph.
- `test_error_envelopes.py`: `"""Request-entry rejection and error-envelope
  conformance tests.` + the same paragraph.
- `test_nesting_limit.py`: `"""Nesting-limit guard tests across the client,
  upstream, SSE, transform, capture, and admin sites.` + the same paragraph.

### Catalog sync (planner lane, Step 3)

Category 1 h4 `tests/test_tier_routing.py — tier and model resolution`
(doc/test-catalog.html L324–352, 26 `<li>` L326–351) re-sections into **four
`<h4>` sections** — kept (title unchanged), `tests/test_model_rewrite.py —
response model rewrite`, `tests/test_error_envelopes.py — rejection shapes
and the error envelope`, `tests/test_nesting_limit.py — the nesting-limit
guard` — with **li texts byte-verbatim from HEAD, 1:1 distribution, per-
section order = the catalog's existing relative order** (two pre-existing
deviations from def order preserved, not normalized: scan-budget li before
nonobject li in the rewrite section; admin li last in the nesting section —
the catalog matches HEAD `ALL_TESTS` order there, not def order). Module-map
row L238–239 (`Tier resolution, model resolution, reverse lookup`) becomes
four rows, pinned verbatim in this order:
`Tier routing and model resolution (kept module; chains the three sub-module const lists)` /
`Response model rewriting: buffered and SSE rewrite, leading-event degradation, the scan budget, and the two-tiers-same-model collision` /
`Request-entry rejection shapes and the error envelope conformance pins` /
`The nesting-limit guard across the client, upstream, SSE, transform, capture, and admin sites`
(emission form `<tr><td><code>FILE</code></td>` + newline + four spaces +
`<td>DESC</td></tr>`; each filename exactly once). Cross-reference fix:
L858's `test_nesting_limit_admin_body</code> (<code>test_tier_routing.py</code>)`
→ `... (<code>test_nesting_limit.py</code>)` (the `test_switch_nesting_gate_...`
li's pointer). **Category 1 scope paragraph (L322)** reworded — after the split
three of the four sections are not routing:
`How a request's model name becomes a tier, and how a config is validated against the keys file before the proxy will start.` →
`How a request's model name becomes a tier, and how a config is validated against the keys file before the proxy will start; the category also carries the response model rewrite, the request-rejection and error-envelope conformance pins, and the nesting-limit guard sites.`
**Both `Last updated` indicators** (header `<p><strong>Last updated:</strong> 2026-11-29</p>` and `<footer>Last updated: 2026-11-29</footer>`) bump to `2026-12-05`. Then
`python scripts/check_doc_anchors.py` exits 0. No other doc, README, or
CLAUDE.md text names these modules (grep-swept 2026-12-05; the three
remaining stale docstring pointers are Step 2, not catalog).

### Rollback

Split by tracked/untracked (mega-audit r1 — the original single sentence
conflated them): **(a) tracked files** — `tests/test_tier_routing.py`,
`tests/test_admin_write.py`, `tests/test_parse_guards.py`,
`doc/test-catalog.html` — restore with `git checkout --`. **(b) untracked
new siblings** — `tests/test_model_rewrite.py`,
`tests/test_error_envelopes.py`, `tests/test_nesting_limit.py` — are NOT
restorable from HEAD; they are removed **by the user** (manual `rm` or a
guarded hand-off script under the /update-and-commit Step 10 contract);
no agent lane deletes them. After any partial rollback the agent-side
procedure stops at (a) plus the instruction: do not `--list` or run the
corpus until the user has removed the untracked siblings.

### Byte-identity sources

Member text is pinned by HEAD span (gate and generator both extract from
HEAD by span — no transcribed member text anywhere). Derived material is
pinned by exact content: import blocks (per-file tables above; the kept
table's names are emitted ASCII-sorted — underscore before lowercase — the
plan's prose enumeration order is non-authoritative, the sort is), consts
(each new const is a plain `ast.List` literal — the kept chain is
`[...] + MODEL_REWRITE_TESTS + ERROR_ENVELOPE_TESTS + NESTING_LIMIT_TESTS`
and a non-list sibling const is a gate failure), docstrings, and the
**footers pinned verbatim** (mega-audit r1): kept
`run_cli(ALL_TESTS, "claude-retry-proxy tests: test_tier_routing")`;
`run_cli(MODEL_REWRITE_TESTS, "claude-retry-proxy tests: test_model_rewrite")`;
`run_cli(ERROR_ENVELOPE_TESTS, "claude-retry-proxy tests: test_error_envelopes")`;
`run_cli(NESTING_LIMIT_TESTS, "claude-retry-proxy tests: test_nesting_limit")` —
each under the AST-guarded `if __name__ == "__main__":`. Const pair order
is **def order per file** (a permutation of that file's HEAD pair subset,
bindings byte-verbatim from HEAD's pairs — not a subsequence of HEAD's
interleaved order). **Seam and line-ending contract** (mega-audit r1): the
generator writes binary (`wb`, LF preserved on this Windows host); exactly
2 blank lines between consecutive top-level members, 1 blank between a
riding block and its member, 2 blanks at the three seams
(last-import→first-member, last-member→const, const→footer); the catalog
sync is byte-spliced from the same generator output. The gate re-derives
both sides from HEAD + this spec and fails on any divergence.

## Tests to investigate for retirement

None — a byte-verbatim partition files none.

## Summary

`tests/test_tier_routing.py` (2,087 raw / 1,688 code lines — over both
refactor-split thresholds) partitions into four theme-coherent modules: kept
`test_tier_routing.py` (6 routing/resolution tests, ~200 code), new
`test_model_rewrite.py` (9 tests, ~634 code), new `test_error_envelopes.py`
(4 tests, ~256 code), new `test_nesting_limit.py` (7 tests, ~534 code) —
every file well under the 1,000-code / 1,500-raw thresholds. Zero top-level
helpers means no support leaf and no cross-cluster seams; all sharing stays
in `_harness`. 26 tests, 16 above-member riding blocks (15 three-line
banners + one 9-line composite), one `ALL_TESTS` chained restructure,
byte-identical aggregator. Steps 2–3 fold in the three stale docstring
re-points (user decision) and the catalog re-sectioning. Shared-inline-code
deduplication (53 duplicated ≥5-line blocks measured, headline: a 15-line
tier-config preamble copied verbatim into 9 tests across three clusters) is
**deliberately out of scope** — a follow-up shape plan keeps this partition
a byte-verbatim move with intact sha256-vs-HEAD gates.

## Repo Mode

Public (publish convention applies at commit: `plans/<id>.md` +
`content.json` entry, `Plan:` footer, no AI mentions per global rules).

## Document Overrides

1. **Kept-file docstring reword** — the HEAD docstring names moved topics
   (`response model rewriting, and two-tiers-same-model collision`); the
   partition would otherwise introduce staleness in the file it legitimately
   reshapes. Delta-logged; the `Part of...` paragraph is unchanged.
2. **Three out-of-lane docstring re-points folded into this plan by user
   decision 2026-12-05** (`tests/test_admin_write.py`, `tests/test_parse_guards.py`)
   — overrides the retry-streaming r1 disposition (frozen test code not
   edited inside a verbatim move) for these pointers only; the mega-audit r1
   three-lens corroboration extended the set to three one-substring
   re-points. All are docstring-only one-substring edits in files the
   partition does not move. Executor lane: the tester (round 1's coder round
   proved the coder lane settings-denied on `tests/` — Issue Log row 1).
3. **Global `ALL_TESTS` order changes** — pinned deliberate per the cli
   partition precedent (order-independence evidence: per-module standalone
   runs).

## Risks

| Risk | Consequence | Mitigation |
|---|---|---|
| Registration order change (nesting block moves after the envelope trio) | `--list` order differs from HEAD; runner executes in new order | Pinned deliberate, precedent cited; four standalone module verifies; slug-set equality gate-pinned |
| Two files are two-span (envelopes: L1174–1228 + L1428–1675; nesting: L1231–1425 + L1678–2053) | Multi-range pinning; a mis-splice could duplicate or drop a member | Gate pins both ranges per file with span+count arithmetic; sha256 per member; completeness scan pins the import block |
| Catalog li order deviations (scan-budget/nonobject; admin last) | A "def order" sync would silently rewrite catalog history | Per-section order = catalog's existing relative order, pinned byte-verbatim; deviations documented here |
| Spawn-isolation corpus hook | New/gate scripts fail the corpus check | Gate + generator + suite runner carry the **verbatim canonical block** (doc/test-catalog.html#pattern-spawn-isolation); corpus hook verified post-change |
| Windows staging-rename WinError 5 (AV holding fresh files) | Step 1 sim placement aborts | Bounded retry, pinned: 6 attempts, delay 0.5 s × (attempt+1); exhaustion is a loud `GENERATOR-FAIL` abort with the source tree untouched (partition-cli r2 precedent, same policy in the generator) |
| Clean-tree guard tripped by the plan's own touched files | Gate hard-aborts mid-verify | Guard is git-show-based and scoped to the two files the plan never touches (`tests/test_claude_proxy.py`, `tests/_harness.py` — the only disk-vs-HEAD comparisons); the plan-touched files are read from HEAD unconditionally |

## Proposed Changes

1. **Step 1:** Partition (tester, sim route) — the four-file edit exactly as
   pinned above (member moves byte-verbatim by HEAD span; derived import
   blocks, consts, docstrings, footers per spec).

   **Files to modify:**
   - `tests/test_tier_routing.py`
   - `tests/test_model_rewrite.py` (new)
   - `tests/test_error_envelopes.py` (new)
   - `tests/test_nesting_limit.py` (new)

   → tester verify (scripted): `python tmp/verification/2026-12-05-partition-tier-routing-gate.py --tests` exits 0.
   → tester verify: `python tests/test_claude_proxy.py` exits 0 (566/566 — count unchanged vs the `618912e` baseline).
   → tester verify: standalone `--list` kept **26** (6 own + 20 chained) / rewrite **9** / envelopes **4** / nesting **7**, order-exact per const; one PASSED single-test run per new module; aggregator `--list` 566 with the 26 tier slugs contiguous at the `TIER_ROUTING_TESTS` position; aggregator + `_harness.py` byte-identical to HEAD; `python scripts/check_spawn_isolation.py` PASS.

2. **Step 2:** Three docstring re-points (tester follow-up round; docstring-only,
   one-substring each, user-folded into this plan; the third added by mega-audit
   r1 — three lenses corroborated the miss; lane corrected from coder after the
   round-1 coder round proved the coder lane settings-denied on `tests/` —
   Issue Log row 1, History row 3):

   **Files to modify:**
   - `tests/test_admin_write.py` — L223: `` `test_nesting_limit_admin_body` (test_tier_routing.py) `` → `` `test_nesting_limit_admin_body` (test_nesting_limit.py) ``
   - `tests/test_parse_guards.py` — L12-13: `` `test_tier_routing.py::test_deep_nested_body_invalid_json`\nrecords the same defect being found and fixed once on the client-body path `` → `` `test_nesting_limit.py::test_nesting_limit_client_body`\nnow covers the client-body path end to end (the 2026-10-25 rewrite) `` — the pointer is doubly stale (old name + old file) and the successor's docstring is about the nesting gate, so the "records the same defect" claim moves into the past-tense provenance form
   - `tests/test_parse_guards.py` — L324 (inside `test_parse_guards_totality`'s docstring): `` `test_deep_nested_body_invalid_json` drives a real proxy and still covers that end to end `` → `` `test_nesting_limit_client_body` drives a real proxy and still covers that end to end `` (the sentence names no file, so only the test name changes; same doubly-stale class, found by three audit lenses)

   → tester verify: `python tests/test_claude_proxy.py` exits 0 (566/566 — docstring-only edits are behavior-neutral; the explicit post-Step-2 suite run is the count re-proof after the last test-file touch).

3. **Step 3:** Catalog sync (planner lane) — the four-h4 re-section, 26 li
   1:1 byte-verbatim, four module-map rows, the L858 cross-reference fix,
   then `python scripts/check_doc_anchors.py` exits 0 and the full gate
   exits 0 on the real tree.

   **Files to modify:**
   - `doc/test-catalog.html`

## Guidance for Planner

- Gate machinery is authored fresh per the nine-trap taxonomy recorded in
  plan `2026-11-28-partition-cli`'s History (2026-11-28 + 2026-12-05 rows):
  (1) completeness scan pins the import block, both directions; (2)
  structural checks AST-only — never raw-text scans; (3) order checks model
  every emitted element incl. trailing consts; (4) derivation is
  footer-aware and keyed on file kind (`run_cli`: 0 body uses, 4 footers);
  (5) cross-file reference check with teeth aimed at real sibling
  references (no support leaf exists here; nothing to whitelist);
  (6) verbatim canonical isolation block in gate, generator, and suite
  runner; (7) clean-tree guard git-show-based, scoped to never-touched
  files; (8) pair registrations derived from HEAD `ALL_TESTS` order-pairs;
  (9) RED + teeth calibration mandatory before any GREEN claim (teeth ≥4:
  member-line mutation → sha check; dropped chained import → import check;
  footer removal → AST check; const pair reorder → order check; collapsed
  seam blank → seam check).
- **Pre-implementation mega-audit:** ≥5 files change — run it after gate
  calibration, before the tester round (the three partition precedents).
- Sim root: `tmp/green-sim-tier/`; generator + gate under
  `tmp/verification/2026-12-05-partition-tier-routing-*`.
- Step 2 is a small tester follow-up round — the coder lane is settings-denied
  on `tests/` (`Edit(./tests/**)` in `coder.settings.json`; proven by the
  round-1 coder round); Step 3 is planner lane. Baseline: 566/566 at
  `618912e`, count unchanged throughout.

## Cross-References to Prior Plans

| Plan | Relationship |
|---|---|
| 2026-11-28-partition-cli | Mechanics adopted wholesale: sim route, chained-const restructure, AST footer guards, riding-block span pinning, gate calibration discipline, and the nine-trap taxonomy recorded in its History (2026-11-28 manchester + 2026-12-05 beiyuan rows) |
| 2026-11-28-partition-chat-transform | Catalog re-sectioning precedent (kept + new h4 sections, 1:1 li distribution) |
| 2026-12-04-forwarder-consolidation | Baseline provenance (566/566 at `618912e` via its permanent pin) |
| 2026-11-27-partition-retry-streaming | Out-of-lane stale-pointer disposition (r1) — overridden for three pointers only, by user decision 2026-12-05; executed in the tester lane (the round-1 coder round proved the coder lane settings-denied on `tests/`) |

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-05 | Initial draft (researcher, HEAD `618912e`) | Survey: 2,087 raw / 1,688 code; 26 tests, zero top-level helpers; 18 harness names; `run_cli` 0 body uses (footer-only); ALL_TESTS 26 pairs L2056–2083 (order deviates from def order in two pairs); catalog h4 L324 with 26 li (order matches ALL_TESTS, not def order, in the nesting section; scan-budget li precedes nonobject li); module-map row L238; stale cross-ref L858; stale docstring pointers `test_admin_write.py:223` + `test_parse_guards.py:12` (doubly stale — names the pre-2026-10-25 `test_deep_nested_body_invalid_json`); aggregator L13/L48 resolves through kept (chain keeps it byte-identical). Shared-code survey (user question): 53 duplicated ≥5-line blocks; headline = 15-line tier-config preamble verbatim in 9 tests across 3 clusters (~135 lines → 1 harness helper); SSE-handler duplication inside the rewrite cluster (25/27/33-line blocks across 6 tests). Dedup ruled out of this plan (byte-verbatim gates) — follow-up shape plan proposed. User decisions: Group A (theme-faithful 4-file); #3 folded into the lane; #2 delegated → names `test_model_rewrite.py` / `test_error_envelopes.py` / `test_nesting_limit.py` chosen (singular nesting name matches the `test_nesting_limit_*` family prefix; rewrite name mirrors `src/model_rewrite.py`) | Support leaf (nothing to move — zero top-level helpers); contiguity-first A′ (theme coherence wins; two-span geometry needed for nesting regardless); 3-file variant B (muddier seams, largest file); in-plan dedup (would forfeit sha256-vs-HEAD verification) |
| 2026-12-05 | Mega-audit iteration 1 (pre-implementation, run `wf_e6eb9ef5-3c9`, 9 lenses after gate calibration; report at `./tmp/reports/2026-12-05-partition-tier-routing-mega-audit-2026-12-05.json`; 26 findings: 2 High / 11 Medium / 13 Low, verdict **plan needs revision**) | **All High + Medium fixed or override-dismissed before the tester round; 12 of 13 Lows fixed beyond severity.** The audit's one convergent catch (defect-tracer + conflict-resolver + test-impact): a **third stale docstring pointer** the survey missed — `test_parse_guards.py:324` (`test_parse_guards_totality`'s docstring names the dead `test_deep_nested_body_invalid_json` in present tense, the same doubly-stale class) — Step 2 extended to three one-substring re-points and the L12-13 sentence reworded to past-tense provenance (the successor's docstring is about the nesting gate, so "records the same defect" would be false). Rollback split tracked/untracked with the user-owned removal route (untracked siblings are not agent-deletable). Plan Metadata rewritten to the 8-field contract (steps array, the three lane file lists, document_overrides, populated retire_inventory). Deviation inventory corrected to three (admin-body moved from def-order fourth to ALL_TESTS-last was undercounted). Footers + module-map row texts pinned verbatim; const-list-literal and def-order-permutation contracts stated; seam + LF-only/binary-write contract stated; WinError-5 retry policy pinned (6 attempts, 0.5 s × (n+1), loud abort, source untouched); clean-tree-guard scope narrowed to the two files actually compared; explicit post-Step-2 suite re-run added; catalog sync extended with the Category 1 scope-paragraph reword and both `Last updated` bumps. **Dismissed:** the 2 High boundary findings (Step 2's coder-lane assignment of two test files) — Document Override #2 is the user's explicit 2026-12-05 decision folding these docstring-only re-points into the coder lane; the override doctrine makes overridden rules not-findings, and the audit's own corroboration extended rather than re-routed that decision. Lows acknowledged: plan prose kept-harness list order (machinery sorts; prose now marked non-authoritative), test-impact Parts B/C empty-by-construction (byte-verbatim move proposes no new permanent tests), coverage gaps recorded in the report's areas_not_fully_verified (41 items — pre-implementation stage) | — |
| 2026-12-05 | Spec revision (/update-plan) after the Step 2 coder round returned blocked (report `./tmp/reports/2026-12-05-partition-tier-routing-coder-2026-12-05.json`, issue `./tmp/reports/2026-12-05-partition-tier-routing-step2-lane-boundary-denied.json`: the first Edit of `tests/test_admin_write.py` was refused "File is in a directory that is denied by your permission settings"; no files modified) | **Step 2 re-routed coder → tester follow-up round**; the three pinned replacement strings and the verify (full suite 566/566) are unchanged; the user's fold decision stands — the re-points stay in this plan, only the executor lane corrected (tester owns `tests/**`, proven live by Step 1's partition application). Classification: **Plan Error** (lane assignment). The r1 dismissal of the mega-audit's 2 High boundary findings is **withdrawn** — the findings were enforcement-accurate (`Edit(./tests/**)` deny in `coder.settings.json`, verified against the deployed lane settings this session); the Document Override doctrine governs plan-authored rules, not settings-level denies, exactly as the issue report argues. Residual r1 revision misses fixed in passing: the Summary and the retry-streaming cross-reference still said "two" pointers after the audit extended the set to three. Metadata: steps array lane label, coder_files → tester_files, Document Override #2 reworded, retire_inventory gains the round-2 tester report name, audit_accumulation counters bumped (1 step, 2 files changed since the audit) | — |
| 2026-12-05 | Phase 6 review (report at `./tmp/reports/2026-12-05-partition-tier-routing-review-2026-12-05.json`) | **COMMIT READY — non-blocking**: 0 Critical / 0 Warning / 2 Suggestion, both pre-existing defects in moved bodies preserved correctly by the byte-verbatim contract and unfixable under it (`tests/test_tier_routing.py:106` dead loop variable `expected_model` carrying the `claude-haudit-4-5` typo, inert because unused; `:164` a `try/except: pass` around the response-model assertion vacates that half of `test_model_resolution_reverse_lookup` on a malformed body) — filed for the proposed follow-up shape/dedup plan. The reviewer independently re-proved: 26/26 member source segments equal to HEAD, comment-line multiset 111 = 111, banner blocks equal, pair slug/binding coverage 26/26 in def order, pyflakes-clean on all four modules (no undefined/unused/conditional/`__all__`/dynamic references — the gate-blind-spot sweep), LF-only structure with correct seams, aggregator + `_harness.py` byte-identical to HEAD, 566 slugs with the 26 tier slugs contiguous at index 51, catalog li multiset identical to HEAD except the intended L876 xref fix with per-section relative order preserved (both pinned deviations included), module-map/scope/bump texts matching the pins, tags balanced, anchors PASS, and a repo-wide sweep finding no live stale pointer to the old monolith or the retired test name (plans/ archives and one intentional historical provenance li out of scope). Step 3's two verifies re-run directly (anchors PASS, full gate 69/0, `--tests` 54/0). Three hunches acknowledged, no action: the Category 1 h3 title still reads routing-only (outside the pinned Step 3 edit set), the plan-pinned "const lists" row phrasing vs the page's `ALL_TESTS` convention, and order-independence evidence being per-module single-test runs plus the aggregator's full ordered pass rather than full standalone module runs | — |

## Plan Metadata

```json
{
  "plan_id": "2026-12-05-partition-tier-routing",
  "created": "2026-12-05",
  "status": "Completed",
  "repo_mode": "Public",
  "baseline_suite_count": 566,
  "baseline_commit": "618912e",
  "steps": [
    "Step 1: Partition (tester, sim route)",
    "Step 2: Three docstring re-points (tester follow-up round)",
    "Step 3: Catalog sync (planner lane)"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/test_tier_routing.py",
    "tests/test_model_rewrite.py",
    "tests/test_error_envelopes.py",
    "tests/test_nesting_limit.py",
    "tests/test_admin_write.py",
    "tests/test_parse_guards.py"
  ],
  "doc_files": [
    "doc/test-catalog.html"
  ],
  "verification_scripts": [
    "tmp/verification/2026-12-05-partition-tier-routing-gate.py",
    "tmp/verification/2026-12-05-partition-tier-routing-green-sim.py",
    "tmp/verification/2026-12-05-partition-tier-routing-suite-run.py"
  ],
  "retire_inventory": [
    "tmp/verification/2026-12-05-partition-tier-routing-gate.py",
    "tmp/verification/2026-12-05-partition-tier-routing-green-sim.py",
    "tmp/verification/2026-12-05-partition-tier-routing-suite-run.py",
    "tmp/green-sim-tier/",
    "tmp/green-sim-tier.staging-*/",
    "tmp/verification/__pycache__/",
    "tmp/reports/2026-12-05-partition-tier-routing-mega-audit-2026-12-05.json",
    "tmp/reports/2026-12-05-partition-tier-routing-coder-2026-12-05.json",
    "tmp/reports/2026-12-05-partition-tier-routing-tester-2026-12-05.json",
    "tmp/reports/2026-12-05-partition-tier-routing-tester-2026-12-05-2.json",
    "tmp/reports/2026-12-05-partition-tier-routing-review-2026-12-05.json",
    "tmp/reports/2026-12-05-partition-tier-routing-suite-2026-12-05.log",
    "tmp/reports/2026-12-05-partition-tier-routing-suite-2026-12-05.log.done"
  ],
  "document_overrides": [
    "Kept-file docstring reword — the HEAD text names moved topics; the partition would otherwise introduce staleness in the file it legitimately reshapes; the Part of... paragraph is unchanged",
    "Three out-of-lane docstring re-points folded into this plan by user decision 2026-12-05 (tests/test_admin_write.py, tests/test_parse_guards.py) — overrides the retry-streaming r1 disposition for these pointers only; the mega-audit r1 three-lens corroboration extended the set to three; executor lane is the tester (the round-1 coder round proved the coder lane settings-denied on tests/)",
    "Global ALL_TESTS order changes — pinned deliberate per the cli partition precedent (order-independence evidence: per-module standalone runs)"
  ],
  "mega_audit": "run wf_e6eb9ef5-3c9 (2026-12-05, 9 lenses, pre-implementation): 26 findings — 2 High / 11 Medium / 13 Low; all High+Medium fixed or override-dismissed pre-round; the r1 override-dismissal of the 2 High boundary findings was withdrawn post-round (History row 3) when the coder round proved the deny enforcement-accurate",
  "audit_accumulation": { "issues_resolved_since_audit": 1, "steps_changed_since_audit": 1, "files_changed_since_audit": 2 },
  "history_rows": 4
}
```

## Audit Accumulation

Iterations: 1 (pre-implementation audit ran 2026-12-05 after gate
calibration, before the tester round — run `wf_e6eb9ef5-3c9`, 9 lenses,
26 findings: 2 High / 11 Medium / 13 Low; all High+Medium fixed or
override-dismissed; counters reset to 0). Since-audit accumulation: 1 step
changed (Step 2 lane re-route, the blocked coder round), 2 files newly in
scope (`tests/test_admin_write.py`, `tests/test_parse_guards.py` — moved
coder_files → tester_files), 1 issue resolved since (step2-lane-boundary-denied,
tester round 2).

## Documentation

- `doc/test-catalog.html` Category 1 re-sections in Step 3 (planner lane):
  four `<h4>` sections, 1:1 `<li>` distribution of the 26 cataloged entries
  with per-section catalog-relative order preserved byte-verbatim, four
  module-map rows (texts pinned in the Catalog sync section), the L858
  cross-reference fix, the Category 1 scope-paragraph reword, and both
  `Last updated` indicator bumps (mega-audit r1). CLAUDE.md's `tests/` line
  stays true (no module enumeration); README does not enumerate test
  modules. Step 2 re-points the three stale docstring references (mega-audit
  r1's three-lens corroboration added the third: `test_parse_guards.py:324`;
  the two in that file are its L12-13 and L324). No other doc names these
  modules (grep-swept 2026-12-05).
- `scripts/check_doc_anchors.py` is the catalog gate at Step 3.
- The doc anchor + credential-shape checker and the corpus-isolation checker
  are committed tools — run as-is, never re-implemented ad hoc.

## Final Results

**Completed 2026-12-05 — status COMPLETED (Phase 6 review COMMIT READY; commit pending user approval).**

**Files changed (7):** `tests/test_tier_routing.py` (partitioned kept module: 6 routing/resolution tests, chained `ALL_TESTS`, reworded docstring, derived imports), `tests/test_model_rewrite.py` + `tests/test_error_envelopes.py` + `tests/test_nesting_limit.py` (new; 9 + 4 + 7 members moved byte-verbatim), `tests/test_admin_write.py` + `tests/test_parse_guards.py` (three one-substring docstring re-points), `doc/test-catalog.html` (four-h4 re-section 6/9/4/7, four module-map rows, scope reword, L858 xref fix, two `Last updated` bumps).

**Test results:** full suite on the final tree **566 passed / 0 failed / 566 total, exit 0** (baseline `618912e` count 566, unchanged throughout; transcript `./tmp/reports/2026-12-05-partition-tier-routing-suite-2026-12-05.log`). Gate `--tests` **54/0** and full gate **69/0, exit 0** on the real tree (full gate **70/70** on the sim root); standalone `--list` kept **26** (6 own + 20 chained) / rewrite **9** / envelopes **4** / nesting **7**, order-exact; one PASSED single-test run per new module; aggregator `--list` 566 with the 26 tier slugs contiguous at the `TIER_ROUTING_TESTS` position; aggregator + `_harness.py` byte-identical to HEAD; `scripts/check_spawn_isolation.py` PASS ("3 spawners, 0 fail"); `scripts/check_doc_anchors.py` PASS (274 anchors, no secret shapes). Every moved member sha256-identical to HEAD by both the gate and the Phase 6 reviewer (the reviewer additionally: comment multiset 111 = 111, banner blocks equal, pair coverage 26/26 in def order, pyflakes-clean imports on all four modules, 566 unique slugs).

**Steps:** Step 1 (partition, tester sim route) — SUCCESS (round-1 report `./tmp/reports/2026-12-05-partition-tier-routing-tester-2026-12-05.json`). Step 2 (three docstring re-points) — blocked in the coder lane (settings-level `Edit(./tests/**)` deny), re-routed by the spec revision (History row 3) to a tester follow-up round — SUCCESS (round-2 report `./tmp/reports/2026-12-05-partition-tier-routing-tester-2026-12-05-2.json`; 3-line/3-hunk docstring-only diff). Step 3 (catalog sync, planner lane) — applied byte-identical to the gate-proven sim catalog after hunk-scoped diff review (all 9 hunks inside the six expected regions), verified by `check_doc_anchors.py` PASS and the full gate 69/0 on the real tree.

**Issues resolved:** [step2-lane-boundary-denied](./tmp/reports/2026-12-05-partition-tier-routing-step2-lane-boundary-denied.json) — Resolved 2026-12-05 by tester (the lane re-route; see the Issue Log and History row 3). No deferrals adopted.

**Review:** Phase 6 **COMMIT READY** (schema verdict "Issues found — non-blocking") — 0 Critical / 0 Warning / 2 Suggestion (report at `./tmp/reports/2026-12-05-partition-tier-routing-review-2026-12-05.json`; History row 4). Both suggestions are pre-existing defects inside moved bodies, preserved by the byte-verbatim contract and out of this plan's scope: the dead `expected_model` loop variable with the `claude-haudit-4-5` typo (`tests/test_tier_routing.py:106`) and the assertion-vacating `try/except: pass` around the response-model half of `test_model_resolution_reverse_lookup` (`:164`).

**Follow-up (out of scope here):** the shared-inline-code deduplication / shape plan proposed in the Summary (53 duplicated ≥5-line blocks; headline: the 15-line tier-config preamble verbatim in 9 tests across 3 clusters) should also adopt the two review suggestions above and may weigh the reviewer's three hunches (Category 1 h3 title still reading routing-only; the pinned "const lists" row phrasing vs the page's `ALL_TESTS` convention; standalone-run order-independence evidence).
