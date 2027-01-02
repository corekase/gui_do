"""Panel control painting mixin: the screen/window draw phases, the drop
indicator and the inset gap connector.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..base._hit_space import draw_ratio

if TYPE_CHECKING:
    import pygame
    from typing import TypeGuard

    from pygame import Rect

    from ...app.gui_application import GuiApplication
    from ...graphics.built_in_factory import InteractiveVisuals
    from ...theme.color_theme import Theme
    from ..base.ui_node import UiNode
    from ..chrome.window_control import WindowControl


class _PanelControlPaintingMixin:
    """Screen/window draw phases and drop hints
    (mixin for PanelControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # PanelControl owns the runtime attributes.
        rect: Rect
        children: list[UiNode]
        visible: bool
        enabled: bool
        draw_background: bool
        _visuals: InteractiveVisuals | None
        _visual_size: tuple[int, int] | None
        _drag_window: WindowControl | None

        def _is_window_like(self, child: UiNode) -> TypeGuard[WindowControl]: ...

        def _clear_occluded_window_hovers_for_pointer(
            self, pointer_pos: tuple[int, int] | None
        ) -> bool: ...

    def draw_screen_phase(
        self, surface: pygame.Surface, theme: Theme, app: GuiApplication | None = None
    ) -> None:
        """Draw panel background and non-window children (screen lifecycle layer).

        The focused control is drawn last so that any content it draws outside its
        assigned rect stays on top of other controls.
        """
        if self.draw_background:
            factory = theme.graphics_factory
            visual_size = (self.rect.width, self.rect.height)
            if self._visuals is None or self._visual_size != visual_size:
                self._visuals = factory.build_frame_visuals(self.rect)
                self._visual_size = visual_size
            selected = factory.resolve_visual_state(
                self._visuals,
                visible=self.visible,
                enabled=self.enabled,
                armed=False,
                hovered=False,
            )
            surface.blit(selected, self.rect)

        # Identify the focused child (if any) to draw it last
        focused_child = None
        if app is not None and hasattr(app, 'focus') and app.focus is not None:
            focused_node = app.focus.focused_node
            if (
                focused_node is not None
                and focused_node in self.children
                and not self._is_window_like(focused_node)
            ):
                focused_child = focused_node

        # Draw non-focused, non-window children
        for child in self.children:
            if self._is_window_like(child):
                continue
            if child is focused_child:
                # Skip focused child for now; draw it last
                continue
            if child.visible:
                child.draw(surface, theme)

        # Draw the focused child last so its extra rendering stays on top
        if focused_child is not None and focused_child.visible:
            focused_child.draw(surface, theme)

    def _draw_drop_indicator(
        self,
        surface: pygame.Surface,
        rect: Rect,
        theme: Theme | None,
        inset_edge: str | None = None,
        inset_px: int = 0,
    ) -> None:
        """Paint the drop-target hint: a translucent fill plus a solid outline.

        Both target kinds share one look -- the window's landing box (``kind ==
        "slot"``, a join/reorder inside an existing row) and the row pad (``kind
        == "row"``, a row the gesture opens between rows) -- so the target reads
        as the same "here" language regardless of which kind it is: a solid
        ``theme.highlight`` outline (1 px, the former dashed hint's line weight)
        around a translucent highlight fill. Tolerates a missing theme (no colour
        to draw with).

        When the landing box is inset from the work-area side the gesture pushed
        toward (``inset_edge`` set, ``inset_px`` > 0 -- a lateral splice whose centred
        row strip falls short of the side), the cue sharpens: the outline thickens to
        2 px and a connector is painted across the gap to the work-area edge, so the
        shortfall reads as the intended landing instead of a missed target.
        """
        if theme is None:
            return
        color = getattr(theme, "highlight", None)
        if color is None or rect.width <= 0 or rect.height <= 0:
            return
        import pygame

        rgb = tuple(color[:3])
        inset = inset_edge in ("left", "right") and inset_px > 0
        previous_clip = surface.get_clip()
        clip_rect = previous_clip.clip(rect)
        if clip_rect.width <= 0 or clip_rect.height <= 0:
            return
        surface.set_clip(clip_rect)
        # Chrome hairlines are design pixels (PD-20): resolve the outline weight
        # through the draw ratio so the hint frame matches the resolved chrome
        # around it at display scale != 1. Identity keeps the raw 1px/2px.
        ratio = draw_ratio(theme)
        outline = max(1, round((2 if inset else 1) * ratio))
        try:
            # Translucent fill: a per-pixel-alpha surface blitted onto the target (the
            # desktop surface may not be SRCALPHA, so a plain fill would be opaque).
            fill = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            fill.fill((*rgb, 70))
            surface.blit(fill, rect.topleft)
            # Solid outline in the highlight colour, drawn inside the rect's edges.
            # Thickened when the landing is inset from the pushed side so the
            # emphasized box reads as "here, short of the edge you pushed toward".
            pygame.draw.rect(surface, rgb, rect, width=outline)
        finally:
            surface.set_clip(previous_clip)
        if inset and inset_edge is not None:
            self._draw_inset_gap_connector(surface, rect, rgb, inset_edge, inset_px, ratio)

    def _draw_inset_gap_connector(
        self,
        surface: pygame.Surface,
        rect: Rect,
        rgb: tuple[int, ...],
        inset_edge: str,
        inset_px: int,
        ratio: float = 1.0,
    ) -> None:
        """Paint the connector across the gap between an inset landing and the pushed side.

        A horizontal line runs from the landing box's edge toward the work-area side
        the gesture pushed toward, with a short vertical tick marking that edge. The
        connector makes the shortfall legible: the landing is here, the side is there,
        and the gap between them is the inset. Drawn under the panel's own clip, so it
        never spills outside the panel.

        ``ratio`` is the draw ratio of the active theme (PD-20): the line weight and
        tick bounds are design chrome and resolve with it; identity keeps the raw
        2px/8-24px values.
        """
        import pygame

        cy = rect.centery
        tick_lo = max(1, round(8 * ratio))
        tick_hi = max(1, round(24 * ratio))
        tick = max(tick_lo, min(tick_hi, rect.height))
        weight = max(1, round(2 * ratio))
        if inset_edge == "right":
            start_x = rect.right
            end_x = rect.right + inset_px
        else:
            start_x = rect.left
            end_x = rect.left - inset_px
        pygame.draw.line(surface, rgb, (start_x, cy), (end_x, cy), width=weight)
        pygame.draw.line(
            surface, rgb, (end_x, cy - tick // 2), (end_x, cy + tick // 2), width=weight
        )

    def draw_window_phase(
        self, surface: pygame.Surface, theme: Theme, app: GuiApplication | None = None
    ) -> None:
        """Draw window children (window lifecycle layer), optionally with per-window hints.

        Window draw order follows child z-order strictly so visual layering
        matches input hit-testing and window-management ordering.
        """
        def _is_actively_shear_dragging(window: UiNode) -> bool:
            if not self._is_window_like(window):
                return False
            controller = getattr(window, "shear_controller", None)
            return bool(getattr(controller, "dragging", False))

        def _is_transition_renderable(window: UiNode) -> bool:
            return bool(getattr(window, "is_visibility_transition_renderable", lambda: False)())

        def _should_draw_window(window: UiNode) -> bool:
            return bool(window.visible or _is_transition_renderable(window))

        if app is not None:
            self._clear_occluded_window_hovers_for_pointer(
                getattr(app, "logical_pointer_pos", None)
            )

        hint_window = None
        if app is not None and hasattr(app, "focus_visualizer"):
            resolve_hint_window = getattr(app.focus_visualizer, "focused_hint_window", None)
            if callable(resolve_hint_window):
                hint_window = resolve_hint_window()

        # The drop-target hint is painted FIRST, under every window: the preview has
        # already moved the peers away, so the target area is empty space the hint can
        # fill. It dies with the gesture (the tiler clears it on drag end).
        if self._drag_window is not None and app is not None:
            tiling = getattr(app, "window_tiling", None)
            read_indicator = (
                getattr(tiling, "drag_drop_indicator", None) if tiling is not None else None
            )
            indicator = read_indicator() if callable(read_indicator) else None
            if indicator is not None:
                self._draw_drop_indicator(
                    surface,
                    indicator.rect,
                    theme,
                    inset_edge=getattr(indicator, "inset_edge", None),
                    inset_px=int(getattr(indicator, "inset_px", 0)),
                )

        # Draw window children in child z-order, but defer any window that is
        # currently playing a visibility (show/hide) transition so it renders
        # *on top*. While hiding, a window is lowered to the back of the z-order
        # before its fade/shrink animation plays; without this deferral the
        # animation would be drawn behind peers (e.g. a large backdrop window)
        # that sit above it. Transitioning windows keep their relative z-order
        # among themselves.
        deferred_transition_windows: list[UiNode] = []
        for child in self.children:
            if not self._is_window_like(child):
                continue
            if not _should_draw_window(child):
                continue
            if _is_transition_renderable(child):
                deferred_transition_windows.append(child)
                continue
            child.draw(surface, theme)
            if app is not None and child.visible and (hint_window is None or child is hint_window):
                app.focus_visualizer.draw_hint_for_window(surface, theme, child)

        for child in deferred_transition_windows:
            child.draw(surface, theme)
            if app is not None and child.visible and (hint_window is None or child is hint_window):
                app.focus_visualizer.draw_hint_for_window(surface, theme, child)
