"""NotificationPanelControl — overlay panel rendering a NotificationCenter log."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..composite.overlay_panel_control import OverlayPanelControl
from ...overlays.notification_center import NotificationCenter
from ...overlays.toast_manager import ToastSeverity
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag
from ..base._hit_space import display_scale, draw_ratio, to_drawn_space
from ...theme.design_metrics import resolve_design_size
from ..base._virtualized_scroll_list_base import hit_scroll_offset, project_scroll_offset

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme
    from ...theme.font_manager import _FontInstance


_ROW_H = 60
_PAD = 8
_SCROLLBAR_W = 10
_HEADER_H = 32

_SEVERITY_COLORS = {
    ToastSeverity.INFO: (100, 150, 255),
    ToastSeverity.SUCCESS: (80, 200, 100),
    ToastSeverity.WARNING: (230, 180, 50),
    ToastSeverity.ERROR: (220, 70, 70),
}


def _c(theme: Theme, name: str, fallback: tuple) -> tuple:
    return getattr(theme, name, fallback)


class NotificationPanelControl(OverlayPanelControl):
    """An overlay panel that renders a :class:`~gui_do.NotificationCenter` log.

    The panel lists notifications in reverse-chronological order (newest first)
    with a coloured severity stripe, title, message, and timestamp.  A "Mark
    all read" button appears in the header when there are unread items.

    Usage::

        nc = NotificationCenter(app.events, max_records=200)
        nc.subscribe("task.done", severity=ToastSeverity.SUCCESS)

        panel = NotificationPanelControl("notif_panel", rect, nc)
        app.overlay.show("notif_panel", panel, dismiss_on_outside_click=True)
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        center: NotificationCenter,
    ) -> None:
        super().__init__(control_id, rect, draw_background=True)
        self._center = center
        self._scroll_offset: int = 0
        self._hovered_row: int = -1
        self._mark_all_rect: Rect | None = None
        self._scrollbar_dragging: bool = False
        self._scrollbar_drag_anchor: int = 0
        # Thumb geometry of the last draw (canvas space) + its ratio, so a press is
        # hit-tested against what is painted rather than its design-space twin.
        self._drawn_handle: Rect | None = None
        self._drawn_sb: Rect | None = None
        self._drawn_list: Rect | None = None
        self._drawn_zoom: float = 1.0
        self._header_font_role: str = "notification_panel.header"
        self._title_font_role: str = "notification_panel.title"
        self._body_font_role: str = "notification_panel.body"
        self._ts_font_role: str = "notification_panel.timestamp"
        self._text_cache: dict[tuple[object, str, tuple[int, int, int]], pygame.Surface] = {}
        self._message_fit_cache: dict[tuple[object, str, int], str] = {}

    _HEADER_SCALE: float = 1.125    # 18/16 — slightly larger header
    _BODY_SCALE: float = 1.0        # 16/16 — body text
    _TITLE_SCALE: float = 0.8125    # 13/16 — compact title/severity label
    _TS_SCALE: float = 0.75         # 12/16 — small timestamp

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        if not self.visible:
            if self._scrollbar_dragging:
                end_thumb_drag(app, self.control_id)
            self._scrollbar_dragging = False
            return False

        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos

        if event.kind == EventType.MOUSE_MOTION and self._scrollbar_dragging:
            pointer_pos = captured_pointer_pos(app, self.control_id, "y", control=self)
            if isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
                handle_rect = self._scrollbar_handle_rect(theme)
                sb_rect = self._scrollbar_rect(theme)
                if handle_rect is not None and sb_rect is not None:
                    top = pointer_pos[1] - self._scrollbar_drag_anchor
                    top = min(max(top, sb_rect.y), sb_rect.bottom - handle_rect.height)
                    self._set_scroll_from_handle_top(top, theme)
                    self.invalidate()
                    return True

        if (
            event.kind == EventType.MOUSE_BUTTON_UP
            and event.button == 1
            and self._scrollbar_dragging
        ):
            self._scrollbar_dragging = False
            end_thumb_drag(app, self.control_id)
            return True

        if (
            event.kind == EventType.MOUSE_BUTTON_DOWN
            and event.button == 1
            and isinstance(pointer, tuple)
            and len(pointer) == 2
        ):
            handle_rect = self._scrollbar_handle_rect(theme)
            sb_rect = self._scrollbar_rect(theme)
            drawn_point = to_drawn_space(self, pointer, self._drawn_zoom)
            if drawn_point is not None and self._drawn_handle is not None:
                hit_handle = self._drawn_handle.collidepoint(drawn_point)
            else:
                hit_handle = handle_rect is not None and handle_rect.collidepoint(pointer)
            if handle_rect is not None and sb_rect is not None and hit_handle:
                self._scrollbar_dragging = True
                self._scrollbar_drag_anchor = begin_thumb_drag(
                    app,
                    self.control_id,
                    "y",
                    sb_rect,
                    (int(pointer[0]), int(pointer[1])),
                    handle_rect,
                )
                return True

        if (
            event.kind == EventType.MOUSE_WHEEL
            and isinstance(pointer, tuple)
            and self.rect.collidepoint(pointer)
        ):
            # wheel_delta is a float notch count; the offset model is integer design pixels.
            self._scroll_offset -= int(event.wheel_delta * _ROW_H)
            self._clamp_scroll(theme)
            self.invalidate()
            return True

        if event.kind == EventType.MOUSE_MOTION:
            self._hovered_row = self._row_at(pointer, theme)
            self.invalidate()
            return isinstance(pointer, tuple) and self.rect.collidepoint(pointer)

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None:
                return False
            # Mark all read button
            if self._mark_all_rect and self._mark_all_rect.collidepoint(pos):
                self._center.mark_all_read()
                self.invalidate()
                return True
            row_idx = self._row_at(pos, theme)
            if row_idx >= 0:
                records = self._center.all_records
                if 0 <= row_idx < len(records):
                    self._center.mark_read(records[row_idx])
                    self.invalidate()
                return True
            return self.rect.collidepoint(pos)

        if event.kind == EventType.KEY_DOWN and event.key == pygame.K_ESCAPE:
            app.overlay.hide(self.control_id)
            return True

        return False

    @staticmethod
    def _metrics(theme: Theme | None = None) -> tuple[int, int, int, int]:
        """(row, header, padding, scrollbar) sizes for the space at hand.

        ``theme=None`` means the control/window space events arrive in (design
        pixels); a theme resolves them for that draw, so the header, rows and the
        scrollbar shrink with the window instead of staying design-sized inside a
        canvas rect (which also made the thumb's travel end above the bar).
        """
        if theme is None:
            return _ROW_H, _HEADER_H, _PAD, _SCROLLBAR_W
        return (
            max(1, resolve_design_size(theme, _ROW_H)),
            max(1, resolve_design_size(theme, _HEADER_H)),
            max(1, resolve_design_size(theme, _PAD)),
            max(1, resolve_design_size(theme, _SCROLLBAR_W)),
        )

    def _scrollbar_rect(self, theme: Theme | None = None) -> Rect | None:
        _row_h, _header_h, _pad, sb_w = self._metrics(theme)
        lr = self._list_rect(theme)
        if self._total_height(theme) <= lr.height:
            return None
        return Rect(self.rect.right - sb_w, lr.y, sb_w, lr.height)

    def _scrollbar_handle_rect(self, theme: Theme | None = None) -> Rect | None:
        sb_rect = self._scrollbar_rect(theme)
        if sb_rect is None:
            return None
        _row_h, _header_h, _pad, sb_w = self._metrics(theme)
        lr = self._list_rect(theme)
        total_h = self._total_height(theme)
        handle_h = max(sb_w, int(lr.height * lr.height / max(1, total_h)))
        travel = max(1, lr.height - handle_h)
        # The scroll model is design pixels; project it (clamped to the drawn
        # content) into the space the bar and list are measured in, or the thumb
        # sits at the wrong ratio at scale != 1 — and never reaches the bar's end.
        ratio_draw = 1.0 if theme is None else draw_ratio(theme)
        offset_px = project_scroll_offset(self._scroll_offset, total_h, lr.height, ratio_draw)
        offset_ratio = offset_px / max(1, total_h - lr.height)
        handle_y = lr.y + int(min(max(offset_ratio, 0.0), 1.0) * travel)
        inset = max(1, sb_w // 4)
        return Rect(sb_rect.x + inset, handle_y, max(1, sb_w - inset * 2), handle_h)

    def _set_scroll_from_handle_top(self, top: int, theme: Theme | None = None) -> None:
        # The drag arrives in the control's rect space; the model's units are design
        # pixels, so the physical travel is un-projected by the draw ratio.
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        if sb_rect is None or handle_rect is None:
            return
        lr = self._list_rect(theme)
        total_h = self._total_height(theme)
        max_scroll = max(0, total_h - lr.height)
        travel = max(1, sb_rect.height - handle_rect.height)
        ratio = (int(top) - sb_rect.y) / float(travel)
        ratio = min(max(ratio, 0.0), 1.0)
        ratio_draw = 1.0 if theme is None else draw_ratio(theme)
        offset_px = ratio * max_scroll
        self._scroll_offset = round(offset_px / ratio_draw) if ratio_draw else round(offset_px)
        self._clamp_scroll(theme)

    def _row_at(self, pos: tuple, theme: Theme | None = None) -> int:
        """Return the record index at *pos* within the list area, or -1.

        The scroll offset is projected into the space the draw used (see
        ``hit_scroll_offset``), so a scrolled panel maps a physical pointer onto
        the painted row at every display scale.
        """
        row_h = self._metrics(theme)[0]
        list_rect = self._list_rect(theme)
        if not list_rect.collidepoint(pos):
            return -1
        records = self._center.all_records
        scroll = hit_scroll_offset(
            self,
            theme,
            self._scroll_offset,
            len(records),
            row_h,
            list_rect.height,
        )
        rel_y = pos[1] - list_rect.y + scroll
        idx = rel_y // max(1, row_h)
        return int(idx) if idx >= 0 else -1

    def _list_rect(self, theme: Theme | None = None) -> Rect:
        """Content area below the header, in the rect space of the caller."""
        _row_h, header_h, _pad, sb_w = self._metrics(theme)
        return Rect(
            self.rect.x,
            self.rect.y + header_h,
            max(1, self.rect.width - sb_w),
            max(1, self.rect.height - header_h),
        )

    def _total_height(self, theme: Theme | None = None) -> int:
        """Total content height for the space at hand (design by default)."""
        return len(self._center.all_records) * self._metrics(theme)[0]

    def _clamp_scroll(self, theme: Theme | None = None) -> None:
        # Design-pixel model: rows at design height minus the design viewport.
        total_design = len(self._center.all_records) * _ROW_H
        if theme is None:
            lr_h = self._list_rect().height
        else:
            ratio = draw_ratio(theme)
            lr_h = (
                max(1, round(self._list_rect(theme).height / ratio))
                if ratio
                else self._list_rect().height
            )
        max_scroll = max(0, total_design - lr_h)
        self._scroll_offset = max(0, min(self._scroll_offset, max_scroll))

    @staticmethod
    def _text_width(font: _FontInstance, text: str) -> int:
        return int(font.text_size(text)[0])

    def _render_cached_text(
        self,
        font: _FontInstance,
        text: str,
        color: tuple[int, int, int],
    ) -> pygame.Surface:
        cache_key = (font, str(text), color)
        cached = self._text_cache.get(cache_key)
        if cached is not None:
            return cached
        if len(self._text_cache) >= 512:
            self._text_cache.clear()
        rendered = font.render(str(text), True, color)
        self._text_cache[cache_key] = rendered
        return rendered

    def _fit_message(self, font: _FontInstance, message: str, max_width: int) -> str:
        if max_width <= 0:
            return ""
        cache_key = (font, str(message), int(max_width))
        cached = self._message_fit_cache.get(cache_key)
        if cached is not None:
            return cached

        fitted = str(message)
        while fitted and self._text_width(font, fitted) > max_width:
            fitted = fitted[:-1]
        if fitted != message and len(fitted) >= 3:
            fitted = fitted[:-3] + "..."
        elif fitted != message:
            fitted = "..."[: max(0, len(fitted))]

        if len(self._message_fit_cache) >= 256:
            self._message_fit_cache.clear()
        self._message_fit_cache[cache_key] = fitted
        return fitted

    # ------------------------------------------------------------------
    # Draw
    # ------------------------------------------------------------------

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return

        bg = _c(theme, "panel", (30, 30, 40))
        header_bg = _c(theme, "accent", (0, 60, 120))
        text_col = _c(theme, "text", (220, 220, 220))
        muted_col = _c(theme, "medium", (150, 150, 160))
        border_col = _c(theme, "border", (70, 70, 85))
        unread_bg = _c(theme, "surface", (40, 40, 55))
        hover_bg = _c(theme, "surface", (50, 50, 65))

        row_height, header_height, pad, _sb_w = self._metrics(theme)

        # PD-27: chrome hairlines and insets are design pixels; resolve them
        # through the draw ratio so a 4K session paints 2x weight. Identity
        # stays byte-identical (ratio 1.0).
        ratio = draw_ratio(theme)
        hairline = max(1, round(1 * ratio))
        title_gap = max(1, round(2 * ratio))
        corner = max(1, round(2 * ratio))

        pygame.draw.rect(surface, bg, self.rect)
        pygame.draw.rect(surface, border_col, self.rect, hairline)

        # Header bar
        header_rect = Rect(self.rect.x, self.rect.y, self.rect.width, header_height)
        pygame.draw.rect(surface, header_bg, header_rect)

        # ...debug code removed...

        try:
            hf = theme.fonts.font_instance(
                self._header_font_role,
                size=theme.fonts.scaled_size(self._HEADER_SCALE),
            )
            ht = self._render_cached_text(hf, "Notifications", text_col)
            surface.blit(
                ht,
                (header_rect.x + pad, header_rect.y + (header_rect.height - ht.get_height()) // 2),
            )

            # "Mark all read" button text
            if self._center.unread_count.value > 0:
                mf = theme.fonts.font_instance(
                    self._title_font_role,
                    size=theme.fonts.scaled_size(self._TITLE_SCALE),
                )
                mt = self._render_cached_text(mf, "Mark all read", (180, 210, 255))
                mx = header_rect.right - mt.get_width() - pad
                my = header_rect.y + (header_rect.height - mt.get_height()) // 2
                self._mark_all_rect = Rect(mx, my, mt.get_width(), mt.get_height())
                surface.blit(mt, (mx, my))
            else:
                self._mark_all_rect = None
        except Exception:
            pass

        # Content list — intersect with the caller's clip so this control
        # renders correctly when hosted inside a ScrollViewControl or any
        # other clipped container.
        lr = self._list_rect(theme)
        old_clip = surface.get_clip()
        effective_clip = lr.clip(old_clip) if old_clip else lr
        surface.set_clip(effective_clip)

        try:
            records = self._center.all_records
            if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
                raise RuntimeError(
                    "NotificationPanelControl requires a non-None theme with a valid 'fonts' "
                    "attribute. Ensure theme is passed everywhere this control is used."
                )
            # Font loads are all-or-nothing: a failure None-outs all three, and the
            # row draw guards its text rendering on ``body_font``.
            body_font: _FontInstance | None
            title_font: _FontInstance | None
            ts_font: _FontInstance | None
            try:
                body_font = theme.fonts.font_instance(
                    self._body_font_role,
                    size=theme.fonts.scaled_size(self._BODY_SCALE),
                )
                title_font = theme.fonts.font_instance(
                    self._title_font_role,
                    size=theme.fonts.scaled_size(self._TITLE_SCALE),
                )
                ts_font = theme.fonts.font_instance(
                    self._ts_font_role,
                    size=theme.fonts.scaled_size(self._TS_SCALE),
                )
            except Exception:
                body_font = title_font = ts_font = None

            # The offset is design pixels and the rows are drawn at the ratio: project
            # and clamp it, or at small scale the list renders past its last item.
            rows_h = len(records) * row_height
            scroll_draw = project_scroll_offset(
                self._scroll_offset, rows_h, int(lr.height), draw_ratio(theme)
            )
            for i, rec in enumerate(records):
                row_y = lr.y + i * row_height - scroll_draw
                if row_y + row_height < lr.y:
                    continue
                if row_y > lr.bottom:
                    break
                rr = Rect(lr.x, row_y, lr.width, row_height)
                # Row background
                if not rec.read:
                    pygame.draw.rect(surface, unread_bg, rr)
                elif i == self._hovered_row:
                    pygame.draw.rect(surface, hover_bg, rr)
                # Severity stripe
                stripe_col = _SEVERITY_COLORS.get(rec.severity, (100, 150, 255))
                pygame.draw.rect(surface, stripe_col, Rect(rr.x, rr.y, max(1, pad // 2), rr.height))
                # Text
                tx = rr.x + pad + max(1, pad // 2)
                # All-or-nothing font loading (see above): checking body_font
                # implies the sibling fonts exist; the explicit conjuncts let
                # the type checker narrow title_font/ts_font for the blits below.
                if body_font and title_font and ts_font:
                    if rec.title:
                        ttxt = self._render_cached_text(title_font, rec.title, text_col)
                        surface.blit(ttxt, (tx, rr.y + pad))
                        msg_y = rr.y + pad + ttxt.get_height() + title_gap
                    else:
                        msg_y = rr.y + pad
                    msg = self._fit_message(body_font, rec.message, rr.width - tx - pad * 2)
                    mtxt = self._render_cached_text(
                        body_font,
                        msg,
                        muted_col if rec.read else text_col,
                    )
                    surface.blit(mtxt, (tx, msg_y))
                    # Timestamp
                    ts_txt = self._render_cached_text(ts_font, rec.timestamp, muted_col)
                    surface.blit(ts_txt, (rr.right - ts_txt.get_width() - pad, rr.y + pad))
                # Separator
                pygame.draw.line(
                    surface, border_col,
                    (rr.x, rr.bottom - hairline), (rr.right, rr.bottom - hairline),
                    width=hairline,
                )
        finally:
            surface.set_clip(old_clip)

        # Scrollbar
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        self._drawn_handle = Rect(handle_rect) if handle_rect is not None else None
        self._drawn_list = Rect(lr)
        self._drawn_zoom = display_scale(self)
        self._drawn_sb = Rect(sb_rect) if sb_rect is not None else None
        if sb_rect is not None and handle_rect is not None:
            pygame.draw.rect(surface, theme.dark, sb_rect)
            pygame.draw.rect(surface, theme.medium, handle_rect, border_radius=corner)

        # Empty state
        if not self._center.all_records:
            try:
                bf = theme.fonts.font_instance(
                    self._body_font_role,
                    size=theme.fonts.scaled_size(self._BODY_SCALE),
                )
                et = self._render_cached_text(bf, "No notifications", muted_col)
                surface.blit(et, (
                    lr.x + (lr.width - et.get_width()) // 2,
                    lr.y + (lr.height - et.get_height()) // 2,
                ))
            except Exception:
                pass
