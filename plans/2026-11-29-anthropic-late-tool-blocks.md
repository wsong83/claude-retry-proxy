# Plan: Learn to strip Claude Code's mid-conversation tool-announcement blocks in anthropic mode

**Plan ID:** 2026-11-29-anthropic-late-tool-blocks
**Created:** 2026-11-29

## Issue Log

| Issue | Status | Found | Resolved | Resolved By |
|-------|--------|-------|----------|-------------|
| [review-discovery-loop-missing-mode-guard](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) — add an explicit `if mode != "anthropic": return result` before the discovery loop (Warning) | Resolved | 2026-11-29 | 2026-11-29 | tester |
| [review-compat-docstring-long-line](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) — wrap the 123-char `_compat_validate_strip_state_entry` docstring | Resolved | 2026-11-29 | 2026-11-29 | tester |
| [review-test5-docstring-order-independent](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) — reword test 5's docstring to what it actually pins | Resolved | 2026-11-29 | 2026-11-29 | tester |
| [review-test8-missing-probation-successes](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) — assert `probation_successes == 1` in test 8 | Resolved | 2026-11-29 | 2026-11-29 | tester |
| [review-mutate-entry-dead-param](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) — drop the unused `feature=` parameter from `_mutate_entry` | Resolved | 2026-11-29 | 2026-11-29 | tester |
| [anthropic-mode-forwarding-rejects-tool-addition](./tmp/reports/defer-issue-anthropic-mode-forwarding-rejects-tool-addition.json) — adopted from the 2026-11-28 deferral; the `late_tool_blocks` compatibility feature is the fix | Resolved | 2026-11-28 | 2026-11-29 | tester |

## Guidance for Coder

**Files to modify:** `src/claude_retry_proxy/compat.py`, `src/claude_retry_proxy/forwarder.py`.

**Do not touch:** `src/claude_retry_proxy/transforms_chat.py`, `tests/*`, `doc/**`, or any `.md` file. The chat-mode block-drop fix is already committed (commit `ccc8741`, HEAD) — its transforms/chat docs/tests are settled; this plan does not change them, and the working tree is clean at plan start.

**Run Steps 1–3 in ONE coder session.** Step 1 changes `_compat_stripped_body`'s signature from one arg to `(body, descriptor)`; the two existing call sites (forwarder `_compat_probe_outcome` and the discovery block) are not updated until Steps 2 and 3, so a tree that applied only Step 1 is unimportable. Steps 1, 2, and 3 land together.

**Step-by-step with verification:** each step below carries `(auto)` and `(scripted)` checks. Run the scripted gates with plain `python` from the repo root (never `-I`). The three gates already carry the canonical spawn-isolation block (PROXY_TRACE_FILE / PROXY_STATE_FILE / PROXY_FEATURE_COMPAT_FILE pointed under a `tempfile.mkdtemp()` before the first package import) — keep it.

## Guidance for Tester

**Tests to create (permanent):** a new module `tests/test_compat_late_tools.py` holding the nine tests below, plus shared fixtures added to `tests/_compat_support.py` and the registry-table entries added to `tests/test_compat.py`.

**Files to modify (tester lane):**
- `tests/test_compat_late_tools.py` (new)
- `tests/_compat_support.py` (the late-tool fixtures below; generalize `_walk_strips` and `_bootstrap_learned_state` so one implementation serves both features — `_mutate_entry` stays CM-scoped per Step 6c, which drops its unused `feature=` parameter)
- `tests/test_compat.py` (import + `ALL_TESTS` union + **both** per-feature tables: `VALID_ENTRY_BODIES` **and** `ALLOWED_STATE_KEYS_BY_FEATURE`)
- `doc/test-catalog.html` is **planner lane** — do not edit it; the planner syncs it after you finish.

`tests/test_claude_proxy.py` stays byte-identical: the aggregator imports `COMPAT_TESTS` from `tests/test_compat.py`, and that module unions the new module's list.

`STRUCTURED_400_BODY` (used by test 2) lives in `tests/test_compat_cm.py`, not `_compat_support.py`; import it cross-module in the new test file (`from test_compat_cm import STRUCTURED_400_BODY`) — this is the established pattern (`test_compat.py` already does `from test_compat_cm import ALL_TESTS …`). Do not duplicate the literal.

**Fixtures to add to `tests/_compat_support.py`:**

```python
# The exact generic body qwen's gateway returns for every rejected shape.
LATE_TOOL_GENERIC_400 = json.dumps({
    "request_id": "req_defer", "code": "InvalidParameter",
    "message": "Request body format invalid",
}).encode()


def _late_tool_request(model="sonnet", with_addition=True,
                       with_removal=False, include_cm=False, text="hello"):
    """An anthropic-mode client body carrying the client's mid-conversation
    tool-announcement message: role "system", a text block, and the
    Anthropic-only announcement blocks. The tool definition also rides in the
    top-level `tools` array (defer_loading), exactly as Claude Code sends it.
    """
    content = [{"type": "text",
                "text": "The following tools just became available and are "
                        "ready to use:\nmcp__x__y"}]
    if with_addition:
        content.append({"type": "tool_addition", "tool": {
            "type": "tool_definition",
            "definition": {"name": "mcp__x__y",
                           "input_schema": {"type": "object"}}}})
    if with_removal:
        content.append({"type": "tool_removal", "tool": {
            "type": "tool_reference", "name": "mcp__x__z"}})
    body = {
        "model": model,
        "max_tokens": 16,
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": text}]},
            {"role": "system", "content": content},
        ],
        "tools": [{"name": "mcp__x__y", "input_schema": {"type": "object"},
                   "defer_loading": True}],
    }
    if include_cm:
        body["context_management"] = CM_VALUE
    return body


def _body_has_late_tool_blocks(body):
    """True when a parsed body carries a tool_addition/tool_removal block."""
    try:
        for msg in body.get("messages", []):
            content = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if (isinstance(block, dict)
                        and block.get("type") in ("tool_addition",
                                                  "tool_removal")):
                    return True
    except Exception:
        return False
    return False


def _late_tool_count(requests):
    """Recorded upstream requests whose body carried an announcement block."""
    n = 0
    for r in requests:
        try:
            if _body_has_late_tool_blocks(json.loads(r["body"])):
                n += 1
        except Exception:
            pass
    return n


def _reject_unstripped_late_tool_responder():
    """400 generic when an announcement block is present, 2xx otherwise.
    Drives both discovery (unstripped 400) and the stripped retry."""
    def responder(info):
        try:
            body = json.loads(info["body"])
        except Exception:
            body = {}
        if _body_has_late_tool_blocks(body):
            return 400, "application/json", LATE_TOOL_GENERIC_400
        return _ok_response(info)
    return responder
```

**Fixture generalizations (add the helpers above, and three parameterizations so one implementation serves both features — existing callers keep working through the defaults):**

- `def _walk_strips(port, mock, n, request_fn=_cm_request, count_fn=_cm_count)` — body unchanged apart from using the two parameters (defaults preserve the CM callers). Tests 7/8 pass `request_fn=_late_tool_request, count_fn=_late_tool_count`. Also parameterize the failure message's "with cm" wording (derive a label from `count_fn.__name__` or take a `label=` argument) so a late-tool walk failure does not claim "cm".
- `def _bootstrap_learned_state(model="claude-sonnet-5", state="unsupported", request_fn=_cm_request, responder_fn=_reject_unstripped_responder)` — generalizes the currently CM-hardcoded helper (`_cm_request()` and `_reject_unstripped_responder()` are baked in at `_compat_support.py:338,346`). Internally build `responders = {"p": responder_fn()}` and send `request_fn()`, so tests 7/8 bootstrap the `late_tool_blocks` feature with `request_fn=_late_tool_request, responder_fn=_reject_unstripped_late_tool_responder`.
- `_mutate_entry` stays CM-scoped: it is **not** generalized with a `feature=` parameter. Step 6c drops that parameter (added during the first tester round but never used — tests 7/8 bootstrap instead). The five existing callers use the default.

No state-file seeding helper is otherwise needed; the probe tests drive the strip counter in memory.

**Tests to create:**

1. `test_late_tool_presence_detection` — unit: true for `tool_addition`, true for `tool_removal`-only, true when the block sits in a non-`system` message; false for a text-only announcement, string content, non-list content, non-dict body, and a missing `messages` key.
2. `test_late_tool_complaint_match` — unit: accepts the generic 400 body (the literal `LATE_TOOL_GENERIC_400`); rejects the context_management message-form body, the context_management structured body (`OBSERVED_400_BODY`/`STRUCTURED_400_BODY`), status 500, status 422, an unparseable body, an empty body, and a body past the nesting limit (mirror the existing matcher-shape test's deep input).
3. `test_late_tool_strip_body` — unit: removes both block types from a `[text, addition, removal]` content list, returns count 2, keeps the text block and the top-level `tools` array untouched; drops a message whose content is emptied; preserves `thinking`/`tool_use` blocks; leaves a malformed `messages` value untouched (returns 0).
4. `test_late_tool_learn_on_400_stripped_2xx` — integration (requirements i + ii): responder `_reject_unstripped_late_tool_responder()`; first request returns client 200 after exactly 2 upstream calls (one unstripped 400, one stripped 2xx) with `_late_tool_count(reqs) == 1`; a `compatibility_learned` event with `feature == "late_tool_blocks"`; the state file holds one entry with that feature. The second request makes exactly 1 upstream call whose body carries no announcement block.
5. `test_late_tool_cm_body_routes_to_cm` — integration (requirement iii): responder 400s with `OBSERVED_400_BODY` when the parsed body carries `context_management`, else 2xx (deliberately *tolerating* the block — this test pins CM-first routing/registry order, not a both-rejecting gateway; the both-present interaction is test 9); send one request carrying BOTH `context_management` and a `tool_addition` block (`_late_tool_request(include_cm=True)`). Assert client 200, exactly 2 upstream calls (the stripped retry drops only `context_management`), exactly one `compatibility_learned` event and its `feature == "context_management"`, no `late_tool_blocks` entry in the state file, and no second retry (no double-learn).
6. `test_late_tool_unconfirmed_400_learns_nothing` — integration (requirement iv): responder **always** returns `LATE_TOOL_GENERIC_400` (so even the stripped confirmation retry fails); request carries a block. Note the generic 400 *does* match the late-tool matcher — the point is that learning is withheld by the confirmation guard, not by matcher rejection. Assert client sees 400, exactly 2 upstream calls, a `compatibility_rejection_detected` event with `feature == "late_tool_blocks"`, no `compatibility_learned` event, and no entries in the state file.
7. `test_late_tool_probe_rejected_strips_retry` — integration: bootstrap-learn against `_reject_unstripped_late_tool_responder()` (one request), stop, restart with the same state path and the same reject responder; walk 31 stripped requests with `_walk_strips(..., request_fn=_late_tool_request, count_fn=_late_tool_count)`; request 32 is the unstripped probe → generic 400 → the immediate stripped retry (single upstream attempt) → 2xx → client 200. Assert `compatibility_probe_rejected` fired, the state file's `threshold` doubled to 64, and the retry call's body carried no announcement block.
8. `test_late_tool_probe_and_delist` — integration: bootstrap-learn as in test 7, restart with an always-2xx responder; walk 31 strips, request 32 is the unstripped successful probe → state `probation` with one probation success; walk 7 strips, request 40 is the second successful probe → `compatibility_delisted` and the entry is gone. Mirrors `test_compat_probation_cycle` for the new feature.
9. `test_late_tool_learns_with_learned_cm` — integration (the H-A regression; the audit's "CM learned, block rides along" case). Bootstrap a learned `context_management` entry via `_bootstrap_learned_state()` (its proxy is stopped on return). Restart with the SAME `state_path` and `_reject_unstripped_late_tool_responder()` (400 `LATE_TOOL_GENERIC_400` when the body carries a `tool_addition` block, else 2xx). Send `_late_tool_request(include_cm=True)`: CM is present+learned → stripped pre-emptively; the block is present+unlearned → forwarded. **Assert client 200 (not 400 — the pre-fix tree returns 400 here because the strip decision short-circuited discovery), a `compatibility_learned` event with `feature == "late_tool_blocks"`, a `late_tool_blocks` entry in the state file, and the stripped retry's upstream body carried no `tool_addition`.**

**Deliberate test parallelism (do not "de-duplicate"):** tests 4, 7, and 8 mirror the CM counterparts (`test_compat_learn_on_400_stripped_2xx`, `test_compat_initial_threshold_probe` / `test_compat_rejection_doubles_threshold`, `test_compat_probation_cycle`) because the suite is organized one module per feature (`test_compat_cm.py`, `test_compat_policy.py`, …) and the coder's Step 3 makes the dispatch descriptor-driven — the per-feature copies pin the new descriptor through the same branches. Name the CM counterpart in each test's docstring and record the intentional mirror in the tester session report so it reads as a decision, not an accident. If the tester judges the two slow probe walks (tests 7–8, ~40 live requests plus proxy restarts each) redundant, it may instead add ONE descriptor-parameterized probe/delist case in this module — tester's call, recorded in the report.

**Registry-table updates in `tests/test_compat.py` — TWO tables, both required.** `test_compat_state_roundtrip` iterates every registered feature (`for feature_name in sorted(compat.COMPAT_FEATURES)`) and indexes BOTH `VALID_ENTRY_BODIES` (line ~245) and `ALLOWED_STATE_KEYS_BY_FEATURE` (line ~271), plus `test_compat_state_write_metadata_only` reads the latter via `.get()`. Adding only one leaves the other raising `KeyError` and the suite red. Add, for `late_tool_blocks`, identical in shape to `context_management`:
- `VALID_ENTRY_BODIES["late_tool_blocks"]` = the same dict as the `context_management` entry with `"feature": "late_tool_blocks"` and `"mode": "anthropic"`.
- `ALLOWED_STATE_KEYS_BY_FEATURE["late_tool_blocks"]` = `ENVELOPE_STATE_KEYS | {"state", "threshold", "strip_counter", "probation_successes"}` (identical to the `context_management` row).

**Module wiring:** `tests/test_compat_late_tools.py` defines its own `ALL_TESTS` list and `__main__` footer (`run_cli(ALL_TESTS, "claude-retry-proxy tests: test_compat_late_tools")`); `tests/test_compat.py` imports `ALL_TESTS as LATE_TOOLS_TESTS` and appends it to its concatenation (after `REASONING_TESTS`). Module docstring: "late_tool_blocks live-loop tests: the mid-conversation tool-announcement blocks, their generic-400 complaint matcher, and the learn/strip/probe flow through a live proxy."

**Tests to investigate for retirement:** No test obsolescence identified — no behavior is removed. The only existing-test edits are additive (`VALID_ENTRY_BODIES`, the import/union, the two default-parameter helper generalizations).

## Summary

**Problem.** Claude Code 2.1.322 emits Anthropic Messages *content blocks* of type `tool_addition` / `tool_removal` inside mid-conversation `role: "system"` messages when MCP tools appear or disappear mid-session. The `anthropic` endpoint mode forwards the body verbatim (model rewrite + tool-pattern sanitize only), so strict third-party gateways reject every later request in the session with a body-less generic `400`. The chat-mode transform already drops these blocks (uncommitted working-tree fix, not touched here); anthropic mode has no handle on nested content-block types.

**Design decision — Option A (new compat feature `late_tool_blocks`).** Evaluated against the alternatives:

| Option | Verdict | Why |
|---|---|---|
| A. New compat feature `late_tool_blocks` (learning) | **Chosen** | Per-provider, learns only from a confirmed rejection, re-probes and delists when support arrives; reuses the whole existing state machine. Cost: the anthropic dispatch must generalize from one feature to an ordered list. |
| B. Per-provider static strip flag in `models.json`/`config.json` | Rejected | Touches the config schema, loader, validation and docs for a static, unlearnable setting; a provider that later supports the blocks would need a manual edit. |
| C. Unconditional strip in anthropic mode | Rejected | Degrades real Anthropic traffic (and any vendor that implements the beta), where the block is a meaningful in-band signal. |
| D. Synthesize a client-recognized error to trigger the client's own inline-tools fallback | Rejected | Depends on undocumented client error classification; the bundle's fallback (`Wr==="tool_addition"`) keys on recognizable signals, and qwen's generic `InvalidParameter` is not one. |

**Evidence the strip preserves tool availability.** The blocks are announcements, not definitions: the same tool rides in the top-level `tools` array with `defer_loading: true`. Verified in the installed 2.1.322 bundle: the announcement builder pushes `{type:"tool_removal",tool:{type:"tool_reference",name:...}}` and `{type:"tool_addition",tool:{type:"tool_definition",definition:...}}` into a `{role:"system",...}` message, while the deferred-tools fallback path reads the request's own tools array (`Ps`, entries carrying `defer_loading:!0`). The live-probe bisect already established the operational claim: baseline 200, `system`+`text` 200, `system`+`text`+`tool_addition` 400, and the same body with only the announcement blocks removed 200 — with `tools` intact. The accompanying text block stays, so the "tools just became available" signal still reaches the model. `tool_removal` needs no compensating edit either: the removed tool is absent from `tools`.

**Architecture (what changes).**

```
compat.py
  _FeatureDescriptor  + strip_body(dict)->count     (None for reasoning_field)
  LATE_TOOL_BLOCK_TYPES = ("tool_addition", "tool_removal")
  _late_tool_blocks_present / _late_tool_blocks_strip
  _late_tool_blocks_complaint_match   (generic 400, minus the CM shapes)
  _context_management_strip           (top-level pop, now descriptor-owned)
  _compat_stripped_body(body, descriptor)             (generic bytes helper)
  _compat_validate_strip_state_entry                  (shared validator)
  COMPAT_FEATURES: 3 entries — CM, reasoning_field, late_tool_blocks
  _features_for_mode(mode) -> list    (ordered; _feature_for_mode stays first-match)
  COMPAT_MULTI_FEATURE_MODES = ("anthropic",)         (multiplicity rule)

forwarder.py, anthropic mode only:
  request gate   : loop descriptors -> probe owner OR pre-emptive strip each
  probe outcome  : descriptor-driven match + strip, from the OUTBOUND body
  discovery      : loop descriptors, skip keys that already have an entry
```

**The multiplicity invariant, explicitly changed.** `_feature_for_mode`'s docstring, `_compat_validate_constants`'s warning, and `doc/compatibility.html` all stated "at most one feature per mode". The registry now allows multiplicity in `anthropic` only, declared by `COMPAT_MULTI_FEATURE_MODES = ("anthropic",)`; a duplicate in any other mode still warns. Dispatch order is registry order (`context_management` first, then `late_tool_blocks`), which is what keeps the two matchers from racing: the CM matcher is specific and checked first, and the late-tool matcher explicitly excludes every CM-matching body.

**Single-body contract.** The outgoing body is still built once before the retry loop; only compatibility retries re-enter the forward path. The one deliberate change is the source of the stripped retry body: `_compat_probe_outcome` and the discovery path now derive it from `rewritten_body` (the bytes actually forwarded) rather than the raw client body, so other learned strips are preserved on the retry and the strip is applied to the exact body that failed. The re-entry still re-runs `_sanitize_body_tools` (idempotent), so the retry body remains a fully built outbound body.

**Planner-determined decisions (flagged, not requester-confirmed):**
1. **Reused event names.** No new trace event. Every learner event already carries `feature`, so `compatibility_field_stripped` covers block removal; the doc's event wording is generalized from "field" to "feature element".
2. **No rediscovery for a key that already has an entry** (`if _compat_get(key) is not None: continue`). Without it, the broad late-tool matcher would burn a stripped retry on every unrelated 400 from a provider where the feature is already learned. This also applies to the existing CM feature (strictly a cost reduction: a learned key's strip is already pre-emptive, and probes own revalidation).
3. **A message emptied by the strip is dropped** from `messages` (the announcement carried nothing else); it is never replaced with an empty content list or an empty text block.
4. **Status 400 only.** The observed qwen failure is 400. A vendor reporting the same condition as 422 (probe evidence from 2026-11-16 saw deepseek reject the block with a typed 422) is out of scope; adding 422 to the matcher's accepted set is a one-line change if a live 422 is ever observed.
5. **Transform-failure reset.** The request-build `except` now releases a probe lock acquired earlier in the same `try` and clears the decision/presence state. Today a failing `json.dumps` (a documented RecursionError band) would leave the proxy-wide retry lock held forever; this is a latent deadlock, fixed while the block is being rewritten.
6. **A strip decision falls through to discovery (audit fix).** The former `if compat_decision is not None: return result` early return is deleted (Step 3f). With two anthropic features, that return would fire on every request carrying a learned feature (a strip decision is set for it), starving discovery of a second present-but-unlearned feature — the exact bug this plan fixes, in the "tools appear mid-session after `context_management` already learned" case. A strip decision now falls through; the discovery loop's per-key `_compat_get` guard skips the just-stripped learned feature and targets the unlearned one. Only a probe decision bypasses discovery (and it already returned via the `compat_owned` block). Decision 2's guard becomes live rather than dead code.
7. **Confirmation retry strips only the feature under confirmation.** When a request carries two *unlearned* anthropic features and the vendor rejects both, the one-feature confirmation retry still carries the sibling and returns 400, so neither learns from that request; after failed confirmations the key is suppressed. The same gap appears on the probe path: a probe owner (a learned feature sent unstripped) whose request also carries an unlearned sibling that the vendor rejects gets a 400 caused by the sibling, which `_compat_probe_rejected` records as a genuine re-rejection and doubles the owner's threshold even though the owner was not the cause. This is a documented limitation (doc + Risks), not fixed by stripping the sibling too: stripping an unlearned sibling and succeeding could attribute the 2xx to the wrong feature and falsely "learn" a feature the vendor actually supports (the Option-C degradation the design rejects). The operator recovers by sending a request carrying only one of the two.

**Out of scope.** `mcp_tool_use` / `mcp_tool_result` blocks (the 2026-11-16 retired probe recorded them as independently fatal on the same gateways). They are a different, non-announcement shape and would be a same-shape fourth descriptor; not part of this fix. No config surface, no admin UI change, no live qwen probing, no proxy restart.

## Repo Mode

Public

## Document Overrides

*(none — every documented rule remains in force; the multiplicity rule is changed in code and doc together)*

| Document | Rule Overridden | Reason |
|----------|----------------|--------|

## Risks

| Risk | Impact | Mitigation |
|------|--------|-----------|
| The generic 400 matcher triggers on unrelated 400s while a block is present | One extra upstream attempt per unrelated 400 until the feature is learned or suppressed | Learning requires a successful stripped retry (the confirmation guard); discovery is skipped for keys that already have an entry; after 3 failed confirmations the key is suppressed |
| A probe-owner request whose 400 is unrelated doubles the threshold | Re-probing is delayed | Bounded by `COMPAT_MAX_THRESHOLD`; documented in `doc/compatibility.html` |
| Both CM and late-tool are unsupported on one vendor *and both still unlearned on the same request* | The one-feature confirmation retry carries the sibling, so neither learns from that request (the key is suppressed after failed confirmations) | Documented limitation in `doc/compatibility.html`; recovered by a request carrying only one of the two. The realistic "one already learned" case works: decision 6 lets the unlearned feature be discovered on a later request |
| CM's stripped retry body changes (outbound instead of raw client bytes) | A byte-level behavioral delta in an existing feature | Re-entry re-sanitizes (idempotent); full suite plus the existing CM tests pin the strip; the late-tool probe-rejection test pins the new derivation |
| A strip decision now falls through to discovery (decision 6) | One extra discovery attempt when an unrelated 400 arrives on a strip-decision request that also carries another present, unlearned feature | Bounded by the shared retry lock and the confirmation guard — nothing is learned without a successful stripped retry |
| The strip hides a tool the model would otherwise discover from the block | Tool availability lost | Empirically disproved: the definition rides in `tools` and the stripped body returns 200; the text announcement remains |

## Proposed Changes

1. **Step 1 (coder): Register the `late_tool_blocks` feature in `compat.py`.**

   In `src/claude_retry_proxy/compat.py`:

   a. Module docstring: `Two features:` → `Three features:` and add a third bullet describing `late_tool_blocks` (anthropic mode): it strips the client's mid-conversation tool-announcement blocks (`tool_addition` / `tool_removal`) after a confirmed generic-400 rejection, on the same learn/probe/delist state machine as `context_management`. Keep the existing shared-plumbing paragraph.

   b. Below `COMPAT_REASONING_SELECTIONS` add:

   ```python
   # The Anthropic Messages block types Claude Code emits in mid-conversation
   # role:"system" announcement messages when tools appear or disappear. The
   # blocks are announcements: the definitions also ride in the top-level
   # `tools` array, so removing them preserves tool availability.
   LATE_TOOL_BLOCK_TYPES = ("tool_addition", "tool_removal")

   # Modes that may register more than one feature (dispatched in registry order).
   COMPAT_MULTI_FEATURE_MODES = ("anthropic",)
   ```

   c. Add the CM strip below the unchanged `_context_management_present` (~line 160); the presence body is byte-identical to today's, so this is an addition, not a rewrite:

   ```python
   def _context_management_present(body_json):
       """True when the client body carries the feature at top level."""
       return isinstance(body_json, dict) and COMPAT_FEATURE in body_json


   def _context_management_strip(body_json):
       """Remove the top-level feature. Returns the number of elements removed."""
       if isinstance(body_json, dict) and COMPAT_FEATURE in body_json:
           body_json.pop(COMPAT_FEATURE, None)
           return 1
       return 0


   def _late_tool_blocks_present(body_json):
       """True when any messages[*].content list carries an announcement block.

       Total: any shape it cannot interpret is False.
       """
       try:
           if not isinstance(body_json, dict):
               return False
           messages = body_json.get("messages")
           if not isinstance(messages, list):
               return False
           for msg in messages:
               if not isinstance(msg, dict):
                   continue
               content = msg.get("content")
               if not isinstance(content, list):
                   continue
               for block in content:
                   if (isinstance(block, dict)
                           and block.get("type") in LATE_TOOL_BLOCK_TYPES):
                       return True
           return False
       except Exception:
           return False


   def _late_tool_blocks_strip(body_json):
       """Remove announcement blocks from every message content list.

       Returns the number of blocks removed. A message whose content list is
       left empty by the removal is dropped: the announcement carried nothing
       else. The top-level `tools` array and the accompanying text blocks are
       untouched. Total.
       """
       try:
           if not isinstance(body_json, dict):
               return 0
           messages = body_json.get("messages")
           if not isinstance(messages, list):
               return 0
           removed = 0
           kept_messages = []
           for msg in messages:
               content = msg.get("content") if isinstance(msg, dict) else None
               if not isinstance(content, list):
                   kept_messages.append(msg)
                   continue
               before = len(content)
               kept = [b for b in content
                       if not (isinstance(b, dict)
                               and b.get("type") in LATE_TOOL_BLOCK_TYPES)]
               if len(kept) == before:
                   kept_messages.append(msg)
                   continue
               removed += before - len(kept)
               if not kept:
                   continue
               msg["content"] = kept
               kept_messages.append(msg)
           if removed:
               body_json["messages"] = kept_messages
           return removed
       except Exception:
           return 0
   ```

   d. After `_compat_rejection_match` (~line 658) add the matcher. It calls `_compat_rejection_match` first, so the CM feature owns its two shapes and the generic matcher can never race it:

   ```python
   def _late_tool_blocks_complaint_match(status, resp_body):
       """Recognize the generic 400 a strict gateway returns for these blocks.

       The observed qwen body carries no field-level detail
       (`{"code": "InvalidParameter", "message": "Request body format
       invalid"}`), so this matcher is deliberately generic: any 400 whose body
       parses to a JSON object, EXCEPT the context_management shapes, which
       that feature owns. Learning is guarded downstream — a match earns one
       stripped retry and nothing is learned unless that retry succeeds.
       """
       if status != 400 or not resp_body:
           return False
       if len(resp_body) > SETTINGS.max_body_size:
           return False
       if _compat_rejection_match(status, resp_body):
           return False
       data = _compat_guarded_parse(resp_body)
       return isinstance(data, dict)
   ```

   e. Rename `_compat_validate_context_management_entry` → `_compat_validate_strip_state_entry`; change its docstring's first line to `"""Shared validator for the strip-state features (context_management, late_tool_blocks). Total: None or a body dict."""`. Its body is unchanged.

   f. Replace `_compat_stripped_body` (line ~796) with:

   ```python
   def _compat_stripped_body(body, descriptor):
       """Derive a stripped copy of an outbound body via its descriptor. None
       if the body does not parse as a JSON object."""
       try:
           stripped = json.loads(body)
           if not isinstance(stripped, dict):
               return None
           descriptor.strip_body(stripped)
           return json.dumps(stripped).encode("utf-8")
       except Exception:  # total per _compat_guarded_parse (RecursionError is not a ValueError)
           return None
   ```

   g. `_FeatureDescriptor.__init__` gains a trailing `strip_body=None` parameter, stored as `self.strip_body`.

   h. Registry: CM gains `strip_body=_context_management_strip` and the renamed validator; append a third entry after `reasoning_field`:

   ```python
       "late_tool_blocks": _FeatureDescriptor(
           name="late_tool_blocks",
           mode="anthropic",
           present=_late_tool_blocks_present,
           complaint_match=_late_tool_blocks_complaint_match,
           validate_entry=_compat_validate_strip_state_entry,
           max_retries_per_request=COMPAT_MAX_RETRIES_PER_REQUEST,
           strip_body=_late_tool_blocks_strip,
       ),
   ```

   i. Multiplicity: in `_compat_validate_constants`, when `descriptor.mode` is already in `seen_modes`, `continue` if the mode is in `COMPAT_MULTI_FEATURE_MODES`; otherwise print the existing ambiguity warning. Update the registry comment above `COMPAT_FEATURES` to say multiplicity is allowed only for the modes in `COMPAT_MULTI_FEATURE_MODES`.

   j. Add `_features_for_mode` and keep `_feature_for_mode` as its first element:

   ```python
   def _features_for_mode(mode):
       """Every registered feature whose mode scope matches, in registry order."""
       return [d for d in COMPAT_FEATURES.values() if d.mode == mode]


   def _feature_for_mode(mode):
       """The first registered feature whose mode scope matches, or None."""
       for descriptor in COMPAT_FEATURES.values():
           if descriptor.mode == mode:
               return descriptor
       return None
   ```

   → coder verify (auto): `grep -n "LATE_TOOL_BLOCK_TYPES\|COMPAT_MULTI_FEATURE_MODES\|_features_for_mode\|_compat_validate_strip_state_entry" src/claude_retry_proxy/compat.py` shows each defined once and referenced; `grep -c "_compat_validate_context_management_entry" src/claude_retry_proxy/compat.py` returns 0.
   → coder verify (auto): `python -c "import claude_retry_proxy.compat as c; print([d.name for d in c._features_for_mode('anthropic')])"` prints `['context_management', 'late_tool_blocks']`.
   → coder verify (scripted): `python ./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step1.py` exits 0 (presence/matcher/strip/validator/registry/multiplicity assertions). Baseline measured on the pre-change tree: exit 1, 11 failed assertions; the two multiplicity checks pass vacuously there (one anthropic feature exists), so they carry teeth only after this step.

2. **Step 2 (coder): Make `_compat_probe_outcome` descriptor-driven, from the outbound body.**

   In `src/claude_retry_proxy/forwarder.py` replace the function signature and body:

   ```python
   def _compat_probe_outcome(result, key, descriptor, request_id, tier, method,
                             path, headers, outbound_body, handler, config,
                             vendors, epoch, retry_original_id=None):
       """Process an unstripped probe response under the state machine.

       2xx records a probation success (evidence recorded at status receipt;
       mid-stream failures do not roll back). A matched complaint doubles the
       threshold and returns the stripped retry result. Anything else is
       inconclusive. The caller owns _compat_retry_lock. The stripped retry is
       derived from the OUTBOUND body — the bytes the probe actually sent — so
       other learned features' strips are preserved and the strip applies to
       the body that failed; the re-entry re-runs the transform pass.
       retry_original_id and epoch ride along unchanged.
       """
       status = result[0]
       if 200 <= status < 300:
           _compat_probe_success(key, request_id, tier)
           return result
       if descriptor.complaint_match(status, result[2]):
           _compat_probe_rejected(key, request_id, tier)
           stripped_body = _compat_stripped_body(outbound_body, descriptor)
           if stripped_body is None:
               return result
           for _attempt in range(descriptor.max_retries_per_request):
               retry_result = _forward_request_impl(
                   method, path, headers, stripped_body, handler, request_id,
                   config, vendors, epoch, suppress_compat=True,
                   retry_original_id=retry_original_id)
               return _compat_merge_retries(result, retry_result)
           return result
       _compat_probe_inconclusive(key, request_id, tier)
       return result
   ```

   Update the single call site (~line 802) to pass the decision's descriptor and `rewritten_body`:

   ```python
               return _compat_probe_outcome(
                   result, compat_decision[1], compat_decision[2], request_id,
                   tier, method, path, headers, rewritten_body, handler,
                   config, vendors, epoch,
                   retry_original_id=retry_original_id)
   ```

   The gate in Step 3 builds `("probe", _ck, _descriptor)`; until then the existing gate still builds a 2-tuple, so **run this step and Step 3 in one coder session** — the intermediate tree is importable but the probe decision would not yet carry a descriptor.

   → coder verify (auto): `inspect.signature(_compat_probe_outcome)` contains both `descriptor` and `outbound_body`; the function body contains no `_compat_rejection_match`.
   → coder verify (scripted): `python ./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step2.py` exits 0. Baseline: exit 1, 7 failed assertions; its "call site passes the outbound body" check passes vacuously pre-change and carries teeth alongside the call-site descriptor check.

3. **Step 3 (coder): Generalize the anthropic request gate and discovery to the feature list.**

   In `_forward_request_impl`, in place:

   a. Initialize the presence map near `compat_decision = None`: `compat_outbound_present = {}` (replacing `= False`).

   b. Replace the whole hard-coded anthropic gate (from the `# Compatibility gate:` comment through the end of the `if ... COMPAT_FEATURE in body_json:` block) with:

   ```python
               # Compatibility gate: Anthropic mode only, one decision per
               # registered anthropic feature present in the parsed body, never
               # on compatibility retries, count_tokens excluded. A learned
               # feature is stripped pre-emptively; the single feature whose
               # threshold is reached and whose proxy-wide retry lock is free
               # becomes the probe owner and is sent unstripped (every other
               # learned feature is still stripped). At most one probe decision
               # per request.
               if (mode == "anthropic" and not _is_count_tokens
                       and not suppress_compat and isinstance(body_json, dict)):
                   for _descriptor in _features_for_mode("anthropic"):
                       _present = _descriptor.present(body_json)
                       compat_outbound_present[_descriptor.name] = _present
                       if not _present:
                           continue
                       _ck = _compat_key(provider_name, mode, actual_model,
                                         _descriptor.name)
                       if _compat_get(_ck) is None:
                           continue
                       _probing = (compat_decision is not None
                                   and compat_decision[0] == "probe")
                       _reached = _compat_record_strip(_ck)
                       if (_reached and not _probing
                               and _compat_retry_lock.acquire(blocking=False)):
                           # Probe owner: send this feature unstripped.
                           _compat_reset_strip_counter(_ck)
                           log_trace({
                               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                               "event": "compatibility_probe_started",
                               "request_id": request_id,
                               "provider": provider_name,
                               "mode": mode,
                               "tier": tier,
                               "actual_model": actual_model,
                               "feature": _descriptor.name,
                           })
                           compat_decision = ("probe", _ck, _descriptor)
                       else:
                           _descriptor.strip_body(body_json)
                           log_trace({
                               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                               "event": "compatibility_field_stripped",
                               "request_id": request_id,
                               "provider": provider_name,
                               "mode": mode,
                               "tier": tier,
                               "actual_model": actual_model,
                               "feature": _descriptor.name,
                           })
                           if not _probing:
                               compat_decision = ("strip", _ck, _descriptor)
   ```

   The literal spelling `_features_for_mode("anthropic")` is required here and once more in the discovery loop (the step gate counts it).

   c. Gate the scalar presence computation to non-anthropic modes only — replace the existing `compat_outbound_present = (active_feature is not None and active_feature.present(body_json))` with `if mode != "anthropic":` followed by the same assignment at one deeper indent. Chat's `reasoning_active = compat_outbound_present` continues to work unchanged.

   d. In the request-build `except` (the `transform_failure` handler) add, before `rewritten_body = body`:

   ```python
               if compat_decision is not None and compat_decision[0] == "probe":
                   _compat_retry_lock.release()
               compat_decision = None
               compat_outbound_present = {}
   ```

   e. Replace the whole discovery block — from `if not compat_outbound_present or active_feature.name != COMPAT_FEATURE:` through the final `finally: _compat_retry_lock.release()` — with:

   ```python
       # Discovery: a registered anthropic feature was present at send time on
       # a key with no learned entry. On a recognized complaint, confirm with
       # one stripped retry (single upstream attempt, same snapshot,
       # suppress_compat=True) and learn only if it succeeds. A key with a
       # learned entry is never rediscovered: its strip is already pre-emptive
       # and a probe owns revalidation. At most one feature learns per request
       # (one compatibility retry per request); registry order decides ties.
       for descriptor in _features_for_mode("anthropic"):
           if not compat_outbound_present.get(descriptor.name):
               continue
           key = _compat_key(provider_name, mode, actual_model, descriptor.name)
           if _compat_get(key) is not None:
               continue
           if not descriptor.complaint_match(result[0], result[2]):
               continue
           log_trace({
               "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "event": "compatibility_rejection_detected",
               "request_id": request_id,
               "provider": provider_name,
               "mode": mode,
               "tier": tier,
               "actual_model": actual_model,
               "feature": descriptor.name,
           })
           if _compat_suppressed(key):
               _compat_note_suppressed_request(key)
               log_trace({
                   "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "event": "compatibility_failed_confirmation_suppressed",
                   "request_id": request_id,
                   "provider": provider_name,
                   "mode": mode,
                   "tier": tier,
                   "actual_model": actual_model,
                   "feature": descriptor.name,
               })
               return result
           if not _compat_retry_lock.acquire(blocking=False):
               return result
           try:
               retry_result = None
               stripped_body = _compat_stripped_body(rewritten_body, descriptor)
               if stripped_body is not None:
                   for _attempt in range(descriptor.max_retries_per_request):
                       retry_result = _forward_request_impl(
                           method, path, headers, stripped_body, handler,
                           request_id, config, vendors, epoch,
                           suppress_compat=True,
                           retry_original_id=retry_original_id)
                       break
               if retry_result is None:
                   return result
               retry_result = _compat_merge_retries(result, retry_result)
               if 200 <= retry_result[0] < 300:
                   _compat_learn(key, request_id, tier)
                   return retry_result
               _compat_record_failed_confirmation(key)
               if _compat_suppressed(key):
                   log_trace({
                       "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "event": "compatibility_failed_confirmation_suppressed",
                       "request_id": request_id,
                       "provider": provider_name,
                       "mode": mode,
                       "tier": tier,
                       "actual_model": actual_model,
                       "feature": descriptor.name,
                   })
               return result
           finally:
               _compat_retry_lock.release()
       return result
   ```

   f. **Delete the stripped-request early return** (currently `forwarder.py:817-819`, `# Stripped request: upstream already saw the stripped body — return as-is.` / `if compat_decision is not None: return result`). Leaving it in place is the defect the audit caught: under the new gate a *strip* decision is set on every request carrying a learned feature, so this return fires before the discovery loop and a second present-but-unlearned feature (e.g. `late_tool_blocks` riding alongside a learned `context_management`) can never be discovered. Replace the three lines with a comment and no return, so a strip decision falls through into the mode-scoped dispatch and the discovery loop:

   ```python
       # A strip decision does NOT short-circuit discovery: a second present-but-
       # unlearned anthropic feature must still be discovered against this 400.
       # The discovery loop below skips the just-stripped learned feature via
       # its `_compat_get(key) is not None` guard; a probe decision already
       # returned through the compat_owned block above.
   ```

   (A probe-only guard spelled `if compat_decision is not None and compat_decision[0] == "probe": return result` is also acceptable — it is unreachable given the compat_owned return, but the step3 gate's AST check treats a BoolOp guard as passing.)

   g. Import line: drop `COMPAT_FEATURE`, `COMPAT_MAX_RETRIES_PER_REQUEST` and `_compat_rejection_match`; add `_features_for_mode` beside `_feature_for_mode`.

   → coder verify (auto): `grep -nE "\bCOMPAT_FEATURE\b|\b_compat_rejection_match\b|\bCOMPAT_MAX_RETRIES_PER_REQUEST\b" src/claude_retry_proxy/forwarder.py` returns nothing (word boundaries matter — `COMPAT_FEATURES["reasoning_field"]` legitimately remains); `python -c "import claude_retry_proxy.server"` exits 0.
   → coder verify (auto): `grep -n "Stripped request: upstream already saw the stripped body" src/claude_retry_proxy/forwarder.py` returns nothing.
   → coder verify (scripted): `python ./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step3.py` exits 0 (baseline: exit 1, 14 failed assertions).

4. **Step 4 (tester): Add the late-tool-block tests and fixtures.**

   Create `tests/test_compat_late_tools.py` with the nine tests in "Guidance for Tester", add the fixtures there listed to `tests/_compat_support.py` (including the `_walk_strips` / `_bootstrap_learned_state` / `_mutate_entry` generalizations), and add the `late_tool_blocks` entries to **both** `VALID_ENTRY_BODIES` and `ALLOWED_STATE_KEYS_BY_FEATURE` plus the import/union in `tests/test_compat.py`.

   → tester verify: `python tests/test_compat_late_tools.py` — all nine slugs PASSED.
   → tester verify: `python tests/test_compat.py` — the new module's tests appear in the union and every existing compat test still passes.
   → tester verify: `python tests/test_claude_proxy.py` exits 0 with the full suite green (baseline 556 tests, measured before this plan; the suite grows by the new tests — do not write any count into a doc).
   → tester verify: `python scripts/check_spawn_isolation.py` PASS (the new fixtures spawn proxies through `_start_compat_proxy`, which inherits the isolation env).

5. **Step 5 (coder): Close the reviewer's Warning and the compat docstring line.**

   a. In `src/claude_retry_proxy/forwarder.py`, insert an explicit mode guard immediately before the anthropic discovery loop — the line `for descriptor in _features_for_mode("anthropic"):` inside the mode-scoped dispatch (~line 884), which currently sits only after the `active_feature is None` / `reasoning_field` returns:

   ```python
           # The discovery loop below is anthropic-only. Response mode returned
           # above (active_feature is None) and chat returns in the
           # reasoning_field block, but this guard makes the inertness structural:
           # compat_outbound_present is a per-feature dict only in anthropic mode
           # and a bool elsewhere, so a future non-anthropic multi-feature mode
           # must not reach the loop's .get() calls.
           if mode != "anthropic":
               return result
   ```

   b. In `src/claude_retry_proxy/compat.py`, wrap `_compat_validate_strip_state_entry`'s one-line docstring (~line 256) over two lines, e.g. `"""Shared validator for the strip-state features (context_management,` / `late_tool_blocks). Total: None or a body dict."""`.

   → coder verify (auto): `grep -n 'if mode != "anthropic"' src/claude_retry_proxy/forwarder.py` shows the guard directly above `_features_for_mode("anthropic")` in `_forward_request_impl`; `python -c "import claude_retry_proxy.server"` exits 0.
   → coder verify (scripted): re-run all three step gates (`step1/2/3.py`) — each exits 0 (the guard adds no `compat_decision` early return, so the step3 AST check is unaffected).

6. **Step 6 (tester): Close the reviewer's test Suggestions.**

   a. `tests/test_compat_late_tools.py` test 5 (`test_late_tool_cm_body_routes_to_cm`): reword its docstring to what it actually pins — one compatibility retry per request, no double-learn, and no `late_tool_blocks` entry — rather than "registry order" (the two matchers are disjoint, so the outcome is order-independent).
   b. `tests/test_compat_late_tools.py` test 8 (`test_late_tool_probe_and_delist`): alongside the `state == "probation"` check, assert `probation_successes == 1` after the first successful probe.
   c. `tests/_compat_support.py` `_mutate_entry`: drop the now-unused `feature=` parameter (revert to the CM-scoped filter) — all five existing callers use the default, and tests 7/8 bootstrap rather than mutate; nothing references a non-default value.

   → tester verify: `python tests/test_compat_late_tools.py` — all nine PASS; `python tests/test_compat.py` PASS; `python tests/test_claude_proxy.py` exits 0 with the full suite green.

## Guidance for Planner

**Files to modify:**
- `./doc/compatibility.html`
- `./doc/provider-modes.html`
- `./doc/test-catalog.html`
- `./doc/content.html`
- `./CLAUDE.md`
- `./README.md`

**When:** after the coder and tester rounds complete (the test catalog needs the final test names).

**What to sync:**

1. `doc/compatibility.html`
   - Intro (~L32-35, "A feature's mode is the endpoint mode it runs in, so the two policies never see the same request") and the Scope note (~L37-43, "context_management is anthropic-mode only, reasoning_field is chat-mode only"): rewrite to the multiplicity rule — modes listed in `COMPAT_MULTI_FEATURE_MODES` (currently `anthropic` only) may host several features that *do* inspect the same request, dispatched in registry order; any other duplicate mode still warns at startup. Fix L119's "the other feature's" (singular) to plural. **Note:** the phrase "At most one feature may claim a given mode" is the *compat.py* registry comment (compat.py:950-951), NOT in this HTML — do not search for it here.
   - Registry paragraph (~L84-92) and Scope-and-states (~L106-114): change "Only `context_management` holds a **retry lock**" (stated twice) to the two anthropic strip-state features (`context_management`, `late_tool_blocks`) sharing the state-object retry lock; `reasoning_field` stays lock-free.
   - Registry table: add a `late_tool_blocks` row (mode `anthropic`, learns which gateways reject the client's mid-conversation tool-announcement blocks).
   - Add a `#late-tool-blocks` section: what the blocks are and where they appear (`role:"system"` message, `text` + `tool_addition`/`tool_removal`), why stripping is safe (definitions ride in `tools`; the text announcement remains; the stripped body was measured 200), the matcher rationale (generic 400 minus the CM shapes — quote the observed qwen error body as the shape example — and the confirmation guard that makes a broad matcher safe), the strip rule (blocks removed; emptied message dropped; `tools` untouched), the asymmetry note (both types share one learned entry), the **both-unsupported limitation** (decision 7: a single request carrying both unlearned features cannot learn either — recover by sending one feature alone), and status 400 only (422 deferred).
   - "What counts as a matching 400" note (~L206, "The proxy recognises two specific shapes, and deliberately not a general one"): scope this sentence to `context_management` and point to the `#late-tool-blocks` section for the deliberately-generic matcher.
   - Learning/transitions/stripping/probing/suppression sections: state that the state machine applies to both strip-state features (`context_management`, `late_tool_blocks`), not CM alone. The registry paragraph gains the descriptor's strip mutator, and the persistence table's `state`/`threshold`/`strip_counter`/`probation_successes` row changes from "**context_management only**" to "the two strip-state features" (the `selection` row stays `reasoning_field`-only).
   - Policy constants table (~L62-65): the `COMPAT_MAX_RETRIES_PER_REQUEST` row currently names only `context_management` and `reasoning_field`; add `late_tool_blocks` (budget 1).
   - Events intro (~L479-482, "The strip, probe and suppression events belong to `context_management` alone"): generalize to the two anthropic strip-state features.
   - Events table: generalize `compatibility_field_stripped`'s wording from "field" to "feature element (a top-level field for `context_management`, announcement blocks for `late_tool_blocks`)"; note every learner event carries `feature`. No new event names.
   - Update "Last updated" (both places).

2. `doc/provider-modes.html` — the `#compat-retry` section only: "Two features" → three; add the `late_tool_blocks` bullet; change "with the stripped variant derived from the original client body" (~L803) to "from the outbound body (the bytes actually sent, so other learned strips are preserved)"; change "Only `context_management` holds a retry lock" (~L808-811) so both anthropic strip-state features share the lock (at most one probe proxy-wide; `reasoning_field` lock-free); extend the per-feature retry-budget bullet (~L801-807) to name `late_tool_blocks` as a second single-retry feature. Verify with `git diff doc/provider-modes.html` that only the `#compat-retry` hunk changed (the chat-transform row is committed, not dirty).

3. `doc/test-catalog.html` — add a `tests/test_compat_late_tools.py` section listing the nine tests; add the catalog-table row for the new module; update the compatibility scope line ("Both learner features" → the three features, naming the strip-state pair and the reasoning selection); change the `test_compat.py` catalog row (~L149, "chains the four sub-module `ALL_TESTS` lists") to **five** and name `test_compat_late_tools.py`. Run `python scripts/check_doc_anchors.py` afterwards.

4. `doc/content.html` — the Contents entry for `compatibility.html` (~L39) describes only the `context_management` state machine and the `reasoning_field` selection; extend it to the three features (the two strip-state features plus the reasoning selection).

5. `CLAUDE.md` — the `compat.py` Structure line (three features; the descriptor's `strip_body`; `_features_for_mode`; the multiplicity rule); the Architecture item 5 parenthetical (~L151): "Two compatibility retries are the exception" → the three, AND "both re-enter the forward path from the *client* body" → the two anthropic stripped retries re-enter from the *outbound* body (other learned strips preserved) while only the `reasoning_field` rescue uses the client body; the Documentation index bullet for `compatibility.html`; add one row to the "Moved out of this section" table: "Mid-conversation tool announcements (`tool_addition`/`tool_removal`) are a learnable anthropic-mode feature, stripped only after a confirmed rejection, alongside `context_management` | [doc/compatibility.html](doc/compatibility.html)".

6. `README.md` — the `anthropic` row of the Provider Modes table (mention conditionally stripped mid-conversation tool-announcement blocks alongside `context_management`); the documentation index row for `compatibility.html`.

No exact counts anywhere (no test totals, no event totals).

## History

| Date | Event | Conclusion | Dismissed |
|------|-------|------------|-----------|
| 2026-11-29 | Initial plan | Option A (a learned `late_tool_blocks` feature plus an ordered anthropic dispatch) chosen over static config, unconditional stripping, and client-fallback synthesis; 4 steps over 2 source files. | — |
| 2026-11-29 | Mega-audit (iteration 1, user-directed pre-implementation) | 46 findings (6 High / 22 Medium / 18 Low). All High + Medium fixed: **H-A** — the retained `if compat_decision is not None: return result` early return starved multi-feature discovery; added Step 3f to delete it and a new step3-gate AST assertion (baseline 14 failures) plus test 9; **H-B** — `test_compat_state_roundtrip` also indexes `ALLOWED_STATE_KEYS_BY_FEATURE`, now in the tester step; **H-C** — test-catalog "four → five" `ALL_TESTS` lists. Corrected the false "successive learning" Risk to the documented both-unsupported limitation (decision 7), fixed the stale dirty-tree premise, retargeted the nonexistent "At most one feature" paragraph to the real HTML text, and added the several stale doc-sync items (shared retry lock, generic-matcher note, events intro, client→outbound body, content.html). Report: [2026-11-29-anthropic-late-tool-blocks-mega-audit-2026-11-29.json](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-mega-audit-2026-11-29.json). 0 High remain. | Dismissed Lows (none blocking), all in the report: `has-bare-early-return` none; the `messages: []` all-dropped edge and the sibling-strip counter drift on transform failure (bounded, extreme-edge); the generic-matcher double-parse and request-amplification notes (bounded by the confirmation guard/lock); the `_context_management_present` byte-identical wording (folded into Step 1c); `_compat_stripped_body` signature-break sequencing (folded into the one-session note); History "2 source files" vs 10 total artifacts (the threshold counts source files, not docs/tests); and finding `rule-enforcer-verification-scripts-lack-spawn-isolation` is **invalid** — all three gates already carry the isolation block (step1:21-26, step2:20-25, step3:19-24). |
| 2026-11-29 | Implementation round (coder) — completed cleanly | Steps 1–3 landed (compat.py +162, forwarder.py +219/−114); all three gates GREEN (step1/2/3 exit 0, their RED baselines were 11/7/14); `import claude_retry_proxy.server` OK; coder `build_result: pass`, zero issues filed, only the two source files touched. | — |
| 2026-11-29 | Implementation round (tester) — SUCCESS | 9/9 new tests pass; full suite 565 passed / 0 failed / 0 skipped (exit 0); both registry tables + union updated; `check_spawn_isolation.py` PASS; all three step gates PASS. Adopted deferral verified → Resolved. | — |
| 2026-11-29 | Review | Verdict: non-blocking — 0 Critical / 1 Warning / 4 Suggestions; commit gate passes. Mega-audit obligations discharged (H-A confirmed; lock balance, registry order, matcher generic-parse measured). Report: [2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json) | Dismissed / deferred improvements (all linked to the report): [discovery-loop-missing-mode-guard](forwarder.py:884 — provably unreachable with the 3-feature registry; a future non-anthropic feature would `.get()` a bool → AttributeError; fix = `if mode != "anthropic": return result` before the loop); [test5-docstring-order-independent](tests/test_compat_late_tools.py:290 — pins no-double-learn, not registry order); [_mutate_entry-dead-param](tests/_compat_support.py:443 — `feature=` has no non-default caller); [test8-missing-probation-successes-assert](tests/test_compat_late_tools.py:481); [validator-docstring-long-line](compat.py:256 — 123 chars). |
| 2026-11-29 | Spec revision (/update-plan) | User approved a polish round: added Step 5 (coder — discovery-loop `mode != "anthropic"` guard + `compat.py` docstring wrap) and Step 6 (tester — test 5 docstring, test 8 `probation_successes == 1` assert, drop unused `_mutate_entry` `feature=` param), addressing the reviewer's 1 Warning + 4 Suggestions; five Issue Log rows added `Fix Planned`. | — |
| 2026-11-29 | Implementation round (coder, polish) — completed cleanly | Step 5 landed: discovery-loop `mode != "anthropic"` guard (forwarder.py:877-884) + `_compat_validate_strip_state_entry` docstring wrap (compat.py:255-257); three step gates re-run GREEN; `build_result: pass`, zero issues. | — |
| 2026-11-29 | Implementation round (tester, polish) — SUCCESS | Step 6 landed: test 5 docstring reworded to what it pins, test 8 asserts `probation_successes == 1`, `_mutate_entry` `feature=` param dropped (filter reverted CM-scoped). Full suite 565 passed / 0 failed / 0 skipped; all three step gates re-run PASS (confirming Step 5's guard did not regress Steps 1-3); `check_spawn_isolation` PASS. All five review issues → Resolved. | — |

## Plan Metadata

```json
{
  "plan_id": "2026-11-29-anthropic-late-tool-blocks",
  "steps": [
    "Step 1: Register the late_tool_blocks feature in compat.py",
    "Step 2: Make _compat_probe_outcome descriptor-driven, from the outbound body",
    "Step 3: Generalize the anthropic request gate and discovery to the feature list, and drop the strip-decision early return",
    "Step 4: Add the late-tool-block tests and fixtures",
    "Step 5: Close the reviewer's Warning and the compat docstring line",
    "Step 6: Close the reviewer's test Suggestions"
  ],
  "coder_files": [
    "src/claude_retry_proxy/compat.py",
    "src/claude_retry_proxy/forwarder.py"
  ],
  "tester_files": [
    "tests/test_compat_late_tools.py",
    "tests/_compat_support.py",
    "tests/test_compat.py"
  ],
  "doc_files": [
    "./doc/compatibility.html",
    "./doc/provider-modes.html",
    "./doc/test-catalog.html",
    "./doc/content.html",
    "./CLAUDE.md",
    "./README.md"
  ],
  "verification_scripts": [
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step1.py",
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step2.py",
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step3.py"
  ],
  "retire_inventory": [
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-coder-2026-11-29.json",
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-coder-2026-11-29-2.json",
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-tester-2026-11-29.json",
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-tester-2026-11-29-2.json",
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-mega-audit-2026-11-29.json",
    "./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json",
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step1.py",
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step2.py",
    "./tmp/verification/2026-11-29-anthropic-late-tool-blocks-step3.py"
  ],
  "repo_mode": "Public",
  "document_overrides": []
}
```

## Audit Accumulation

*Counters reset when mega-audit runs. Used by Phase 5 entry trigger.*

| Counter | Value | Last Updated |
|---------|-------|--------------|
| issues_resolved_since_audit | 6 | 2026-11-29 |
| steps_changed_since_audit | 2 | 2026-11-29 |
| files_changed_since_audit | 0 | 2026-11-29 |

## Documentation

The `doc/` tree is the human-facing reference indexed by `doc/content.html`. Doc reconciliation is **complete** (2026-11-29): `doc/compatibility.html` (new `#late-tool-blocks` section, multiplicity rule, shared retry lock, scoped matching-400 note, generalized strip-state sections, persistence/events), `doc/provider-modes.html` (`#compat-retry`), `doc/test-catalog.html` (module row, test index, scope line, "four → five"), `doc/content.html` (Contents entry), `CLAUDE.md` (compat.py Structure line, Architecture item 5, documentation index, "Moved out" row, env-var row), and `README.md` (provider-modes row, env-var row, documentation index). No exact counts introduced; the stale "eleven events" was removed.

## Final Results

**Status: COMPLETED** — 2026-11-29

The `late_tool_blocks` anthropic-mode compatibility feature landed: Claude Code's mid-conversation `tool_addition` / `tool_removal` announcement blocks are now stripped after a confirmed generic-400 rejection, on the shared learn/probe/delist state machine, so a strict gateway (observed: qwen/DashScope) no longer fails every request of a session once MCP tools connect mid-session.

### What was implemented
- **`compat.py`** — a third feature descriptor (`late_tool_blocks`); `LATE_TOOL_BLOCK_TYPES`; `COMPAT_MULTI_FEATURE_MODES`; presence/strip helpers; the deliberately-generic 400 matcher (accepts any parseable-object 400 except the two `context_management` shapes); the shared `_compat_validate_strip_state_entry` validator (renamed from the CM-only name); a descriptor `strip_body` mutator; `_features_for_mode`; and the multiplicity allowance (anthropic may host several features, dispatched in registry order).
- **`forwarder.py`** — the anthropic request gate and discovery generalized from one hard-coded feature to the ordered feature list; `_compat_probe_outcome` made descriptor-driven and deriving its retry body from the outbound bytes; the request-build `except` now releases a held probe lock and clears decision/presence state; and the `if compat_decision is not None: return result` early return **deleted** so a strip decision falls through to multi-feature discovery (the audit's H-A fix — without it `late_tool_blocks` could never learn once `context_management` is learned).
- **Tests** — `tests/test_compat_late_tools.py` (nine tests, including the H-A regression `test_late_tool_learns_with_learned_cm`), `tests/_compat_support.py` fixture generalizations (`_walk_strips` / `_bootstrap_learned_state`), and `tests/test_compat.py` (both per-feature registry tables + `ALL_TESTS` union).
- **Docs** — all six files above synced.
- **Polish round (Steps 5–6)** — the reviewer's non-blocking findings closed: an explicit `if mode != "anthropic": return result` guard before the discovery loop (forwarder.py:877-884), the `_compat_validate_strip_state_entry` docstring wrapped, test 5's docstring corrected to what it pins, test 8 asserting `probation_successes == 1`, and the unused `_mutate_entry` `feature=` parameter dropped.

### Test results
- `python tests/test_claude_proxy.py`: **565 passed / 0 failed / 0 skipped** (exit 0) — the 556-test baseline plus the nine new tests; re-run green after the polish round.
- Three step gates: PASS (RED baselines were 11 / 7 / 14 before the coder round).
- `check_spawn_isolation.py`: PASS. `check_doc_anchors.py`: PASS (274 anchors resolved, no secret shapes). `doc_structure_check.py --mode public`: PASS (9 files). `tests/test_docs.py`: 11/11.

### Issues
- The adopted deferral `anthropic-mode-forwarding-rejects-tool-addition` is **Resolved** (tester-verified). The five reviewer findings (1 Warning + 4 Suggestions) are **Resolved** (tester-verified after the polish round). No issues deferred from this plan.

### Review
- Verdict: **non-blocking** — 0 Critical / 1 Warning / 4 Suggestions. Report: [2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json](./tmp/reports/2026-11-29-anthropic-late-tool-blocks-review-2026-11-29.json).
- **All five findings addressed** in Steps 5–6 (see above), each Resolved. No remaining known caveats from the review.

### Deliberate limitations (documented in `doc/compatibility.html`)
- Both anthropic strip-state features present on one request, **both unlearned and both rejected**: neither learns from that request (the confirmation retry strips only the confirmed feature; stripping the sibling too risks false-positive learning). Recover by sending a request carrying one feature alone. Matcher accepts status 400 only (422 deferred). `mcp_tool_use` / `mcp_tool_result` blocks are out of scope.
- No prior-plan cross-references: the adopted deferral was a standalone 2026-11-28 report, not an entry in a prior plan's Issue Log.