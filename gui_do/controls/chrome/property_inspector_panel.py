"""PropertyInspectorPanel — scrollable UI control that renders a PropertyInspectorModel."""
from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode
from ...introspection.property_inspector import InspectedProperty, PropertyInspectorModel
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag
from ..base._hit_space import display_scale, draw_ratio, to_drawn_space
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme
    from ...theme.font_manager import _FontInstance


_HEADER_HEIGHT = 22
_ROW_HEIGHT = 24
_SCROLLBAR_WIDTH = 12
_LABEL_FRACTION = 0.45  # portion of content width reserved for property label
_TEXT_CACHE_LIMIT = 256


class _InspectorRow:
    """Flattened render unit: either a group header or a property row."""

    __slots__ = ("group_name", "is_header", "prop")

    def __init__(
        self,
        *,
        is_header: bool,
        group_name: str = "",
        prop: InspectedProperty | None = None,
    ) -> None:
        self.is_header = is_header
        self.group_name = group_name
        self.prop = prop


class PropertyInspectorPanel(UiNode):
    """Scrollable panel that renders the groups and properties of a
    :class:`~gui_do.core.property_inspector.PropertyInspectorModel`.

    Each group is shown as a coloured section header row followed by one row
    per property (label on the left, current value string on the right).
    The panel is read-only by default; call :meth:`set_editable` to allow the
    user to click a value row and edit it (requires the application's overlay
    for a text-input popup — not yet wired; reserved for a future pass).

    Usage::

        from gui_do import PropertyInspectorPanel, PropertyInspectorModel

        model = PropertyInspectorModel(my_control)
        panel = PropertyInspectorPanel("props", Rect(0, 0, 300, 400), model)
        app.add(panel)

    Refresh the display after changing target properties with::

        panel.refresh()
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        model: PropertyInspectorModel | None = None,
        *,
        header_height: int = _HEADER_HEIGHT,
        row_height: int = _ROW_HEIGHT,
        show_scrollbar: bool = True,
        font_role: str = "body",
        on_select: Callable[[InspectedProperty], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._model: PropertyInspectorModel | None = model
        self._header_height: int = max(8, int(header_height))
        self._row_height: int = max(8, int(row_height))
        self._show_scrollbar: bool = bool(show_scrollbar)
        self._font_role: str = font_role
        self._on_select: Callable[[InspectedProperty], None] | None = on_select

        self._rows: list[_InspectorRow] = []
        self._scroll_offset: int = 0
        # Thumb geometry of the last draw (canvas space) + its ratio: a press has
        # to be hit-tested against the painted thumb, not its design twin.
        self._drawn_handle: Rect | None = None
        self._drawn_zoom: float = 1.0
        self._selected_prop: InspectedProperty | None = None
        self._scrollbar_dragging: bool = False
        self._scrollbar_drag_anchor: int = 0
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()

        self._rebuild()
        self.tab_index = 0
        self._draw_font_role: str = "property_inspector.row"

    _FONT_SCALE: float = 1.0   # 16/16 — body-size property labels

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def model(self) -> PropertyInspectorModel | None:
        return self._model

    @property
    def scroll_offset(self) -> int:
        return self._scroll_offset

    @property
    def selected_property(self) -> InspectedProperty | None:
        return self._selected_prop

    def set_model(self, model: PropertyInspectorModel | None) -> None:
        """Replace the inspected model and refresh the display."""
        self._model = model
        self._selected_prop = None
        self._scroll_offset = 0
        self._rebuild()
        self.invalidate()

    def refresh(self) -> None:
        """Re-read property values from the target and redraw."""
        self._rebuild()
        self.invalidate()

    # ------------------------------------------------------------------
    # Internal layout
    # ------------------------------------------------------------------

    def _rebuild(self) -> None:
        self._rows = []
        if self._model is None:
            return
        grouped: dict[str, list[InspectedProperty]] = self._model.grouped()
        for group_name, props in grouped.items():
            self._rows.append(_InspectorRow(is_header=True, group_name=group_name))
            for prop in props:
                self._rows.append(_InspectorRow(is_header=False, prop=prop))

    def _total_height(self, theme: Theme | None = None) -> int:
        """Content total in the space ``theme`` resolves to (design by default)."""
        if theme is None:
            return sum(
                self._header_height if row.is_header else self._row_height
                for row in self._rows
            )
        header_h = resolve_design_size(theme, self._header_height)
        row_h = resolve_design_size(theme, self._row_height)
        return sum(header_h if row.is_header else row_h for row in self._rows)

    def _viewport_height(self, theme: Theme | None = None) -> int:
        """Viewport in the same space as :meth:`_total_height`.

        The scroll model is design pixels; at scene level ``self.rect`` is
        physical, so the design viewport is derived back from the ratio (mirrors
        the draw). Comparing a design total against a physical viewport hid the
        bar and clamped the wheel to zero at display scale != 1.
        """
        if theme is None:
            return max(1, self.rect.height)
        ratio = draw_ratio(theme)
        return (
            max(1, round(self.rect.height / ratio))
            if ratio > 0
            else max(1, int(self.rect.height))
        )

    def _scrollbar_rect(self, theme: Theme | None = None) -> Rect | None:
        if not self._show_scrollbar or self._total_height(theme) <= self._viewport_height(theme):
            return None
        sb_w = _SCROLLBAR_WIDTH if theme is None else resolve_design_size(theme, _SCROLLBAR_WIDTH)
        return Rect(
            self.rect.right - sb_w,
            self.rect.y,
            sb_w,
            self.rect.height,
        )

    def _scrollbar_handle_rect(self, theme: Theme | None = None) -> Rect | None:
        sb = self._scrollbar_rect(theme)
        if sb is None:
            return None
        total = max(1, self._total_height(theme))
        vh = self._viewport_height(theme)
        ratio = min(1.0, vh / total)
        min_handle = 16 if theme is None else resolve_design_size(theme, 16)
        handle_h = max(min_handle, int(sb.height * ratio))
        handle_h = min(handle_h, sb.height)
        scroll_range = sb.height - handle_h
        offset_ratio = self._scroll_offset / max(1, total - vh)
        handle_y = sb.y + int(scroll_range * min(1.0, offset_ratio))
        if theme is None:
            return Rect(sb.x, handle_y, sb.width, handle_h)
        # Mirror the draw's inset handle (pad // 2 inset, width minus pad).
        pad = max(1, resolve_design_size(theme, 4))
        return Rect(sb.x + max(1, pad // 2), handle_y, max(1, sb.width - pad), handle_h)

    def _clamp_scroll(self, theme: Theme | None = None) -> None:
        total = self._total_height(theme)
        vh = self._viewport_height(theme)
        max_scroll = max(0, total - vh)
        self._scroll_offset = max(0, min(self._scroll_offset, max_scroll))

    def _prop_at_y(self, pixel_y: int, theme: Theme | None = None) -> InspectedProperty | None:
        if theme is None:
            row_h = self._row_height
            header_h = self._header_height
            offset = self._scroll_offset
        else:
            row_h = resolve_design_size(theme, self._row_height)
            header_h = resolve_design_size(theme, self._header_height)
            ratio = draw_ratio(theme)
            offset = round(self._scroll_offset * ratio) if ratio > 0 else self._scroll_offset
        y = self.rect.y - offset
        for row in self._rows:
            h = header_h if row.is_header else row_h
            if y <= pixel_y < y + h:
                if not row.is_header and row.prop is not None:
                    return row.prop
                return None
            y += h
        return None

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        if not self.visible or not self.enabled:
            return False

        if (
            self._scrollbar_dragging
            and event.kind == EventType.MOUSE_BUTTON_UP
            and event.button == 1
        ):
            self._scrollbar_dragging = False
            end_thumb_drag(app, self.control_id)
            return True

        if self._scrollbar_dragging and event.kind == EventType.MOUSE_MOTION:
            pointer_pos = captured_pointer_pos(app, self.control_id, "y", control=self)
            if isinstance(pointer_pos, tuple):
                sb = self._scrollbar_rect(theme)
                handle = self._scrollbar_handle_rect(theme)
                if sb is not None and handle is not None:
                    top = pointer_pos[1] - self._scrollbar_drag_anchor
                    top = max(sb.y, min(top, sb.bottom - handle.height))
                    total = max(1, self._total_height(theme))
                    vh = self._viewport_height(theme)
                    ratio = (top - sb.y) / max(1, sb.height - handle.height)
                    self._scroll_offset = int(ratio * max(0, total - vh))
                    self._clamp_scroll(theme)
                    self.invalidate()
            return True

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            sb = self._scrollbar_rect(theme)
            handle = self._scrollbar_handle_rect(theme)
            pos = event.pos
            if pos is None:
                return False
            drawn_point = to_drawn_space(self, pos, self._drawn_zoom)
            if drawn_point is not None and self._drawn_handle is not None:
                hit_handle = self._drawn_handle.collidepoint(drawn_point)
            else:
                hit_handle = handle is not None and handle.collidepoint(pos)
            if handle is not None and sb is not None and hit_handle:
                self._scrollbar_dragging = True
                self._scrollbar_drag_anchor = begin_thumb_drag(
                    app, self.control_id, "y", sb, (int(pos[0]), int(pos[1])), handle
                )
                return True
            if self.rect.collidepoint(pos):
                prop = self._prop_at_y(pos[1], theme)
                self._selected_prop = prop
                if prop is not None and self._on_select is not None:
                    try:
                        self._on_select(prop)
                    except Exception:
                        pass
                self.invalidate()
                return True

        if (
            event.kind == EventType.MOUSE_WHEEL
            and event.pos is not None
            and self.rect.collidepoint(event.pos)
        ):
            # wheel_delta is a float notch count; the offset model is integer design pixels.
            self._scroll_offset -= int(event.wheel_delta * self._row_height)
            self._clamp_scroll(theme)
            self.invalidate()
            return True

        return False

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return

        r = self.rect

        # Background
        bg = getattr(theme, "background", (28, 28, 30))
        pygame.draw.rect(surface, bg, r)

        if not self._rows:
            return

        font = theme.fonts.font_instance(
            self._draw_font_role,
            size=theme.fonts.scaled_size(self._FONT_SCALE),
        )

        # Resolve colors
        text_color = theme.text
        header_bg = getattr(theme, "panel", (50, 52, 60))
        header_text = getattr(theme, "accent", (160, 200, 255))
        row_alt = getattr(theme, "row_alt", (35, 35, 38))
        sel_color = theme.highlight
        val_color = getattr(theme, "text_secondary", (160, 165, 175))

        ratio = draw_ratio(theme)
        row_height = resolve_design_size(theme, self._row_height)
        header_height = resolve_design_size(theme, self._header_height)
        pad = max(1, resolve_design_size(theme, 4))
        sb_width = resolve_design_size(theme, _SCROLLBAR_WIDTH)

        # The scroll model is design-space: during a scaled draw ``self.rect`` is the
        # canvas rect, so the design viewport is derived back from the ratio.
        # Comparing a design total against a canvas height showed a bar at one zoom
        # and hid it at another.
        design_viewport = max(1, round(r.height / ratio)) if ratio > 0 else max(1, int(r.height))
        sb_shown = bool(self._show_scrollbar and self._total_height() > design_viewport)
        content_w = r.width - (sb_width if sb_shown else 0)
        content_rect = Rect(r.x, r.y, max(1, content_w), r.height)

        clip = surface.get_clip()
        surface.set_clip(content_rect.clip(clip) if clip else content_rect)

        # Offsets stay in design pixels (that is the model's unit); the draw maps
        # them through the ratio so rows and text scale together.
        y = r.y - round(self._scroll_offset * ratio)
        alt = False
        label_w = int(content_w * _LABEL_FRACTION)
        val_x = r.x + label_w

        for row in self._rows:
            h = header_height if row.is_header else row_height
            row_rect = Rect(r.x, y, content_w, h)

            if y + h >= r.y and y <= r.bottom:
                if row.is_header:
                    pygame.draw.rect(surface, header_bg, row_rect)
                    surf = self._get_cached_text_surface(font, row.group_name, header_text)
                    surface.blit(
                        surf,
                        (row_rect.x + pad, row_rect.y + (h - surf.get_height()) // 2),
                    )
                else:
                    if row.prop is not None:
                        is_selected = (
                            self._selected_prop is not None
                            and row.prop is self._selected_prop
                        )
                        row_bg = sel_color if is_selected else (row_alt if alt else bg)
                        pygame.draw.rect(surface, row_bg, row_rect)
                        # Label (left side)
                        lbl = row.prop.descriptor.label or row.prop.descriptor.name
                        lbl_surf = self._get_cached_text_surface(font, lbl, text_color)
                        surface.blit(
                            lbl_surf,
                            (row_rect.x + pad, row_rect.y + (h - lbl_surf.get_height()) // 2),
                        )
                        # Value (right side)
                        try:
                            val_str = str(row.prop.value)
                        except Exception:
                            val_str = "—"
                        vc = text_color if is_selected else val_color
                        val_surf = self._get_cached_text_surface(font, val_str, vc)
                        surface.blit(
                            val_surf,
                            (val_x + pad, row_rect.y + (h - val_surf.get_height()) // 2),
                        )
                        alt = not alt

            y += h

        surface.set_clip(clip)

        # Scrollbar, drawn at this ratio (a design-space bar inside a canvas rect is
        # in the wrong place once the window is zoomed) and remembered for presses.
        self._drawn_handle = None
        # Window render zoom — the authority ``to_drawn_space`` compares against.
        self._drawn_zoom = display_scale(self)
        if sb_shown:
            sb_canvas = Rect(r.right - sb_width, r.y, sb_width, r.height)
            pygame.draw.rect(surface, theme.dark, sb_canvas)
            total = max(1, self._total_height())
            viewport = design_viewport
            handle_h = max(
                resolve_design_size(theme, 16),
                round(sb_canvas.height * viewport / total),
            )
            handle_h = min(handle_h, sb_canvas.height)
            travel = max(1, sb_canvas.height - handle_h)
            offset_ratio = self._scroll_offset / max(1, total - viewport)
            handle_canvas = Rect(
                sb_canvas.x + max(1, pad // 2),
                r.y + round(min(1.0, offset_ratio) * travel),
                max(1, sb_width - pad),
                handle_h,
            )
            pygame.draw.rect(surface, theme.medium, handle_canvas, border_radius=max(1, pad // 2))
            self._drawn_handle = Rect(handle_canvas)

    def _get_cached_text_surface(
        self,
        font: _FontInstance,
        text: str,
        color: tuple[int, ...],
    ) -> pygame.Surface:
        # The size belongs in the key: without it the first (design-size) surface was
        # reused at every zoom, so the inspector's text never shrank with the window.
        cache_key = (self._draw_font_role, getattr(font, "point_size", None), text, color)
        cached = self._text_cache.get(cache_key)
        if cached is not None:
            self._text_cache.move_to_end(cache_key)
            return cached
        rendered = font.render(text, True, color)
        self._text_cache[cache_key] = rendered
        if len(self._text_cache) > _TEXT_CACHE_LIMIT:
            self._text_cache.popitem(last=False)
        return rendered
