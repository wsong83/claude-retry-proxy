"""Response-handling leaf: the non-retryable response routes of _forward_core (plan 2026-12-04-forwarder-consolidation, steps F2b-F3: moved verbatim from forwarder.py, then the constant differences merged into the four route helpers). Imports leaves only; never its parent."""

import sys
import time

from .forward_result import ForwardResult
from .model_rewrite import _rewrite_json_response
from .settings import SETTINGS
from .sinks import log_trace
from .swap_drain import _drain, _swap_abort_tuple
from .transforms_chat import _chat_to_anthropic
from .transforms_common import _transform_and_guard
from .transforms_response import _response_to_anthropic


def _buffer_capped(resp, request_id):
    """Read the buffered response body under the response-size cap.

    Touches the swap's shared upstream-activity clock per chunk, keeps the
    first-byte timing, and slices before appending: iter_raw chunks are
    wire-sized, so one chunk can cross the cap by any amount, and appending
    first and testing after would return a cap-busting body whole. A body
    past the cap is truncated with one response_size_cap_exceeded event and
    stderr line. Returns (body, first_byte_elapsed_ms).
    """
    first_byte_start = time.time()
    chunks = []
    first_byte = True
    first_byte_elapsed = None
    total_bytes = 0

    for chunk in resp.iter_raw():
        _drain.touch()
        if first_byte:
            first_byte_elapsed = (time.time() - first_byte_start) * 1000
            first_byte = False
        keep = chunk[:SETTINGS.max_response_size - total_bytes]
        chunks.append(keep)
        total_bytes += len(chunk)
        if len(keep) < len(chunk):
            log_trace({
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "event": "response_size_cap_exceeded",
                "request_id": request_id,
                "bytes_read": total_bytes,
                "limit": SETTINGS.max_response_size,
            })
            print("[proxy] Response size limit exceeded ({} bytes), rid={}".format(
                total_bytes, request_id), file=sys.stderr)
            break

    return b"".join(chunks), first_byte_elapsed


def _epoch_evict_or_none(epoch, request_id, tier, provider_name,
                         actual_model, total_start, retries):
    """The buffered-response eviction checkpoint.

    Buffered bodies cannot be woken mid-read; their stall exits late and then
    fails this checkpoint (recorded boundary). The swap's result must not
    reach the client. Returns the swap-abort tuple, or None to continue.
    """
    if not _drain.epoch_changed(epoch):
        return None
    _drain.note_eviction("buffered", request_id, tier=tier,
                         provider=provider_name, model=actual_model)
    return _swap_abort_tuple(request_id, total_start, retries, tier,
                             provider_name, actual_model)


def _stream_via_handler(handler, resp, resp_status, resp_headers,
                        request_id, retries, epoch, total_start,
                        content_type, tier, mode, tools_declared,
                        provider_name, actual_model, key_name,
                        retry_original_id):
    """Dispatch the response to the handler's stream conversion.

    Owns the streamed forward result: the handler writes the body itself, so
    the result carries an empty body and the handler's first-byte timing.
    """
    first_byte_ms = handler._stream_upstream_response(
        resp, resp_status, resp_headers, request_id, retries,
        epoch=epoch, content_type=content_type, tier=tier, mode=mode,
        tools_declared=tools_declared,
        provider=provider_name, key=key_name,
        retry_original_id=retry_original_id)
    return ForwardResult(resp_status, resp_headers, b"",
                         first_byte_ms, time.time() - total_start, retries, tier, provider_name, actual_model)


def _transform_buffered(resp_body, resp_headers, mode, route_2xx,
                        content_type, tier, request_id, provider_name):
    """The buffered-body transform policy, one arm per route.

    Dispatch keys on the ROUTE, never on the status alone: the fall-through
    route serves both non-2xx bodies and handler-None 2xx bodies, and the
    latter must pass through byte-for-byte untransformed. route_2xx is True
    on the two handler+2xx buffered routes and False on the fall-through.
    Owns Content-Length on exactly the branches that rewrite the body.
    """
    if route_2xx:
        if mode == "chat":
            resp_body = _transform_and_guard(
                resp_body, tier, _chat_to_anthropic, request_id, mode, provider_name)
        elif mode == "response":
            resp_body = _transform_and_guard(
                resp_body, tier, _response_to_anthropic, request_id, mode, provider_name)
        else:
            resp_body = _rewrite_json_response(resp_body, tier, request_id)
        resp_headers["Content-Length"] = str(len(resp_body))
    elif "application/json" in content_type and mode == "anthropic":
        resp_body = _rewrite_json_response(resp_body, tier, request_id)
        resp_headers["Content-Length"] = str(len(resp_body))
    return resp_body


def _handle_response(handler, resp, mode, tier, provider_name,
                     actual_model, request_id, epoch, total_start,
                     retries, tools_declared, key_name, retry_original_id):
    """The non-retryable response routes of _forward_core: stream,
    buffered+transform, buffered+passthrough. Returns the forward
    9-tuple (ForwardResult from plan step 5). Epoch evictions return
    the swap-abort tuple through the same shape."""
    # Non-retryable response. Headers are mapped from
    # Headers.raw — the only carrier of the raw wire pairs:
    # dict(resp.headers) lowercases keys and comma-joins
    # duplicate values, which would change every forwarded
    # header's casing. This comprehension reproduces today's
    # dict(resp.getheaders()) exactly: received casing,
    # last-wins duplicates.
    resp_headers = {k.decode("latin-1"): v.decode("latin-1")
                    for k, v in resp.headers.raw}
    # Dispatch lookup is case-insensitive per RFC 9110
    # field-name rules: HTTP/2 connections and some gateways
    # emit lowercased names, which a canonical-spelling
    # lookup on the received-casing dict above would miss.
    # Forwarding keeps received casing; only the dispatch
    # value is normalized (lowercased keys, last-wins).
    content_type = {k.lower(): v
                    for k, v in resp_headers.items()}.get(
                        "content-type", "").lower()

    if handler is not None and 200 <= resp.status_code < 300:
        # 2xx response - check Content-Type to decide streaming vs buffering
        if "text/event-stream" in content_type:
            # SSE: stream with mode-appropriate rewriting/transform
            return _stream_via_handler(handler, resp, resp.status_code, resp_headers, request_id, retries, epoch, total_start, content_type, tier, mode, tools_declared, provider_name, actual_model, key_name, retry_original_id)
        elif "application/json" in content_type:
            # JSON: buffer, then dispatch mode-appropriate transform
            resp_body, first_byte_elapsed = _buffer_capped(resp, request_id)
            total_elapsed = time.time() - total_start
            evicted = _epoch_evict_or_none(epoch, request_id, tier, provider_name, actual_model, total_start, retries)
            if evicted is not None:
                return evicted
            resp_body = _transform_buffered(resp_body, resp_headers, mode, True, content_type, tier, request_id, provider_name)
            return ForwardResult(resp.status_code, resp_headers, resp_body,
                                 first_byte_elapsed, total_elapsed, retries, tier, provider_name, actual_model)
        else:
            # Other content types: chat/response modes buffer and
            # transform as JSON (OpenAI APIs return JSON or SSE);
            # anthropic mode streams unchanged (existing behavior).
            if mode in ("chat", "response"):
                resp_body, first_byte_elapsed = _buffer_capped(resp, request_id)
                total_elapsed = time.time() - total_start
                evicted = _epoch_evict_or_none(epoch, request_id, tier, provider_name, actual_model, total_start, retries)
                if evicted is not None:
                    return evicted
                resp_body = _transform_buffered(resp_body, resp_headers, mode, True, content_type, tier, request_id, provider_name)
                return ForwardResult(resp.status_code, resp_headers, resp_body,
                                     first_byte_elapsed, total_elapsed, retries, tier, provider_name, actual_model)
            else:
                return _stream_via_handler(handler, resp, resp.status_code, resp_headers, request_id, retries, epoch, total_start, content_type, tier, mode, tools_declared, provider_name, actual_model, key_name, retry_original_id)

    # Non-2xx or no handler — buffer the body so upstream error content
    # stays in the trace log.
    resp_body, first_byte_elapsed = _buffer_capped(resp, request_id)
    total_elapsed = time.time() - total_start
    evicted = _epoch_evict_or_none(epoch, request_id, tier, provider_name, actual_model, total_start, retries)
    if evicted is not None:
        return evicted

    # Non-2xx error path: anthropic mode keeps the model rewrite it had before;
    # chat/response modes pass upstream error bodies through
    # byte-for-byte untransformed.
    resp_body = _transform_buffered(resp_body, resp_headers, mode, False, content_type, tier, request_id, provider_name)

    return ForwardResult(resp.status_code, resp_headers, resp_body,
                         first_byte_elapsed, total_elapsed, retries, tier, provider_name, actual_model)
