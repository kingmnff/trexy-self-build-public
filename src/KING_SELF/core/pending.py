"""
Central pending/draft registry with silent 1-hour timeout.
All interactive flows that wait for user text should register here
so /cancel and the cleanup job can clear them reliably.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

# user_id -> {"kind": str, "data": any, "ts": float, "clear": optional callable}
_PENDING: dict[int, dict[str, Any]] = {}

TIMEOUT_SEC = 3600  # 1 hour — silent cleanup


def set_pending(
    user_id: int,
    kind: str,
    data: Any = None,
    on_clear: Optional[Callable[[], None]] = None,
) -> None:
    _PENDING[user_id] = {
        "kind": kind,
        "data": data,
        "ts": time.time(),
        "on_clear": on_clear,
    }


def get_pending(user_id: int, kind: str | None = None) -> Any | None:
    entry = _PENDING.get(user_id)
    if not entry:
        return None
    if time.time() - entry["ts"] > TIMEOUT_SEC:
        clear_pending(user_id, silent=True)
        return None
    if kind is not None and entry.get("kind") != kind:
        return None
    return entry.get("data")


def has_pending(user_id: int, kind: str | None = None) -> bool:
    return get_pending(user_id, kind) is not None or (
        user_id in _PENDING
        and (kind is None or _PENDING[user_id].get("kind") == kind)
        and time.time() - _PENDING[user_id]["ts"] <= TIMEOUT_SEC
    )


def clear_pending(user_id: int, silent: bool = False) -> bool:
    """Clear pending for user. Returns True if something was cleared."""
    entry = _PENDING.pop(user_id, None)
    if not entry:
        return False
    cb = entry.get("on_clear")
    if callable(cb):
        try:
            cb()
        except Exception:
            pass
    return True


def touch_pending(user_id: int) -> None:
    """Refresh timeout clock while user is still interacting."""
    entry = _PENDING.get(user_id)
    if entry:
        entry["ts"] = time.time()


def cleanup_expired() -> int:
    """Silent purge of expired entries. Returns number cleared."""
    now = time.time()
    expired = [uid for uid, e in list(_PENDING.items()) if now - e.get("ts", 0) > TIMEOUT_SEC]
    for uid in expired:
        clear_pending(uid, silent=True)
    return len(expired)


def clear_all_kinds(user_id: int) -> bool:
    """Force-clear regardless of kind (for /cancel)."""
    return clear_pending(user_id)
