"""Scheduling engine: single backend layer for booking actions (wraps calendar_api)."""

from __future__ import annotations

__all__ = ["check_availability", "create_booking", "reschedule_booking"]


def __getattr__(name: str):
    if name in __all__:
        from scheduling.engine import check_availability, create_booking, reschedule_booking

        return {
            "check_availability": check_availability,
            "create_booking": create_booking,
            "reschedule_booking": reschedule_booking,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
