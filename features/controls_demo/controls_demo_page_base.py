"""Base class shared by every Controls Demo page.

A page owns a panel filling the area below the tab strip plus a ``layout(rect)``
pass over its panel-local children. Children are created once and re-laid out in
*design* pixels for the current page rect, so a window resize reflows a page
without rebuilding controls (and without reading a live zoom).

The base lives on its own so a filled page (which needs the base) and the page
registry (which needs the filled page) do not import each other in a cycle.
"""

from __future__ import annotations

from pygame import Rect

from gui_do import LabelControl, PanelControl
from gui_do.app.virtual_resolution import resolve_virtual_metric

from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
)

PLACEHOLDER_NOTE = "Controls for this category are added in a later stage."


class ControlsDemoPage:
    """Base page: a caption, an optional note, and a layout entry point.

    Subclasses set :attr:`key` and add their controls in ``__init__``, extending
    :meth:`layout` to size them from the page rect.

    ``host`` (optional) carries the virtual-resolution profile: the design-px
    caption/padding constants resolve through it into instance attributes so a
    page laid out at any display resolution stays proportionally identical.
    """

    key: str = ""
    #: Placeholder text for a page whose controls have not been added yet.
    placeholder_note: str | None = PLACEHOLDER_NOTE

    def __init__(self, rect: Rect, *, caption: str, host: object | None = None) -> None:
        self._host = host
        # Design-px page metrics, resolved once into instance attributes.
        self._pad = resolve_virtual_metric(host, CONTROLS_DEMO_PAGE_PADDING)
        self._page_caption_h = resolve_virtual_metric(host, CONTROLS_DEMO_PAGE_CAPTION_HEIGHT)
        self._page_caption_gap = resolve_virtual_metric(host, CONTROLS_DEMO_PAGE_CAPTION_GAP)
        self.caption = str(caption)
        self.panel = PanelControl(
            f"controls_demo_page_{self.key}", Rect(rect), draw_background=False
        )
        self._title = LabelControl(
            f"controls_demo_caption_{self.key}", Rect(0, 0, 1, 1), self.caption, align="left"
        )
        self.panel.add_at(self._title, self._pad, self._pad)
        self._note: LabelControl | None = None
        if self.placeholder_note:
            self._note = LabelControl(
                f"controls_demo_note_{self.key}", Rect(0, 0, 1, 1), self.placeholder_note, align="left"
            )
            self.panel.add_at(
                self._note,
                self._pad,
                self._pad + self._page_caption_h + self._page_caption_gap,
            )
        self._init_content(rect)

    def _init_content(self, rect: Rect) -> None:
        """Build this page's content, then lay it out.

        Subclasses that host controls override this to create them before the
        layout pass runs; a placeholder page has nothing to build.
        """
        self.layout(rect)

    def update(self, dt_seconds: float) -> None:
        """Advance anything on this page that animates (no-op by default)."""
        return None

    def resolve_metric(self, px: int) -> int:
        """Resolve one design-px metric to physical pixels via the host."""
        return resolve_virtual_metric(self._host, px)

    def layout(self, rect: Rect) -> None:
        """Position and size this page's children for *rect* (physical pixels)."""
        page_rect = Rect(rect)
        pad = self._pad
        inner_w = max(1, int(page_rect.width) - pad * 2)
        self._title.set_rect(
            Rect(page_rect.left + pad, page_rect.top + pad, inner_w, self._page_caption_h)
        )
        if self._note is not None:
            self._note.set_rect(
                Rect(
                    page_rect.left + pad,
                    page_rect.top + pad + self._page_caption_h + self._page_caption_gap,
                    inner_w,
                    self._page_caption_h,
                )
            )



__all__ = ["PLACEHOLDER_NOTE", "ControlsDemoPage"]
