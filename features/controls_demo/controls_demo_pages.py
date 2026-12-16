"""Page registry for the Controls Demo tabs.

The base class lives in ``controls_demo_page_base``; a filled page lives beside
its controls (``controls_demo_input_page``); this module wires them into one
ordered registry and keeps the not-yet-filled tabs as placeholders.
"""

from __future__ import annotations

from .controls_demo_page_base import ControlsDemoPage, PLACEHOLDER_NOTE
from .controls_demo_input_page import InputPage
from .controls_demo_specs import CONTROLS_DEMO_TABS


class DisplayPage(ControlsDemoPage):
    key = "display"


class ChromePage(ControlsDemoPage):
    key = "chrome"


class CompositePage(ControlsDemoPage):
    key = "composite"


class DataBoundPage(ControlsDemoPage):
    key = "data_bound"


_PAGE_CLASSES: dict[str, type[ControlsDemoPage]] = {
    page_cls.key: page_cls
    for page_cls in (InputPage, DisplayPage, ChromePage, CompositePage, DataBoundPage)
}


def controls_demo_page_classes() -> tuple[type[ControlsDemoPage], ...]:
    """One page class per tab, in tab-bar order."""
    missing = [key for key, _label in CONTROLS_DEMO_TABS if key not in _PAGE_CLASSES]
    if missing:
        raise RuntimeError(f"Controls Demo tabs without a page class: {missing!r}")
    return tuple(_PAGE_CLASSES[key] for key, _label in CONTROLS_DEMO_TABS)


__all__ = [
    "PLACEHOLDER_NOTE",
    "ChromePage",
    "CompositePage",
    "ControlsDemoPage",
    "DataBoundPage",
    "DisplayPage",
    "InputPage",
    "controls_demo_page_classes",
]
