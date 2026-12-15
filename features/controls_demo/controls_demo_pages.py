"""Page classes for the Controls Demo tabs.

Each tab owns one page: a panel filling the area below the tab strip, plus a
``layout(rect)`` pass over its panel-local children. Children are created once
and re-laid out in *design* pixels for the current page rect, so a window resize
reflows a page without rebuilding controls (and without reading a live zoom).
"""

from __future__ import annotations

from pygame import Rect

from gui_do import LabelControl, PanelControl

from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
    CONTROLS_DEMO_TABS,
)

_PLACEHOLDER_NOTE = "Controls for this category are added in a later stage."


class ControlsDemoPage:
    """Base page: a caption, a placeholder note, and a layout entry point.

    Subclasses set :attr:`key` and add their controls in ``__init__``, extending
    :meth:`layout` to size them from the page rect.
    """

    key: str = ""

    def __init__(self, rect: Rect, *, caption: str) -> None:
        pad = CONTROLS_DEMO_PAGE_PADDING
        self.caption = str(caption)
        self.panel = PanelControl(
            f"controls_demo_page_{self.key}", Rect(rect), draw_background=False
        )
        self._title = LabelControl(
            f"controls_demo_caption_{self.key}", Rect(0, 0, 1, 1), self.caption, align="left"
        )
        self._note = LabelControl(
            f"controls_demo_note_{self.key}", Rect(0, 0, 1, 1), _PLACEHOLDER_NOTE, align="left"
        )
        self.panel.add_at(self._title, pad, pad)
        self.panel.add_at(self._note, pad, pad + CONTROLS_DEMO_PAGE_CAPTION_HEIGHT + CONTROLS_DEMO_PAGE_CAPTION_GAP)
        self.layout(rect)

    def layout(self, rect: Rect) -> None:
        """Position and size this page's children for *rect* (design pixels)."""
        page_rect = Rect(rect)
        pad = CONTROLS_DEMO_PAGE_PADDING
        inner_w = max(1, int(page_rect.width) - pad * 2)
        left = page_rect.left + pad
        self._title.set_rect(
            Rect(left, page_rect.top + pad, inner_w, CONTROLS_DEMO_PAGE_CAPTION_HEIGHT)
        )
        self._note.set_rect(
            Rect(
                left,
                page_rect.top + pad + CONTROLS_DEMO_PAGE_CAPTION_HEIGHT + CONTROLS_DEMO_PAGE_CAPTION_GAP,
                inner_w,
                CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
            )
        )


class InputPage(ControlsDemoPage):
    key = "input"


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
    "ChromePage",
    "CompositePage",
    "ControlsDemoPage",
    "DataBoundPage",
    "DisplayPage",
    "InputPage",
    "controls_demo_page_classes",
]
