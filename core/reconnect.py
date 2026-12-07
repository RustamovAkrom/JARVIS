"""Reconnect delay helpers shared by startup and tests."""


def next_backoff(previous: int, *, base: int = 3, cap: int = 60) -> int:
    """Double the previous delay while enforcing a nonzero floor and cap."""
    try:
        current = max(0, int(previous))
    except (TypeError, ValueError, OverflowError):
        current = 0
    return min(max(current, base) * 2, cap)
