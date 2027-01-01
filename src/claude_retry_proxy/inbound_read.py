"""Bounded inbound reads on the client socket (created 2026-12-08,
plan 2026-12-08-inbound-read-bounds; read wrapper added 2026-12-08,
plan 2026-12-08-inbound-header-read-bound).

read_body_bounded bounds the client-declared body read at its three
call sites (do_POST in server.py, _admin_handle_switch and
_admin_handle_session in admin_api.py) — a client that sends complete
headers, declares a body, and then stalls pins a ThreadingHTTPServer
worker thread for up to one read gap per byte delivered (deferred issue
admin-body-read-timeout, found 2026-11-23; sibling on the main path
found 2026-12-08). arm_inbound_reads wraps the inbound rfile itself
(installed by ProxyHandler.setup), so the earlier request-line/header
phase is bounded by the same doctrine (deferred issue
inbound-header-read-unbounded, found 2026-12-08). One request per
connection: the proxy never sets protocol_version (HTTP/1.0), and
stdlib's keep-alive branch requires HTTP/1.1, so the three bounded
phases — request line, headers, declared body — are the only inbound
reads a connection ever performs. Both
mechanisms arm SETTINGS.read_timeout around the read only — a
per-read-gap bound, never a total deadline — and restore the previous
socket timeout in every outcome, so response writes and SSE streaming
on the same connection keep today's blocking behavior. A
total-deadline bound was deliberately rejected (plan Summaries,
residual exposures).

read_body_bounded converts timeouts to a None marker; the wrapper
lets the timeout propagate verbatim to stdlib handle_one_request's
`except TimeoutError`, which closes the connection — the header phase
has no HTTP surface to answer with. Every other socket error
(ConnectionResetError, BrokenPipeError, ...) propagates verbatim in
both mechanisms, exactly as the unbounded reads did. A peer FIN
yields a short read, as before — the caller's body parse rejects it
downstream. Direct future reads of rfile must go through
readline/read (the wrapper's armed methods) or the wrapper grows the
method — the verified caller inventory is stdlib
handle_one_request/parse_headers readline plus read_body_bounded's
read, and nothing else.
"""
import socket
import time

from .settings import SETTINGS
from .sinks import log_trace


def read_body_bounded(handler, content_length):
    """Read the request body under the inbound read bound.

    Returns the body bytes on success (b"" when content_length <= 0, no
    timeout armed), or None when the peer delivered no byte within
    SETTINGS.read_timeout — the caller answers 408 per its own surface
    convention. The socket timeout is armed only for the duration of
    the read; the previous value (None, blocking) is always restored,
    and a failed restore never masks the read result. Buffered rfile
    data is served without touching the socket, so an already-arrived
    body can never trip the bound.
    """
    if content_length <= 0:
        return b""
    prev = handler.connection.gettimeout()
    try:
        handler.connection.settimeout(SETTINGS.read_timeout)
        try:
            return handler.rfile.read(content_length)
        except (TimeoutError, socket.timeout):
            # socket.timeout is TimeoutError since 3.10; both names
            # carried for intent across the alias boundary.
            return None
    finally:
        try:
            handler.connection.settimeout(prev)
        except OSError:
            # A socket torn down mid-read must not convert the read's
            # outcome (bytes or None) into an exception.
            pass


class _BoundedInboundReader:
    """rfile proxy arming SETTINGS.read_timeout around each read call.

    Installed by ProxyHandler.setup (server.py) over the stock-built
    BufferedReader. One mechanism covers every inbound read phase:
    the request line and headers (stdlib handle_one_request and
    parse_headers readline) and the declared body
    (read_body_bounded's window encloses the wrapper's arming —
    same value, harmless LIFO restores). One request per connection
    (the proxy is HTTP/1.0; stdlib's keep-alive branch requires
    HTTP/1.1), so these three reads are the only ones a connection
    performs. Writes never pass through this object, so response
    writes and SSE streaming keep today's blocking behavior
    byte-identically.

    A timeout is NOT converted here: it propagates verbatim to the
    stdlib handle_one_request `except TimeoutError`, which closes the
    connection. The wrapper's only additions are the arming window
    and the trace event; every non-timeout outcome is byte-identical
    to the unwrapped read.
    """

    def __init__(self, inner, handler):
        self._inner = inner
        self._handler = handler

    def _read_bounded(self, name, method, args, kwargs):
        conn = self._handler.connection
        try:
            prev = conn.gettimeout()
            conn.settimeout(SETTINGS.read_timeout)
        except OSError:
            # Socket torn down before the bound could arm (process
            # death mid-teardown): read unbounded — the read fails
            # on its own, exactly as it would without the wrapper.
            # The shipped read_body_bounded carries the same
            # unguarded arm; inherited-and-accepted (plan Summary).
            return method(*args, **kwargs)
        try:
            return method(*args, **kwargs)
        except (TimeoutError, socket.timeout):
            # socket.timeout is TimeoutError since 3.10; both
            # names carried for intent across the alias boundary.
            self._trace_timeout(prev, name)
            raise
        finally:
            try:
                conn.settimeout(prev)
            except OSError:
                # A socket torn down mid-read must not convert the
                # read's outcome into a different exception.
                pass

    def readline(self, *args, **kwargs):
        return self._read_bounded(
            "readline", self._inner.readline, args, kwargs)

    def read(self, *args, **kwargs):
        return self._read_bounded(
            "read", self._inner.read, args, kwargs)

    def _trace_timeout(self, prev, name):
        # Only the broadest arming reports: prev non-None means an
        # inner bounded window is active. The inbound socket timeout
        # is armed at exactly ONE site — read_body_bounded, whose
        # window encloses the wrapper's arming — and under the
        # one-request-per-connection semantics no inbound read
        # follows a body read, so prev non-None can only be that
        # window, whose caller answers the client; a second event
        # here would double-count one stall. If keep-alive or a
        # second arming site ever lands, replace this inference
        # with an explicit nesting flag (initial mega-audit).
        if prev is not None:
            return
        try:
            peer = self._handler.client_address
            if isinstance(peer, (tuple, list)) and peer:
                peer_text = "{}:{}".format(
                    peer[0], peer[1] if len(peer) > 1 else 0)
            else:
                peer_text = "unknown"
        except Exception:
            peer_text = "unknown"
        try:
            log_trace({
                "timestamp": time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "event": "inbound_header_timeout",
                "peer": peer_text,
                "read": name,
                "timeout_sec": SETTINGS.read_timeout,
            })
        except Exception:
            # Tracing must never convert a timeout into a different
            # failure; the stdlib catch still closes the connection.
            pass

    def __getattr__(self, name):
        # Recursion guard: __getattr__ fires for names the instance
        # does not carry, including the two slots themselves if
        # probed before __init__ assigns them.
        if name in ("_inner", "_handler"):
            raise AttributeError(name)
        # Note: readinto/peek forward UNARMED through here. The
        # verified caller inventory uses readline/read only; a
        # future direct read must go through the armed methods or
        # this wrapper grows the method (module docstring).
        return getattr(self._inner, name)


def arm_inbound_reads(rfile, handler):
    """Wrap the inbound rfile with the per-read-gap bound.

    Called from ProxyHandler.setup after the stock setup built rfile.
    Returns the wrapper; every later read of handler.rfile (stdlib
    request-line and header reads, read_body_bounded's body read)
    flows through it. No other call site may
    construct the wrapper. See _BoundedInboundReader for the
    semantics.
    """
    return _BoundedInboundReader(rfile, handler)
