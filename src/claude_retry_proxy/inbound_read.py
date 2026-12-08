"""Bounded inbound request-body read (created 2026-12-08, plan
2026-12-08-inbound-read-bounds).

Two sites read a client-declared Content-Length off the inbound socket:
the main request path (do_POST in server.py) and the admin switch
branch (_admin_handle_switch in admin_api.py). With no read bound, a
client that sends complete headers, declares a body, and then stalls
pins a ThreadingHTTPServer worker thread for up to one read gap per
byte delivered (deferred issue admin-body-read-timeout, found
2026-11-23; sibling on the main path found 2026-12-08).
read_body_bounded arms SETTINGS.read_timeout around the read only — a
per-read-gap bound, never a total deadline — and restores the previous
socket timeout in every outcome, so response writes and SSE streaming
on the same connection keep today's blocking behavior. A total-deadline
bound was deliberately rejected (plan Summary, residual exposures).

Timeouts are converted to a None marker; every other socket error
(ConnectionResetError, BrokenPipeError, ...) propagates verbatim,
exactly as the unbounded read did. A peer FIN yields a short read, as
before — the caller's body parse rejects it downstream.
"""
import socket

from .settings import SETTINGS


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
