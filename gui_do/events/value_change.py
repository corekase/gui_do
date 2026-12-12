from enum import Enum
from typing import Optional, TypeVar
from collections.abc import Callable


class ValueChangeReason(str, Enum):
    """Canonical source tags for value/offset change notifications."""

    KEYBOARD = "keyboard"
    PROGRAMMATIC = "programmatic"
    MOUSE_DRAG = "mouse_drag"
    WHEEL = "wheel"


TValue = TypeVar("TValue")
ValueChangeCallback = Callable[[TValue, ValueChangeReason], None]


def validate_value_change_callback(callback: ValueChangeCallback[TValue] | None) -> None:
    """Raise TypeError if callback is not None and not callable."""
    if callback is not None and not callable(callback):
        raise TypeError("on_change callback must be callable or None")


def dispatch_value_change(
    callback: ValueChangeCallback[TValue] | None,
    value: TValue,
    reason: ValueChangeReason,
) -> None:
    """Invoke a value-change callback with (value, reason)."""
    if callback is None:
        return
    callback(value, reason)
