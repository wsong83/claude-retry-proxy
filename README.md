# claude-retry-proxy

A local HTTP retry gateway for the Claude API. It listens on `localhost`, routes
requests by model tier (haiku/sonnet/opus) to different upstream providers,
retries `429` (Too Many Requests) and `503` (Service Unavailable) responses with
jittered exponential backoff, rewrites model names bidirectionally (tier ↔
actual), and logs every request to a JSONL trace file.

It works with **any** upstream provider — official Anthropic, third-party
gateways, or self-hosted endpoints. Different tiers can route to different
providers simultaneously.

Python 3.10+. `cryptography` package required (for encrypted key storage; plain JSON keys files don't need it) and `httpx2` (the upstream HTTP/SSE transport). MIT licensed.

**Going deeper:** this README is self-contained for setup and daily use. The
[`doc/`](doc/content.html) tree holds the detailed reference — request path,
retry mechanics, provider-mode transforms, and the compatibility learner. See
[Going deeper](#going-deeper) below for the full index.

## Why

Some upstream endpoints return `503` under load or `429` when rate-limiting.
Claude Code treats a `503` as a hard failure, so a transiently-busy provider
interrupts your session. This proxy sits between Claude Code and your upstream
providers, transparently retrying `429`s, `503`s, and connection errors with
jittered exponential backoff so a busy provider doesn't abort your work. Jitter
(±25% per delay, de-synchronized per thread) prevents concurrent sessions
from re-stampeding the upstream in lockstep.

Additionally, the proxy enables **multi-provider routing**: send lightweight
tasks (haiku) to a cheaper provider, standard tasks (sonnet) to your primary
provider, and complex tasks (opus) to a premium provider — all from a single
proxy with hot-switchable tier mappings via an admin page.

## Install

From git (editable, for development):

```bash
pip install -e .
```

Requires `setuptools >= 64` (for PEP 660 src-layout editable installs). Python
3.10 or newer.

## Quick start

```bash
# 1. Configure ~/.claude/settings.json (once, manually):
#    ANTHROPIC_BASE_URL = http://localhost:8080
#    ANTHROPIC_DEFAULT_SONNET_MODEL = sonnet
#    ANTHROPIC_DEFAULT_OPUS_MODEL = opus
#    ANTHROPIC_DEFAULT_HAIKU_MODEL = haiku
#    ANTHROPIC_API_KEY = <any value — the proxy injects the real key>

# 2. Prepare ~/.claude/keys-index.json with your provider URLs and API keys.
#    Copy the template: src/claude_retry_proxy/templates/keys-index.json → ~/.claude/keys-index.json
#    Can be plain JSON (convenient for testing/automation) or encrypted
#    with `vim -n -x` (blowfish2, VimCrypt~03!, recommended for production).
#    See "Keys file" section below for format details.

# 3. Start the proxy (prompts for passphrase if keys are encrypted;
#    starts immediately if keys are plain JSON)
claude-retry-proxy start

# 4. Use Claude Code as usual — its traffic now flows through the proxy

# 5. Hot-switch tier mappings via the admin page
#    Open http://localhost:8080/admin/ in your browser

# 6. Stop the proxy
claude-retry-proxy stop
```

Check state at any time:

```bash
claude-retry-proxy status     # running/stopped + tier mapping
claude-retry-proxy reload     # claim an admin session, then refresh the provider catalog from models.json (retires any open admin page)
```

`stop` asks the proxy to shut down, waits up to 5 seconds, then force-kills it
if it is still alive. If the process survives that too, `stop` **exits 1** and
**leaves `~/.claude/proxy/proxy-state.json` in place**, so the orphan stays
findable by a later `stop`, `status`, or `reload`. The state file is removed
only once the process is confirmed gone — so `Proxy: stopped` and a removed
state file both mean the proxy really is not running.

## How it works

When you run `claude-retry-proxy start`:

1. It checks that `~/.claude/proxy/config.json` and its sibling
   `~/.claude/proxy/models.json` both exist. On first run it copies the template
   pair and tells you to populate the config with your tier→provider mappings.
   If either file is missing later, the install re-runs and provisions **only**
   what is absent — an existing file is never overwritten.
2. It prompts for your passphrase and decrypts `~/.claude/keys-index.json`
   (provider URLs and API keys, vim blowfish2 encrypted).
3. It validates the config with the same canonical rules the server enforces
   (one shared policy, housed in the source package's `config.py`/`keys.py`):
   required tiers, valid provider references, models-catalog shape, tier key
   selectors, extra-header rules, the count-token flag, the
   `reasoning_field_switch` policy, and the `reasoning_roundtrip` policy.
   See `doc/configuration.html#validation` for the full rule list.
4. It checks the trace log and prunes entries older than 5 days.
5. It launches the proxy server, piping the passphrase via stdin.

For each request from Claude Code:

1. The body is checked against the proxy's own JSON nesting limit (500 levels):
   a body nested deeper is rejected with `400 nesting_limit_exceeded`. The
   message always names the offset of the first excess, and names the offending
   JSON path when the locator could derive one — a path being too deep to
   locate (past the repair cap, or past the walk's node budget) leaves the
   offset and says which of the two it was, rather than implying the body is
   malformed.
2. The model name is resolved to a tier (haiku/sonnet/opus)
3. The config maps the tier to a specific provider and model name
4. The request body's `model` field is rewritten to the actual model name
5. The provider's API key is injected (replacing the client's dummy key) —
   the tier's selected key, when the provider holds several named keys
6. The request is forwarded to the provider's URL with retry handling
7. The response model name is rewritten back to the tier name

500 levels is a deliberate outer bound, not a measured protocol limit: it sits
~2× below the deepest nesting the proxy's own body walkers survive and ~80×
deeper than real traffic reaches, so the interpreter's json and recursion
ceilings stay unreachable by construction. The walker ceiling behind it was
measured 2026-10-25 on Python 3.14.7; how to re-take that measurement lives in
`doc/architecture.html#nesting-limit`.

`settings.json` is never touched — it points at `localhost:8080` permanently.

## Usage

```
Usage: claude-retry-proxy <command> [options]

Commands:
  start   Start the proxy (passphrase prompt + config validation + launch server)
  stop    Stop the proxy
  status  Show proxy status + current tier mapping
  reload  Claim an admin session, then refresh the provider catalog from models.json (tier mapping untouched; retires any open admin page)
```

### `start` options

```
claude-retry-proxy start [-h] [--port PORT] [--log LOG] [--all]
                         [--config-path PATH] [--keys-path PATH]

  --port, -p PORT         Port to listen on (default: 8080)
  --log, -l LOG           Trace log file path
  --all, -a               Log full request/response bodies
  --config-path PATH      Config file path (default: ~/.claude/proxy/config.json)
  --keys-path PATH        Keys file path (default: ~/.claude/keys-index.json)
```

### Direct server invocation

The server can also be run directly (the `start` subcommand normally does this
for you):

```bash
claude-retry-proxy-server --port 8080 --config-path ~/.claude/proxy/config.json --keys-path ~/.claude/keys-index.json
# or
python -m claude_retry_proxy.server --port 8080 --config-path ... --keys-path ...
```

The server prompts for the passphrase on stdin. Use `--passphrase-file <path>`
for non-interactive use.

## Configuration

### Config file (`~/.claude/proxy/config.json`)

A template is provided at
[`src/claude_retry_proxy/templates/config.json`](src/claude_retry_proxy/templates/config.json).
On first `claude-retry-proxy start`, if `~/.claude/proxy/config.json` doesn't exist, the template
pair is copied there automatically.

Maps each tier to a provider, model name, and an optional key selector. It holds **only** the tier
mapping — the provider catalog, the header rules, and the count-tokens flag live in the sibling
`models.json`.

Editable via the admin page: "Apply Config" writes this file. Direct edits on disk are read at
startup, but `claude-retry-proxy reload` no longer picks them up — reload refreshes the provider
catalog, not the tier mapping.

### Provider catalog (`~/.claude/proxy/models.json`)

The sibling of `config.json`, resolved from the same directory — so
`--config-path /tmp/x/config.json` reads `/tmp/x/models.json`. It carries `models`,
`extra_request_headers`, `disable_retry_claude_count_token`, `reasoning_field_switch`, and
`reasoning_roundtrip`, and
**both files must exist**: a missing `models.json` stops the proxy from starting rather than
degrading it.

It is normally written by `update-claude-env`, or by hand. The proxy never writes it, with one
exception: provisioning the template on a first install, and only when the file is absent. Because
it is import-owned, a header rule narrowed — or a flag set — only on this machine does not survive
a deploy; change it in the repo's copy instead.

"Reload Providers" in the admin page (or `claude-retry-proxy reload`) re-reads it in place, and
refuses — naming the tier — if the reloaded catalog has dropped a model a tier is using. Reload is
stricter than startup here: startup only requires a tier's provider to have *some* catalog entry.

```json
{
  "tiers": {
    "haiku":  { "provider": "provider-a", "model": "claude-haiku-4-5-20251001" },
    "sonnet": { "provider": "provider-b", "model": "claude-sonnet-5" },
    "opus":   { "provider": "provider-c", "model": "claude-opus-5" }
  },
  "models": {
    "provider-a": ["claude-haiku-4-5-20251001", "model-x"],
    "provider-b": ["claude-sonnet-5", "model-y"],
    "provider-c": ["claude-opus-5", "model-z"]
  },
  "disable_retry_claude_count_token": true,
  "reasoning_field_switch": { "saturation_max": 10, "saturation_on_switch": 3 },
  "reasoning_roundtrip": { "provider-b/model-y": "always" }
}
```

The `models` section populates the admin page dropdowns. Each key is a provider
name (matching the provider names in the tiers section); the value is a list of
model names shown in the admin page dropdown when that provider is selected.

### Per-tier key selection (optional)

Each tier object may carry an optional `"key"` field naming one of that
provider's API keys (see the Keys file section below for multi-key
providers). When absent, empty, or null, the provider's **first key** is
used. A `"key"` that names no key of that provider — or a non-string value —
is a validation error at startup, `reload`, and admin Apply. Use it to route
two tiers to the same provider under different keys:

```json
"tiers": {
  "haiku":  { "provider": "opencode-go", "model": "go", "key": "SW" },
  "sonnet": { "provider": "opencode-go", "model": "go", "key": "CZ" }
}
```

### `disable_retry_claude_count_token` (optional, boolean)

When `true`, the proxy does not retry the `/v1/messages/count_tokens` endpoint
on failure — it attempts exactly once and returns the result immediately.
Claude Code sends this for token accounting, but most third-party providers
don't support it. Defaults to `false` when absent (retry as normal). The
shipped config template sets it to `true`.

```json
"disable_retry_claude_count_token": true
```

### `reasoning_field_switch` (optional, object)

Tunes the `reasoning_field` learner's credit — how much evidence the proxy needs
before it switches a provider/model pair to the next reasoning-echo candidate
(`reasoning_content`, `reasoning`, or none). Optional; defaults to
`{ "saturation_max": 10, "saturation_on_switch": 3 }`.

```json
"reasoning_field_switch": { "saturation_max": 10, "saturation_on_switch": 3 }
```

`saturation_on_switch` is the credit a selection *arrives* with — first sight,
post-switch and post-restart alike — and the value it is re-armed to after a
switch: a low value makes the learner switch quickly, a high one makes it
stubborn. `saturation_max` caps how much credit quiet successes can bank. The
credit lives in memory, per provider/model pair, and is shared by every session
routing through that pair — the evidence is about the pair, not the session. A
`reasoning_field_switch` placed in `config.json` by mistake is warned about and
dropped, like the count-token flag. See
[doc/configuration.html#reasoning-field-switch](doc/configuration.html#reasoning-field-switch)
for the semantics and the validation rules.

### `reasoning_roundtrip` (optional, object)

Names the provider/model pairs whose chat-mode requests must always carry a
reasoning field, for gateways that reject a request whose tool-calling turns
omit one. Optional; the shipped default is empty, which leaves every pair on the
learned behavior alone.

```json
"reasoning_roundtrip": { "some-provider/some-model": "always" }
```

For a listed pair, every assistant message of a conversation that contains a
tool call carries the pair's learned echo field — the real reasoning where one
exists, and `""` where it does not. Those gateways check that the field is
*present*, not that it carries content, so an empty string satisfies the
contract while a missing key is refused. Only the flag is configuration; the
field is learned per pair, so a flagged pair whose selection is still `none` is
unaffected until an on-demand rescue teaches it one. The key must name a
provider in the catalog and one of that provider's models — a typo'd pair is
refused at startup and again at `reload` — and it is carried across an admin
Apply like the header rules. See
[doc/configuration.html#reasoning-roundtrip](doc/configuration.html#reasoning-roundtrip)
for the semantics and the validation rules.

### `extra_request_headers` (optional, object)

An optional top-level map keyed by provider name. Each provider maps to a
list of header specs; every spec attaches one outbound header to all
upstream requests for that provider, in any mode.

```json
"extra_request_headers": {
  "opencode-go": [
    {
      "header": "x-opencode-session",
      "from": ["x-opencode-session", "x-claude-code-session-id"],
      "fallback": "request_id"
    }
  ]
}
```

Each spec has:

- `header` — the outbound header name. Alphanumeric plus hyphens; names
  that collide with proxy-managed or protocol headers (`authorization`,
  `x-api-key`, `host`, `content-length`, `content-type`, `accept`,
  `anthropic-version`, `anthropic-beta`, `user-agent`, `connection`,
  `transfer-encoding`, …) are rejected at startup/reload.
- `from` — list of inbound header names, checked case-insensitively left
  to right; the first non-empty (stripped) value wins. Entries cannot be
  `authorization` or `x-api-key` (client auth credentials are never copied).
- `fallback` — used when no `from` header is present: a literal string
  (emitted stripped) or the token `"request_id"` resolving to a fresh UUID
  per request (note: per-request, not per-conversation — Claude Code ≥ 2.1.86
  sends the stable `X-Claude-Code-Session-Id` header, which the example above
  translates so the conversation ID is preserved).

At least one of `from` (non-empty) / `fallback` is required. Duplicate header
names within a provider are rejected. The top-level key itself is optional —
configs without it behave exactly as before. Resolved values are computed once
per request, so they are stable across retries, and are recorded in the trace
log (see Trace log below).

The proxy also forwards your client's `User-Agent` (e.g.
`claude-cli/2.1.220 (external, cli)`) to upstream providers in every mode, so
providers can identify the client instead of logging "Unknown client".

### Keys file format (`~/.claude/keys-index.json`)

A template is provided at [`src/claude_retry_proxy/templates/keys-index.json`](src/claude_retry_proxy/templates/keys-index.json). Copy it to
`~/.claude/keys-index.json` and fill in your provider details.

The keys file can be either:

- **Encrypted** (recommended for production): Encrypt with `vim -n -x
  keys-index.json` using the default blowfish2 method (`VimCrypt~03!`).
  The server and CLI will prompt for the passphrase. Use
  `--passphrase-file` for non-interactive starts.

- **Plain JSON** (convenient for testing/automation): A standard JSON file
  with a `"vendors"` key. No passphrase is required. The server emits a
  warning to stderr when plain keys are loaded. On Windows, restrict the
  file ACL with `icacls` since `chmod` is a near-no-op.

The format is auto-detected by checking for the `VimCrypt~03!` magic bytes
at the start of the file. The JSON structure is the same in both cases:

```json
{
  "vendors": {
    "provider-a": {
      "url": "https://api.anthropic.com",
      "key": "sk-ant-api03-your-key-here"
    },
    "provider-b": {
      "url": "https://api.openai.com",
      "key": "sk-your-openai-key",
      "mode": "chat"
    }
  }
}
```

Each vendor carries exactly one API key field:

- **`"key"` (string)** — a single key. Its name is `"default"` (shown in the
  admin page).
- **`"keys"` (object)** — multiple named keys, name → key string:

  ```json
  "opencode-go": {
    "url": "https://opencode.ai/zen/go",
    "mode": "chat",
    "keys": {
      "SW": "sk-your-first-key",
      "CZ": "sk-your-second-key"
    }
  }
  ```

  Key names are the object's keys (non-empty, letters/digits/`_`/`.`/`/`/`-`).
  The object order defines the key order — the **first entry is the default**
  when a tier does not pick one. Each tier picks a key via its optional `key`
  selector in `config.json` (see Configuration above).

Every payload must be a non-empty string without CR/LF or control characters
(it is sent verbatim in the auth header). Malformed `keys` objects, vendors
carrying both `key` and `keys` or neither, and non-string `key` values are
rejected at startup with a per-vendor error — including providers no tier
currently uses. A string-form `"key": ""` loads with a stderr warning, and
requests through it fail with a clear 500 (`invalid_provider_key`).

### Provider Modes

Each vendor entry in `keys-index.json` may carry an optional `mode` field
controlling which API format the proxy uses when routing to that provider.
Three modes are supported:

| Mode | API Endpoint | Auth Header | Description |
|------|-------------|-------------|-------------|
| `anthropic` | `{url}/v1/messages` | `x-api-key` | Anthropic Messages API (default). Request/response body is model-name-rewritten; the `context_management` field and the client's mid-conversation tool-announcement blocks (`tool_addition`/`tool_removal`) are conditionally stripped for learned-unsupported providers. SSE streaming forwarded+rewritten verbatim. |
| `chat` | `{url}/v1/chat/completions` | `Authorization: Bearer` | OpenAI Chat Completions API. Request body transformed from Anthropic Messages to Chat Completions format; response body transformed back to Anthropic Messages. SSE streaming is synthesized from OpenAI SSE. `count_tokens` returns 400. |
| `response` | `{url}/v1/responses` | `Authorization: Bearer` | OpenAI Responses API. Request body transformed from Anthropic Messages to Responses format (buffered: full text/tool history, stream forced false); response body transformed back to Anthropic Messages. `count_tokens` returns 400. |

When `mode` is absent, `null`, or empty, it defaults to `"anthropic"`.
Invalid modes return a 500 error at request time. Startup validates the
mode enum and emits a stderr warning for each vendor without an explicit
mode.

**URL configuration:** For chat and response modes, the proxy appends the
API endpoint path (`/v1/chat/completions` or `/v1/responses`) to the
vendor's `url`. If the URL already ends in `/v1`, the trailing `/v1` is
stripped first to avoid doubling (e.g., `https://api.openai.com/v1` →
`https://api.openai.com/v1/chat/completions`, not
`/v1/v1/chat/completions`).

**Limitations:** Response mode is buffered-only (stream forced false) and
converts the full conversation history including text, tools, tool_use, and
tool_result items to the Responses API format. Chat-mode
non-streaming requests correctly transform tool_use/tool_result in both
directions (thinking blocks echo the learned per-pair `reasoning_field` — nothing by default,
`reasoning_content` or `reasoning` once learned, and always present on every assistant message of
a tool-calling conversation for a pair flagged in `reasoning_roundtrip`, with `""` where no
reasoning exists — tool_use→tool_calls, tool_result→role:tool).
Chat-mode streaming correctly converts tool-call SSE deltas to Anthropic
`tool_use` content blocks (per-index state, parallel/interleaved support,
argument fragments forwarded verbatim, count-only diagnostics on malformed
frames), and reads on past `finish_reason` so a trailing usage chunk or a
late tool call is not lost; a provider that then goes silent ends its drain
at the next read boundary (bounded by `PROXY_READ_TIMEOUT`), or at a 5-second
budget if frames keep arriving after the finish signal. A stream that
ends with no `finish_reason` at all is closed with a synthesised ending if the
provider sent its `[DONE]` sentinel — even one written without the blank line
that normally delimits a frame, since the sentinel is unambiguous at EOF — and
with a retryable `api_error` event if the connection was cut before it did; a
truncated turn is never reported to the client as a turn the model finished. A tool-bearing turn whose stream ends
in a colon with no tool call is closed with a retryable error the same way
rather than passed off as `end_turn`, and the retry that continues the
conversation is nudged upstream to emit the tool call it narrated (see
`PROXY_CHAT_RETRY_NUDGE` below; setting it empty restores the old
pass-through). Image content blocks are mapped in the Anthropic&rarr;Chat request
direction: valid `image` blocks — top-level and inside `tool_result` content —
become `image_url` parts (base64 as `data:` URIs, URLs verbatim); inconvertible
blocks are dropped and counted. There is deliberately no reverse mapping:
chat response bodies keep their text-only filter. In chat and response modes, error responses (non-2xx) pass through
untransformed in the upstream format.

### Admin page (`http://localhost:8080/admin/`)

A browser-based admin panel for hot-switching tier mappings. Changes are
written to `config.json` and take effect immediately. The admin page is
localhost-only with CSRF protection (Origin header validation).

**One active page at a time.** On load the page claims a session from
`POST /admin/api/session` and sends that token (`X-Admin-Session`) with every
write. A newer claim — a second browser tab, or a `claude-retry-proxy reload` —
retires every earlier token: the retired page greys both buttons and all tier
selects out at its next status read (or at its next press, refused
`409 admin_session_retired`) and shows a sticky warning; **reloading the page
is the only way back** — there is no take-over button. The token is page
identity, not authentication: the surface stays localhost-only and
Origin-checked, a closed page's token simply stays active until the next
claim, and the claims counter (`generation`, visible on
`/admin/api/swap-status`) resets when the proxy restarts — a page left open
across a restart retires at its next status read and recovers the same way.

Each tier row has **Provider**, **Model**, and **Key** columns. The Key
dropdown lists that provider's key names (never the key material); for a
single-key provider it shows `default` and appears fixed, disabled, and
greyed out.

**If the page's own data failed to load, Apply refuses instead of guessing.** Two
incomplete states are possible, and in both the press is refused with a sticky red
line rather than acting on a view the page does not actually have. If the config
fetch failed, the tier area stays empty and there are no selects to read. If the
**key list** fetch failed the row looks entirely normal — but its key dropdowns are
empty and disabled, and an empty dropdown means "no choice" to you while it means
"use the provider's *first* key" to the server, so pressing Apply would silently
re-point every multi-key tier to its first credential. **Reload Providers** does rescue
the first state — it rebuilds the tier row from the server's config — but it never
re-fetches the key list, so the second state still needs a full page reload. That is why
both refusals simply say "reload the page": it is the one instruction that works for
both.

If you script against the API rather than using the page, the responses worth knowing
are all rejections, and they exist so the endpoint *answers* instead of going quiet:
`GET /admin/api/config` answers `500` when the configuration cannot be re-serialized
(a config can decode and still fail to encode), and so does `POST /admin/api/reload`
— before it drains, so a press that can never succeed disturbs nothing.
`POST /admin/api/switch` answers `400` for a tier name that is not a safe-charset
string, for a tier carrying any key
other than `provider`, `model` and `key`, for a `provider`/`model` that is not a
string, and for a `model` that is not in the provider's catalog. Those four did not
fail the same way, and the difference matters if you are reading an old trace: a
non-string `provider`/`model` is the one that produced **no HTTP response at all** — the
name validator raised rather than returning false, so the handler aborted and the socket
closed. An off-charset tier name was never an abort, it was a *persistence* defect: the
text was accepted and written to `config.json`. An unknown per-tier key was accepted too
unless the value was deeply nested enough to fail the write. The catalog rule is the
other kind of fix again: it never aborted anything, it just disagreed with Reload, which
already refused an off-catalog model.

One thing the name check deliberately does **not** do is restrict which tiers may
exist. Extra tiers beyond the required three are supported and reachable through
reverse lookup, so a well-formed fourth tier applies normally; only a malformed *name*
is refused. But the **page** is not an editor for them: its three rows are the three
standard tiers, and pressing Apply sends exactly those, so an extra tier configured by
hand in `config.json` is removed by that press. Keep extras in `config.json` and press
Reload Providers, or script the API, which honours whatever tier map it is given.

**Scripted writes are two-step.** `POST /admin/api/switch` and
`POST /admin/api/reload` require the active session token: claim first with
`POST /admin/api/session` (Origin header as always, no body), then send the
returned token as `X-Admin-Session` on the write. A missing, foreign, or
retired token is refused `409 admin_session_retired` in the Anthropic error
envelope — fail-closed, including on a freshly started proxy before any claim.
Claiming retires whatever page or token was active before, so a script claim
sends any open admin page to its grey-out screen; reads (`GET`) need no token.

**What Apply and Reload wait for.** A change pauses new requests briefly and then
lets the requests already in flight finish — a long generation is waited out, not
killed, so the page can spin for minutes on a heavy turn. What it will *not* wait
for is silence: once no upstream byte has arrived from any in-flight request for
`PROXY_SWAP_SILENCE_TIMEOUT` (default 30 s), whatever is still running is stopped
and told to retry (`config_swap_restart`) — your client's retry then lands on the
new mapping. Requests sleeping between retries are dropped immediately rather
than waited on.

**The page shows what a press is doing, and locks while it does it.** A press
paints a live status line that keeps repainting at 1 Hz with the drain's own
detail (how many requests are in flight, and how long the upstream has been
silent against the silence budget), so
a multi-minute wait is legible rather than a blank page. From the moment a swap is
in play — this page's own press, an in-flight swap detected on load, or one it was
refused into — both buttons **and** all nine tier selects are locked, so nothing
can be edited against a mapping that is about to change. The line says **no need
to refresh**: a mid-swap refresh is harmless, because the fresh page detects the
running swap on load, re-locks, and takes over the progress line where the old one
left off.

**Presses are single-flight, and the refusal is handled.** A second press while
one is in progress is refused with `409 config_swap_in_progress` and changes
nothing to the config; rather than dead-ending in a red line, the page attaches to
the in-flight swap, keeps reporting it, and stays locked until it ends — then
re-reads the tier row from the server and unlocks, so the operator's next press is
based on a truthful baseline. The real single-flight guard is server-side in
`_drain.drain()` (the config-swap drain's owned singleton); the page's lockout is
an affordance on top of it, not the enforcement.

If the swap-status poll fails repeatedly (5 consecutive failures) the page says the
proxy is unreachable and that reloading is now safe — it stays locked, because an
unreadable status is not evidence that no swap is running. Likewise, if a reload is
refused `409 config_reload_stale` the page re-reads the tier row and only unlocks on
a **successful** re-read; if that re-read fails it says so and stays locked. The same
gate covers a page that loads with no swap running: the drain may have finished
between that page's two reads, so its one-shot check re-reads the row too, and if that
re-read fails the controls stay locked and the line says the tier list could not be
re-read — a possibly pre-swap row must never be left pressable, and since the
single-active-page session the server enforces that invariant too: a write
from any page whose token is no longer active is refused `409
admin_session_retired` before any swap or disk write, so a stale baseline
cannot revert a completed swap even if the page's own lockout were bypassed.

> **Restart the proxy after upgrading.** The running server serves `admin.html`
> from a process-lifetime in-memory cache, so a new page is not picked up until
> `claude-retry-proxy stop` then `start`.

### Server environment variables

| Variable | Default | Range | Description |
|----------|---------|-------|-------------|
| `PROXY_PORT` | `8080` | 1024–65535 | Port to listen on |
| `PROXY_MAX_RETRIES` | `10` | 1–100 | Max retry attempts per request (shared by 429 and 503) |
| `PROXY_INITIAL_DELAY` | `1` | 1–60 | First backoff delay, seconds |
| `PROXY_MAX_DELAY` | `30` | 1–300 | Backoff cap, seconds. Applied before jitter; 429 retries use this directly. |
| `PROXY_MAX_BODY_SIZE` | `33554432` | 1024–100 MiB | Request body size cap (bytes); larger → 413. Also bounds the upstream error-body drain on retry exhaustion and the compat 400-complaint matchers. |
| `PROXY_MAX_RESPONSE_SIZE` | `104857600` | 1024–1 GiB | Streaming response size cap (bytes); larger → truncated with a warning trace event. |
| `PROXY_SWAP_SILENCE_TIMEOUT` | `30` | 1–300 | Per-request silence budget (seconds) for the config-swap drain: how long the drain waits with no upstream byte from *any* in-flight request before declaring the remainder silent and evicting it retryably (`config_swap_restart`). Read at startup. |
| `PROXY_READ_TIMEOUT` | `120` | 10–600 | Upstream stall timeout, seconds — applied uniformly on the httpx2 upstream client (connect, headers, and each inter-byte gap). Also bounds the inbound request-body read (main path, admin switch, and the admin session endpoint's read-and-discarded body): armed around the read only — a per-read-gap bound, never a total deadline — and a peer that stalls with a declared but undelivered body gets `408 inbound_body_timeout`. It also bounds the request-line/header read before it: `ProxyHandler.setup` wraps the inbound rfile (`arm_inbound_reads`) so request line, headers, and declared body all carry the same per-read-gap bound — one request per connection (the proxy is HTTP/1.0; there is no idle keep-alive read). A header-phase timeout emits an `inbound_header_timeout` trace event and the connection closes without an HTTP answer. Slow-drip clients (one byte per gap) and concurrent stalled connections stay uncapped; the response-write direction is deliberately unarmed (a client that stops reading a large response still pins its writer). A streamed response silent longer than this ends at its next read boundary. Read at startup. |
| `PROXY_LOG_ALL` | unset | `1` to enable | Log full request bodies; response bodies on error paths only (streamed 2xx bodies are not captured) |
| `PROXY_TRACE_FILE` | `~/.claude/logs/proxy-trace.jsonl` | path | Trace log location |
| `PROXY_KEYS_PATH` | `~/.claude/keys-index.json` | path | Keys file location (encrypted or plain JSON) |
| `PROXY_STATE_FILE` | `~/.claude/proxy/proxy-state.json` | path | State file path override. The server heartbeat writes PID/port/start_time here; `claude-retry-proxy stop`/`status`/`reload` read it. Override for test and script isolation. |
| `PROXY_FEATURE_COMPAT_FILE` | `~/.claude/proxy/feature-compatibility.json` | path | Compatibility state file path. Stores learned per-provider feature incompatibility (the strip-state features and the reasoning selection). Override for test and script isolation. |
| `PROXY_CHAT_RETRY_NUDGE` | `[proxy nudge] Your previous turn ended without a tool call. If you intended to call a tool, emit that tool call now and continue the task.` | unset = default; empty, blank, or >4096 chars = **disabled** | Chat mode only. Text injected as a trailing user message into the retry that recovers a turn errored as unfinished (nudging the model to emit the tool call it narrated). `PROXY_CHAT_RETRY_NUDGE=""` is the kill switch; a restart or relaunch applies it. |

Backoff is `PROXY_INITIAL_DELAY * 2**attempt`, capped at `PROXY_MAX_DELAY`.
**429** responses retry using `PROXY_MAX_DELAY` directly (maximal latency);
**503** and connection errors use the exponential. Every retry delay then gets
**±25% uniform jitter** (integer seconds), drawn from a per-thread RNG, so
concurrent sessions de-synchronize instead of retrying in lockstep.

> **Worst case:** jitter raises the per-retry upper bound to `1.25 *
> PROXY_MAX_DELAY` (the cap is applied before the ±25%). With the max bounds
> (`PROXY_MAX_RETRIES=100`, `PROXY_MAX_DELAY=300`), a single request that keeps
> getting `429`/`503` can block a worker thread for up to ~10.4 hours. With the
> defaults (10 retries, 30 s cap) the worst case is about 3.8 minutes per
> request.

## Trace log

Default location: `~/.claude/logs/proxy-trace.jsonl` (one JSON object per line).

Each request logs: timestamp, method, path, model, tier, provider, the
resolved key name (`key`), status, http_status, retry count, total latency,
first-byte latency, and a sanitized error. Only the key **name** is logged —
never the key material — and the field is omitted when resolution is
impossible. Requests to providers with `extra_request_headers` rules
additionally log an `extra_request_headers` field with the resolved header
map. Every routed request also logs `client_user_agent` — your client's inbound
`User-Agent` as the proxy forwards it, capped at 512 bytes with a visible
`[proxy: user-agent truncated]` marker — and `model`, which is likewise capped
at 512 characters with a `[proxy: model truncated]` marker when the client's
model string runs long. When a request carries the header more
than once, the recorded value is the last `User-Agent` line the proxy sends
upstream, so it still names the UA that produced the response; the field is
omitted when that resolved value is empty (no header at all, or an empty last
one). (Pre-routing rejections are the exception — the 413 for an oversized body,
the 400 for a body past the nesting limit, and the 408 for a declared body that
never arrives within `PROXY_READ_TIMEOUT`: all are written before routing and
carry no `client_user_agent`, no `tier` and no `provider`.) It is the
*inbound* value, the opposite of `extra_request_headers`, which records
resolved *outbound* values.
Lifecycle markers (`proxy_start`, `proxy_ready`, `proxy_stop`) and per-retry
events are also logged. `proxy_ready` is written once the proxy is fully
initialised — socket bound, heartbeat thread running, signal handlers registered
— so it, not `proxy_start`, is the marker to wait on before signalling the
process. When a client disconnects mid-response, a
`client_disconnect` event is logged instead of printing a traceback.

Entries older than 5 days are pruned on each `claude-retry-proxy start`.

### If the trace or state file can't be written

Startup **fails fast**: if the trace file or `proxy-state.json` is not writable,
the proxy exits before becoming ready, and `claude-retry-proxy start` reports
"Proxy exited during startup" with the underlying error. Fix the path — or point
`PROXY_TRACE_FILE` / `PROXY_STATE_FILE` somewhere writable — and start again.

Once running, a failing write never stops the proxy and never drops a request.
The failure is reported on stderr (captured in
`~/.claude/proxy/proxy-stderr.log`): the first failure reports immediately, and
further failures while the fault persists report at most once per 60s with a
count of those suppressed in between. When writes recover, a
`resumed after N failed write(s)` line closes the episode — so an intermittent
fault that comes and goes reports each time it returns, not once per minute. **Entries emitted while a sink is failing are lost** —
there is no buffer — so that count is the record of the gap. Transient causes
(the file or its directory deleted, a transient lock, a full disk that later
frees space) recover on their own at the next write with no restart; a
permanently unwritable path has to be fixed by hand.

### Analyzing the trace log

```bash
python scripts/analyze_proxy_trace.py --days 3
```

This prints per-model statistics including request count, average retries,
query success rate, attempt success rate, and geomean TTFT/latency. Models are
auto-detected from the trace (no hardcoded names). Outliers (latency >30 min,
max retries + failure) are filtered automatically.

### ⚠️ Data exposure with `--all` / `PROXY_LOG_ALL`

With `--all`, the trace file contains **raw prompts** (plus error-path
response bodies) in plaintext; streamed 2xx success bodies are not captured.
Resolved `extra_request_headers` values are logged on every request for
providers with rules regardless of `--all` — a resolved session id is a
stable per-conversation identifier, so treat the trace file accordingly.
The `client_user_agent` field is likewise logged on every routed request
regardless of `--all`; its value is arbitrary raw client text with no
allowlist, and it is not the only such field — `method`, `path` and `model`
are verbatim client strings too (`model` head-capped at 512 characters with a
visible `[proxy: model truncated]` marker), and `extra_request_headers` copies client
header values. The trace escapes all of them, which keeps the file one entry
per line and free of raw control characters, but escaping is not trust. The
resolved key **name**
(`key` field) is likewise logged on every request
regardless of `--all`; the key material itself never enters the trace. The
proxy applies `0600` permissions to the trace and state files on
**POSIX** systems. On **Windows**, `chmod` is effectively a no-op (it only
toggles the read-only attribute; there is no Unix group/other model), so you
must restrict the trace directory's ACL yourself, e.g.:

```powershell
icacls "$env:USERPROFILE\.claude\logs" /inheritance:r /grant:r "$env:USERNAME:(OI)(CI)F"
```

## Features

- **Multi-provider tier routing** — route haiku/sonnet/opus to different
  upstream providers. Hot-switchable via admin page.
- **Model name rewriting** — request: tier → actual model. Response: actual
  model → tier. Claude Code only sees tier names.
- **Config-driven extra request headers** — per-provider
  `extra_request_headers` rules attach stable outbound headers (e.g.
  `x-opencode-session`) in all modes; the client `User-Agent` is forwarded
  upstream.
- **Automatic retries** — `429`, `503`, and connection errors retried with
  jittered exponential backoff (default 10 attempts). `429`s back off at the
  maximal delay; jitter de-synchronizes concurrent sessions.
- **Error body preservation** — exhausted retries on `429`/`503` return the
  upstream error body to the client; connection-error exhaustion returns a
  synthesized `upstream_unreachable` body with status `502` (visible in the
  trace log).
- **Anthropic error envelope** — every error the proxy generates *itself*,
  rather than forwards, is returned in the standard Anthropic envelope
  (`{"type":"error","error":{"type","code","message"},"request_id"}`), so a
  client that already handles Anthropic errors needs no special case for the
  proxy's own failures. The admin surface's non-press rejections (403 CSRF,
  413 oversize, 408 stalled body, 400 nesting) keep their flat shapes; its
  three press-path 409s (`config_swap_in_progress`, `config_reload_stale`,
  `admin_session_retired`) are envelope-carried.
- **Graceful disconnect handling** — client disconnects mid-response are
  logged as `client_disconnect` trace events; no tracebacks.
- **Trace pruning** — `start` removes entries older than 5 days from the
  trace log and prints a one-line summary.
- **Admin page** — browser-based tier switching at `http://localhost:8080/admin/`.
  CSRF-protected, localhost-only.
- **Per-tier API key selection** — a provider may hold multiple named keys
  (`keys` object in keys-index.json); each tier picks one via its `key`
  selector (admin Key column, hot-switchable), defaulting to the provider's
  first key.
- **Encrypted key storage** — provider credentials stored in vim blowfish2
  encrypted `keys-index.json`, decrypted at startup via passphrase.
- **Concurrent sessions** — `ThreadingHTTPServer` handles multiple in-flight
  requests.
- **Localhost-only** — the proxy binds `127.0.0.1`; it is not reachable from
  the network.

## Files written at runtime

While the proxy runs, it creates (all under `~/.claude/`):

| Path | Purpose |
|------|---------|
| `proxy/config.json` | Tier→provider mapping (written by "Apply Config" in the admin page) |
| `proxy/models.json` | Provider catalog, header rules, the count-tokens flag, and the reasoning policies (the switch threshold and the always-present field) (written by `update-claude-env` or by hand — never by the proxy) |
| `proxy/proxy-state.json` | Runtime state (PID, port, heartbeat); removed on clean shutdown |
| `proxy/proxy-stderr.log` | Server stderr (startup messages, retry notices); append-only across runs — `start`'s failure diagnostics read only the current attempt's window |
| `logs/proxy-trace.jsonl` | The JSONL request trace (pruned of entries >5 days on each `start`) |

## Testing

```bash
pip install -e .
python tests/test_claude_proxy.py
```

The suite covers tier routing, model rewriting, admin API, config validation,
key decryption, retry logic, streaming delivery, disconnect handling, and trace
logging. Tests use mock upstream servers and temporary config/keys files — no
live `~/.claude/settings.json` mutation required.

It also carries **static invariants over the package's own source**, which no
behavioural test can express. The load-bearing one: every JSON parse in `src/`
must sit behind a guard that catches `Exception`. The three ways a parse fails —
malformed syntax, input bytes that are not valid UTF-8, and nesting past the
stack ceiling — are *not* related by inheritance (the second is a sibling of
`JSONDecodeError` rather than a subclass; the third is not a `ValueError` at
all), so a guard naming exception types one at a time lets two of the three
escape. The invariant is checked by walking the AST and asking whether each call
site is *enclosed* by a total handler, which is a structural question a text
search cannot answer.

The suite is safe to run while a proxy is live: it redirects its state,
compatibility, and trace paths into a session temp directory at import time, so a
test proxy can never touch a running proxy's files. One module also scans the
repo's gitignored verification-script corpus each pass
(`python scripts/check_spawn_isolation.py` measures it on demand), so a run can
go red from workspace content rather than code. See
[doc/test-catalog.html](doc/test-catalog.html) for the module map, the harness
helpers, and the testing patterns.

## Going deeper

This README is self-contained for setup and daily use. The `doc/` tree is the
detailed reference, indexed by [doc/content.html](doc/content.html):

| Page | Covers |
|------|--------|
| [doc/architecture.html](doc/architecture.html) | Request path, tier resolution, retry and backoff, give-up, size caps, disconnects, config swap, heartbeat, sinks, shutdown |
| [doc/provider-modes.html](doc/provider-modes.html) | The `anthropic` / `chat` / `response` modes: auth headers, path rewriting, request and response transforms, SSE, tool-call degradation |
| [doc/configuration.html](doc/configuration.html) | the `config.json`, `models.json`, and `keys-index.json` documents, environment variables, validation rules |
| [doc/operations.html](doc/operations.html) | CLI commands, readiness protocol, passphrase handling, admin API and CSRF, shutdown, runtime artifacts |
| [doc/compatibility.html](doc/compatibility.html) | The compatibility learner's registry: the two anthropic strip-state features (`context_management` and the mid-conversation tool-announcement `late_tool_blocks`) — states, transitions, suppression, and the generic 400 matcher — and the `reasoning_field` selection (credit rule, lock-free rescue), plus shared persistence |
| [doc/trace-log.html](doc/trace-log.html) | Trace entry schema, event inventory, `--all`, file permissions, pruning, analysis |
| [doc/test-catalog.html](doc/test-catalog.html) | Test suite layout, harness helpers, isolation, patterns, anti-patterns |

## Dependencies

- `cryptography` (>= 38.0) — Blowfish ECB for vim blowfish2 decryption of
  `keys-index.json`
- Python standard library — all other functionality

## License

MIT. See [LICENSE](LICENSE).
