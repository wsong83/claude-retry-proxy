"""Config validation, models-per-provider catalog, heartbeat state,
config template copy, key decryption, and keys-index tests.

Part of the claude-retry-proxy suite; runnable standalone.
"""

import json
import os
import shutil
import subprocess
import tempfile

from _harness import (
    CLAUDE_PROXY,
    PROXY_STATE_FILE,
    _backup_proxy_state,
    _create_test_config,
    _create_test_keys,
    _create_test_keys_plain,
    _read_child_stderr,
    _restore_proxy_state,
    _send_proxy_request,
    _setup_tier_routing_test,
    _start_proxy_server_directly,
    cleanup_lock_files,
    fail,
    find_free_port,
    pass_,
    run_cli,
)




def _write_split_pair(dir_path, merged_config, config_name="config.json"):
    """Write a pre-split-era merged config dict as the split pair.

    Only the tier mapping goes into config.json; the catalog and its
    riders (models, extra_request_headers,
    disable_retry_claude_count_token, reasoning_field_switch) go into the
    sibling models.json the loader resolves beside the config path. Returns
    the config path.
    """
    body = {"tiers": merged_config["tiers"]}
    cpath = os.path.join(dir_path, config_name)
    with open(cpath, "w") as f:
        json.dump(body, f)
    models_doc = {"models": merged_config.get("models", {})}
    for rider in ("extra_request_headers", "disable_retry_claude_count_token",
                  "reasoning_field_switch"):
        if rider in merged_config:
            models_doc[rider] = merged_config[rider]
    mpath = os.path.join(dir_path, "models.json")
    with open(mpath, "w") as f:
        json.dump(models_doc, f)
    return cpath


# ===========================================================================
# Test: Config Validation Missing Tier
# ===========================================================================

def test_config_validation_missing_tier():
    """Config with empty provider → server refuses to start."""
    print("\n--- Test: Config Validation Missing Tier ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_config_test_")
    try:
        # Create invalid config (missing model in haiku tier)
        invalid_config = {
            "tiers": {
                "haiku": {"provider": "p"},  # missing model
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            },
            "models": {"p": ["claude-sonnet-5", "claude-opus-5"]}
        }
        config_path = _write_split_pair(temp_dir, invalid_config)

        keys_path = os.path.join(temp_dir, "keys-index.json")
        with open(keys_path, "w") as f:
            json.dump({"vendors": {"p": {"url": "http://127.0.0.1:9999", "key": "k"}}}, f)

        proxy_port = find_free_port()
        proc, probe_ok = _start_proxy_server_directly(
            proxy_port, config_path=config_path, keys_path=keys_path
        )

        # Server should not start (probe_ok should be False)
        if not probe_ok:
            pass_("Server refused to start with invalid config")
        else:
            fail("Server started with invalid config (should have refused)")
            proc.kill()

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: Config Validation Unknown Provider
# ===========================================================================

def test_config_validation_unknown_provider():
    """Config references provider not in keys-index.json → server refuses to start."""
    print("\n--- Test: Config Validation Unknown Provider ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_config_test_")
    try:
        # Config references "unknown-provider" but keys only has "p"
        invalid_config = {
            "tiers": {
                "haiku": {"provider": "unknown-provider", "model": "m"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            },
            # "p" has models so the only validation error is the unknown provider
            "models": {"p": ["claude-sonnet-5", "claude-opus-5"]}
        }
        config_path = _write_split_pair(temp_dir, invalid_config)

        keys_path = os.path.join(temp_dir, "keys-index.json")
        with open(keys_path, "w") as f:
            json.dump({"vendors": {"p": {"url": "http://127.0.0.1:9999", "key": "k"}}}, f)

        proxy_port = find_free_port()
        proc, probe_ok = _start_proxy_server_directly(
            proxy_port, config_path=config_path, keys_path=keys_path
        )

        if not probe_ok:
            pass_("Server refused to start with unknown provider")
        else:
            fail("Server started with unknown provider (should have refused)")
            proc.kill()

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: Config Validation Models To Keys
# ===========================================================================

def test_config_validation_models_to_keys():
    """Config validation direction is config→keys, not keys→config.

    A provider present in config.models but missing from keys-index.json →
    server refuses to start with "has no entry in keys-index.json". A provider
    present in keys-index.json but absent from config.models and not referenced
    by any tier → server starts successfully (config is authoritative; inactive
    keys providers are silently ignored).
    """
    print("\n--- Test: Config Validation Models To Keys ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_cfg_models_keys_")

    # Subdirectory split: the two halves need different catalogs, and under
    # the sibling rule every config.json in one directory shares one
    # models.json — so each half gets its own directory.
    temp_dir_a = os.path.join(temp_dir, "half_refuses")
    temp_dir_b = os.path.join(temp_dir, "half_starts")
    os.makedirs(temp_dir_a)
    os.makedirs(temp_dir_b)
    try:
        # Config models references "orphan" which has no entry in keys-index.json
        invalid_config = {
            "tiers": {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            },
            "models": {"p": ["claude-sonnet-5", "claude-opus-5"], "orphan": ["some-model"]}
        }
        config_path = _write_split_pair(temp_dir_a, invalid_config)

        keys_path = os.path.join(temp_dir_a, "keys-index.json")
        with open(keys_path, "w") as f:
            json.dump({"vendors": {"p": {"url": "http://127.0.0.1:9999", "key": "k"}}}, f)

        proc, probe_ok = _start_proxy_server_directly(
            find_free_port(), config_path=config_path, keys_path=keys_path
        )

        if not probe_ok:
            try:
                err = _read_child_stderr(proc, timeout=5)
            except Exception:
                err = ""
            if "has no entry in keys-index.json" in err:
                pass_("Server refused to start when config.models references a provider missing from keys-index.json")
            else:
                fail(f"Server refused but without 'has no entry in keys-index.json' error: {err[:300]!r}")
        else:
            fail("Server started although config.models references a provider missing from keys-index.json")
            proc.kill()

        # Now: provider in keys-index.json but not in config.models and not tier-referenced → starts
        valid_config = {
            "tiers": {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            },
            "models": {"p": ["claude-sonnet-5", "claude-opus-5"]}
        }
        config_path2 = _write_split_pair(temp_dir_b, valid_config)

        # keys-index.json contains an extra "legacy" provider not in config.models
        keys_path2 = os.path.join(temp_dir_b, "keys-index.json")
        with open(keys_path2, "w") as f:
            json.dump({"vendors": {
                "p": {"url": "http://127.0.0.1:9999", "key": "k"},
                "legacy": {"url": "http://127.0.0.1:9998", "key": "k2"},
            }}, f)

        proc2, probe_ok2 = _start_proxy_server_directly(
            find_free_port(), config_path=config_path2, keys_path=keys_path2
        )
        if probe_ok2:
            pass_("Server started with a keys-only provider absent from config.models (not tier-referenced)")
            proc2.terminate()
            try:
                proc2.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc2.kill()
        else:
            try:
                err2 = _read_child_stderr(proc2, timeout=5)
            except Exception:
                err2 = ""
            fail(f"Server refused to start with tier-unreferenced keys-only provider: {err2[:300]!r}")

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: Config Validation Tier Provider Needs Models
# ===========================================================================

def test_config_validation_tier_provider_needs_models():
    """A tier-referenced provider must have an entry in config.models.

    Server refuses to start when a tier's provider has no models entry, with a
    clear error mentioning the tier name.
    """
    print("\n--- Test: Config Validation Tier Provider Needs Models ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_cfg_tier_models_")
    try:
        # "q" is referenced by the opus tier but has no entry in config.models
        invalid_config = {
            "tiers": {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "q", "model": "claude-opus-5"},
            },
            "models": {"p": ["claude-sonnet-5", "claude-opus-5"]}
        }
        config_path = _write_split_pair(temp_dir, invalid_config)

        keys_path = os.path.join(temp_dir, "keys-index.json")
        with open(keys_path, "w") as f:
            json.dump({"vendors": {
                "p": {"url": "http://127.0.0.1:9999", "key": "k"},
                "q": {"url": "http://127.0.0.1:9998", "key": "k2"},
            }}, f)

        proc, probe_ok = _start_proxy_server_directly(
            find_free_port(), config_path=config_path, keys_path=keys_path
        )

        if not probe_ok:
            try:
                err = _read_child_stderr(proc, timeout=5)
            except Exception:
                err = ""
            if "used by tier" in err and "opus" in err:
                pass_("Server refused to start when tier-referenced provider has no models entry, mentioning the tier")
            else:
                fail(f"Server refused but without 'used by tier'/'opus' error: {err[:300]!r}")
        else:
            fail("Server started although a tier-referenced provider had no models entry")
            proc.kill()

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: Heartbeat Preserves State
# ===========================================================================

def test_heartbeat_preserves_state():
    """Heartbeat writes the in-memory startup state, never a disk-read {}.

    The heartbeat must write from _startup_state (full pid/port fields), not
    from read_state() which returns {} when proxy-state.json is deleted
    externally. This test exercises the server module in-process: it sets
    _startup_state to a full state dict (as main() does at startup), runs the
    same write the heartbeat performs, and asserts pid/port are preserved when
    the file was deleted first (simulating external deletion).
    """
    print("\n--- Test: Heartbeat Preserves State ---")

    import claude_retry_proxy.server as srv
    import claude_retry_proxy.runtime_state as runtime_state

    state_path = srv.SETTINGS.state_file
    state_backup = None
    if os.path.exists(state_path):
        with open(state_path) as f:
            state_backup = f.read()
    try:
        # Simulate external deletion of the state file (file gone on disk)
        try:
            os.remove(state_path)
        except OSError:
            pass

        # Simulate main() startup: _startup_state holds the full state dict
        full_state = {
            "pid": 12345,
            "port": 8080,
            "started_at": "2026-08-26T00:00:00Z",
            "owner_pid": 54321,
            "last_heartbeat": "2026-08-26T00:00:00Z",
            "last_request_at": "2026-08-26T00:00:00Z",
        }
        runtime_state._startup_state = full_state

        # Heartbeat write: update last_heartbeat on the in-memory copy and write it
        runtime_state._startup_state["last_heartbeat"] = "2026-08-26T01:00:00Z"
        srv.write_state(runtime_state._startup_state)

        with open(state_path) as f:
            recreated = json.load(f)

        pid_ok = recreated.get("pid") == 12345
        port_ok = recreated.get("port") == 8080
        started_ok = recreated.get("started_at") == "2026-08-26T00:00:00Z"
        hb_ok = recreated.get("last_heartbeat") == "2026-08-26T01:00:00Z"

        if pid_ok and port_ok and started_ok:
            pass_("Heartbeat write preserves pid, port, started_at from in-memory state")
        else:
            fail(f"Heartbeat write lost fields: {recreated!r}")
        if hb_ok:
            pass_("Heartbeat write updates last_heartbeat")
        else:
            fail(f"Heartbeat write did not update last_heartbeat: {recreated!r}")

        # Clean up the file we wrote
        try:
            os.remove(state_path)
        except OSError:
            pass
    finally:
        # Restore the previous state file (if any)
        if state_backup is not None:
            os.makedirs(os.path.dirname(state_path), exist_ok=True)
            with open(state_path, "w") as f:
                f.write(state_backup)
        else:
            try:
                os.remove(state_path)
            except OSError:
                pass




# ===========================================================================
# Test: Models Per Provider Validation
# ===========================================================================

def test_models_per_provider_validation():
    """Config.models entries must have valid shape; tier-referenced providers must have a models entry.

    Server refuses to start when a provider's models entry is malformed (missing,
    empty list, a string instead of a list, or a list whose entries are empty or
    whitespace-only) — with a clear "has no models" error — and when a provider
    referenced by a tier has no models entry ("used by tier" error). Starts when
    all tier-referenced providers have at least one non-empty model name.
    Providers in keys-index.json that are neither referenced by a tier nor
    present in config.models are silently ignored.
    """
    print("\n--- Test: Models Per Provider Validation ---")

    def try_start(models, keys_vendors=None):
        temp_dir = tempfile.mkdtemp(prefix="proxy_models_val_")
        try:
            config = {
                "tiers": {
                    "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                    "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                    "opus": {"provider": "p", "model": "claude-opus-5"},
                },
                "models": models,
                }
            config_path = _write_split_pair(temp_dir, config)
            if keys_vendors is None:
                keys_vendors = {"p": {"url": "http://127.0.0.1:1", "key": "k"}}
            keys_path = _create_test_keys(temp_dir, keys_vendors)
            proc, probe_ok = _start_proxy_server_directly(
                find_free_port(), config_path=config_path, keys_path=keys_path
            )
            err = ""
            if probe_ok:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            else:
                # Validation refused startup — collect the error message
                try:
                    err = _read_child_stderr(proc, timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            return probe_ok, err or ""
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    # (a) provider "p" missing from models but referenced by tiers -> refuse with "used by tier"
    started, err = try_start({})
    if not started and "used by tier" in err:
        pass_("Server refused to start with 'used by tier' when tier provider has no models entry")
    else:
        fail(f"Expected refusal with 'used by tier', got started={started}, stderr={err[:300]!r}")

    # (b) provider "p" present but empty list -> refuse (shape)
    started, err = try_start({"p": []})
    if not started and "has no models" in err:
        pass_("Server refused to start when provider models list is empty")
    else:
        fail(f"Expected refusal for empty models list, got started={started}, stderr={err[:300]!r}")

    # (c) provider "p" has >=1 model -> starts
    started, err = try_start({"p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
    if started:
        pass_("Server started when all providers have at least one model")
    else:
        fail(f"Server refused to start although all providers had models: {err[:300]!r}")

    # (d) provider "p" has a string instead of a list -> refuse (shape)
    started, err = try_start({"p": "claude-sonnet-5"})
    if not started and "has no models" in err:
        pass_("Server refused to start when models.p is a string (not a list)")
    else:
        fail(f"Expected refusal for string models value, got started={started}, stderr={err[:300]!r}")

    # (e) provider "p" has a list containing an empty string -> refuse (shape)
    started, err = try_start({"p": [""]})
    if not started and "has no models" in err:
        pass_("Server refused to start when models.p list contains an empty string")
    else:
        fail(f"Expected refusal for list with empty string, got started={started}, stderr={err[:300]!r}")

    # (f) provider "p" has a list containing a whitespace-only string -> refuse (shape)
    started, err = try_start({"p": ["   "]})
    if not started and "has no models" in err:
        pass_("Server refused to start when models.p list contains a whitespace-only string")
    else:
        fail(f"Expected refusal for whitespace-only model string, got started={started}, stderr={err[:300]!r}")

    # (g) provider in keys but not in models and not referenced by any tier -> starts
    #     (config→keys validation direction: keys-index.json is not authoritative)
    started, err = try_start({"p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]},
                             keys_vendors={"p": {"url": "http://127.0.0.1:1", "key": "k"},
                                           "legacy": {"url": "http://127.0.0.1:2", "key": "k2"}})
    if started:
        pass_("Server started with a keys-only provider absent from models (not tier-referenced)")
    else:
        fail(f"Server refused to start although extra keys provider is tier-unreferenced: {err[:300]!r}")




# ===========================================================================
# Test: Key Decryption Wrong Passphrase
# ===========================================================================

def test_key_decryption_wrong_passphrase():
    """Wrong passphrase → start fails with clear error."""
    print("\n--- Test: Key Decryption Wrong Passphrase ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "k"}}

    temp_dir = tempfile.mkdtemp(prefix="proxy_keys_test_")
    try:
        config_path = _create_test_config(temp_dir, tiers)
        keys_path = _create_test_keys(temp_dir, vendors, passphrase="correct-passphrase")

        proxy_port = find_free_port()
        # Try to start with wrong passphrase
        proc, probe_ok = _start_proxy_server_directly(
            proxy_port, config_path=config_path, keys_path=keys_path,
            passphrase="wrong-passphrase"
        )

        if not probe_ok:
            pass_("Server failed to start with wrong passphrase")
            # Check stderr for error message
            try:
                stderr = _read_child_stderr(proc, timeout=2)
                if "passphrase" in stderr.lower() or "decrypt" in stderr.lower():
                    pass_("Error message mentions passphrase/decryption")
                else:
                    fail("Error message doesn't mention passphrase issue")
            except Exception:
                pass
        else:
            fail("Server started with wrong passphrase (should have failed)")
            proc.kill()

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: Key Decryption Missing File
# ===========================================================================

def test_key_decryption_missing_file():
    """No keys-index.json → start fails with clear error."""
    print("\n--- Test: Key Decryption Missing File ---")

    temp_dir = tempfile.mkdtemp(prefix="proxy_keys_test_")
    try:
        tiers = {
            "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
            "opus": {"provider": "p", "model": "claude-opus-5"},
        }
        config_path = _create_test_config(temp_dir, tiers)
        # Don't create keys file

        proxy_port = find_free_port()
        proc, probe_ok = _start_proxy_server_directly(
            proxy_port, config_path=config_path, keys_path="/nonexistent/keys.json"
        )

        if not probe_ok:
            pass_("Server failed to start with missing keys file")
        else:
            fail("Server started with missing keys file (should have failed)")
            proc.kill()

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)




# ===========================================================================
# Test: API Key From Keys-Index
# ===========================================================================

def test_api_key_from_keys_index():
    """Verify x-api-key sent to upstream comes from keys-index.json, not from client."""
    print("\n--- Test: API Key From Keys-Index ---")

    upstream_port = find_free_port()
    tiers = {
        "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
        "opus": {"provider": "p", "model": "claude-opus-5"},
    }
    vendors = {"p": {"url": f"http://127.0.0.1:{upstream_port}", "key": "keys-index-key-12345"}}

    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return

    try:
        # Send request with a different API key in the client request
        import http.client as _hc
        body = json.dumps({"model": "sonnet", "messages": [{"role": "user", "content": "hi"}]})
        conn = _hc.HTTPConnection("127.0.0.1", proxy_port, timeout=10)
        conn.request("POST", "/v1/messages", body=body,
                    headers={"Content-Type": "application/json", "x-api-key": "client-key-99999"})
        resp = conn.getresponse()
        resp.read()
        conn.close()

        # Verify upstream received the keys-index key, not the client key
        reqs = mock_servers["p"]["requests"]
        if len(reqs) == 0:
            fail("Upstream received no requests")
            return

        if reqs[0]["api_key"] == "keys-index-key-12345":
            pass_("Upstream received API key from keys-index.json (client key ignored)")
        else:
            fail(f"Upstream received wrong API key: {reqs[0]['api_key']}")

    finally:
        cleanup()


# ===========================================================================
# extra_request_headers validation matrix (plan 2026-09-06-opencode-session-header)
# ===========================================================================

def _base_valid_config():
    """Configuration that validates cleanly (no extra_request_headers key).

    Providers set for validate_config is {"p"}. The unknown-provider check for
    extra_request_headers keys is membership in config['models'], matching the
    plan ('unknown provider key (not in config.models)').
    """
    return {
        "tiers": {
            "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
            "opus": {"provider": "p", "model": "claude-opus-5"},
        },
        "models": {"p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]},
    }


_RESERVED_EXTRA_HEADER_NAMES = [
    "authorization", "x-api-key", "host", "content-length", "content-type",
    "accept", "anthropic-version", "anthropic-beta", "user-agent",
    "connection", "transfer-encoding", "expect", "te", "accept-encoding",
    "cookie",
]


def _expect_extra_errors(cfg, wanted_substrings, label, srv, n_exact=None):
    """Run validate_config over cfg and assert wanted substrings appear.

    wanted_substrings: list of substrings, each must appear in some error.
    n_exact: optional exact error-list length (when the variant is fully
    specified and the base config is clean). Pass None to skip the check
    (variants that legitimately emit multiple errors).
    """
    errors = srv.validate_config(cfg, {"p"})
    if n_exact is not None and len(errors) != n_exact:
        fail(f"{label}: expected exactly {n_exact} error(s), got {len(errors)}: {errors}")
        return
    for sub in wanted_substrings:
        if not any(sub in e for e in errors):
            fail(f"{label}: no error contains {sub!r}; got {errors}")
            return
    pass_(f"{label}: errors matched ({errors!r})")


def test_extra_request_headers_validation_matrix():
    """Validation matrix for extra_request_headers: every malformed variant
    yields its specific validation error (never a raise), and the two valid
    sides (with rules / without the key) pass empty-error.

    Error substrings are pinned from the coder's implementation (see coder
    report out_of_scope field). In-process validate_config keeps ~40
    sub-checks fast; one spawn-refusal integration test covers the startup
    path.
    """
    print("\n--- Test: extra_request_headers validation matrix ---")
    import claude_retry_proxy.server as srv

    base = _base_valid_config()
    if srv.validate_config(base, {"p"}):
        fail("base config should validate clean without extra_request_headers")
        return
    pass_("config without extra_request_headers key validates clean (optional key)")

    def variant(extra):
        cfg = dict(base)
        cfg["extra_request_headers"] = extra
        return cfg

    RESERVED = _RESERVED_EXTRA_HEADER_NAMES

    # Top-level shape (string, null, list)
    _expect_extra_errors(variant("x"), ["extra_request_headers must be an object, got str"], "top-level string", srv, n_exact=1)
    _expect_extra_errors(variant(None), ["extra_request_headers must be an object, got NoneType"], "top-level null", srv, n_exact=1)
    _expect_extra_errors(variant(["x"]), ["extra_request_headers must be an object, got list"], "top-level list", srv, n_exact=1)

    # Unknown provider key (not in config.models)
    _expect_extra_errors(variant({"ghost": [{"header": "x-a", "fallback": "v"}]}),
                         ["extra_request_headers references unknown provider 'ghost'"],
                         "unknown provider key", srv, n_exact=1)

    # Provider value not a list
    _expect_extra_errors(variant({"p": "notalist"}),
                         ["extra_request_headers['p'] must be a list of rule objects, got str"],
                         "provider value string", srv, n_exact=1)
    _expect_extra_errors(variant({"p": None}),
                         ["extra_request_headers['p'] must be a list of rule objects, got NoneType"],
                         "provider value null", srv, n_exact=1)

    # Spec not a dict (and null)
    _expect_extra_errors(variant({"p": ["notadict"]}),
                         ["extra_request_headers['p'] rule must be an object, got str"],
                         "spec string", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [None]}),
                         ["extra_request_headers['p'] rule must be an object, got NoneType"],
                         "spec null", srv, n_exact=1)

    # Missing header
    _expect_extra_errors(variant({"p": [{"fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'header' must be a string, got NoneType"],
                         "missing header", srv)

    # Non-string header (int)
    _expect_extra_errors(variant({"p": [{"header": 42, "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'header' must be a string, got int"],
                         "non-string header int", srv, n_exact=1)

    # Header empty
    _expect_extra_errors(variant({"p": [{"header": "", "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'header' cannot be empty"],
                         "empty header", srv, n_exact=1)

    # Header regex failure
    _expect_extra_errors(variant({"p": [{"header": "bad name", "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'header' 'bad name' does not match ^[A-Za-z0-9][A-Za-z0-9-]*$"],
                         "header regex", srv, n_exact=1)

    # Reserved header names — one row per name, case-insensitive
    for h in RESERVED:
        _expect_extra_errors(variant({"p": [{"header": h.upper(), "fallback": "v"}]}),
                             ["extra_request_headers['p'] rule 'header' '{}' is reserved and cannot be set".format(h.upper())],
                             "reserved header {}".format(h), srv, n_exact=1)

    # Duplicate header names — exact and case-variant
    dup_cfg = {"p": [
        {"header": "x-opencode-session", "from": ["x-s"], "fallback": "request_id"},
        {"header": "x-opencode-session", "fallback": "v2"},
    ]}
    _expect_extra_errors(variant(dup_cfg),
                         ["duplicate rule 'header' 'x-opencode-session' (case-insensitive)"],
                         "duplicate header exact", srv)
    dup_cfg2 = {"p": [
        {"header": "x-opencode-session", "from": ["x-s"], "fallback": "request_id"},
        {"header": "X-OpenCode-Session", "fallback": "v2"},
    ]}
    _expect_extra_errors(variant(dup_cfg2),
                         ["duplicate rule 'header' 'X-OpenCode-Session' (case-insensitive)"],
                         "duplicate header case-variant", srv)

    # from not a list
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": "notalist", "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' must be a list of header names, got str"],
                         "from not a list", srv, n_exact=1)

    # from entry non-string (int)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": [42], "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' entry must be a string, got int"],
                         "from entry int", srv)

    # from entry stripped-empty
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["", "  "], "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' entry cannot be empty"],
                         "from entry whitespace", srv)

    # from entry regex failure
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["bad name"], "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' entry 'bad name' does not match ^[A-Za-z0-9][A-Za-z0-9-]*$"],
                         "from entry regex", srv, n_exact=1)

    # from entry reserved auth name — case-insensitive
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["Authorization"], "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' entry 'Authorization' is reserved (client auth headers cannot be copied)"],
                         "from entry authorization", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-api-key"], "fallback": "v"}]}),
                         ["extra_request_headers['p'] rule 'from' entry 'x-api-key' is reserved (client auth headers cannot be copied)"],
                         "from entry x-api-key", srv, n_exact=1)

    # fallback non-string (int and dict)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": 42}]}),
                         ["extra_request_headers['p'] rule 'fallback' must be a string, got int"],
                         "fallback int", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": {}}]}),
                         ["extra_request_headers['p'] rule 'fallback' must be a string, got dict"],
                         "fallback dict", srv, n_exact=1)

    # fallback empty and stripped-empty
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": ""}]}),
                         ["extra_request_headers['p'] rule 'fallback' cannot be empty"],
                         "fallback empty", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": "   "}]}),
                         ["extra_request_headers['p'] rule 'fallback' cannot be empty"],
                         "fallback stripped-empty", srv, n_exact=1)

    # fallback CR/LF and control char
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": "a\nb"}]}),
                         ["extra_request_headers['p'] rule 'fallback' contains control characters"],
                         "fallback CR/LF", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": "a\x00b"}]}),
                         ["extra_request_headers['p'] rule 'fallback' contains control characters"],
                         "fallback control char", srv, n_exact=1)

    # fallback not latin-1 encodable (U+6728 is outside latin-1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": ["x-b"], "fallback": "a木b"}]}),
                         ["extra_request_headers['p'] rule 'fallback' must be latin-1 encodable"],
                         "fallback non-latin1", srv, n_exact=1)

    # neither from (non-empty, non-[]) nor fallback present — including from: []
    _expect_extra_errors(variant({"p": [{"header": "x-a"}]}),
                         ["extra_request_headers['p'] rule needs a non-empty 'from' list or a 'fallback'"],
                         "neither from nor fallback", srv, n_exact=1)
    _expect_extra_errors(variant({"p": [{"header": "x-a", "from": []}]}),
                         ["extra_request_headers['p'] rule needs a non-empty 'from' list or a 'fallback'"],
                         "from empty list no fallback", srv, n_exact=1)

    # Valid side: provider with a well-formed rule list validates clean
    valid_rules = {"p": [
        {"header": "x-opencode-session",
         "from": ["x-opencode-session", "x-claude-code-session-id"],
         "fallback": "request_id"},
    ]}
    errs = srv.validate_config(variant(valid_rules), {"p"})
    if errs:
        fail("config with well-formed extra_request_headers should validate clean, got {}".format(errs))
    else:
        pass_("config with well-formed extra_request_headers validates clean")


def test_extra_request_headers_startup_refusal():
    """Server refuses to start with a malformed extra_request_headers and
    starts with a well-formed one (startup integration)."""
    print("\n--- Test: extra_request_headers startup integration ---")

    def try_start(extra):
        temp_dir = tempfile.mkdtemp(prefix="proxy_erh_start_")
        try:
            cfg = _base_valid_config()
            cfg["extra_request_headers"] = extra
            config_path = _write_split_pair(temp_dir, cfg)
            keys_path = _create_test_keys_plain(temp_dir, {"p": {"url": "http://127.0.0.1:9999", "key": "k"}})
            proc, probe_ok = _start_proxy_server_directly(
                find_free_port(), config_path=config_path, keys_path=keys_path)
            err = ""
            if probe_ok:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            else:
                try:
                    err = _read_child_stderr(proc, timeout=5)
                except Exception:
                    pass
            return probe_ok, err or ""
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    started, err = try_start("not-a-map")
    # The refusal may be loader-level (models.json naming the file) or the
    # validate_config-level message; both must refuse and name the key.
    if not started and "extra_request_headers" in err \
            and "must be an object" in err:
        pass_("Server refused to start with malformed extra_request_headers (top-level string)")
    else:
        fail(f"Expected malformed extra_request_headers to refuse startup, got started={started}, stderr={err[:300]!r}")

    started, err = try_start({"p": [{"header": "x-opencode-session", "from": ["x-s"], "fallback": "request_id"}]})
    if started:
        pass_("Server started with a well-formed extra_request_headers config")
    else:
        fail(f"Server refused to start with valid extra_request_headers: {err[:300]!r}")


# ===========================================================================
# Multi-key provider selection (plan 2026-09-10-multi-key-provider-selection)
# ===========================================================================

def test_multikey_keys_load_and_route():
    """Object-form keys vendor loads through the encrypted path (load_keys_file);
    a tier key selector reaches the upstream with the selected payload; a tier
    without a selector defaults to the first insertion-order entry."""
    print("\n--- Test: Multi-key keys load and route ---")
    port = find_free_port()
    tiers = {
        "haiku": {"provider": "mkp", "model": "claude-haiku-4-5", "key": "CZ"},
        "sonnet": {"provider": "mkp", "model": "claude-sonnet-5", "key": "SW"},
        "opus": {"provider": "mkp", "model": "claude-opus-5"},
    }
    vendors = {
        "mkp": {"url": "http://127.0.0.1:{}".format(port),
                "keys": {"SW": "p1", "CZ": "p2"}},
    }
    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "claude-haiku-4-5", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("haiku request expected 200, got {}".format(status))
            return
        got = mock_servers["mkp"]["requests"][-1]["api_key"]
        if got == "p2":
            pass_("tier haiku key=CZ routes with payload p2")
        else:
            fail("haiku (key=CZ) expected wire auth p2, got {!r}".format(got))

        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "claude-sonnet-5", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("sonnet request expected 200, got {}".format(status))
            return
        got = mock_servers["mkp"]["requests"][-1]["api_key"]
        if got == "p1":
            pass_("tier sonnet key=SW routes with payload p1")
        else:
            fail("sonnet (key=SW) expected wire auth p1, got {!r}".format(got))

        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "claude-opus-5", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("opus request expected 200, got {}".format(status))
            return
        got = mock_servers["mkp"]["requests"][-1]["api_key"]
        if got == "p1":
            pass_("tier opus (no key) defaults to first entry SW -> p1")
        else:
            fail("opus (no key) expected default wire auth p1, got {!r}".format(got))
    finally:
        cleanup()


def test_tier_key_absent_defaults_first():
    """A tier with no key field (legacy config) uses the provider's first key."""
    print("\n--- Test: Tier key absent defaults to first ---")
    port = find_free_port()
    tiers = {
        "haiku": {"provider": "mkp", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "mkp", "model": "claude-sonnet-5"},
        "opus": {"provider": "mkp", "model": "claude-opus-5"},
    }
    vendors = {"mkp": {"url": "http://127.0.0.1:{}".format(port),
                       "keys": {"A": "pay-a", "B": "pay-b"}}}
    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "claude-sonnet-5", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("request expected 200, got {}".format(status))
            return
        got = mock_servers["mkp"]["requests"][-1]["api_key"]
        if got == "pay-a":
            pass_("tier without key uses the first key payload")
        else:
            fail("expected first-key payload pay-a, got {!r}".format(got))
    finally:
        cleanup()


def test_tier_key_empty_string_defaults_first():
    """A tier with an empty-string key selector defaults to the first key."""
    print("\n--- Test: Tier key '' defaults to first ---")
    port = find_free_port()
    tiers = {
        "haiku": {"provider": "mkp", "model": "claude-haiku-4-5", "key": ""},
        "sonnet": {"provider": "mkp", "model": "claude-sonnet-5", "key": ""},
        "opus": {"provider": "mkp", "model": "claude-opus-5", "key": ""},
    }
    vendors = {"mkp": {"url": "http://127.0.0.1:{}".format(port),
                       "keys": {"A": "pay-a", "B": "pay-b"}}}
    temp_dir, proxy_port, proc, mock_servers, cleanup = _setup_tier_routing_test(tiers, vendors)
    if proc is None:
        fail("Failed to set up test")
        return
    try:
        status, _ = _send_proxy_request(proxy_port, body=json.dumps({
            "model": "claude-haiku-4-5", "messages": [{"role": "user", "content": "hi"}]}))
        if status != 200:
            fail("request expected 200, got {}".format(status))
            return
        got = mock_servers["mkp"]["requests"][-1]["api_key"]
        if got == "pay-a":
            pass_("tier with empty-string key uses the first key payload")
        else:
            fail("expected first-key payload pay-a, got {!r}".format(got))
    finally:
        cleanup()


def test_validate_config_key_name_checks():
    """validate_config's provider_keys mode validates per-tier key selectors
    for ALL config tiers; the two-arg (legacy) call skips key checks."""
    print("\n--- Test: validate_config key-name checks ---")
    import claude_retry_proxy.server as srv

    names = {"mkp": ["default", "SW", "CZ"]}
    base = {
        "tiers": {
            "haiku": {"provider": "mkp", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "mkp", "model": "claude-sonnet-5"},
            "opus": {"provider": "mkp", "model": "claude-opus-5"},
        },
        "models": {"mkp": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]},
    }

    def with_key(tier, value, extra_tier=None):
        cfg = json.loads(json.dumps(base))
        cfg["tiers"][tier]["key"] = value
        if extra_tier is not None:
            cfg["tiers"][extra_tier] = {"provider": "mkp", "model": "m-extra"}
        return cfg

    errs = srv.validate_config(base, {"mkp"}, names)
    if errs == []:
        pass_("clean multi-key config validates")
    else:
        fail("clean config should validate, got {!r}".format(errs))

    errs = srv.validate_config(with_key("opus", "SW"), {"mkp"}, names)
    if errs == []:
        pass_("known selector SW passes")
    else:
        fail("expected no errors for key=SW, got {!r}".format(errs))

    errs = srv.validate_config(with_key("opus", "NOPE"), {"mkp"}, names)
    if any("opus" in e and "NOPE" in e and "mkp" in e and "available" in e for e in errs):
        pass_("unknown key errors name tier, provider, and the available list")
    else:
        fail("unknown-key error missing context: {!r}".format(errs))

    for bad in (123, False, []):
        errs = srv.validate_config(with_key("opus", bad), {"mkp"}, names)
        if any("must be a string" in e for e in errs):
            pass_("non-string selector {!r} rejected as 'must be a string'".format(bad))
        else:
            fail("expected 'must be a string' for {!r}, got {!r}".format(bad, errs))

    for val in ("", None):
        errs = srv.validate_config(with_key("opus", val), {"mkp"}, names)
        if errs == []:
            pass_("selector {!r} treated as unset (no error)".format(val))
        else:
            fail("expected no error for {!r}, got {!r}".format(val, errs))

    cfg = json.loads(json.dumps(base))
    cfg["tiers"]["sonnet"] = ["not", "a", "dict"]
    errs = srv.validate_config(cfg, {"mkp"}, names)
    if any("must be an object" in e for e in errs):
        pass_("non-dict tier keeps the 'must be an object' error (no raise)")
    else:
        fail("non-dict tier should produce 'must be an object', got {!r}".format(errs))

    cfg = with_key("opus", None, extra_tier="extra")
    cfg["tiers"]["extra"]["key"] = "NOPE"
    errs = srv.validate_config(cfg, {"mkp"}, names)
    if any("extra" in e and "unknown key" in e for e in errs):
        pass_("extra (non-required) tier with unknown key is validated")
    else:
        fail("extra-tier unknown key should error, got {!r}".format(errs))

    errs = srv.validate_config(with_key("opus", "NOPE"), {"mkp"})
    if errs == []:
        pass_("two-arg validate_config skips key checks (legacy compatible)")
    else:
        fail("two-arg call should skip key checks, got {!r}".format(errs))


def test_keys_file_invalid_multikey_shapes_rejected():
    """Every malformed multi-key vendor shape refuses server startup with a
    per-vendor ValueError — never a silent load-and-route."""
    print("\n--- Test: invalid multi-key shapes rejected at startup ---")

    def try_start(vendors):
        temp_dir = tempfile.mkdtemp(prefix="proxy_mkey_start_")
        try:
            tiers = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path = _create_test_config(temp_dir, tiers, models={
                "p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
            keys_path = _create_test_keys_plain(temp_dir, vendors)
            proc, probe_ok = _start_proxy_server_directly(
                find_free_port(), config_path=config_path, keys_path=keys_path)
            err = ""
            if probe_ok:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            else:
                try:
                    err = _read_child_stderr(proc, timeout=5)
                except Exception:
                    pass
            return probe_ok, err or ""
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    url = "http://127.0.0.1:1"
    cases = [
        ("vendor with both key and keys",
         {"p": {"url": url, "key": "k", "keys": {"A": "p"}}},
         "both 'key' and 'keys'"),
        ("vendor with neither key nor keys",
         {"p": {"url": url, "mode": "chat"}},
         "missing 'key' or 'keys'"),
        ("keys not a dict (string)",
         {"p": {"url": url, "keys": "SW"}},
         "must be a non-empty object"),
        ("keys not a dict (int)",
         {"p": {"url": url, "keys": 123}},
         "must be a non-empty object"),
        ("keys empty object",
         {"p": {"url": url, "keys": {}}},
         "must be a non-empty object"),
        ("empty key name",
         {"p": {"url": url, "keys": {"": "p"}}},
         "empty key name"),
        ("key name fails charset",
         {"p": {"url": url, "keys": {"bad name": "p"}}},
         "invalid characters"),
        ("non-string payload",
         {"p": {"url": url, "keys": {"SW": 42}}},
         "payload"),
        ("empty payload",
         {"p": {"url": url, "keys": {"SW": ""}}},
         "payload"),
        ("payload with CR/LF",
         {"p": {"url": url, "keys": {"SW": "a\nb"}}},
         "control"),
        ("payload with C0 control char",
         {"p": {"url": url, "keys": {"SW": "a\x00b"}}},
         "control"),
        ("non-string key value",
         {"p": {"url": url, "key": 123}},
         "must be a string"),
    ]
    for label, vendors, sub in cases:
        started, err = try_start(vendors)
        if not started and sub.lower() in err.lower():
            pass_("{}: startup refused ({!r})".format(label, sub))
        else:
            fail("{}: expected startup refusal citing {!r}, got started={} stderr={!r}".format(
                label, sub, started, err[:400]))


def test_string_form_empty_key_warns_not_rejects():
    """A string-form empty key still loads (startup warning on stderr) and a
    request through that provider fails with invalid_provider_key — no empty
    auth header is forwarded upstream."""
    print("\n--- Test: string-form empty key warns, does not reject ---")
    upstream = find_free_port()
    temp_dir = tempfile.mkdtemp(prefix="proxy_empty_key_")
    try:
        tiers = {
            "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
            "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
            "opus": {"provider": "p", "model": "claude-opus-5"},
        }
        config_path = _create_test_config(temp_dir, tiers, models={
            "p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
        keys_path = _create_test_keys_plain(temp_dir, {
            "p": {"url": "http://127.0.0.1:{}".format(upstream), "key": ""}
        })
        port = find_free_port()
        proc, probe_ok = _start_proxy_server_directly(
            port, config_path=config_path, keys_path=keys_path)
        if not probe_ok:
            fail("server refused to start with empty-string key (expected warn)")
            return
        try:
            status, body = _send_proxy_request(port)
            text = body.decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body)
            except Exception as e:
                fail("empty-key response is not valid JSON: {} ({!r})".format(e, text[:200]))
                parsed = None
            if parsed is not None:
                err = parsed.get("error")
                code = err.get("code") if isinstance(err, dict) else None
                if status == 500 and code == "invalid_provider_key":
                    pass_("request through empty-key provider returns 500 invalid_provider_key")
                else:
                    fail("expected 500 error.code invalid_provider_key, got {} {!r}".format(
                        status, text[:200]))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            # stderr is line-buffered; the startup warning is already flushed
            try:
                err = _read_child_stderr(proc, timeout=5)
            except Exception:
                err = ""
            if "WARNING" in err and ("empty" in err or "key" in err):
                pass_("startup stderr warns about the empty key")
            else:
                fail("expected empty-key WARNING on stderr, got {!r}".format(err[:400]))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_invalid_provider_url_envelope():
    """A vendor URL that loads but cannot be parsed yields 500 invalid_provider_url
    in the standard envelope.

    The keys loader only checks that 'url' is present; a URL with no usable
    scheme/host passes startup validation and fails at request time in
    parse_upstream. Nothing else in the suite covers this code, and it is
    asserted from the response body (not the trace).

    parse_upstream defers the port check to attribute access, so a
    port-bearing malformed URL (out-of-range or non-numeric port) or a
    malformed IPv6 authority raises before the None return. Every shape here
    must reach the envelope rather than aborting with zero bytes.
    """
    print("\n--- Test: Invalid Provider URL Envelope ---")
    corpus = [
        "not-a-url",                 # no scheme/host -> urlparse host is None
        "http://127.0.0.1:99999",    # port out of range -> parsed.port raises
        "http://127.0.0.1:abc",      # non-numeric port -> parsed.port raises
        "http://[::1",               # malformed IPv6 authority -> urlparse raises
    ]
    for bad_url in corpus:
        temp_dir = tempfile.mkdtemp(prefix="proxy_badurl_")
        try:
            tiers = {
                "haiku": {"provider": "p", "model": "claude-haiku-4-5"},
                "sonnet": {"provider": "p", "model": "claude-sonnet-5"},
                "opus": {"provider": "p", "model": "claude-opus-5"},
            }
            config_path = _create_test_config(temp_dir, tiers, models={
                "p": ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5"]})
            keys_path = _create_test_keys_plain(temp_dir, {
                "p": {"url": bad_url, "key": "K"}
            })
            port = find_free_port()
            proc, probe_ok = _start_proxy_server_directly(
                port, config_path=config_path, keys_path=keys_path, passphrase=None)
            if not probe_ok:
                fail("server refused to start with URL {!r} (expected load OK)".format(
                    bad_url))
                continue
            try:
                status, body = _send_proxy_request(port)
                text = body.decode("utf-8", errors="replace")
                if status == 0:
                    fail("URL {!r}: dropped the connection (zero-byte abort)".format(
                        bad_url))
                    continue
                if status != 500:
                    fail("URL {!r}: expected 500, got {} ({!r})".format(
                        bad_url, status, text[:200]))
                    continue
                try:
                    parsed = json.loads(body)
                except Exception as e:
                    fail("URL {!r}: response is not valid JSON: {} ({!r})".format(
                        bad_url, e, text[:200]))
                    continue
                err = parsed.get("error")
                code = err.get("code") if isinstance(err, dict) else None
                if code != "invalid_provider_url":
                    fail("URL {!r}: expected error.code invalid_provider_url, "
                         "got {!r}".format(bad_url, code))
                    continue
                if parsed.get("type") != "error" or not parsed.get("request_id"):
                    fail("URL {!r}: invalid-url envelope shape wrong: {!r}".format(
                        bad_url, parsed))
                    continue
                pass_("URL {!r} -> 500 invalid_provider_url envelope".format(bad_url))
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


ALL_TESTS = [
    ("config-validation-missing-tier", test_config_validation_missing_tier),
    ("config-validation-unknown-provider", test_config_validation_unknown_provider),
    ("config-validation-models-to-keys", test_config_validation_models_to_keys),
    ("config-validation-tier-provider-needs-models", test_config_validation_tier_provider_needs_models),
    ("models-per-provider-validation", test_models_per_provider_validation),
    ("heartbeat-preserves-state", test_heartbeat_preserves_state),
    ("key-decryption-wrong-passphrase", test_key_decryption_wrong_passphrase),
    ("key-decryption-missing-file", test_key_decryption_missing_file),
    ("api-key-from-keys-index", test_api_key_from_keys_index),
    ("extra-request-headers-validation-matrix", test_extra_request_headers_validation_matrix),
    ("extra-request-headers-startup-integration", test_extra_request_headers_startup_refusal),
    ("multikey-keys-load-and-route", test_multikey_keys_load_and_route),
    ("tier-key-absent-defaults-first", test_tier_key_absent_defaults_first),
    ("tier-key-empty-string-defaults-first", test_tier_key_empty_string_defaults_first),
    ("validate-config-key-name-checks", test_validate_config_key_name_checks),
    ("keys-file-invalid-multikey-shapes-rejected", test_keys_file_invalid_multikey_shapes_rejected),
    ("string-form-empty-key-warns-not-rejects", test_string_form_empty_key_warns_not_rejects),
    ("invalid-provider-url-envelope", test_invalid_provider_url_envelope),
]


if __name__ == "__main__":
    run_cli(ALL_TESTS, "claude-retry-proxy tests: test_config_keys")
