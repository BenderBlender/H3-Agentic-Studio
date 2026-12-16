"""Compact status-chip builder for Tela Flow canvas nodes and inspector diagnostics."""

from __future__ import annotations

from typing import Any


VALID_FEATURE_STATES = frozenset({"on", "off", "auto", "missing", "incompatible", "pending", "warn"})


def make_feature(
    feature_id: str,
    label: str,
    state: str,
    *,
    reason: str = "",
    locked: bool = False,
    available: bool = True,
) -> dict[str, Any]:
    st = state if state in VALID_FEATURE_STATES else "auto"
    return {
        "id": feature_id,
        "label": label,
        "state": st,
        "available": bool(available),
        "locked": bool(locked),
        "reason": reason,
    }
