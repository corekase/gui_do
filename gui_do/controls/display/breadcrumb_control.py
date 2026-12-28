"""BreadcrumbControl — clickable path navigation trail."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..base.ui_node import UiNode
from ...events.gui_event import GuiEvent
from ...theme.design_metrics import measure_text_width
from ..base._hit_space import draw_ratio, to_drawn_space

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme

# Ratios relative to the default font size.
_FONT_SCALE: float = 1.0           # breadcrumb label text size ratio
_PAD_X_RATIO: float = 0.375       # horizontal padding before first item
_FALLBACK_FONT_SIZE: int = 16      # design default used when no theme is supplied
_SEP_TEXT: str = " › "


@dataclass
class BreadcrumbItem:
    """A single segment in a :class:`BreadcrumbControl`."""
    label: str
    value: object = None
    on_click: Callable[[BreadcrumbItem], None] | None = None


@dataclass(frozen=True)
class _BreadcrumbSegmentLayout:
    """Geometry of one segment, in the rect space it was laid out for."""

    label_rect: Rect
    sep_x: int | None   # separator glyph x; ``None`` for the last segment
    clickable: bool


class BreadcrumbControl(UiNode):
    """Horizontal breadcrumb path control.

    Each segment is a clickable label separated by ``>`` arrows.
    The last item is rendered without a click affordance (current location).

    Usage::

        crumb = BreadcrumbControl(
            "breadcrumb", Rect(0, 0, 400, 24),
            items=[
                BreadcrumbItem("Home", on_click=go_home),
                BreadcrumbItem("Projects", on_click=go_projects),
                BreadcrumbItem("gui_do"),   # current — not clickable
            ],
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[BreadcrumbItem] | None = None,
        font_role: str = "body",
        on_navigate: Callable[[BreadcrumbItem, int], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._items: list[BreadcrumbItem] = list(items or [])
        self._font_role = font_role
        self._on_navigate = on_navigate
        self._hit_rects: list[Rect | None] = []
        self._hovered_index: int = -1
        # Space the last draw laid these rects out in (see _index_at).
        self._drawn_zoom: float = 1.0
        self._drawn_rect: Rect | None = None
        self.tab_index = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def items(self) -> list[BreadcrumbItem]:
        return self._items

    def set_items(self, items: list[BreadcrumbItem]) -> None:
        self._items = list(items)
        self._hit_rects = []
        self._hovered_index = -1
        self.invalidate()

    def push(self, item: BreadcrumbItem) -> None:
        self._items.append(item)
        self._hit_rects = []
        self.invalidate()

    def pop(self) -> BreadcrumbItem | None:
        if not self._items:
            return None
        item = self._items.pop()
        self._hit_rects = []
        self._hovered_index = -1
        self.invalidate()
        return item

    def navigate_to(self, index: int) -> None:
        """Trim path to ``index`` (inclusive) and fire navigate callback."""
        if 0 <= index < len(self._items):
            item = self._items[index]
            self._items = self._items[: index + 1]
            self._hit_rects = []
            self._hovered_index = -1
            self.invalidate()
            if item.on_click:
                item.on_click(item)
            if self._on_navigate:
                self._on_navigate(item, index)

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled and len(self._items) > 1

    def accepts_mouse_focus(self) -> bool:
        return False

    def reconcile_hover(self, wants_hover: bool) -> None:
        if not wants_hover and self._hovered_index != -1:
            self._hovered_index = -1
            self.invalidate()

    def _on_enabled_changed(self, old_enabled: bool, new_enabled: bool) -> None:
        self._hovered_index = -1
        super()._on_enabled_changed(old_enabled, new_enabled)

    def _on_visibility_changed(self, old_visible: bool, new_visible: bool) -> None:
        self._hovered_index = -1
        super()._on_visibility_changed(old_visible, new_visible)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            self._hovered_index = -1
            return False

        pos = event.pos
        if pos is None:
            return False

        if event.is_mouse_motion():
            prev = self._hovered_index
            self._hovered_index = self._index_at(pos, theme)
            if prev != self._hovered_index:
                self.invalidate()
            return False

        if event.is_mouse_down(1):
            idx = self._index_at(pos, theme)
            if idx >= 0:
                self.navigate_to(idx)
                return True

        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        r = self.rect
        font_size, _pad_x = self._segment_metrics(theme)
        segments = self._segment_layout(theme)
        # Draw-space copy for diagnostics only: hit-testing re-derives the layout
        # in the space the event arrives in (see _segment_layout); the theme-aware
        # fallback is what a scene-level display scale relies on.
        self._hit_rects = [seg.label_rect if seg.clickable else None for seg in segments]
        self._drawn_zoom = draw_ratio(theme)
        self._drawn_rect = Rect(r)
        last_idx = len(self._items) - 1

        for idx, (item, seg) in enumerate(zip(self._items, segments)):
            is_last = idx == last_idx
            is_hovered = idx == self._hovered_index and not is_last

            if not self.enabled:
                color = theme.dark
            elif is_last:
                color = theme.medium
            elif is_hovered:
                color = theme.highlight
            else:
                color = theme.text

            label_surf = theme.render_text(
                item.label, role=self._font_role,
                size=font_size, color=color,
            )
            ty = r.top + (r.height - label_surf.get_height()) // 2
            surface.blit(label_surf, (seg.label_rect.left, ty))

            if seg.sep_x is not None:
                sep_color = theme.dark if not self.enabled else theme.medium
                sep_surf = theme.render_text(
                    _SEP_TEXT, role=self._font_role,
                    size=font_size, color=sep_color,
                )
                surface.blit(sep_surf, (seg.sep_x, ty))

        # Focus ring
        if self._focused:
            pygame.draw.rect(surface, theme.highlight, r, 2)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _segment_metrics(self, theme: ColorTheme | None = None) -> tuple[int, int]:
        """(font size, leading padding) for the space ``self.rect`` is currently in.

        ``theme=None`` means window (design) space: event dispatch maps the pointer
        into window space, so no draw ratio may be applied.
        """
        if theme is None:
            return (
                max(8, round(_FALLBACK_FONT_SIZE * _FONT_SCALE)),
                max(3, round(_FALLBACK_FONT_SIZE * _PAD_X_RATIO)),
            )
        fonts = theme.fonts
        return fonts.scaled_size(_FONT_SCALE), max(3, fonts.scaled_size(_PAD_X_RATIO))

    def _segment_layout(self, theme: ColorTheme | None = None) -> list[_BreadcrumbSegmentLayout]:
        """Per-segment geometry, laid out in the rect space of ``self.rect``.

        Derived on demand rather than cached across draws: a render-zoomed window
        re-places this control's rect for the duration of a draw, so rects built
        during that draw describe canvas space and must never be compared with an
        event point, which the window maps into window space.
        """
        font_size, pad_x = self._segment_metrics(theme)
        font = theme.fonts.font_instance(self._font_role, size=font_size) if theme is not None else None

        def _width(text: str) -> int:
            return measure_text_width(font, text, font_size)

        segments: list[_BreadcrumbSegmentLayout] = []
        x = self.rect.left + pad_x
        last_idx = len(self._items) - 1
        for idx, item in enumerate(self._items):
            label_w = _width(item.label)
            label_rect = Rect(x, self.rect.top, label_w, self.rect.height)
            if idx == last_idx:
                segments.append(_BreadcrumbSegmentLayout(label_rect, None, False))
                x += label_w
            else:
                segments.append(_BreadcrumbSegmentLayout(label_rect, x + label_w, True))
                x += label_w + _width(_SEP_TEXT)
        return segments

    def _index_at(self, pos: tuple, theme: ColorTheme | None = None) -> int:
        """Index of the crumb under *pos*, hit-testing the geometry that was drawn."""
        point = to_drawn_space(self, pos, self._drawn_zoom)
        if point is not None and self._hit_rects:
            bounds = self._drawn_rect
            hits = self._hit_rects
        else:
            point = (int(pos[0]), int(pos[1]))
            bounds = self.rect
            hits = [seg.label_rect if seg.clickable else None for seg in self._segment_layout(theme)]
        if bounds is None or not bounds.collidepoint(point):
            return -1
        for idx, hit in enumerate(hits):
            if hit is not None and hit.collidepoint(point):
                return idx
        return -1
