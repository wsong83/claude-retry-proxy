"""The admin single-active-page session store: owned state for the write gate.

One `_AdminSession` instance, the module singleton `_session`: the active
page-claim token, the claims counter (`generation`), and the instance lock
serializing claim internals. Newest claimant wins — every earlier token is
retired the moment a new `claim()` lands. The leaf is stdlib-only
(`secrets`, `threading`, `hmac`): it imports neither its parent nor any
sibling (the package's parent modules reach it attribute-form through
`_session`; all cross-module lock coupling — claims and the authoritative
Phase 3 re-check under the drain lock — lives in the callers).

The token is a non-secret correlation id in this threat model (the admin
surface is localhost-only and Origin-checked; a local process that can
reach the port could already POST a write directly). The constant-time
compare is free insurance against timing side-channels, not a security
boundary — and `is_active` is total: it never raises, whatever the caller
passes.
"""

import hmac
import secrets
import threading


# The request header carrying the active page-claim token on admin writes.
ADMIN_SESSION_HEADER = "X-Admin-Session"


class _AdminSession:
    """Owned state: the active token, the generation counter, and the lock."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active_token = None  # None until the first claim; str thereafter
        self._generation = 0  # Incremented on every claim

    def claim(self):
        """Mint a new active token, retiring the previous one.

        Returns `(token, generation)` — the POST-claim values, atomically
        under the instance lock: the token is stored active and the
        generation incremented in the same acquisition, so a concurrent
        reader never observes the new token beside the old counter.
        """
        token = secrets.token_hex(16)
        with self._lock:
            self._active_token = token
            self._generation += 1
            return token, self._generation

    def is_active(self, token):
        """True iff `token` is the current active token. Total, never raises.

        Three guards, in order:
          1. a non-str or empty value fails closed (missing header / empty);
          2. the active token is read once — before the first claim it is
             `None` (the sentinel, never `""`), and `hmac.compare_digest`
             against `None` would raise TypeError out of `do_POST` with no
             HTTP response at all;
          3. byte comparison with `hmac.compare_digest` — a str-vs-str
             compare raises on non-ASCII content, and latin-1 header
             decoding makes a non-ASCII `X-Admin-Session` value reachable;
             `surrogatepass` keeps the never-raises promise even for a
             lone-surrogate str.

        The token is a non-secret correlation id in this threat model; the
        constant-time compare is free insurance, not a security boundary.
        """
        if not isinstance(token, str) or not token:
            return False
        active = self._active_token
        if not isinstance(active, str):
            return False
        return hmac.compare_digest(
            token.encode("utf-8", "surrogatepass"),
            active.encode("utf-8", "surrogatepass"))

    def generation(self):
        """The current claims counter — lock-free read.

        A single int read is atomic under the GIL, and a stale read only
        defers the retirement detection; same shape as
        `swap_drain.epoch_changed`.
        """
        return self._generation


_session = _AdminSession()
