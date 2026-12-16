"""The Display tab: the display-tier controls hosted and wired live.

Same shape as the input page: labelled slots in design pixels, two columns wide, and
a status line every control reports into. The animated image and the indeterminate
progress bar are advanced by :meth:`DisplayPage.update`, which the presenter ticks
each frame, so a probe can prove they keep animating while the window is scaled.
"""

from __future__ import annotations

import pygame
from pygame import Rect

from gui_do import (
    AnimatedImageControl,
    ArrowBoxControl,
    BreadcrumbControl,
    BreadcrumbItem,
    FrameAnimation,
    FrameControl,
    ImageControl,
    LabelControl,
    ProgressBarControl,
    RichLabelControl,
    SpriteSheet,
    UiNode,
)

from .controls_demo_page_base import ControlsDemoPage
from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
)

_CAPTION_H = 16
_CAPTION_GAP = 2
_ROW_GAP = 8
_COLUMN_GAP = 16
_STATUS_H = 20
_ANIMATION_FPS = 4

# (caption, control attribute, control height), design pixels.
_ROWS: tuple[tuple[str, str, int], ...] = (
    ("Label", "label", 22),
    ("Rich label", "rich_label", 40),
    ("Image", "image", 56),
    ("Animated image", "animated_image", 48),
    ("Progress bar", "progress_bar", 20),
    ("Indeterminate bar", "indeterminate_bar", 20),
    ("Breadcrumb", "breadcrumb", 24),
    ("Arrow box", "arrow_box", 32),
    ("Frame", "frame", 56),
)


def _sample_image(size: tuple[int, int]) -> pygame.Surface:
    """A small self-contained bitmap so the page needs no asset on disk."""
    surface = pygame.Surface(size, pygame.SRCALPHA)
    surface.fill((30, 60, 90))
    for x in range(0, size[0], 8):
        pygame.draw.line(surface, (90, 160, 200), (x, 0), (x, size[1]), 2)
    pygame.draw.rect(surface, (238, 230, 0), Rect(0, 0, size[0], size[1]), 2)
    return surface


def _sprite_atlas() -> SpriteSheet:
    """A 4-frame strip for the animated image (one tile per frame)."""
    frame_w, frame_h = 32, 32
    atlas = pygame.Surface((frame_w * 4, frame_h), pygame.SRCALPHA)
    colours = ((200, 80, 80), (80, 200, 120), (80, 120, 220), (220, 200, 80))
    for index, colour in enumerate(colours):
        atlas.fill(colour, Rect(index * frame_w, 0, frame_w, frame_h))
        pygame.draw.rect(atlas, (10, 20, 30), Rect(index * frame_w, 0, frame_w, frame_h), 2)
    return SpriteSheet(atlas, frame_w=frame_w, frame_h=frame_h)


class DisplayPage(ControlsDemoPage):
    """Display-tier controls, wired live into a status line."""

    key = "display"
    placeholder_note = None

    def __init__(self, rect: Rect, *, caption: str) -> None:
        self._slots: dict[str, tuple[LabelControl, UiNode]] = {}
        self.status = LabelControl(
            "controls_demo_display_status", Rect(0, 0, 1, 1), "Display status: –", align="left"
        )
        self._elapsed = 0.0
        super().__init__(rect, caption=caption)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _init_content(self, rect: Rect) -> None:
        self.panel.add_at(self.status, CONTROLS_DEMO_PAGE_PADDING, CONTROLS_DEMO_PAGE_PADDING)
        self._create_controls()
        self.layout(rect)

    def _create_controls(self) -> None:
        self.label = LabelControl("demo_display_label", Rect(0, 0, 1, 22), "Label text", align="left")
        self.rich_label = RichLabelControl(
            "demo_display_rich_label", Rect(0, 0, 1, 40),
            "Rich label with **emphasis** and a second line.", align="left",
        )
        self.image = ImageControl("demo_display_image", Rect(0, 0, 1, 56), _sample_image((96, 48)))
        self.animated_image = AnimatedImageControl(
            "demo_display_animated_image", Rect(0, 0, 1, 48),
            animation=FrameAnimation(_sprite_atlas(), frames=list(range(4)), fps=_ANIMATION_FPS, loop=True),
        )
        self.progress_bar = ProgressBarControl(
            "demo_display_progress_bar", Rect(0, 0, 1, 20), value=0.65
        )
        self.indeterminate_bar = ProgressBarControl(
            "demo_display_indeterminate_bar", Rect(0, 0, 1, 20), indeterminate=True
        )
        self.breadcrumb = BreadcrumbControl(
            "demo_display_breadcrumb", Rect(0, 0, 1, 24),
            items=[
                BreadcrumbItem("Home", on_click=lambda item: self._set_status(f"breadcrumb {item.label}")),
                BreadcrumbItem("Projects", on_click=lambda item: self._set_status(f"breadcrumb {item.label}")),
                BreadcrumbItem("gui_do"),
            ],
        )
        self.arrow_box = ArrowBoxControl(
            "demo_display_arrow_box", Rect(0, 0, 1, 32), 0,
            on_activate=lambda: self._set_status("arrow box activated"),
        )
        self.frame = FrameControl("demo_display_frame", Rect(0, 0, 1, 56), border_width=2)

        for caption, attr, _height in _ROWS:
            control = getattr(self, attr)
            title = LabelControl(
                f"demo_display_caption_{attr}", Rect(0, 0, 1, _CAPTION_H), caption, align="left"
            )
            self._slots[attr] = (title, control)
            self.panel.add_at(control, 0, 0)
            self.panel.add_at(title, 0, 0)

    # ------------------------------------------------------------------
    # Live wiring / per-frame work
    # ------------------------------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.text = f"Display status: {text}"

    def update(self, dt_seconds: float) -> None:
        """Advance the controls that animate (the window ticks its presenter)."""
        self._elapsed += float(dt_seconds)
        self.animated_image.animation.update(float(dt_seconds))
        self.animated_image.invalidate()
        self.indeterminate_bar.tick(float(dt_seconds))

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        page = Rect(rect)
        pad = CONTROLS_DEMO_PAGE_PADDING
        inner_w = max(1, int(page.width) - pad * 2)
        top = page.top + pad + CONTROLS_DEMO_PAGE_CAPTION_HEIGHT + CONTROLS_DEMO_PAGE_CAPTION_GAP
        self.status.set_rect(Rect(page.left + pad, top, inner_w, _STATUS_H))
        body_top = top + _STATUS_H + CONTROLS_DEMO_PAGE_CAPTION_GAP
        body_bottom = page.bottom - pad
        body_h = max(1, body_bottom - body_top)

        row_heights = [_CAPTION_H + _CAPTION_GAP + height + _ROW_GAP for _c, _a, height in _ROWS]
        total = sum(row_heights)
        columns = max(2, -(-total // body_h))
        columns = min(columns, len(_ROWS))
        col_w = max(1, (inner_w - _COLUMN_GAP * (columns - 1)) // columns)

        x = page.left + pad
        y = body_top
        column = 0
        for (_caption, attr, height), row_h in zip(_ROWS, row_heights):
            if y + row_h - _ROW_GAP > body_bottom and column + 1 < columns:
                column += 1
                x = page.left + pad + column * (col_w + _COLUMN_GAP)
                y = body_top
            title, control = self._slots[attr]
            title.set_rect(Rect(x, y, col_w, _CAPTION_H))
            control.set_rect(Rect(x, y + _CAPTION_H + _CAPTION_GAP, col_w, height))
            y += row_h

    # ------------------------------------------------------------------
    # Introspection (used by probes)
    # ------------------------------------------------------------------

    def controls(self) -> tuple[UiNode, ...]:
        """Every control the page hosts, in layout order."""
        return tuple(self._slots[attr][1] for _caption, attr, _height in _ROWS)

    def captions(self) -> tuple[LabelControl, ...]:
        return tuple(self._slots[attr][0] for _caption, attr, _height in _ROWS)

    def control_by_id(self, control_id: str):
        for control in self.controls():
            if getattr(control, "control_id", None) == control_id:
                return control
        return None


__all__ = ["DisplayPage"]
