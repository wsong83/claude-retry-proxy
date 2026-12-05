"""Shared helpers for the CLI test modules: the tiers/vendors config
fixture (consumed by the stop, startup, and port files) and the
post-exit stderr drain (consumed by the startup and port files). Not a
test module — no ALL_TESTS and no __main__ footer
(plan 2026-11-28-partition-cli)."""

import subprocess
from _harness import _read_child_stderr


# --- Sink startup fail-fast (plan 2026-09-10-guard-trace-state-sinks) ---
#
# The sinks return True/False; main() acts on the two startup writes and exits
# non-zero before printing READY. No separate preflight check exists — the real
# write is the check.

def _drain_after_exit(proc, timeout=20):
    """Wait for a server process to exit; return (stdout, stderr).

    stderr is read back through the harness drain buffer rather than through
    communicate(): a child spawned by _start_proxy_server_directly has its
    stderr pipe owned by that helper's daemon reader, so communicate() returns
    "" for it and would leave the caller's diagnostic assertion empty. stdout
    still comes from communicate(), whose closing of the child's stdout pipe is still needed; no caller asserts
on stdout any more -- the readiness signal they need is the spawn's probe_ok.
    """
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pass
    stderr = _read_child_stderr(proc, timeout=timeout)
    try:
        stdout, _ = proc.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        stdout = ""
    return stdout, stderr


def _sink_tiers_and_vendors(upstream_port, mode="anthropic"):
    """Standard three-tier config whose single vendor declares its mode.

    The explicit mode matters for the failing-stderr test below: a vendor
    without one makes startup emit an unguarded mode warning, which would raise
    out of a failing stderr before the fail-fast is reached.
    """
    tiers = {
        "haiku": {"provider": "test-provider", "model": "claude-haiku-4-5"},
        "sonnet": {"provider": "test-provider", "model": "claude-sonnet-5"},
        "opus": {"provider": "test-provider", "model": "claude-opus-5"},
    }
    vendors = {
        "test-provider": {"url": "http://127.0.0.1:{}".format(upstream_port),
                          "key": "test-api-key", "mode": mode}
    }
    return tiers, vendors
