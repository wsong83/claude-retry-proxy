"""Upstream-prep resolution leaf: the target URL, the vendor key, and the config-driven extra headers — everything resolved before the retry loop is entered. Extracted verbatim from forwarder.py (plan 2026-12-04-forwarder-consolidation). Imports leaves only; never its parent."""

from urllib.parse import urlparse

from .keys import vendor_key_entries


def parse_upstream(url):
    """Parse upstream URL into (host, port, use_ssl, path_prefix). Returns None on failure."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        if not host:
            return None
        # urlparse defers the port check to attribute access, so an
        # out-of-range or non-numeric port raises here rather than at the
        # urlparse call; a malformed IPv6 authority raises out of urlparse.
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme == "https":
        port = port or 443
        use_ssl = True
    elif parsed.scheme == "http":
        port = port or 80
        use_ssl = False
    else:
        return None
    path_prefix = parsed.path.rstrip("/") if parsed.path else ""
    return (host, port, use_ssl, path_prefix)


def resolve_api_key(vendor, tier_config):
    """Resolve the (payload, name) for a request against a tier config.

    Exact-name match on a non-empty string tier_config["key"]; any other
    selection (absent/None/""/non-string, or a non-dict tier_config) falls
    back to the first entry. Total and pure.
    """
    entries = vendor_key_entries(vendor)
    if isinstance(tier_config, dict):
        selected = tier_config.get("key")
        if isinstance(selected, str) and selected:
            for name, payload in entries:
                if name == selected:
                    return (payload, name)
    return (entries[0][1], entries[0][0])


def _resolve_extra_request_headers(headers, provider_name, config, request_id):
    """Resolve outbound extra request headers for a provider from config rules.

    Pure helper — no globals. Total: unexpected shapes (missing top-level key,
    unknown/None provider, malformed rules, non-string fields, request_id None
    with the token fallback) degrade to a skipped rule / {}; never raises.
    Config validation is the strict gate; this is defense-in-depth, not a
    second gate.

    Inbound `from` names are matched case-insensitively over a plain dict
    (both call sites pass plain dicts, so we compare k.lower() ourselves);
    the first non-empty stripped value wins and the emitted value is the
    stripped value. `fallback` is a literal string or the exact case-sensitive
    token "request_id", which resolves to the `request_id` argument (None
    yields nothing for that rule). Rules whose resolved value contains CR/LF
    are skipped.
    """
    if not provider_name or not isinstance(config, dict):
        return {}
    extra = config.get("extra_request_headers")
    if not isinstance(extra, dict):
        return {}
    rules = extra.get(provider_name)
    if not isinstance(rules, list):
        return {}
    inbound = {}
    for k, v in headers.items():
        if isinstance(k, str):
            lk = k.lower()
            if lk not in inbound:
                inbound[lk] = v
    resolved = {}
    for spec in rules:
        if not isinstance(spec, dict):
            continue
        header = spec.get("header")
        if not isinstance(header, str) or not header:
            continue
        value = None
        from_list = spec.get("from")
        if isinstance(from_list, list):
            for name in from_list:
                if not isinstance(name, str):
                    continue
                candidate = inbound.get(name.lower())
                if candidate is None:
                    continue
                stripped = candidate.strip() if isinstance(candidate, str) else None
                if stripped:
                    value = stripped
                    break
        if value is None:
            fallback = spec.get("fallback")
            if isinstance(fallback, str):
                if fallback == "request_id":
                    if request_id is not None:
                        value = request_id
                elif fallback.strip():
                    value = fallback.strip()
        if value is None:
            continue
        if "\r" in value or "\n" in value:
            continue
        resolved[header] = value
    return resolved
