"""ScrollViewControl — clipped viewport with scrollable child content."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import ControlContainer, UiNode
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag
from ..base._hit_space import display_scale, draw_ratio, to_drawn_space
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme


class ScrollViewControl(UiNode, ControlContainer):
    """Clipped scrollable container for child controls.

    Children are positioned in **content-local coordinates** where ``(0, 0)`` is
    the top-left of the scrollable content area.  The visible window (viewport)
    is defined by the control's :attr:`rect`.

    Horizontal and/or vertical scrolling are each enabled independently.
    Thin scrollbar tracks are drawn inside the viewport whenever the content
    overflows in the corresponding axis.

    Usage::

        scroll = ScrollViewControl("sv", Rect(10, 10, 400, 300), scroll_y=True)
        scroll.add(LabelControl("lbl", Rect(0, 0, 380, 24), "Hello"))
        scroll.add(LabelControl("lbl2", Rect(0, 30, 380, 24), "World"))
        panel.add(scroll)
    """

    _SCROLLBAR_W: int = 12
    # Design-pixel bases the per-draw metrics resolve from.
    _HANDLE_MIN: int = 16

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        *,
        content_width: int = 0,
        content_height: int = 0,
        scroll_x: bool = False,
        scroll_y: bool = True,
    ) -> None:
        super().__init__(control_id, rect)
        self._content_width = max(0, int(content_width))
        self._content_height = max(0, int(content_height))
        self._scroll_x_pos: int = 0
        self._scroll_y_pos: int = 0
        self._scroll_x_enabled: bool = bool(scroll_x)
        self._scroll_y_enabled: bool = bool(scroll_y)
        # Parallel lists: children (also in self.children) + their content-space rects
        self._child_content_rects: list[Rect] = []
        self._drag_axis: str | None = None
        # Thumbs of the last draw (canvas space) + its ratio: a press is hit-tested
        # against what is painted, not its design twin.
        self._drawn_y_handle: Rect | None = None
        self._drawn_x_handle: Rect | None = None
        self._drawn_zoom: float = 1.0
        self._drag_anchor: int = 0

    # ------------------------------------------------------------------
    # Child management
    # ------------------------------------------------------------------

    def add(self, child: UiNode, content_x: int = 0, content_y: int = 0) -> UiNode:
        """Add *child* at content-local position ``(content_x, content_y)``.

        The child's rect dimensions are preserved; only its position within the
        content area is set by ``content_x``/``content_y``.
        """
        content_rect = Rect(
            int(content_x),
            int(content_y),
            child.rect.width,
            child.rect.height,
        )
        child.parent = self
        self.children.append(child)
        self._child_content_rects.append(content_rect)
        # Expand content bounds to accommodate the child
        self._content_width = max(
            self._content_width, int(content_x) + child.rect.width
        )
        self._content_height = max(
            self._content_height, int(content_y) + child.rect.height
        )
        self._sync_child_screen_rects()
        return child

    def remove(self, child: UiNode) -> bool:
        """Remove *child* from the scroll view. Returns ``True`` if found."""
        for i, c in enumerate(self.children):
            if c is child:
                self.children.pop(i)
                self._child_content_rects.pop(i)
                child.parent = None
                self.invalidate()
                return True
        return False

    # ------------------------------------------------------------------
    # Scroll API
    # ------------------------------------------------------------------

    @property
    def scroll_x(self) -> int:
        """Current horizontal scroll offset in pixels."""
        return self._scroll_x_pos

    @property
    def scroll_y(self) -> int:
        """Current vertical scroll offset in pixels."""
        return self._scroll_y_pos

    def set_scroll(self, x: int | None = None, y: int | None = None) -> None:
        """Set the scroll position, clamping to valid bounds."""
        if x is not None:
            max_x = max(0, self._content_width - self._viewport_w())
            self._scroll_x_pos = max(0, min(int(x), max_x))
        if y is not None:
            max_y = max(0, self._content_height - self._viewport_h())
            self._scroll_y_pos = max(0, min(int(y), max_y))
        self._sync_child_screen_rects()
        self.invalidate()

    def scroll_by(self, dx: int = 0, dy: int = 0) -> None:
        """Scroll relative to the current position."""
        self.set_scroll(
            x=self._scroll_x_pos + int(dx) if dx else None,
            y=self._scroll_y_pos + int(dy) if dy else None,
        )

    @property
    def scrollbar_width(self) -> int:
        """Width of the vertical scrollbar, in design pixels."""
        return int(self._SCROLLBAR_W)

    def viewport_rect(self) -> Rect:
        """The visible content viewport in this control's own space.

        Content laid out by a consumer should span this rect: sizing rows against
        the control's full rect leaves a blank band where the scrollbar sits.
        """
        return Rect(
            self.rect.x,
            self.rect.y,
            self._viewport_w(),
            self._viewport_h(),
        )

    def set_child_content_rect(self, child: UiNode, rect: Rect) -> None:
        """Re-place/resize one child's content rect and refresh the content extent.

        Content rects are captured when a child is added, so a container that
        reflows (a resize, or rows that must reach the scrollbar) had no way to
        update them; children kept their creation width and a blank band appeared
        between the content and the bar.
        """
        try:
            index = self.children.index(child)
        except ValueError:
            return
        self._child_content_rects[index] = Rect(rect)
        self._content_width = max(
            (c.width + int(c.x) for c in self._child_content_rects), default=0
        )
        self._content_height = max(
            (c.height + int(c.y) for c in self._child_content_rects), default=0
        )
        self._clamp_scroll()
        self._sync_child_screen_rects()
        self.invalidate()

    def set_content_size(self, width: int, height: int) -> None:
        """Explicitly set the scrollable content area dimensions in pixels."""
        self._content_width = max(0, int(width))
        self._content_height = max(0, int(height))
        self._clamp_scroll()
        self._sync_child_screen_rects()
        self.invalidate()

    # ------------------------------------------------------------------
    # Geometry overrides — keep children in sync when this node moves
    # ------------------------------------------------------------------

    def set_pos(self, x: int, y: int) -> None:
        self.rect.x = int(x)
        self.rect.y = int(y)
        self._sync_child_screen_rects()
        self.invalidate()

    def resize(self, width: int, height: int) -> None:
        self.rect.width = int(width)
        self.rect.height = int(height)
        self._clamp_scroll()
        self._sync_child_screen_rects()
        self.invalidate()

    def set_rect(self, rect: Rect) -> None:
        self.rect = Rect(rect)
        self._clamp_scroll()
        self._sync_child_screen_rects()
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def update(self, dt_seconds: float) -> None:
        for child in self.children:
            child.update(dt_seconds)

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def _scrollbar_geometry(self, theme: ColorTheme | None = None) -> tuple[Rect | None, Rect | None, Rect | None, Rect | None]:
        y_track = self._scrollbar_y_track_rect(theme)
        y_handle = self._scrollbar_y_handle_rect(theme) if y_track is not None else None
        x_track = self._scrollbar_x_track_rect(theme)
        x_handle = self._scrollbar_x_handle_rect(theme) if x_track is not None else None
        return y_track, y_handle, x_track, x_handle

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            if self._drag_axis is not None:
                end_thumb_drag(app, self.control_id)
            self._drag_axis = None
            return False

        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos
        y_track, y_handle, x_track, x_handle = self._scrollbar_geometry(theme)

        if event.kind == EventType.MOUSE_MOTION and self._drag_axis is not None:
            pointer_pos = captured_pointer_pos(app, self.control_id, self._drag_axis, control=self)
            if isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
                if self._drag_axis == "y" and y_track is not None and y_handle is not None:
                    top = pointer_pos[1] - self._drag_anchor
                    top = min(max(top, y_track.y), y_track.bottom - y_handle.height)
                    self._set_scroll_from_y_handle_top(top, theme)
                    return True
                if self._drag_axis == "x" and x_track is not None and x_handle is not None:
                    left = pointer_pos[0] - self._drag_anchor
                    left = min(max(left, x_track.x), x_track.right - x_handle.width)
                    self._set_scroll_from_x_handle_left(left, theme)
                    return True

        if event.kind == EventType.MOUSE_BUTTON_UP and event.button == 1 and self._drag_axis is not None:
            self._drag_axis = None
            end_thumb_drag(app, self.control_id)
            return True

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1 and isinstance(pointer, tuple) and len(pointer) == 2:
            drawn_point = to_drawn_space(self, pointer, self._drawn_zoom)
            if drawn_point is not None and self._drawn_y_handle is not None:
                y_hit = self._drawn_y_handle.collidepoint(drawn_point)
            else:
                y_hit = y_handle is not None and y_handle.collidepoint(pointer)
            if y_track is not None and y_handle is not None and y_hit:
                self._drag_axis = "y"
                self._drag_anchor = begin_thumb_drag(
                    app,
                    self.control_id,
                    "y",
                    y_track,
                    (int(pointer[0]), int(pointer[1])),
                    y_handle,
                )
                return True
            if drawn_point is not None and self._drawn_x_handle is not None:
                x_hit = self._drawn_x_handle.collidepoint(drawn_point)
            else:
                x_hit = x_handle is not None and x_handle.collidepoint(pointer)
            if x_track is not None and x_handle is not None and x_hit:
                self._drag_axis = "x"
                self._drag_anchor = begin_thumb_drag(
                    app,
                    self.control_id,
                    "x",
                    x_track,
                    (int(pointer[0]), int(pointer[1])),
                    x_handle,
                )
                return True

        if (
            event.kind == EventType.MOUSE_WHEEL
            and isinstance(pointer, tuple)
            and self.rect.collidepoint(pointer)
        ):
            step = resolve_design_size(theme, 24) if theme is not None else 24
            self.scroll_by(dy=int(-event.wheel_y) * step)
            return True

        # When this container has focus, allow embedded list-like children to
        # consume navigation keys even if those children are intentionally not
        # focusable on their own (e.g. list view inside a scroll view demo).
        if event.kind == EventType.KEY_DOWN and self._focused:
            for child in reversed(self.children):
                if not (child.visible and child.enabled):
                    continue
                handle_key = getattr(child, "_handle_key", None)
                if callable(handle_key):
                    try:
                        if bool(handle_key(event.key, event.mod)):
                            return True
                    except Exception:
                        pass

        # Forward to children — their rects are already in screen-space.
        # The theme must travel with the event: a child that maps its own hit
        # geometry (row heights, paddings) needs the same resolved metrics the
        # draw used, or hover and selection land on the wrong row at display
        # scale (PD-16).
        for child in reversed(self.children):
            if not child.visible:
                continue
            if child.handle_event(event, app, theme=theme):
                return True

        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self.visible:
            return

        # Resolve the viewport for THIS draw: subtracting the design bar width from a
        # canvas rect makes the clip narrower than the space left of the bar, which
        # reads as a gap between the rows and the scrollbar once the window is scaled.
        vw = self._viewport_w(theme)
        vh = self._viewport_h(theme)
        viewport_rect = Rect(self.rect.x, self.rect.y, vw, vh)

        old_clip = surface.get_clip()
        new_clip = viewport_rect.clip(old_clip) if old_clip else viewport_rect
        surface.set_clip(new_clip)

        bg = getattr(theme, "background", (30, 30, 30))
        if hasattr(bg, "value"):
            bg = bg.value
        pygame.draw.rect(surface, bg, viewport_rect)

        for child in self.children:
            if not child.visible:
                continue
            if viewport_rect.colliderect(child.rect):
                child.draw(surface, theme)

        surface.set_clip(old_clip)

        # Scrollbar tracks are drawn outside the clipped area so they appear
        # on top of the viewport edge rather than being clipped themselves.
        self._draw_scrollbar_y(surface, theme)
        self._draw_scrollbar_x(surface, theme)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _scroll_metrics(self, theme: ColorTheme | None = None) -> tuple[int, int]:
        """(scrollbar width, handle minimum) for the space at hand.

        ``theme=None`` is the control/window space events use (design pixels); a
        theme resolves them for that draw so the bar keeps its proportions instead
        of staying design-wide inside a scaled rect.
        """
        if theme is None:
            return self._SCROLLBAR_W, self._HANDLE_MIN
        return (
            max(1, resolve_design_size(theme, self._SCROLLBAR_W)),
            max(1, resolve_design_size(theme, 16)),
        )

    def _viewport_w(self, theme: ColorTheme | None = None) -> int:
        bar_w, _handle_min = self._scroll_metrics(theme)
        w = self.rect.width
        if self._scroll_y_enabled and self._content_height > self.rect.height:
            w -= bar_w
        return max(1, w)

    def _viewport_h(self, theme: ColorTheme | None = None) -> int:
        bar_w, _handle_min = self._scroll_metrics(theme)
        h = self.rect.height
        if self._scroll_x_enabled and self._content_width > self.rect.width:
            h -= bar_w
        return max(1, h)

    def _clamp_scroll(self) -> None:
        max_x = max(0, self._content_width - self._viewport_w())
        max_y = max(0, self._content_height - self._viewport_h())
        self._scroll_x_pos = max(0, min(self._scroll_x_pos, max_x))
        self._scroll_y_pos = max(0, min(self._scroll_y_pos, max_y))

    def _sync_child_screen_rects(self) -> None:
        """Update all children's screen rects from content-space rects and scroll."""
        ox = self.rect.x - self._scroll_x_pos
        oy = self.rect.y - self._scroll_y_pos
        for child, content_rect in zip(self.children, self._child_content_rects):
            child.rect.update(
                ox + content_rect.x,
                oy + content_rect.y,
                content_rect.width,
                content_rect.height,
            )

    def _draw_scrollbar_y(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        track_rect = self._scrollbar_y_track_rect(theme)
        handle_rect = self._scrollbar_y_handle_rect(theme)
        if track_rect is None or handle_rect is None:
            return
        pygame.draw.rect(surface, theme.dark, track_rect)
        pygame.draw.rect(surface, theme.medium, handle_rect, border_radius=max(1, round(2 * draw_ratio(theme))))
        self._drawn_y_handle = Rect(handle_rect)
        self._drawn_zoom = display_scale(self)

    def _draw_scrollbar_x(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        track_rect = self._scrollbar_x_track_rect(theme)
        handle_rect = self._scrollbar_x_handle_rect(theme)
        if track_rect is None or handle_rect is None:
            return
        pygame.draw.rect(surface, theme.dark, track_rect)
        pygame.draw.rect(surface, theme.medium, handle_rect, border_radius=max(1, round(2 * draw_ratio(theme))))
        self._drawn_x_handle = Rect(handle_rect)
        self._drawn_zoom = display_scale(self)

    def _scrollbar_y_track_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        if not self._scroll_y_enabled:
            return None
        bar_w, _handle_min = self._scroll_metrics(theme)
        content_h = self._content_height
        vh = self._viewport_h(theme)
        if content_h <= vh:
            return None
        return Rect(self.rect.right - bar_w, self.rect.y, bar_w, vh)

    def _scrollbar_y_handle_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        """Thumb rect for the vertical bar, in the space of the caller.

        The proportion math runs in the rect space — the space the scroll
        model, the wheel and the drag all use. Features resolve the content
        size at app scale while the rect carries the window zoom on top, so
        the content is normalized by the window zoom before the proportion.
        The old formula recovered a design viewport from the draw ratio but
        left the content in its authored space: correct only when the two
        spaces coincide (identity), which halved the thumb at scene level
        with display scale != 1.
        """
        track_rect = self._scrollbar_y_track_rect(theme)
        if track_rect is None:
            return None
        bar_w, handle_min = self._scroll_metrics(theme)
        viewport_h = self._viewport_h(theme)
        zoom = display_scale(self) if theme is not None else 1.0
        scaled = abs(zoom - 1.0) >= 1e-6
        content_h = (
            max(1, round(self._content_height * zoom)) if scaled
            else max(1, self._content_height)
        )
        handle_h = max(handle_min, int(viewport_h * viewport_h / content_h))
        handle_h = min(handle_h, viewport_h)
        # The offset denominator matches the scroll model's clamp in event
        # space (the rect the events see: canvas / window zoom).
        event_vh = round(viewport_h / zoom) if scaled else viewport_h
        max_scroll = max(1, self._content_height - event_vh)
        travel = max(1, viewport_h - handle_h)
        offset = travel * min(max(self._scroll_y_pos / max_scroll, 0.0), 1.0)
        handle_y = track_rect.y + round(offset)
        inset = max(1, bar_w // 6)
        return Rect(track_rect.x + inset, handle_y, max(1, bar_w - inset * 2), handle_h)

    def _scrollbar_x_track_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        if not self._scroll_x_enabled:
            return None
        bar_w, _handle_min = self._scroll_metrics(theme)
        content_w = self._content_width
        vw = self._viewport_w(theme)
        if content_w <= vw:
            return None
        return Rect(self.rect.x, self.rect.bottom - bar_w, vw, bar_w)

    def _scrollbar_x_handle_rect(self, theme: ColorTheme | None = None) -> Rect | None:
        """Thumb rect for the horizontal bar — same rect-space math as the y bar."""
        track_rect = self._scrollbar_x_track_rect(theme)
        if track_rect is None:
            return None
        bar_w, handle_min = self._scroll_metrics(theme)
        viewport_w = self._viewport_w(theme)
        zoom = display_scale(self) if theme is not None else 1.0
        scaled = abs(zoom - 1.0) >= 1e-6
        content_w = (
            max(1, round(self._content_width * zoom)) if scaled
            else max(1, self._content_width)
        )
        handle_w = max(handle_min, int(viewport_w * viewport_w / content_w))
        handle_w = min(handle_w, viewport_w)
        event_vw = round(viewport_w / zoom) if scaled else viewport_w
        max_scroll = max(1, self._content_width - event_vw)
        travel = max(1, viewport_w - handle_w)
        offset = travel * min(max(self._scroll_x_pos / max_scroll, 0.0), 1.0)
        handle_x = track_rect.x + round(offset)
        inset = max(1, bar_w // 6)
        return Rect(handle_x, track_rect.y + inset, handle_w, max(1, track_rect.height - inset * 2))

    def _set_scroll_from_y_handle_top(self, top: int, theme: ColorTheme | None = None) -> None:
        track_rect = self._scrollbar_y_track_rect(theme)
        handle_rect = self._scrollbar_y_handle_rect(theme)
        if track_rect is None or handle_rect is None:
            return
        max_scroll = max(0, self._content_height - self._viewport_h())
        travel = max(1, track_rect.height - handle_rect.height)
        ratio = (int(top) - track_rect.y) / float(travel)
        ratio = min(max(ratio, 0.0), 1.0)
        self.set_scroll(y=round(ratio * max_scroll))

    def _set_scroll_from_x_handle_left(self, left: int, theme: ColorTheme | None = None) -> None:
        track_rect = self._scrollbar_x_track_rect(theme)
        handle_rect = self._scrollbar_x_handle_rect(theme)
        if track_rect is None or handle_rect is None:
            return
        max_scroll = max(0, self._content_width - self._viewport_w())
        travel = max(1, track_rect.width - handle_rect.width)
        ratio = (int(left) - track_rect.x) / float(travel)
        ratio = min(max(ratio, 0.0), 1.0)
        self.set_scroll(x=round(ratio * max_scroll))
