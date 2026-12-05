# Plan: Adopt psutil for cli.py PID liveness/kill (terminate-only, contract-preserving)

**Plan ID:** 2026-12-05-psutil-cli-pid-liveness
**Created:** 2026-12-05

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| doc-claude-md-mechanism-stale | Resolved | 2026-12-05 ([report](tmp/reports/2026-12-05-psutil-cli-pid-liveness-doc-claude-md-mechanism-stale.json)) | 2026-12-05 | planner (doc-sync: CLAUDE.md L128–129 → psutil; grep-verified clean) |
| step2-tester-grep-ctypes-src-scope | Resolved | 2026-12-05 ([report](tmp/reports/2026-12-05-psutil-cli-pid-liveness-step2-tester-grep-ctypes-src-scope.json)) | 2026-12-05 | tester (revision 2 verified green — rescoped grep exact, gates ALL PASS) |
| step1-gate-tasklist-in-docstring | Resolved | 2026-12-05 ([report](tmp/reports/2026-12-05-psutil-cli-pid-liveness-step1-gate-tasklist-in-docstring.json)) | 2026-12-05 | tester (revision 2 verified green — gate 14/14, invocation-token check discriminating) |
| psutil-cli-pid-liveness-kill | Resolved | 2026-12-04 (`defer-issue-psutil-cli-pid-liveness-kill.json`; scheduling precondition — after the test_cli partition — satisfied at `618912e`) | 2026-12-05 | This plan (Step 1) |

## Guidance for Coder

This is a **behavior-preserving replacement**, not a byte move: the hand-rolled
ctypes/tasklist/`os.kill` machinery (~90 lines) becomes psutil calls behind the
**preserved `is_pid_alive` module-level seam**. The seam is load-bearing:
`test_stop_returns_one_and_keeps_state_file_when_proxy_survives`
(tests/test_cli.py L321) drives `cmd_stop` in a child process stubbing
`cli.is_pid_alive`, `cli.kill_process_windows`, and `os.kill` **by name** — so
the module-level function must survive as the stub target and the test file
stays **byte-identical**. All seven `is_pid_alive` call sites (L461 cmd_start
already-running gate, L678 stop graceful-shutdown gate, L710/L736/L740 stop
force-kill/poll/re-check, L780/L823 status) call the seam — no call-site edits.
psutil `terminate()` is platform-exact: `TerminateProcess` on Windows, `SIGTERM`
on POSIX — the same primitives the branches being deleted used. **No
`psutil.kill()` anywhere** (the no-SIGKILL-escalation contract, doc/operations.html
stop-contract warn box, stays true verbatim).

`doc/operations.html` is **not** in your file list — documentation is the
planner's lane; this plan's Guidance for Planner carries the one-line doc edit.

### Current code (HEAD `cddfcc1`; cli.py unchanged since `c4e710a`, so the deferral's line pins hold — planner-verified 2026-12-05)

- `is_pid_alive(pid)` L53–111: Windows ctypes cascade — OpenProcess
  SYNCHRONIZE → PROCESS_QUERY_LIMITED_INFORMATION → WaitForSingleObject(0),
  alive ⇔ ret == WAIT_TIMEOUT; fallback `tasklist /FI "PID eq N"` substring
  with 5 s timeout; tasklist error → conservative **True**. POSIX:
  `os.kill(pid, 0)`, OSError → False. `_trace("is_pid_alive: …")` lines
  throughout.
- `kill_process_windows(pid)` L114–138: OpenProcess(PROCESS_TERMINATE) →
  TerminateProcess(handle, 0) → True; null handle / exception → False.
- Stop path L709–753 — step 3 is **platform-asymmetric today**: Windows
  terminate + `sleep(0.3)` and **no poll** (L712–714); POSIX SIGTERM
  best-effort (OSError swallowed) + a ≤5 s monotonic poll at 0.3 s intervals
  (L715–737). Step 4 (L739–745): still alive → trace + `WARNING: Proxy PID
  {pid} may still be running` on stderr + **return 1, state file preserved**.
  Step 5 (L747–753): state file removed best-effort. Steps 4–5 are
  **byte-unchanged** by this plan.
- `import signal` appears only at L716 (the POSIX branch); `import ctypes`
  only at L66 and L121 — both inside the code this plan deletes.

### Step 1 edit spec

**`pyproject.toml`** — dependencies gain one line (after httpx2):

    "psutil",  # PID liveness/kill in cli.py only; releases carried no
               # provenance/Trusted Publishing as of the 2026-12-04 check —
               # accepted by user decision (third-party-library policy)

Bare name, no floor beyond current-stable (7.2.2 verified on this host).

**`src/claude_retry_proxy/cli.py`** — three edits:

1. Top-level `import psutil` (manager-only module; server/lifecycle never
   import cli — the ~30–80 ms import cost lands on `claude-retry-proxy`
   commands only). Replaces the lazy `import ctypes` / `import subprocess`
   inside the deleted branches (`subprocess` remains imported where the
   server spawn uses it — inside `cmd_start`, L338 — untouched).
2. `is_pid_alive` — body rewrite, seam name and trace prefixes preserved:

       def is_pid_alive(pid):
           """Check if process is alive (cross-platform, via psutil).

           psutil.pid_exists handles uniformly what the old cascade
           approximated: access-mask classes on Windows (OpenProcess-based,
           exit-code aware), os.kill(pid, 0) semantics on POSIX — an
           unreaped zombie still reads alive, exactly as before, which is
           the safe property the stop contract documents. Check failure
           reads conservative-True, matching the old tasklist-error stance.
           """
           _trace("is_pid_alive: pid={}".format(pid))
           if pid is None:
               _trace("is_pid_alive: pid is None -> False")
               return False
           try:
               alive = psutil.pid_exists(pid)
           except Exception as e:
               _trace("is_pid_alive: psutil error: {}, assuming alive".format(e))
               alive = True
           _trace("is_pid_alive: {}".format(alive))
           return alive

3. Stop step 3 — unified, deleting `kill_process_windows` and the
   per-platform branches (the old L717–734 rationale comment condenses; the
   full rationale lives in the doc's warn box, which stays verbatim):

       # 3. Force kill if still running. psutil terminate() is the same
       #    primitive the old branches used (TerminateProcess on Windows,
       #    SIGTERM on POSIX). No SIGKILL escalation: PID liveness is not
       #    proxy identity, the state file is deliberately preserved on
       #    failure, and an unrecoverable kill of an unverified PID would
       #    repeat on every later stop — see doc/operations.html#stop-contract.
       if pid and is_pid_alive(pid):
           _trace("cmd_stop: force-killing pid={}".format(pid))
           try:
               psutil.Process(pid).terminate()
           except psutil.NoSuchProcess:
               _trace("cmd_stop: process already gone")
           except psutil.AccessDenied as e:
               _trace("cmd_stop: access denied terminating pid={}: {}".format(pid, e))
           time.sleep(0.3)
           deadline = time.monotonic() + 5
           while time.monotonic() < deadline and is_pid_alive(pid):
               time.sleep(0.3)

   `import signal` (old POSIX branch, L716) is deleted with the branch.

### Contract pins (every row test-exercised by the existing suite)

| Case | Before | After | Δ |
|---|---|---|---|
| pid None | False | False | none |
| Windows alive/dead | WAIT_TIMEOUT / WAIT_OBJECT_0 | `pid_exists` bool | none — equivalence pinned by the real-process stop tests, not by internals |
| Windows access-denied classes | mask ladder → tasklist fallback | psutil uniform handling | none observable |
| POSIX alive (incl. unreaped zombie) | `os.kill(pid, 0)` True | `pid_exists` True | none — the documented safe property |
| POSIX dead | False | False | none |
| Liveness-check machinery failure | tasklist error → True | `except` → True | none |
| Stop, Windows | TerminateProcess + 0.3 s, **no poll** | TerminateProcess + **unified ≤5 s poll** | **DELTA A (deliberate, doc-aligned)** — see Overrides |
| Stop, POSIX | SIGTERM + ≤5 s poll | SIGTERM (via psutil) + same poll | none |
| Target vanished mid-stop | null handle → False / OSError swallowed | `NoSuchProcess` caught → proceed | none |
| Survives the wait | rc 1 + stderr WARNING + state preserved | same | none |
| Confirmed dead | state file removed best-effort | same | none |
| Stub seam | driver stubs `is_pid_alive` / `kill_process_windows` / `os.kill` by name | first preserved; latter two stubs become inert attribute assignments (legal) — the child now runs the real `psutil.Process(424242).terminate()`, which lands in the pinned `NoSuchProcess` catch; see the out-of-scope note for why the fake PID is unreachable as a live target | none — test byte-identical |

### Explicitly out of scope

- **Zombie-awareness** (`p.status() != psutil.STATUS_ZOMBIE`): a *behavior
  change* — today zombies read alive on POSIX and the doc's warn box states
  that as the safe property. No incident drives the change; dismissed.
- Process-identity hardening via (pid, create_time) matching: the deferral's
  noted possible follow-up, untouched.
- Any edit to `tests/` — the suite pins the contract as-is. This includes the
  surviving-proxy test's driver, whose `kill_process_windows` / `os.kill`
  stubs become inert after the swap: the child then attempts a **real**
  `psutil.Process(424242).terminate()` (user decision 2026-12-05: accept +
  document). The attempt is unreachable-by-construction as a live target —
  Windows PIDs are multiples of 4 and 424242 % 4 == 2, so `OpenProcess` can
  never name a real process; the Linux default `pid_max` (32768) is below it,
  and a collision requires a raised `pid_max` *and* that exact PID live at
  that instant. It therefore lands in the pinned `NoSuchProcess` catch and the
  test outcome is unchanged (`is_pid_alive` stubbed True → ≤5 s poll → rc 1 +
  state preserved). The test's own docstring line "so nothing is ever
  signalled" (tests/test_cli.py L333–334) becomes stale as a result; the
  byte-identical pin deliberately leaves it in place.
- Any edit to `doc/` by the coder — the one-line operations.html parenthetical
  is the planner's (Guidance for Planner).

## Guidance for Tester

- Baseline **566/566** at `cddfcc1` (planner-verified: `--list` prints 566
  entries); expectation **count unchanged**, and the three test files that
  exercise this code (`tests/test_cli.py`, `tests/_cli_support.py`, plus the
  untouched aggregator) are **byte-identical to HEAD** after the round —
  verify by sha256.
- **DELTA A timing:** `test_stop_returns_one_and_keeps_state_file_when_proxy_survives`
  takes ~5 s on **both** platforms under the unified poll (previously ~0.3 s
  on Windows via the stubbed no-op kill and absent poll; ~5 s on POSIX
  already). Driver timeout is 60 s — expect PASS, slower.
- Verification chain: `python tests/test_claude_proxy.py` exits 0 (transcript
  to `tmp/reports/2026-12-05-psutil-cli-pid-liveness-suite-<date>.log`);
  standalone run of the kept cli module; aggregator `--list` 566;
  `python scripts/check_spawn_isolation.py` PASS;
  `python scripts/check_doc_anchors.py` exit 0 (runs after the planner's doc
  edit — it gates that edit).
<!-- UPDATED: revision 2 — issue step2-tester-grep-ctypes-src-scope: the dead-machinery grep is cli.py-scoped (vimcrypt.py's ctypes usage is legitimate and untouched by this plan) and drops the bare tasklist token (the docstring's historical mention is deliberate) -->
- Import-isolation greps (discrete, traceable): `grep -rn "import psutil"
  src/` → **exactly one hit** (cli.py); `grep -n
  "kill_process_windows\|ctypes\|import signal" src/claude_retry_proxy/cli.py`
  → **zero hits**. The bare word `tasklist` remains in the `is_pid_alive`
  docstring by design ("matching the old tasklist-error stance"); the
  invocation token `"tasklist"` is what must be absent — the scripted gate
  asserts exactly that.

## Summary

Replaces cli.py's hand-rolled PID liveness/kill machinery (Windows ctypes
cascade + tasklist fallback + `kill_process_windows`, ~90 lines) with psutil
7.2.2 (`pid_exists` + `terminate()`), scoring on the third-party-library
policy's four goals: edge classes handled uniformly (access masks, per-check
subprocess spawns gone), ~-70 code lines, no Win32 constants to re-verify,
one maintained dependency instead of three OS mechanisms. The stop contract —
terminate-only, no SIGKILL escalation, rc 1 + WARNING + preserved state file
on survival, state removed only on confirmed death — is preserved exactly and
remains pinned byte-identically by the existing suite. One deliberate delta
(A): the Windows stop path gains the documented ≤5 s post-terminate poll it
never had. Adopts and retires `defer-issue-psutil-cli-pid-liveness-kill`.

## Repo Mode

Public (publish convention at commit: `plans/<id>.md` + `content.json`
entry, `Plan:` footer, no AI mentions per global rules).

## Document Overrides

1. **DELTA A — Windows stop gains the ≤5 s post-terminate poll** (today:
   0.3 s then re-check). Doc-aligned: operations.html has documented the
   5-second wait as *the* stop contract all along; the Windows shortcut was
   the artifact. Strictly safer (fewer false rc-1 alarms). Test-visible only
   as the +~4.7 s timing note above.

## Risks

| Risk | Consequence | Mitigation |
|---|---|---|
| `pid_exists` platform-internal equivalence overclaimed | Subtle liveness regression on one OS | Pinned by behavior, not internals: the suite's real-process stop/start/status tests run on both hosts; the deferral's 2026-12-04 verification (7.2.2 imports, `pid_exists` dispatches to compiled per-platform code) is on record |
| psutil is the second compiled dependency | Supply-chain posture | User-blessed 2026-12-04 (option A); no-provenance acceptance documented in pyproject |
| NoSuchProcess / AccessDenied unhandled | Trace-time crash instead of proceed | Both caught explicitly in the pinned spec; AccessDenied leaves the ≤5 s poll to classify (alive → rc 1 path) |
| +5 s on one suite test misread as a hang | False tester failure | Timing expectation pinned in Guidance for Tester |
| Driver's inert stubs confuse a later reader | Speculative churn | Documented here and in the out-of-scope note; the test stays byte-identical — no cleanup rider |

## Proposed Changes

1. **Step 1: Implement the psutil swap (coder round)** — exactly per the
   edit spec above: the pyproject dependency line and the three cli.py edits.
   psutil must be importable in the round's environment first (7.2.2 is
   installed on this host; a manchester round runs `pip install psutil`
   first — networked).

   **Files to modify:**
   - `pyproject.toml`
   - `src/claude_retry_proxy/cli.py`

   → coder verify (scripted): script at
   `./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step1.py` — proves
<!-- UPDATED: revision 2 — issue step1-gate-tasklist-in-docstring: the gate asserts the quoted "tasklist" invocation token, not the bare word (the mandated docstring keeps "tasklist-error stance") -->
   the pyproject dep line, the top-level `import psutil` in cli.py, the
   surviving module-level `is_pid_alive` seam, zero
   `kill_process_windows`/`ctypes`/`import signal` hits and zero quoted
   `"tasklist"` invocation tokens in cli.py (the docstring's historical
   `tasklist-error` mention is deliberate — issue
   `step1-gate-tasklist-in-docstring`),
   the pinned stop-path shape (`psutil.Process(pid).terminate()` +
   `NoSuchProcess`/`AccessDenied` catches + monotonic ≤5 s poll), psutil
   import isolation (exactly one `import psutil` hit in `src/`, and it is
   cli.py), and a clean `import claude_retry_proxy.cli`; exits 0 iff every
   check passes (authored RED pre-change 2026-12-05 — see History).
   → coder verify (auto): `python -c "import claude_retry_proxy.server"`
   exits 0 — the server/lifecycle surface never imports psutil.
   → tester verify: the stop cluster in tests/test_cli.py stays green
   byte-identically, including
   `test_stop_returns_one_and_keeps_state_file_when_proxy_survives`
   (~5 s under the unified poll; DELTA A).

2. **Step 2: Verify the swap (tester round)** — the Guidance-for-Tester
   chain in full.

   → tester verify: `python tests/test_claude_proxy.py` exits 0 — 566/566,
   count unchanged vs baseline `cddfcc1` (transcript under
   `tmp/reports/2026-12-05-psutil-cli-pid-liveness-suite-<date>.log`).
   → tester verify: `tests/test_cli.py`, `tests/_cli_support.py`, and
   `tests/test_claude_proxy.py` byte-identical to HEAD (sha256).
   → tester verify: standalone cli-module run green; aggregator `--list`
   prints 566.
   → tester verify: `python scripts/check_spawn_isolation.py` PASS;
   `python scripts/check_doc_anchors.py` exit 0 (after the planner's doc
   edit).
<!-- UPDATED: revision 2 — same rescoping as Guidance for Tester (issue step2-tester-grep-ctypes-src-scope) -->
   → tester verify: import-isolation greps — `import psutil` exactly one hit
   in `src/` (cli.py); zero hits for
   `kill_process_windows|ctypes|import signal` in
   `src/claude_retry_proxy/cli.py` (the docstring's bare `tasklist` mention
   is deliberate).

## Guidance for Planner

Documentation you execute yourself (not the coder — planner.md forbids
listing `doc/**` in the coder's file table):

- **Files to modify:**
  - `doc/operations.html`
- **When:** after the coder round, before the tester round (Step 2's chain
  runs `scripts/check_doc_anchors.py`, which gates this edit).
- **What to sync:** the stop-contract parenthetical at L429:
  `(<code>taskkill</code> on Windows, <code>SIGTERM</code> on POSIX)` →
  `(<code>TerminateProcess</code> on Windows via psutil,
  <code>SIGTERM</code> on POSIX)`. One line. The edit fixes pre-existing
  staleness — the code has used OpenProcess+TerminateProcess via ctypes
  (never taskkill) since before this deferral — and names the new mechanism
  in one stroke. The 5-second-wait sentence (L428) and the no-SIGKILL warn
  box (L441–450, including the zombie sentence) stay byte-verbatim and
  become *more* accurate on Windows under the unified poll.
  <!-- UPDATED: revision 3 — issue doc-claude-md-mechanism-stale: the CLAUDE.md half of the original claim ("README and CLAUDE.md name no mechanism — grep-verified") was false; the 2026-12-05 grep covered README only -->
  README.md names no mechanism (grep-verified 2026-12-05). CLAUDE.md **did**
  name the deleted mechanism (L128–129, `ctypes`/`os.kill`) — edited by the
  planner on 2026-12-05 to name psutil (grep-verified post-edit). Test-catalog's
  TerminateProcess mentions (L89, L936) describe SIGTERM platform semantics in
  tests — unaffected.

Also planner-owned:

- No pre-implementation mega-audit: 2 coder files / 3 files total / 2 steps,
  below the ≥5 threshold; the suite is the gate and the contract table is
  the review checklist.
- Step 1 needs psutil importable in the round's environment — verified
  installed (7.2.2) on this Windows host; a manchester round must
  `pip install psutil` (networked) before Step 1's verifies. The plan's own
  steps need no network: the pyproject line is hygiene for the *next*
  install, not a runtime requirement.
- Retires `defer-issue-psutil-cli-pid-liveness-kill.json` via the Issue Log
  row above at `/update-and-commit` Step 9.6.

## Cross-References to Prior Plans

| Plan | Relationship |
|---|---|
| 2026-11-28-partition-cli | Where the pinning tests now live (kept `test_cli.py` holds the stop cluster; port-ownership tests are lifecycle-side, unaffected); baseline provenance |
| 2026-10-15-posix-shutdown-and-stop-reporting | Origin of the stop-contract reordering and of the surviving-proxy regression guard this plan must keep green byte-identically |
| 2026-12-04-forwarder-consolidation | 566/566 baseline provenance |

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-12-05 | Initial draft (researcher, HEAD `cddfcc1`) | Survey: cli.py unchanged since `c4e710a` (deferral line pins hold); seam discovery — the surviving-proxy test stubs `is_pid_alive`/`kill_process_windows`/`os.kill` by name, so the module-level seam must survive and the test file stays byte-identical (inert stubs documented); stop step-3 asymmetry found (Windows 0.3 s no-poll vs POSIX ≤5 s poll) → DELTA A unifies on the documented contract; operations.html L429 found doubly stale (names `taskkill`, code has always used TerminateProcess via ctypes) — one line fixes both; no README/CLAUDE.md/test-catalog edits needed; zombie-awareness scoped out (behavior change, no incident); user direction: draft the psutil plan now (precondition satisfied at `618912e`) and file the tier-preamble dedup deferral (`defer-issue-tier-preamble-dedup.json`, filed same day) | — |
| 2026-12-05 | Planner review (pins + template conformance) | All line pins verified against HEAD `cddfcc1` (seam L53–111, kill helper L114–138, stop path L709–753, seven call sites, `import signal`/`ctypes` confinement, doc parenthetical L429, 566 baseline via `--list`, psutil 7.2.2 on host); doc edit moved coder→planner lane (template boundary); steps carried owner-executable verification lines; scripted gate authored at `./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step1.py` and proven RED pre-change (exit 1, 10 FAIL lines: dep line, top-level import, four dead-machinery hits, three stop-path shape checks, isolation; the four both-sides checks — seam survival, poll presence, clean cli/server imports — PASS as expected); Plan Metadata conformed; stub-seam consequence documented (real terminate on unreachable fake PID 424242 — accept + document, user decision 2026-12-05) | — |
| 2026-12-05 | Spec revision (/update-plan) | Two Plan Errors fixed — both planner-authored checks unsatisfiable as written; the implementation itself was correct and is left in the tree: [step1-gate-tasklist-in-docstring](tmp/reports/2026-12-05-psutil-cli-pid-liveness-step1-gate-tasklist-in-docstring.json) — the gate's whole-file tasklist scan became a quoted invocation-token check, re-proven discriminating (1 hit at HEAD, 0 post-change) and now ALL PASS exit 0; [step2-tester-grep-ctypes-src-scope](tmp/reports/2026-12-05-psutil-cli-pid-liveness-step2-tester-grep-ctypes-src-scope.json) — the tester grep rescoped from `src/` to `src/claude_retry_proxy/cli.py` and its pattern swaps the bare `tasklist` for `import signal` (vimcrypt.py's ctypes usage is legitimate and untouched); planner doc edit applied between the rounds (operations.html L429 parenthetical; check_doc_anchors exit 0, 274 anchors) | — |
| 2026-12-05 | Tester round + revision 3 (/update-plan, finalize) | Tester verdict SUCCESS ([report](tmp/reports/2026-12-05-psutil-cli-pid-liveness-tester-2026-12-05.json)): 566/566 (563 exercised + 3 platform-gated self-skips, count unchanged vs `cddfcc1`), standalone cli module 27/27, DELTA A survivor case 8.79 s wall inside the 60 s driver timeout, three pinned test files sha256-identical, revision 2's two issues verified green; tester hardening adopted: both gate scripts gained the canonical spawn-isolation block after `check_spawn_isolation.py` failed them (no gate assertion changed), and the tester authored `tmp/verification/2026-12-05-psutil-cli-pid-liveness-step2.py` (9 checks) plus a suite-runner helper; new issue [doc-claude-md-mechanism-stale](tmp/reports/2026-12-05-psutil-cli-pid-liveness-doc-claude-md-mechanism-stale.json) — the plan's "README and CLAUDE.md name no mechanism" claim was half-false (CLAUDE.md L128–129 named the deleted ctypes/os.kill mechanism; the earlier grep covered README only) — closed by the planner's CLAUDE.md edit, grep-verified clean | — |

## Plan Metadata

```json
{
  "plan_id": "2026-12-05-psutil-cli-pid-liveness",
  "steps": ["Step 1: Implement the psutil swap (coder round)", "Step 2: Verify the swap (tester round)"],
  "coder_files": ["pyproject.toml", "src/claude_retry_proxy/cli.py"],
  "tester_files": [],
  "doc_files": ["doc/operations.html"],
  "verification_scripts": ["./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step1.py", "./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step2.py", "./tmp/verification/2026-12-05-psutil-cli-pid-liveness-suite-runner.py"],
  "retire_inventory": [
    "./tmp/reports/2026-12-05-psutil-cli-pid-liveness-coder-2026-12-05.json",
    "./tmp/reports/2026-12-05-psutil-cli-pid-liveness-tester-2026-12-05.json",
    "./tmp/reports/2026-12-05-psutil-cli-pid-liveness-suite-2026-12-05.log",
    "./tmp/reports/2026-12-05-psutil-cli-pid-liveness-suite-2026-12-05.log.done",
    "./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step1.py",
    "./tmp/verification/2026-12-05-psutil-cli-pid-liveness-step2.py",
    "./tmp/verification/2026-12-05-psutil-cli-pid-liveness-suite-runner.py"
  ],
  "repo_mode": "Public",
  "document_overrides": ["doc/operations.html: Windows stop path gains the documented ≤5 s post-terminate poll (DELTA A) (Reason: unifies the platform-asymmetric shortcut on the stop contract operations.html has documented all along; strictly safer — fewer false rc-1 alarms)"]
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 0 | 2026-12-05 |
| steps_changed_since_audit | 0 | 2026-12-05 |
| files_changed_since_audit | 0 | 2026-12-05 |

## Documentation

- `doc/operations.html` stop-contract section: the L429 parenthetical edit is
  the only doc change, executed by the planner between the two rounds (see
  Guidance for Planner — What to sync carries the exact old→new text).
- `scripts/check_doc_anchors.py` gates the doc edit at Step 2.
<!-- UPDATED: revision 3 — CLAUDE.md doc-sync added (issue doc-claude-md-mechanism-stale) -->
- `CLAUDE.md` CLI `start` bullet: names the deleted `ctypes`/`os.kill`
  mechanism — planner edited L128–129 on 2026-12-05 to name psutil
  (`pid_exists` / `Process.terminate()` — `TerminateProcess` on Windows,
  `SIGTERM` on POSIX); grep-verified clean afterwards (no
  `ctypes`/`tasklist`/`kill_process_windows` outside test-catalog's
  test-semantics mentions).
- README: no mechanism named — no edits (grep-verified 2026-12-05).

## Final Results

**Status:** COMPLETED — 2026-12-05 (both steps executed; no in-scope issues remain)

**Implementation** (4 files, net −70 lines, on HEAD `cddfcc1`):
- `pyproject.toml` — psutil dependency line with the no-provenance acceptance
  note (coder).
- `src/claude_retry_proxy/cli.py` — top-level `import psutil`; `is_pid_alive`
  rewritten over `psutil.pid_exists` behind the preserved module-level seam;
  stop step 3 unified on `psutil.Process(pid).terminate()` with the ≤5 s
  monotonic poll (DELTA A); `kill_process_windows`, the ctypes/tasklist
  cascade, and `import signal` deleted (coder).
- `doc/operations.html` — stop-contract parenthetical now names
  TerminateProcess-via-psutil (planner, between rounds).
- `CLAUDE.md` — CLI `start` bullet now names psutil (planner, post-tester
  doc-sync; issue `doc-claude-md-mechanism-stale`).

**Test results:** 566/566, 0 failed, count unchanged vs baseline `cddfcc1`
(563 exercised + 3 platform-gated self-skips, each pre-existing and by
design) — transcript `tmp/reports/2026-12-05-psutil-cli-pid-liveness-suite-2026-12-05.log`;
standalone cli module 27/27; aggregator `--list` 566; DELTA A timing confirmed
(surviving-proxy case 8.79 s wall, driver timeout 60 s); `tests/test_cli.py`,
`tests/_cli_support.py`, `tests/test_claude_proxy.py` sha256-identical to
HEAD; Step 1 gate ALL PASS (14 checks); Step 2 gate ALL PASS (9 checks);
`check_spawn_isolation.py` PASS; `check_doc_anchors.py` PASS (274 anchors).

**Issues resolved (4):** `psutil-cli-pid-liveness-kill` (the adopted deferral,
resolved by Step 1); `step1-gate-tasklist-in-docstring` and
`step2-tester-grep-ctypes-src-scope` (Plan Errors in planner-authored checks,
fixed in revision 2, verified by the tester); `doc-claude-md-mechanism-stale`
(Plan Error in the plan's doc claim, closed by the planner's CLAUDE.md edit).

**Deferred issues:** `psutil-cli-pid-liveness-kill` — adopted and retired by
this plan; the only deferral in scope.

**Transient artifacts:** the 7 `retire_inventory` entries in Plan Metadata (2
session reports, the suite transcript + its `.done` marker, 3 verification
scripts) sweep at Final; the three in-plan issue reports retire via their
Resolved Issue Log rows at `/update-and-commit` Step 9.6, as does the adopted
deferral's report.
