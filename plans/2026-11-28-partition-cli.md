# Plan: Partition tests/test_cli.py into feature-area test files

**Plan ID:** 2026-11-28-partition-cli
**Created:** 2026-11-28

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|

## Guidance for Coder

None. Test-file changes are tester-lane exclusively; no coder steps.

## Guidance for Tester

**Tests to create:** none — this plan moves tests and helpers byte-verbatim; no test's behavior changes.

**Verification scripts to create:** none by the tester — the planner-authored gate at `./tmp/verification/2026-11-28-partition-cli-gate.py` is the scripted check; reference any behavioral script you add in the session report.

**Files to modify (tester lane):**
- `tests/test_cli.py` (kept: header rewritten, 6 tests remain)
- `tests/_cli_support.py` (new: 2 helpers, not a test module — no `ALL_TESTS`, no `__main__` footer)
- `tests/test_cli_commands.py` (new: 9 members — 8 tests + 1 helper)
- `tests/test_cli_startup.py` (new: 7 members — 6 tests + 1 helper)
- `tests/test_cli_port.py` (new: 15 members — 7 tests + 4 helpers + 4 classes)

**Step-by-step with verification:**

1. **Step 1 (tester): Partition.** Partition the 39 pinned members byte-verbatim — **33 move** (9 to commands, 7 to startup, 15 to port, 2 to the support leaf), **6 stay** byte-verbatim in the kept file; `ALL_TESTS` is restructured per its own section. Each member is exactly `ast.get_source_segment(HEAD:tests/test_cli.py, member)` (classes via their `ClassDef` statement source). Each riding comment block moves **with the member it precedes** in the source's own geometry — block lines, then one blank line, then the member line (all eleven blocks carry blanks_between=1; the pair above `test_start_rejects_uncatalogued_model_selector_at_cli` is **stacked**: block L799–801, blank L802, block L803–806, blank L807, def L808 — the gate pins the composite). Member order within each destination file preserves the source def order (the Move Inventory order). Separators: exactly **2 blank lines between top-level members in every destination file** (uniform convention; a riding block sits inside its member's block). The 2-blank rule also pins three seams — last-import→first-member, last-member→`ALL_TESTS`, and `ALL_TESTS`→footer (only intra-import seams are unpinned; the green-sim generator's emitted form is the reference geometry). Build each file's import block from its pinned Derived Imports table below (stdlib sorted as in source; one `_harness` block ordered uppercase constants alphabetically, then underscore names alphabetically, then lowercase names alphabetically — the source's own convention; one `_cli_support` import where pinned). Each new test module ends with its own `ALL_TESTS` list (exactly its pinned pairs, same `("slug", name)` form) and the pinned `__main__` footer; **`_cli_support.py` gets neither** (it is not a test module — the `_compat_support.py` precedent). The kept file's `ALL_TESTS` becomes its own 6 pairs followed by `+ COMMANDS_TESTS + STARTUP_TESTS + PORT_TESTS` from three new pinned intra-test imports (see ALL_TESTS restructure). **The aggregator `tests/test_claude_proxy.py` is untouched byte-for-byte** (it imports `CLI_TESTS` from the kept file, which chains). A drifted or zero-length source range on re-verification is a stop-and-report.
   → tester verify (scripted): `python3 ./tmp/verification/2026-11-28-partition-cli-gate.py --tests` exits 0 (the test-file checks; the catalog checks are Step-2-gated and excluded here).
   → tester verify: `python tests/test_claude_proxy.py` exits 0 (full suite green — during-plan the corpus holds this plan's two compliant planner scripts, so the spawn-isolation corpus hook passes; see Baseline). The catalog's §Adding-a-test step-5 "with a live proxy running" clause is satisfied by construction: the harness isolation makes the suite safe alongside a live proxy (documented in project CLAUDE.md) and a byte-verbatim partition changes no behavior the clause guards.
   → tester verify: each new module standalone: `python tests/test_cli_commands.py --list` (8 slugs), `…_startup.py --list` (6), `…_port.py --list` (7); plus one single-test run per new module proving the standalone import path, each PASSED: `python tests/test_cli_commands.py -t cli-reload`, `python tests/test_cli_startup.py -t startup-abort-exits-one-with-failing-stderr`, `python tests/test_cli_port.py -t readiness-wait-bounds-hung-alive-child`.
   → tester verify: `python tests/test_cli.py --list` — 27 slugs (6 own + 21 concatenated), the concatenated order the pinned kept-then-siblings sequence.
   → tester verify: `python tests/test_claude_proxy.py --list` — the aggregator-level registration proof: the full list runs and the 27 cli slugs appear contiguously at the `CLI_TESTS` position.
   → tester verify: one aggregator-level targeted run through the chained registration, e.g. `python tests/test_claude_proxy.py -t cli-reload` — PASSED.
   → tester verify: `python scripts/check_spawn_isolation.py` PASS (the support leaf imports `_harness`, whose header carries the isolation assignments — no spawner standard applies to files under `tests/`).

2. **Step 2 (planner): Catalog sync.** Re-section `doc/test-catalog.html` per the Catalog sync section, then `python3 ./tmp/verification/2026-11-28-partition-cli-gate.py` exits 0 (the full gate) and `python scripts/check_doc_anchors.py` exits 0. No other doc changes: CLAUDE.md's `tests/` line stays true.

### Move Inventory

39 members (27 tests + 12 non-test: 8 helper functions + 4 readiness classes, per HEAD's AST inventory at `4c63fcd`); 33 leave the kept file (9 commands + 7 startup + 15 port + 2 support); `ALL_TESTS` is restructured, not moved. Source line numbers are `HEAD:tests/test_cli.py` spans, re-verified before cutting. Riding comment blocks: **11 physical blocks — 7 `====` banners + 4 multi-line plan-provenance prose blocks** (two prose blocks sit above helpers, one above a class, one stacked above a test). The L799–801 banner and the L803–806 prose block are **stacked** — both above `test_start_rejects_uncatalogued_model_selector_at_cli`, one blank apart — and the gate pins them as one composite: 10 pinned positions for 11 blocks. Every top-level statement of the source file lands in exactly one destination.

**`tests/test_cli.py` (kept) — 7 members (6 byte-verbatim, 586 member-lines + the restructured 29-line `ALL_TESTS`) :**

| Member | Kind | Source lines | Riding block |
|---|---|---|---|
| `test_stop_cleans_proxy_state` | def | 80–187 | L76–78 (3) `Test Case 13: Stop Cleans proxy-state.json` |
| `test_stop_trace_with_proxy` | def | 192–285 | — |
| `test_stop_cleans_proxy_state_lock` | def | 294–365 | L290–292 (3) `Test Case 21: Stop Cleans proxy-state.json (dead PID)` |
| `test_stop_returns_one_and_keeps_state_file_when_proxy_survives` | def | 375–443 | L370–373 (4) `Test: stop reports failure truthfully (plan 2026-10-15-posix-shutdown-and-stop-reporting)` |
| `test_sigterm_shutdown_is_graceful_on_posix` | def | 446–575 | — |
| `test_cli_unreadable_state_file_distinct_from_absent` | def | 2177–2289 | — |
| `ALL_TESTS` | const | 2540–2568 | (restructured, see below) |

**`tests/_cli_support.py` (new) — 2 members, 37 member-lines (not a test module):**

| Member | Kind | Source lines | Riding block |
|---|---|---|---|
| `_drain_after_exit` | def | 1398–1417 | L1392–1396 (5) `--- Sink startup fail-fast (plan 2026-09-10-guard-trace-state-sinks) ---` prose block |
| `_sink_tiers_and_vendors` | def | 1522–1538 | — |

**`tests/test_cli_commands.py` (new) — 9 members, 794 member-lines:**

| Member | Kind | Source lines | Riding block |
|---|---|---|---|
| `_wait_port_closed` | def | 46–71 | — |
| `test_start_stdout_not_contaminated` | def | 584–669 | L580–582 (3) `Test Case 22: Start Stdout Not Contaminated by Trace` |
| `test_cli_reload` | def | 678–794 | L674–676 (3) `Test: CLI Reload` |
| `test_start_rejects_uncatalogued_model_selector_at_cli` | def | 808–976 | L799–801 (3) `Test: CLI Start Invalid Config` **stacked with** L803–806 (4) `Plan 2026-09-17-extract-config-keys: canonical validation at CLI start (single-sourced validate_config) and the parameterized template flow` |
| `test_cli_start_template_flow` | def | 979–1140 | — |
| `test_cli_start_invalid_config` | def | 1144–1187 | — |
| `test_cli_status_shows_tiers` | def | 1196–1265 | L1192–1194 (3) `Test: CLI Status Shows Tiers` |
| `test_cli_status_shows_loader_error` | def | 1268–1318 | — |
| `test_start_status_reload_tier_lines_show_key` | def | 1321–1389 | — |

**`tests/test_cli_startup.py` (new) — 7 members, 375 member-lines:**

| Member | Kind | Source lines | Riding block |
|---|---|---|---|
| `_assert_startup_aborted` | def | 1420–1442 | — |
| `test_startup_aborts_on_unwritable_trace_path` | def | 1445–1480 | — |
| `test_startup_aborts_on_unwritable_state_path` | def | 1483–1519 | — |
| `test_relative_state_path_starts_and_writes` | def | 1541–1587 | — |
| `test_startup_abort_exits_one_with_failing_stderr` | def | 1590–1669 | — |
| `test_state_file_path_is_per_run_isolated` | def | 1672–1715 | — |
| `test_run_cli_loop_clears_direct_spawn_state_file` | def | 1718–1825 | — |

**`tests/test_cli_port.py` (new) — 15 members, 545 member-lines:**

| Member | Kind | Source lines | Riding block |
|---|---|---|---|
| `_occupied_reuse_port` | def | 1839–1851 | L1828–1837 (10) `--- Port ownership and per-attempt stderr diagnostics (plan 2026-10-18-start-truthfulness) ---` prose block |
| `_kill_pid` | def | 1854–1870 | — |
| `_terminate_state_file_child` | def | 1873–1886 | — |
| `_accepts_connection` | def | 1889–1903 | — |
| `test_start_refuses_occupied_port` | def | 1906–1975 | — |
| `test_server_refuses_occupied_port_directly` | def | 1978–2044 | — |
| `test_proxy_http_server_class_pins_platform_reuse` | def | 2047–2103 | — |
| `test_start_failure_reports_only_this_attempts_stderr` | def | 2106–2174 | — |
| `_FakeProc` | class | 2303–2310 | L2292–2301 (10) `Readiness wait contract: one liveness-gated extension (plan 2026-11-03-gate-scope-echo-retirement, Step 5)` prose block |
| `_RefusingSocket` | class | 2313–2341 | — |
| `_RefusingSocketModule` | class | 2344–2361 | — |
| `_always_refusing` | class | 2364–2387 | — |
| `test_readiness_wait_grants_second_window_to_slow_alive_child` | def | 2390–2439 | — |
| `test_readiness_wait_returns_false_fast_for_dead_child` | def | 2442–2471 | — |
| `test_readiness_wait_bounds_hung_alive_child` | def | 2474–2537 | — |

Helper affinity is mechanically derived at HEAD and gate-checked: `_wait_port_closed` → `test_cli_reload` + `test_start_rejects_uncatalogued_model_selector_at_cli` (both commands — co-located, no support entry); `_assert_startup_aborted` → the two unwritable-path tests (startup; itself consumes `_drain_after_exit`); `_sink_tiers_and_vendors` → six consumers across three families (kept: sigterm; startup: relative-path, abort-stderr; port: refuses-occupied, refuses-directly, reports-stderr) → support leaf; `_drain_after_exit` → `_assert_startup_aborted` (startup) + `test_server_refuses_occupied_port_directly` (port) → support leaf; `_occupied_reuse_port` → the three port-ownership tests; `_kill_pid` → `_terminate_state_file_child`; `_terminate_state_file_child` → refuses-occupied + reports-stderr; `_accepts_connection` → refuses-occupied; `_FakeProc`/`_always_refusing` → the three readiness tests; `_RefusingSocket` → `_RefusingSocketModule` + bounds-hung; `_RefusingSocketModule` → `_always_refusing` (the class chain rides port whole). **The support leaf is the compat partition's recorded design lesson (no sibling-import seams).** Cross-test references: none (no test calls another test).

### ALL_TESTS restructure

Source `ALL_TESTS` (L2540–2568) is one plain list of 27 `("slug", name)` pairs whose order **interleaves the clusters** (commands pairs first, then stop, startup, port; the `cli-unreadable` pair sits between the port-ownership and readiness pairs; `cli-start-stdout` sits after the stop pairs), so no per-module concatenation can reproduce it. The global execution order deliberately changes to kept-then-siblings; within each file the pairs preserve their source relative order (which within a file may differ from def order — in commands, `cli-start-stdout-not-contaminated` is the def-first member but the pairs-last slug). The gate asserts each file's pairs as a name-and-slug-exact subsequence of HEAD's list, the total at 27, and slug-set equality. Order independence: the four standalone `--list`/single-test verifies exercise each cluster in its own module order, and the reorder itself is the fifth committed instance of the campaign's kept-then-siblings pattern (compat, chat-sse, admin, retry-streaming, chat-transform — each shipped a single green full-suite run as the independence evidence, all five green since); the tests share no order-sensitive state — each drives its own CLI subprocess with harness-managed state paths.

- `tests/test_cli.py` (kept) — own 6 pairs, source order: `cli-stop-cleans-proxy-state-lock`, `cli-stop-cleans-proxy-state`, `cli-stop-trace-with-proxy`, `cli-stop-returns-one-and-keeps-state-when-proxy-survives`, `sigterm-shutdown-is-graceful-on-posix`, `cli-unreadable-state-file-distinct-from-absent`; then `+ COMMANDS_TESTS + STARTUP_TESTS + PORT_TESTS` from three new pinned intra-test imports placed after the `_cli_support` import line:
  ```python
  from test_cli_commands import ALL_TESTS as COMMANDS_TESTS
  from test_cli_startup import ALL_TESTS as STARTUP_TESTS
  from test_cli_port import ALL_TESTS as PORT_TESTS
  ```
  (consecutive lines, the form the GREEN proof generates; the gate pins only the module/alias sequence, not blank separation)
- `tests/test_cli_commands.py` (8): `cli-reload`, `start-rejects-uncatalogued-model-selector-at-cli`, `cli-start-template-flow`, `cli-start-invalid-config`, `cli-status-shows-tiers`, `cli-status-shows-loader-error`, `start-status-reload-tier-lines-show-key`, `cli-start-stdout-not-contaminated`.
- `tests/test_cli_startup.py` (6): `startup-aborts-on-unwritable-trace-path`, `startup-aborts-on-unwritable-state-path`, `relative-state-path-starts-and-writes`, `startup-abort-exits-one-with-failing-stderr`, `state-file-path-is-per-run-isolated`, `run-cli-loop-clears-direct-spawn-state-file`.
- `tests/test_cli_port.py` (7): `start-refuses-occupied-port`, `server-refuses-occupied-port-directly`, `start-failure-reports-only-this-attempts-stderr`, `proxy-http-server-class-pins-platform-reuse`, `readiness-wait-grants-second-window-to-slow-alive-child`, `readiness-wait-returns-false-fast-for-dead-child`, `readiness-wait-bounds-hung-alive-child`.
- `tests/_cli_support.py`: **no `ALL_TESTS`, no footer, no `__main__` guard** (the gate asserts their absence).
- Footers: each new test module `run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli_commands")` / `…_startup` / `…_port`. Kept: `run_cli(ALL_TESTS, "claude-retry-proxy tests: test_cli")` unchanged.

### Pinned file docstrings

- `tests/test_cli.py` (replaces the source docstring):
  ```
  """CLI stop and state-file lifecycle tests: the stop command across live,
  locked, and surviving proxies, the POSIX SIGTERM shutdown path, and the
  _read_state contract that keeps an unreadable proxy-state.json distinct
  from an absent one.

  The command-surface, startup-abort, and port/readiness clusters live in
  their own modules (test_cli_commands, test_cli_startup, test_cli_port),
  chained through this module's ALL_TESTS (plan 2026-11-28-partition-cli);
  the two cross-cluster helpers live in _cli_support.py.

  Part of the claude-retry-proxy suite; runnable standalone."""
  ```
- `tests/_cli_support.py`:
  ```
  """Shared helpers for the CLI test modules: the tiers/vendors config
  fixture (consumed by the stop, startup, and port files) and the
  post-exit stderr drain (consumed by the startup and port files). Not a
  test module — no ALL_TESTS and no __main__ footer
  (plan 2026-11-28-partition-cli)."""
  ```
- `tests/test_cli_commands.py`:
  ```
  """CLI command-surface tests: start's stdout cleanliness, uncatalogued
  model-selector validation, the template provisioning flow, invalid-config
  rejection, status output, the cross-command tier/key display lines, and
  reload."""
  ```
- `tests/test_cli_startup.py`:
  ```
  """CLI startup-abort and state-path tests: unwritable trace and state
  paths, relative state paths, the abort stderr contract, per-run state
  isolation, and the run_cli loop's direct-spawn state-file cleanup."""
  ```
- `tests/test_cli_port.py`:
  ```
  """Port-ownership and readiness tests: occupied-port refusals at the CLI
  and the directly spawned server, the platform allow_reuse_address pin,
  per-attempt stderr diagnostics, and the readiness wait's two-window
  liveness contract."""
  ```

### Derived Imports (gate-pinned, exact)

Per-file import blocks. Stdlib sorted as in source; one `_harness` block ordered **uppercase constants alphabetically, then underscore names alphabetically, then lowercase names alphabetically** (the source's own convention); one `_cli_support` from-import where pinned; `run_cli` rides every footer-bearing module's `_harness` set (footer-aware derivation). Function-local imports inside member bodies are body-verbatim and never appear here (the derivation binds local Import aliases as locals). Delivered physical form: single-line unseparated import statements (the green-sim generator's reference geometry; the gate pins subjects/order, not blank separation or line-wrapping) — the retry-streaming precedent's accepted form.

| File | stdlib | `_harness` | `_cli_support` | chained |
|---|---|---|---|---|
| `test_cli.py` (kept) | json, os, shutil, signal, subprocess, sys, tempfile, time | `CLAUDE_PROXY`, `PROXY_DIR`, `PROXY_STATE_FILE`, `_backup_proxy_state`, `_cli_start_with_plain_keys`, `_create_test_config`, `_create_test_keys_plain`, `_remove_test_state_file`, `_restore_proxy_state`, `_start_proxy_server_directly`, `cleanup_lock_files`, `fail`, `find_free_port`, `info`, `pass_`, `run_cli`, `warn` | `_sink_tiers_and_vendors` | 3 intra-test imports |
| `_cli_support.py` | subprocess | `_read_child_stderr` | — | — |
| `test_cli_commands.py` | json, os, shutil, socket, subprocess, tempfile, time | `CLAUDE_PROXY`, `_backup_proxy_state`, `_cli_start_with_plain_keys`, `_close_child_stdin`, `_create_test_config`, `_create_test_keys_plain`, `_read_child_stderr`, `_remove_test_state_file`, `_restore_proxy_state`, `_send_proxy_request`, `_start_mock_upstream`, `_start_proxy_server_directly`, `cleanup_lock_files`, `fail`, `find_free_port`, `info`, `pass_`, `proxy_status`, `run_cli`, `warn` | — | — |
| `test_cli_startup.py` | json, os, shutil, subprocess, sys, tempfile | `PROXY_STATE_FILE`, `_STATE_FILE_PRESENT_AFTER_IMPORT`, `_create_test_config`, `_create_test_keys`, `_create_test_keys_plain`, `_start_proxy_server_directly`, `fail`, `find_free_port`, `pass_`, `run_cli` | `_drain_after_exit`, `_sink_tiers_and_vendors` | — |
| `test_cli_port.py` | json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time | `PROXY_STATE_FILE`, `_backup_proxy_state`, `_cli_start_with_plain_keys`, `_create_test_config`, `_create_test_keys_plain`, `_remove_test_state_file`, `_restore_proxy_state`, `_start_proxy_server_directly`, `cleanup_lock_files`, `fail`, `find_free_port`, `info`, `pass_`, `run_cli` | `_drain_after_exit`, `_sink_tiers_and_vendors` | — |

The sets are derived mechanically from member bodies at HEAD by a scope-aware free-name scan (flat per-member scope subtraction — nested-scope shadowing not modeled; adequate for this source, proven by the GREEN derivation-equality pass), intersected with the stdlib, `_harness`, and support candidate universes; the gate re-derives the same sets from the working-tree member bodies and asserts exact equality with this table, asserts that no member references a member housed in another file (support-affinity: only the pinned support imports exist), and asserts `test_cli_commands.py` imports **no** support name. A member-derived name the tester finds genuinely unused after a real edit is a stop-and-report, never a silent import drop. The three intra-test imports in the kept file are pinned as ordered (commands, startup, port).

### Catalog sync (planner lane, Step 2)

`doc/test-catalog.html`:

1. **Category 9** (`<h3 id="cat-9">Category 9 — CLI Lifecycle</h3>`, current h4 at L887): the current single section anchors on `<h4><code>tests/test_cli.py</code> — CLI lifecycle</h4>` and holds **26 `<li>` entries — the HEAD catalog is one short of the file's 27 tests: `test_cli_unreadable_state_file_distinct_from_absent` was never cataloged** (pre-existing gap, acknowledged here and deliberately not fixed inside a verbatim move; it is reachable in the kept section's prose via the docstring). Replace with four `<h4>` sections in this order, descriptive prose suffixes: `tests/test_cli.py` — stop and state-file lifecycle (5 `<li>`); `tests/test_cli_commands.py` — the command surface: start, status, reload (8); `tests/test_cli_startup.py` — startup aborts and state paths (6); `tests/test_cli_port.py` — port ownership and readiness (7). 5+8+6+7 = 26 ✓. Per-section `<li>` order is the module's def order; entries move **byte-identical** (including the ` (added 2026-11-04)` annotations on the readiness entries).
2. **Module-map table**: replace the `<tr><td><code>test_cli.py</code></td>
    <td>CLI lifecycle: start, stop, status, reload</td></tr>` row (L222–223) with five rows in this order — kept: "CLI stop and state-file lifecycle (kept module; chains the three sub-module `<code>ALL_TESTS</code>` lists)"; `_cli_support.py`: "Not a test module. Shared CLI-test helpers, moved byte-verbatim from <code>test_cli.py</code>" (the `_compat_support.py` row's form); commands: "The command surface: start validation and templates, stdout cleanliness, status, reload"; startup: "Startup aborts, state paths, per-run isolation, run_cli-loop state cleanup"; port: "Port ownership, occupied-port refusals, per-attempt stderr, readiness-wait contract". Emission form pinned as in the previous partitions (`<tr><td><code>FILE</code></td>` + newline + four spaces + `<td>DESC</td></tr>`); each filename cell exactly once.
3. **Three prose accuracy fixes** (count-free rewords in the planner lane): (a) the L80 phrase "removals the <code>test_cli.py</code> bodies perform go through the shared <code>_remove_test_state_file()</code> helper" → "removals the CLI test modules' bodies perform go through the shared <code>_remove_test_state_file()</code> helper" (the sentence's leading "the" ends the previous line; the anchored phrase starts mid-sentence); (b) the `test_lifecycle.py` module-map row's "the behavioral no-arg pin is the spawned <code>s.main()</code> path in test_cli.py" → "…in <code>test_cli_startup.py</code>"; (c) Category 15's `test_lifecycle_entry_wrapper` `<li>` (L1154): "the spawned <code>s.main()</code> driver in test_cli.py." → "…driver in <code>test_cli_startup.py</code>." — the same referent as (b) at a second location the initial survey's `head`-truncated grep missed (found by five audit lenses).

Then: full gate exits 0; `python scripts/check_doc_anchors.py` exits 0. Do not refresh any other counts. No other catalog row carries cli counts (checked).

### Rollback

`git restore --source=HEAD --staged --worktree tests/test_cli.py` (Step 1's tracked file) and — once Step 2 has touched it — `git restore --source=HEAD --staged --worktree doc/test-catalog.html`; **precondition:** each tracked file's only uncommitted changes are this plan's edits. The four new files are untracked and are **left in place** by rollback — inert for the aggregator (the restored kept file chains nothing) but still importable and runnable standalone: do not `--list` or run them until the user removes them (the gate's `C.parses-*` FAILs name any file left behind). Their eventual removal is the user's, never a scripted `rm`. The gate script and green-sim generator under `tmp/verification/` and the generated tree at `tmp/green-sim-cli/` are untracked verification artifacts and survive by design. The gate is a pre-change-HEAD tool: after the Step 10 commit a re-run aborts at its HEAD-calibration check — expected post-commit behavior, not a fault.

### Byte-identity sources

Every moved def/class segment is byte-identical to `HEAD:tests/test_cli.py`'s same-named segment (name-keyed sha256; classes compared as their `ClassDef` statement source). Riding comment blocks (11 physical, pinned as 9 positions incl. the stacked pair as a composite) are gate-checked positionally adjacent above their member in the source's block/blank/def geometry and text-identical to HEAD's block, each conserved exactly once across the partition. New-file-only text (docstrings, import blocks, footers, `ALL_TESTS` restructures) is pinned above, not sha-pinned. The kept file's 6 moved members are sha-identical to their HEAD segments; its 7th member, `ALL_TESTS`, is the pinned restructure.

## Tests to investigate for retirement

None — members move, no test's coverage changes.

## Summary

**Problem.** `tests/test_cli.py` is the suite's next-largest over-threshold module (2,572 lines, 27 tests, 8 helper functions, 4 readiness classes) — the next target of the /refactor-split test-partition campaign after the chat-transform partition. Its docstring names the mixed commands ("start, stop, status, reload, stdout cleanliness, and proxy-state cleanup"); the port-ownership and readiness halves carry their own helper/class rigs; two cross-cluster helpers serve three families each. Eleven riding comment blocks (7 banners + 4 plan-provenance prose blocks) ride inside one file.

**Approach.** Partition into a kept stop/state-file file + three feature-area files + one support leaf, following the campaign's mechanics (byte-verbatim moves, name-keyed sha256 gates, chained-ALL_TESTS registration with the aggregator byte-identical, catalog re-section). The support leaf (`_cli_support.py`, the `_compat_support.py` precedent) holds the two cross-cluster helpers — the recorded design lesson of the compat partition (no sibling-import seams); `_wait_port_closed` and `_assert_startup_aborted` co-locate with their consumers.

**Key decisions** (user-approved grouping, 2026-11-28).
- kept: stop ×4 + SIGTERM + the `_read_state` three-outcome contract (unreadable ≠ absent) — the state-file lifecycle.
- commands: start's stdout/validation/template surface + status ×2 + the cross-command tier/key lines + reload; `_wait_port_closed` co-locates (both consumers).
- startup: the abort/path family; `_assert_startup_aborted` co-locates.
- port: the port-ownership and readiness rigs whole (4 helpers + 4 classes are single-family).
- support: `_sink_tiers_and_vendors` (6 consumers, 3 families) + `_drain_after_exit` (2 families) + the sinks-fail-fast prose block that rides above `_drain_after_exit`.
- `test_start_stdout_not_contaminated` rides commands (a successful start's stdout, not an abort path); `test_cli_unreadable_state_file_distinct_from_absent` rides kept (the state-file read contract); SIGTERM rides kept (the stop mechanism).
- The source `ALL_TESTS` order interleaves the clusters — kept-then-siblings pinned as deliberate; the gate pins subsequences + slug-set equality, never the interleaved order.

**Baseline (measured 2026-11-28 at HEAD `4c63fcd`, pre-change tree):** full suite **555 passed / 0 failed / 555 total**, exit 0 (the chat-transform partition's committed state; measured during that plan's rounds and re-verified at this plan's start). The corpus holds this plan's two planner scripts (gate + green-sim generator, canonical spawn-isolation blocks, census "2 spawners, 0 fail") so the corpus hook passes during-plan; it reverts to failing-by-design after the post-commit sweep until the next plan seeds it (documented in the two preceding partition plans).

**Out of scope:** the remaining over-threshold test modules (`test_tier_routing.py` 2,087, `_harness.py` 2,045, `test_trace.py` 1,744, `test_mode_dispatch.py` 1,612) — each its own plan; the corpus-hook vacuity contract; the catalog's missing `unreadable` entry (acknowledged, out of a verbatim move's lane).

## Repo Mode

Public

## Document Overrides

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| A moved member misses a dependency in its new file | `NameError` at import, suite red | Derived-import tables are gate-pinned exact per file (incl. the support imports); full suite + standalone `--list` verifies are the gate; affinity derived and gate-checked at HEAD |
| Separator/prose-block drift makes the move non-verbatim | Gate byte-checks fail, red round | 2-blank separators pinned; the 10 riding blocks gate-checked adjacent + text-identical (the stacked pair as a composite); per-member sha256 vs HEAD |
| ALL_TESTS concatenation breaks count or slugs | Suite count/slug drift | Gate asserts per-file exact pairs vs HEAD-filtered subsequences, total 27, slug-set equality; aggregator untouched |
| Support leaf drifts into a test module (gains ALL_TESTS/footer) | Registration double-count | Gate asserts the absence of `ALL_TESTS`, footer, and `__main__` in `_cli_support.py` |
| Catalog sync drops, duplicates, or reorders an `<li>` | Doc/test catalog desync | 1:1 distribution pinned (5/8/6/7 of the 26 at HEAD) in def order; gate asserts per-section sequences + the five module-map rows + the two prose fixes; `check_doc_anchors.py` in Step 2 |
| Post-sweep corpus-hook failure mistaken for a plan regression | False alarm in a later session | Baseline documents the designed vacuity behavior; carried from the preceding partition plans |

## Proposed Changes

1. **Step 1 (tester): Partition** — the five-file edit exactly as pinned above.
   → tester verify (scripted): `python3 ./tmp/verification/2026-11-28-partition-cli-gate.py --tests` exits 0.
   → tester verify: `python tests/test_claude_proxy.py` exits 0.
   → tester verify: standalone `--list` per new module (8/6/7, pinned slugs); kept `--list` 27; one single-test run per new module, each PASSED.
   → tester verify: `python scripts/check_spawn_isolation.py` PASS.
2. **Step 2 (planner): Catalog sync** — `doc/test-catalog.html` per the Catalog sync section, then the full gate exits 0 and `check_doc_anchors.py` exits 0.

## Guidance for Planner

- **Files to modify (What to sync):** `doc/test-catalog.html` — the Catalog sync section above is the spec (planner lane; the three precedent partitions assigned the catalog to the planner in a dedicated step). CLAUDE.md's `tests/` line stays true; no other doc names the cli test modules beyond the three prose fixes above (the remaining `test_cli.py` mentions are the rebuilt Category 9 section itself, L923's SIGTERM reference — which stays true, the test remains kept — and file-agnostic mentions).
- **`doc/architecture.html`, `doc/operations.html`, `README.md`:** reviewed — none names test modules; no update needed. **Out-of-lane acknowledged:** `tests/test_lifecycle.py`'s docstrings (L19/L112 s.main() pointer, L137 `_ProxyHTTPServer` reference) and `_harness.py` L117's "test_cli.py bodies" phrase also become stale — the retry-streaming r1 disposition applies (frozen test code is not edited inside a verbatim move; the catalog is the maintained index); a later doc pass may re-point them.
- **`.claude/mega-audit-files.json`:** no declared audit locations exist in this repo.
- **Gate authoring:** `./tmp/verification/2026-11-28-partition-cli-gate.py` — RED-calibrated against the pre-change tree (every FAIL an exact not-yet-done condition), spawn-isolation-compliant (canonical mkdtemp + three-assignment block + atexit cleanup before its subprocess spawns), carries `--tests` phase gating catalog checks to the full run, BinOp left-spine descent + synthetic-shape selfcheck for the restructured kept `ALL_TESTS`, plain-List shape checks on sibling `ALL_TESTS`, AST `__main__`-guard footer checks (guard presence + exact pinned call), support-leaf shape checks (`ALL_TESTS`/footer/`__main__` absence), scope-aware import re-derivation with the harness order-convention pin, support-affinity checks, guarded working-tree reads, riding-block handling with per-block geometry incl. the stacked composite, a visible Phase-C wholesale-skip note, and HEAD-parse guarding routed to the exit-2 calibration abort. GREEN state proven by `./tmp/verification/2026-11-28-partition-cli-green-sim.py` — itself carrying the same canonical block — which mechanically generates the pinned post-partition tree (five files + HEAD's aggregator and `_harness` + the synced catalog) into a staging directory renamed atomically to `tmp/green-sim-cli/` (outside the spawn-isolation corpus) with a completion marker the gate's `--root` mode requires; the full gate exits 0 there and the sim modules `--list` live.
- **Pre-implementation mega-audit:** ≥5 test files change — run it after gate calibration, before the tester round (the three precedents).
- **When:** Step 2 runs after Step 1's green verifies, before `/update-and-commit`.

## Cross-References to Prior Plans

| Prior Plan | Deferred Issue | Resolution |
|------------|----------------|------------|
| 2026-11-28-partition-chat-transform | — | Mechanics, chained registration, footer-guard AST checks, per-block riding geometry, atomic staging sim, and gate disciplines adopted wholesale |
| 2026-11-27-partition-retry-streaming | — | Per-block riding geometry origin; the single-line import precedent |
| 2026-11-26-partition-test-compat | — | The support-leaf precedent (`_compat_support.py` → `_cli_support.py`) and chained-ALL_TESTS origin |

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-11-28 | Initial plan | Survey at `4c63fcd`: 2,572 lines, 27 tests, 8 helper functions + 4 readiness classes (12 non-test members), plain-List `ALL_TESTS` (27 interleaved pairs), 10 riding comment blocks (7 banners + 3 plan-provenance prose blocks; one stacked pair above the uncatalogued-selector test; two prose blocks above helpers, one above `_FakeProc`). User approved the 5-file grouping with support leaf and five judgment calls (unreadable-state → kept; stdout-cleanliness → commands; sigterm → kept; support leaf over sibling seams; `_wait_port_closed` co-locates). Mechanical derivation: `_sink_tiers_and_vendors` (6 consumers, 3 families) and `_drain_after_exit` (2 families) are the cross-cluster pair → support; per-file import tables derived scope-aware (the harness order convention pinned: uppercase, underscore, lowercase). Catalog region mapped: one h4 (`cat-9`) with **26 `<li>` — the unreadable-state test was never cataloged (pre-existing gap, acknowledged not fixed)**; module-map row L222–223; two stale prose mentions pinned for count-free reword (L80 "test_cli.py bodies" → "CLI test modules' bodies"; the `test_lifecycle.py` row's "s.main() path in test_cli.py" → `test_cli_startup.py`, the pinned test being `test_startup_abort_exits_one_with_failing_stderr` at L1590) | 4-file variant (no support leaf; siblings import the two helpers from kept) — user chose the support leaf per the compat design lesson; `test_cli_unreadable_state_file_distinct_from_absent` catalog entry — pre-existing gap, out of a verbatim move's lane |
| 2026-11-28 | Gate authored + RED-calibrated + GREEN proven (`./tmp/verification/2026-11-28-partition-cli-gate.py`, `…-green-sim.py`, planner lane) | RED: `--tests` 20 PASS / 5 FAIL, full 25 PASS / 13 FAIL — every FAIL an exact not-yet-done condition (four destination files absent / catalog unsynced); all HEAD preconditions PASS. GREEN: the sim generator built the pinned tree under `tmp/green-sim-cli/` (outside the corpus; staging + completion marker); full gate **100/100 exit 0** there; sim `--list` live (kept 27 = 6 own + 21 chained; commands 8 / startup 6 / port 7); support-leaf teeth negative-tested (a bare `__main__` guard appended to the sim support file FAILs `C.support-no-main-guard`; regenerated → 100/100); `check_spawn_isolation.py` PASS ("2 spawners, 0 fail, 1 skip"). Riding blocks are pinned by HEAD span+count (gate and generator both extract block text from HEAD by span — no transcribed block text anywhere), and the stacked pair above the uncatalogued-selector test is pinned as one 8-line composite. Calibration caught and fixed five real gate/generator defects: (1) the S-phase riding-adjacency slice dropped the blank run from the comparison (end bound `mline-1-blanks` instead of `mline-1`) — same off-by-`blanks` bug recurred in the C-phase slice and was fixed there too (sim caught it); (2) the composite's shape check forbade its own internal blank — the check now requires every nonblank span line to start with `#`; (3) the cross-file-reference check flagged the designed support imports — support names whitelisted; (4) the ALL_TESTS `want` pairs were built by zipping def-order names with source-order slugs — misaligned; `want` is now HEAD-order-derived with a pinned slug-set equality; (5) the derivation injected `run_cli` into the support leaf (footer-awareness keyed on membership, not file kind) — now keyed on test-file-ness. The generator caught and fixed: the same slug-pairing zip bug (def-order names × source-order slugs — the gate's subsequence check refused the mispaired registration; mapping now derived from HEAD pairs), the `tests/` double-prefix on the catalog section lookup, and the prose-A anchor spanning a line break (the sentence's leading "the" ends the previous line; anchors now start mid-sentence and the plan's Catalog sync quotes the on-line form) | — |
| 2026-11-28 | Mega-audit iteration 1 (pre-implementation, run `wf_bfbcd91a-16f`, 9 lenses; 17 findings: 0 High / 7 Medium / 10 Low, verdict **non-blocking** — 0 High exits the iteration loop at the first run; report at `./tmp/reports/2026-11-28-partition-cli-mega-audit-2026-11-28.json`) | Five lenses (defect-tracer, reality-checker, conflict-resolver, edge-case-explorer, boundary-checker) converge on one real root: a **second** stale `s.main()` prose mention at catalog L1154 (Category 15's `test_lifecycle_entry_wrapper` li: "driver in test_cli.py") — the initial survey's grep was `head`-truncated and missed it. Fixed as prose fix (c): re-pointed to `<code>test_cli_startup.py</code>`, gate-pinned (`D.prose-fix-c`), generator-applied; the completeness claims updated to three; GREEN re-proven **101/101**, RED 20/5 `--tests` / 25/14 full (+1 catalog check). Mediums: the order-independence evidence gap closed by stating the explicit precedent (fifth committed kept-then-siblings reorder; the four standalone module verifies are the per-cluster order evidence) rather than a new shuffle run. Lows fixed beyond severity: `_always_refusing` Kind cell `def` → `class` (AST-verified; the plan's own 39 arithmetic required the class reading); the riding-block arithmetic reworded to the physical truth — **11 blocks** (7 banners + 4 prose), the earlier "10 + stacked pair" wording double-counted L799–801 and omitted L803–806 (9 pinned positions); the module-map check hardened to per-filename count==1; the kept header states the restructured `ALL_TESTS`'s 29 lines explicitly; the Rollback section now warns that untracked siblings left by a partial rollback remain runnable standalone and must not be `--list`-ed or run until removed. Acknowledged, no fix (with precedent): `tests/test_lifecycle.py`'s docstring pointers (L19/L112/L137) and `_harness.py` L117's "test_cli.py bodies" phrase — the retry-streaming r1 disposition applies (frozen test code is not edited inside a verbatim move; the catalog is the maintained index); per-file Phase-C loops (the visible-skip note disposition, chat-transform r2); the chained-import design note (accepted as designed). Remaining `test_cli.py` mentions sweep-verified: L923's SIGTERM reference stays true (kept), the rest are the rebuilt section itself | — |
| 2026-11-28 | Tester round (`~/bin/claude-tester`, `--operate 2026-11-28-partition-cli --project-root /home/wsong83/proj/claude-retry-proxy`; report at `./tmp/reports/2026-11-28-partition-cli-tester-2026-11-28.json`) | **SUCCESS** — Step 1 executed on the sim route: the generator-built tree's five modules placed into `tests/`; full suite **555/555** (count unchanged), gate `--tests` **86/0**, standalone `--list` kept 27 (6 own + 21 chained) / commands 8 / startup 6 / port 7, aggregator byte-identical, `check_spawn_isolation.py` PASS ("2 spawners, 0 fail, 1 skip"). One documentation discrepancy reported and fixed in-plan below: the Move Inventory's "9 pinned positions" was stale — the gate's `RIDING_BLOCKS` carries **10** entries (11 physical blocks, the stacked pair folded to one composite), re-verified against the gate constants before this row's edit | — |
| 2026-11-29 | Step 2 catalog sync (planner lane, five Edits splicing the gate-proven sim regions) | cat-9 re-sectioned into the four `<h4>` sections (kept 5 li — the uncatalogued unreadable-state test excluded per the acknowledged pre-existing gap — commands 8 / startup 6 / port 7, def order, li texts byte-verbatim from HEAD), five module-map rows (kept chaining annotation + the support leaf's "Not a test module" row), prose fixes (a)/(b)/(c) applied as exact-substring replacements. Verify chain: full gate on the real tree **100 PASS / 0 FAIL, exit 0** (the sim root's 101st check is the sim-only `C.green-sim-marker`), `check_doc_anchors.py` exit 0, `diff` real vs `tmp/green-sim-cli/doc/test-catalog.html` **IDENTICAL**. Plan Metadata amended: the never-created `baseline-suite-cli.log` removed from `retire_inventory` (the Baseline section cites the chat-transform committed count re-verification; the tester report is the count evidence) and the review-report date moved to 2026-11-29 (Phase 6 launches today) | — |
| 2026-12-05 | Provenance recovery + independent verification (researcher, beiyuan, HEAD `d0b9034`) | The 2026-11-29 manchester run was **never committed and never reached beiyuan**: this tree still holds the unpartitioned `test_cli.py` (2,572 lines, all 27 tests; the four new modules absent), and the local untracked copy of this plan vanished (sync round-trip or manual cleanup) while surviving at `manchester:~/proj/claude-retry-proxy/plans/` — recovered via `ssh cat` into `tmp/plans/` (byte-identical, 359 lines). Researcher verification of every pinned claim on THIS tree, all green: 40/40 members name+span-exact vs AST (0 mismatches, 0 unpinned; the only other top-level statements are the docstring L1 and `__main__` guard L2571, both covered by the footer handling); counts 27 = 6+8+6+7 tests, 8 helpers, 4 classes, 1 const; `ALL_TESTS` 27 pairs at the pinned span with the interleaved-order claims verified (commands-first, stdout-after-stop, unreadable between port-ownership and readiness); all 11 riding blocks text+geometry verified incl. the L799–807 stacked composite and the L370–373 banner+prose wrap (the plan's own mega-audit r1 arithmetic — 11 blocks, stacked pair folded — is what the tree shows); `_start_mock_upstream` at L33; `__main__` at L2571; catalog claims current at `d0b9034` (Category 9: 26 `<li>`, unreadable uncataloged, module-map row present); `test_cli.py` unchanged since `8d1b312` (pre-dating the `4c63fcd` inventory), so every anchor is valid at HEAD. **Execution caveats for the implementing round on this tree:** (1) the manchester `tmp/verification/` machinery (gate + green-sim generator + `tmp/green-sim-cli/`) is absent here — re-author per the gate-authoring History row, or execute with equivalent verification coverage; the Step 1 verify list stands as the acceptance contract; (2) full-suite baseline is now **566** (not the historical 555) — the count-unchanged expectation updates accordingly; (3) `_harness.py` changed since (`cc291cc` mock-upstream dedup: public builder names/signatures preserved, `_start_mock_upstream` verified present at `test_cli.py:33`) — the Derived Imports tables re-derive identically, gate-checked at round time; (4) `doc/test-catalog.html` gained entries since (`d0b9034`) — the pinned catalog claims re-verified current (see above) | — |
| 2026-12-05 | Gate + generator re-authored on this tree (planner lane; manchester machinery unrecoverable — ssh BatchMode refused from this session's shell) and RED/GREEN calibrated | `./tmp/verification/2026-11-28-partition-cli-gate.py` + `…-green-sim.py` re-authored per the gate-authoring History row. Calibration caught and fixed eight real defects: (1) the completeness scan did not pin the import block (same bug fixed in both scripts); (2) a `"".join(lines)` parse crash; (3) the members-order check omitted the trailing `ALL_TESTS` const every destination module carries; (4) the support-leaf `__main__` raw-literal scan false-positived on the docstring's own "no __main__ footer" text — replaced with AST-level absence (no `ALL_TESTS` assign, no top-level `If`, no top-level `run_cli` call); (5) xfile-refs' housed-elsewhere set wrongly included the support members (support references are legal by design); (6) the derivation was not footer-aware — `run_cli` rides every footer-bearing module's `_harness` set (kept and commands members never call it); (7) both scripts carried a non-canonical isolation block — replaced with the verbatim canonical form after `check_spawn_isolation.py` flagged both, corpus then PASS ("3 spawners, 0 fail, 1 skip"); (8) the A-phase disk-vs-HEAD identity guard also compared `doc/test-catalog.html`, which Step 2 legitimately modifies — scoped to the two never-touched files only (caught at Step 2's full-gate verify, exit-2 abort). A WinError 5 on the staging rename (Windows AV holding fresh files) got a bounded retry. RED `--tests` **18 PASS / 5 FAIL / 39 skip**, RED full **23 PASS / 12 FAIL / 42 skip**, exit 1, every FAIL an exact not-yet-done condition, all HEAD preconditions PASS. GREEN: generator exit 0, sim `--list` live (kept 27 = 6 own + 21 chained / commands 8 / startup 6 / port 7, order-exact), full gate `--root tmp/green-sim-cli` **79 passed / 0 failed, exit 0**. Teeth 4/4 — appended `__main__` guard on the sim support leaf → `C.support-no-main-guard`; member-line mutation → `C.sha-commands`; collapsed seam blank → `C.seps-startup`; dropped chained import → `C.imports-kept` — each exactly its named FAIL with clean regeneration. Generated geometry reproduces the recorded manchester line counts exactly (kept 650 / commands 862 / startup 415 / port 629; catalog 1,441 lines = 1,421 + this tree's `d0b9034` entries). Mega-audit not re-run: satisfied by the recorded 2026-11-28 non-blocking run (0 High, all findings folded into the plan, no step/spec change since — Audit Accumulation counters 0) plus the same-day researcher re-verification of every pinned claim on this tree | — |
| 2026-12-05 | Tester round (`~/bin/claude-tester`, `--operate 2026-11-28-partition-cli --project-root D:\proj\claude-retry-proxy --timeout 7200`; report at `./tmp/reports/2026-11-28-partition-cli-tester-2026-12-05.json`) | **SUCCESS** — Step 1 executed on the sim route (the generator-built five modules placed into `tests/`): gate `--tests` **63/0** post-change (RED baseline 18/5 re-verified pre-change), full suite **566/566, exit 0** (count unchanged vs the `d0b9034` baseline — the plan's 566 expectation confirmed), standalone `--list` kept 27 (6 own + 21 chained) / commands 8 / startup 6 / port 7 order-exact, one PASSED single-test run per new module, aggregator `--list` 566 with the 27 cli slugs contiguous at the `CLI_TESTS` position + aggregator `-t cli-reload` PASSED, aggregator and `_harness.py` byte-identical to HEAD, `check_spawn_isolation.py` PASS. One new tester-lane helper: `tmp/verification/2026-11-28-partition-cli-suite-run.py` (spawn-isolation-compliant suite runner emitting the suite transcript) — added to Plan Metadata's verification_scripts and retire_inventory. Three discrepancies reported, all dispositioned: the acknowledged pre-existing catalog gap (preserved by design); the Final Results section still carrying manchester's 555 count (planner reconciles at finalization); the out-of-lane stale doc pointers (retry-streaming r1 disposition applies) | — |
| 2026-12-05 | Step 2 catalog sync (planner lane): the gate-proven sim catalog spliced onto the real tree (byte-copy of `tmp/green-sim-cli/doc/test-catalog.html` after a 40-line diff review confirming exactly the pinned change set: three prose fixes, 1→5 module-map rows, the cat-9 li redistribution 5/8/6/7 in def order with li texts byte-identical) | Verify chain: `diff` real vs sim **IDENTICAL**; full gate on the real tree **77 passed / 0 failed, exit 0** (after calibration defect 8 — the A-phase disk-identity guard scoped to the two never-touched files; the exit-2 abort it initially raised at this verify is recorded in the gate-authoring row above); `check_doc_anchors.py` exit 0; working tree exactly the five test files + the catalog | — |
| 2026-12-05 | Phase 6 review (report at `./tmp/reports/2026-11-28-partition-cli-review-2026-12-05.json`) | **COMMIT READY — non-blocking**: 0 Critical / 0 Warning / 1 Suggestion, all dimensions clean. The reviewer independently re-derived 39/39 members byte-identical to HEAD, 11/11 riding blocks text+geometry identical, every free name in all five modules resolving (symtable), no unused imports, acyclic chained imports, 566 unique aggregator slugs contiguous at the `CLI_TESTS` position, pyc-vs-source freshness, and 35/35 catalog li byte-identical — corroborating every gate claim. The one Suggestion was actionable (new-file-only text) and **applied**: `tests/_cli_support.py`'s docstring claimed both helpers are "consumed across the stop, startup, and port files", but `_drain_after_exit` never serves the stop file — reworded to per-helper parentheticals; the pinned docstring, generator, and gate were updated in lockstep (calibration defect 9: the generator's clean-tree guard also read the two plan-touched files from disk — now git-show-based, mirroring defect 8), sim regenerated (GREEN-SIM COMPLETE, gate full 78/0), the real support leaf re-synced byte-identical (REAL==SIM), real `--tests` 62/0, real full gate 77/0, `check_doc_anchors.py` exit 0, and a fresh full-suite run launched on the final tree. Five hunches and four areas-not-fully-verified recorded in the report, all under standing dispositions (moved-member text, acknowledged catalog gap, full-suite non-rerun policy) | — |

## Plan Metadata

```json
{
  "plan_id": "2026-11-28-partition-cli",
  "steps": [
    "Step 1: Partition",
    "Step 2: Catalog sync"
  ],
  "coder_files": [],
  "tester_files": [
    "tests/test_cli.py",
    "tests/_cli_support.py",
    "tests/test_cli_commands.py",
    "tests/test_cli_startup.py",
    "tests/test_cli_port.py"
  ],
  "doc_files": [
    "doc/test-catalog.html"
  ],
  "verification_scripts": [
    "./tmp/verification/2026-11-28-partition-cli-gate.py",
    "./tmp/verification/2026-11-28-partition-cli-green-sim.py",
    "./tmp/verification/2026-11-28-partition-cli-suite-run.py"
  ],
  "retire_inventory": [
    "./tmp/verification/2026-11-28-partition-cli-gate.py",
    "./tmp/verification/2026-11-28-partition-cli-green-sim.py",
    "./tmp/verification/2026-11-28-partition-cli-suite-run.py",
    "./tmp/green-sim-cli/",
    "./tmp/green-sim-cli.staging-*/",
    "./tmp/verification/__pycache__/",
    "./tmp/reports/2026-11-28-partition-cli-mega-audit-2026-11-28.json",
    "./tmp/reports/2026-11-28-partition-cli-tester-2026-12-05.json",
    "./tmp/reports/2026-11-28-partition-cli-suite-2026-12-05.log",
    "./tmp/reports/2026-11-28-partition-cli-review-2026-12-05.json"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 0 | 2026-11-28 |
| steps_changed_since_audit | 0 | 2026-11-28 |
| files_changed_since_audit | 0 | 2026-11-28 |

## Documentation

- `doc/test-catalog.html` Category 9 re-sections in Step 2, planner lane (four file sections, 1:1 `<li>` distribution of the 26 cataloged entries in def order, byte-identical descriptions, five module-map rows incl. the support row, the three prose accuracy fixes). No other doc names cli test modules beyond the three prose fixes; CLAUDE.md's `tests/` line stays true; README does not enumerate test modules.

## Final Results

**Completed 2026-12-05 — status COMPLETED (Phase 6 review COMMIT READY; commit pending user approval).**
This section records the re-execution on this tree (HEAD `d0b9034`); the 2026-11-29 manchester round it supersedes never committed and never reached this tree.

**Files changed:**
- `tests/test_cli.py` — kept module: 650 lines, 6 tests (incl. the never-cataloged `test_cli_unreadable_state_file_distinct_from_absent`) + the restructured chained `ALL_TESTS` (6 own pairs `+ COMMANDS_TESTS + STARTUP_TESTS + PORT_TESTS`; `--list` resolves 27 = 6 own + 21 chained)
- `tests/_cli_support.py` — new support leaf (not a test module): `_drain_after_exit` + `_sink_tiers_and_vendors`, byte-verbatim; docstring carries this round's review fix (per-helper consumption parentheticals)
- `tests/test_cli_commands.py` — new: 862 lines, 8 tests + `_wait_port_closed`
- `tests/test_cli_startup.py` — new: 415 lines, 6 tests + `_assert_startup_aborted`
- `tests/test_cli_port.py` — new: 629 lines, 7 tests + 8 non-test members (4 helpers + 4 stub classes incl. `_always_refusing`)
- `doc/test-catalog.html` — Step 2 catalog sync (Category 9 re-sectioned into four `<h4>` sections in def order — kept 5 cataloged li, the unreadable-state test's pre-existing catalog gap acknowledged not fixed; five module-map rows with the kept-row chaining annotation and the support row; the three prose accuracy fixes); byte-identical to the green-sim reference
- `tests/test_claude_proxy.py` + `tests/_harness.py` — untouched, byte-identical to HEAD (the aggregator's `CLI_TESTS` import is unchanged)

27 tests + 12 non-test members conserved across the five files.

**Test results:** full suite on the final tree **566 passed / 0 failed / 566 total, exit 0** (baseline: the `d0b9034` committed count 566, re-verified by the researcher row; count unchanged); transcript at `./tmp/reports/2026-11-28-partition-cli-suite-2026-12-05.log` (566 PASSED markers, zero FAILED). Gate `--tests` **62/0** on the real tree (RED baseline 18/5), full gate **77/77, exit 0** on the real tree and **78/78** on the sim root; standalone `--list` kept 27 / commands 8 / startup 6 / port 7 order-exact; one PASSED single-test run per new module; aggregator `--list` 566 with the 27 cli slugs contiguous at the `CLI_TESTS` position + aggregator `-t cli-reload` PASSED; `scripts/check_spawn_isolation.py` PASS ("3 spawners, 0 fail"); `scripts/check_doc_anchors.py` exit 0. Every moved member verified sha256-identical to HEAD by both the gate and the Phase 6 reviewer (name-keyed; the reviewer additionally symtable-verified free-name resolution in all five modules, no unused imports, acyclic chained imports, 566 unique aggregator slugs, and pyc-vs-source freshness).

**Issues resolved:** none — the plan adopted no deferrals and filed none; the Issue Log stayed empty through the 2026-11-28 audit iteration, the manchester tester round, and this tree's full re-execution.

**Deferred issues:** none.

**Review:** Phase 6 **COMMIT READY** (schema verdict "Issues found — non-blocking") — 0 Critical / 0 Warning / 1 Suggestion (report at `./tmp/reports/2026-11-28-partition-cli-review-2026-12-05.json`): the support leaf's docstring claimed both helpers are consumed across all three families, but `_drain_after_exit` never serves the stop file — new-file-only text, so actionable; fixed in place with the pinned docstring, generator, and gate updated in lockstep and the full verify chain re-run green (sim 78/0, real `--tests` 62/0, real full 77/0, anchors exit 0, final-tree suite 566/566). The manchester round's four review suggestions were artifacts of that tree's round and do not carry; this round's reviewer independently corroborated the byte-identity claims (39/39 members, 11/11 riding blocks incl. the stacked composite, 35/35 catalog li) and found the partition clean on every dimension.

**Mega-audit:** 1 iteration, non-blocking (2026-11-28 r1: 0 High / 7 Medium / 10 Low — all fixed or dismissed with precedent; the report lives on the manchester machine and is absent here; the sweep names that inventory entry already-retired). The re-execution did not re-run the audit: no step or spec change since it ran (Audit Accumulation counters 0), and the same-day researcher row re-verified every pinned claim on this tree.
