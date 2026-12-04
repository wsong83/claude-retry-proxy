"""The forward-path result contract (extracted 2026-12-04, plan
2026-12-04-forwarder-consolidation step F4a). A NamedTuple IS a tuple:
every positional unpack, index access, and plain-tuple equality in
consumers keeps working unchanged."""

from typing import NamedTuple


class ForwardResult(NamedTuple):
    status: int
    headers: dict
    body: bytes
    first_byte_ms: float | None
    total_sec: float
    retries: int
    tier: str
    provider: str | None
    actual_model: str | None
