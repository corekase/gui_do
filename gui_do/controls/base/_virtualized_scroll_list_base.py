from __future__ import annotations


from .ui_node import UiNode
from ._hit_space import display_scale, draw_ratio, hit_painted_rect
from ...theme.design_metrics import resolve_design_size

from pygame import Rect

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pygame
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance



def project_scroll_offset(
    design_offset: int, content_height: int, viewport_height: int, ratio: float
) -> int:
    """Design scroll offset projected into a draw's space, clamped to its content.

    The model is design pixels; the draw rounds row heights, so the drawn content can
    be taller than the projected offset can reveal. Clamping here is what keeps the
    last row inside the viewport (and keeps the offset from running past the end).
    """
    projected = round(int(design_offset) * float(ratio))
    limit = max(0, int(content_height) - int(viewport_height))
    return max(0, min(projected, limit))


def visible_row_range(
    scroll_draw: int, row_height: int, viewport_height: int, row_count: int
) -> tuple[int, int]:
    """Half-open range of rows that intersect the viewport — no extra rows beyond it."""
    row_height = max(1, int(row_height))
    first = max(0, int(scroll_draw) // row_height)
    last = min(int(row_count), (int(scroll_draw) + int(viewport_height)) // row_height + 1)
    return first, max(first, last)


def hit_scroll_offset(
    control: object,
    theme: object,
    scroll_offset: int,
    row_count: int,
    row_height: int,
    viewport_height: int,
) -> int:
    """Scroll offset in the space the hit path sees — the draw projection mirrored.

    The draw projects the design offset into its own space (``project_scroll_offset``
    with the theme's draw ratio); a hit path that adds the raw design offset maps a
    physical pointer onto the wrong row once the display scale departs from 1.0.

    Inside a render-zoomed window events arrive in natural (window) space, where the
    canvas projection cancels against the window transform and the raw design offset
    is already the hit-space value — so the projection applies only at scene level
    (window zoom 1.0). A missing theme means design space throughout.
    """
    if theme is None:
        return int(scroll_offset)
    if abs(display_scale(control) - 1.0) < 1e-6:
        return project_scroll_offset(
            scroll_offset,
            int(row_count) * int(row_height),
            int(viewport_height),
            draw_ratio(theme),
        )
    return int(scroll_offset)


class _VirtualizedScrollListBase(UiNode):
    """Shared scroll state and geometry helpers for virtualized list-like controls."""

    #: Design-pixel row height. Every concrete virtualized list subclass sets
    #: this in its ``__init__``; ``_draw_row_height`` reads it here.
    _row_height: int

    def __init__(self, control_id: str, rect: Rect) -> None:
        super().__init__(control_id, rect)
        self._scroll_offset: int = 0
        self._scrollbar_dragging: bool = False
        self._scrollbar_drag_anchor: int = 0
        # Thumb geometry of the last draw (canvas space) + that draw's ratio. A
        # press must be hit-tested against what is painted; initialised here so a
        # press that arrives before the first draw cannot raise.
        self._drawn_handle: Rect | None = None
        self._drawn_zoom: float = 1.0

    # ------------------------------------------------------------------
    # Abstract helpers (override in subclasses)
    # ------------------------------------------------------------------

    # Design-pixel scrollbar metrics shared by every virtualized list.
    _SCROLLBAR_WIDTH: int = 12
    _MIN_HANDLE: int = 16

    def _content_height(self) -> int:
        """Total scrollable content height in pixels."""
        return 0

    def _scroll_draw_offset(self, theme: ColorTheme | None, row_count: int, row_height: int, viewport_height: int) -> int:
        """Design scroll offset projected into a draw's space, clamped to its content.

        The model is design pixels; the draw rounds row heights, so the drawn content can
        be taller than the projected offset can reveal. Clamping here is what keeps the
        last row inside the viewport (and keeps the offset from running past the end).
        """
        ratio = draw_ratio(theme)
        limit = max(0, int(row_count) * int(row_height) - int(viewport_height))
        # The model's end, expressed against the viewport this draw actually has: inside a
        # draw ``self.rect`` is the canvas rect, so ``_max_scroll()`` would subtract a
        # canvas viewport from a design content height and never report "at the end".
        design_viewport = max(1, round(int(viewport_height) / ratio)) if ratio else 1
        model_max = max(0, self._scroll_content_height() - design_viewport)
        if self._scroll_offset >= model_max - 1:
            # At the end of the model's travel the drawn view must show the end of the
            # content. Rounding the row height up (20 rows of 24 at 0.36 -> 9) makes the
            # drawn content taller than the projected offset can reveal, which clipped
            # the last row even though the scrollbar was at its end.
            return limit
        return max(0, min(round(self._scroll_offset * ratio), limit))

    def _hit_scroll_offset(self, theme: ColorTheme | None, row_count: int, row_height: int, viewport_height: int) -> int:
        """Scroll offset in the space the hit path sees (mirrors the draw projection).

        Hit paths add this instead of the raw design offset so a painted row and the
        row a click lands on agree at every display scale (see ``hit_scroll_offset``).
        """
        return hit_scroll_offset(self, theme, self._scroll_offset, row_count, row_height, viewport_height)

    def _row_area_top(self, theme: ColorTheme | None = None) -> int:
        """Y offset (from ``rect.top``) where rows start, in the caller's space."""
        return 0

    def _scroll_content_height(self) -> int:
        """Content height used by the scrollbar, in design pixels."""
        return self._content_height()

    def _scrollbar_width_for(self, theme: ColorTheme | None = None) -> int:
        if theme is None:
            return self._SCROLLBAR_WIDTH
        return max(1, resolve_design_size(theme, self._SCROLLBAR_WIDTH))

    def _viewport_height(self, theme: ColorTheme | None = None) -> int:
        """Viewport height for the scrollbar maths, in design pixels.

        During a scaled draw ``rect`` is the canvas rect; the caller's visible band is
        converted back so thumb length and travel are design values projected once.
        """
        available = max(1, self.rect.height - self._row_area_top(theme))
        if theme is None:
            return available
        ratio = draw_ratio(theme)
        return available if abs(ratio - 1.0) < 1e-6 else max(1, round(available / ratio))

    def _visible_rows(self, theme: ColorTheme | None, row_count: int, row_height: int, viewport_height: int) -> tuple[int, int]:
        """Rows that intersect the viewport for a draw, using the shared projection."""
        scroll_draw = self._scroll_draw_offset(theme, row_count, row_height, viewport_height)
        return visible_row_range(scroll_draw, row_height, viewport_height, row_count)

    def _row_draw_width(self, theme: ColorTheme | None = None) -> int:
        """Width a row may paint: the caller's rect minus the bar **as drawn**.

        Rows and their highlights must reach the bar exactly; subtracting the design
        constant from a canvas width leaves a gap at small scale.
        """
        bar_w = self._scrollbar_width_for(theme) if self._scrollbar_track_rect(theme) is not None else 0
        return max(1, int(self.rect.width) - bar_w)

    def _scrollbar_track_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        """Track rect in the caller's space, or None when the bar is not shown."""
        if not getattr(self, "_show_scrollbar", True):
            return None
        # Compare design content against the design viewport: during a scaled draw
        # ``rect`` is the canvas rect, so the theme-aware variant must be used.
        if self._scroll_content_height() <= self._viewport_height(theme):
            return None
        top = self._row_area_top(theme)
        bar_w = self._scrollbar_width_for(theme)
        return Rect(
            self.rect.right - bar_w,
            self.rect.y + top,
            bar_w,
            max(1, self.rect.height - top),
        )

    def _row_height_for(self, theme: ColorTheme | None = None) -> int:
        """Row height in the caller's space: design with no theme, drawn with one."""
        return self._draw_row_height(theme)

    def _draw_row_height(self, theme: ColorTheme | None = None) -> int:
        """Row height for the space at hand: design when no theme, resolved otherwise.

        Rows drawn from the design constant inside a scaled rect left the text
        shrinking while its row kept design height, so glyphs read as a different
        size relative to their row at every zoom.
        """
        if theme is None:
            return max(1, int(self._row_height))
        return max(1, resolve_design_size(theme, self._row_height))

    # ------------------------------------------------------------------
    # Text cache (shared by every virtualized list)
    # ------------------------------------------------------------------

    def _cached_text(self, font: _FontInstance, text: str, color: tuple[int, int, int]) -> pygame.Surface:
        """Rendered label, cached per drawn size.

        The point size belongs in the key: with a key of ``(text, colour)`` the first
        (design-size) surface was reused at every zoom, so a list's text never shrank
        with the window.
        """
        cache = getattr(self, "_text_surface_cache", None)
        if cache is None:
            cache = {}
            self._text_surface_cache = cache
        key = (getattr(font, "point_size", None), str(text), tuple(color))
        surface = cache.get(key)
        if surface is not None:
            return surface
        if len(cache) >= 512:
            cache.clear()
        surface = font.render(str(text), True, color)
        cache[key] = surface
        return surface

    # ------------------------------------------------------------------
    # Painted-thumb hit-testing (shared by every virtualized list)
    # ------------------------------------------------------------------

    def _record_drawn_handle(self, handle_rect: Rect | None, theme: ColorTheme | None) -> None:
        """Remember the thumb as painted, and the window zoom it was painted at.

        ``to_drawn_space`` compares the recorded zoom against the *window* render
        zoom (``transform_for``); recording the theme's draw ratio instead made
        scene-level controls at display scale != 1 mismatch every press, so the
        hit fell back to design-space geometry and missed the painted thumb.
        """
        self._drawn_handle = Rect(handle_rect) if handle_rect is not None else None
        self._drawn_zoom = display_scale(self)

    def _thumb_pressed(self, pointer: tuple[int, int], handle_rect: Rect | None) -> bool:
        """True when *pointer* lands on the thumb as painted (design as fallback)."""
        return hit_painted_rect(
            self, pointer, self._drawn_handle, self._drawn_zoom, handle_rect
        )

    # ------------------------------------------------------------------
    # Shared scroll geometry
    # ------------------------------------------------------------------

    def _max_scroll(self, theme: ColorTheme | None = None) -> int:
        """Scroll travel in design pixels.

        The scroll model is design pixels; with a theme the viewport converts from
        the caller's rect space, so the max is design at every display scale. The
        themeless form keeps the design-rect contract (rect *is* design) used by
        tests and themeless callers.
        """
        return max(0, self._content_height() - self._viewport_height(theme))

    def _clamp_scroll(self, theme: ColorTheme | None = None) -> None:
        self._scroll_offset = max(0, min(self._scroll_offset, self._max_scroll(theme)))

    def _set_scroll_from_handle_top(self, top: int, theme: ColorTheme | None = None) -> None:
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        if sb_rect is None or handle_rect is None:
            return
        travel = max(1, sb_rect.height - handle_rect.height)
        offset = int(top) - int(sb_rect.y)
        # Snap within a hair of either end: a scaled drag rounds the pointer through
        # the capture, so the thumb could otherwise stop 1/zoom px short of its end,
        # leaving the last row's text clipped.
        if offset <= 2:
            ratio = 0.0
        elif offset >= travel - 2:
            ratio = 1.0
        else:
            ratio = min(max(offset / float(travel), 0.0), 1.0)
        self._scroll_offset = round(ratio * self._max_scroll(theme))
        self._clamp_scroll(theme)
        self.invalidate()

    def _scrollbar_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        """Return scrollbar track rect, or None if scrollbar is not shown."""
        return self._scrollbar_track_rect(theme)

    def _scrollbar_handle_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        """Thumb rect: length/travel in design units, projected once for a draw."""
        track = self._scrollbar_track_rect(theme)
        if track is None:
            return None
        ratio = 1.0 if theme is None else draw_ratio(theme)
        viewport = max(1, self._viewport_height(theme))
        content = max(1, self._scroll_content_height())
        thumb = min(max(self._MIN_HANDLE, int(viewport * viewport / content)), viewport)
        travel = max(1, viewport - thumb)
        offset_ratio = min(max(self._scroll_offset / max(1, content - viewport), 0.0), 1.0)
        bar_w = self._scrollbar_width_for(theme)
        inset = max(1, round(2 * ratio))
        height = max(1, round(thumb * ratio))
        # At either end the thumb is flush with the track: projecting travel and
        # length with two independent roundings can otherwise leave a pixel gap at
        # the bottom when the window is scaled.
        if offset_ratio >= 1.0 - 1e-9:
            top = track.bottom - height
        elif offset_ratio <= 1e-9:
            top = track.y
        else:
            top = track.y + round(travel * offset_ratio * ratio)
        return Rect(track.x + inset, top, max(1, bar_w - inset * 2), height)
