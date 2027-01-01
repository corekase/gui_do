"""Focus visualization with dashed rectangles and smooth fade-out."""
from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pygame

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..controls.base.ui_node import UiNode
    from ..controls.chrome.window_control import WindowControl
    from ..theme.color_theme import ColorTheme, Theme


class FocusVisualizer:
    """Manages visual focus indicators (dashed rectangles).

    Draws a dashed rectangle around the currently focused node on every render
    pass.  The focused node is read directly from ``app.focus`` at draw time so
    the hint is always in sync with actual focus state — no separate tracking
    or timeout is needed.  Painter's draw order (screen roots before windows)
    handles natural occlusion automatically.
    """

    # Dashed rectangle rendering
    DASH_WIDTH = 2  # Width of dashes in pixels
    GAP_WIDTH = 2  # Width of gaps in pixels
    LINE_WIDTH = 1  # Thickness of rectangle outline
    PADDING = 2  # Padding between control rect and focus rectangle

    def __init__(self, app: GuiApplication) -> None:
        self.app = app
        self._window_overlay_cache: pygame.Surface | None = None
        self._window_overlay_cache_size = (0, 0)

    def _window_overlay(self, size: tuple[int, int]) -> pygame.Surface:
        cache = self._window_overlay_cache
        if cache is None or self._window_overlay_cache_size != size:
            cache = pygame.Surface(size, pygame.SRCALPHA)
            self._window_overlay_cache = cache
            self._window_overlay_cache_size = size
        return cache

    def _focused_node(self) -> UiNode | None:
        """Return the currently focused UI node when hint drawing is enabled."""
        if not self.app.focus.should_draw_focus_hint():
            return None
        node = self.app.focus.focused_node
        if self._should_suppress_node_hint(node):
            return None
        return node

    def _should_suppress_node_hint(self, node: UiNode | None) -> bool:
        if node is None:
            return False
        overlay = getattr(self.app, "overlay", None)
        has_overlay = getattr(overlay, "has_overlay", None)
        if not callable(has_overlay) or not has_overlay("__command_palette__"):
            return False
        module_name = str(getattr(node.__class__, "__module__", ""))
        # While command palette is open, only draw focus hints for palette-owned controls.
        return module_name != "gui_do.overlays.command_palette_manager"

    def draw_hints(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        """Draw focus hint for the currently focused node."""
        node = self._focused_node()
        if node is None:
            return
        self._draw_dashed_rect(surface, node, theme=theme)

    def focused_hint_window(self) -> UiNode | None:
        """Return the window containing the currently focused node, if any."""
        node = self._focused_node()
        if node is None:
            return None
        return self._find_ancestor_window(node)

    def draw_hint_for_scene_root(self, surface: pygame.Surface, theme: ColorTheme, root_node: UiNode) -> None:
        """Draw the current hint only when it belongs to the given scene root subtree.

        This allows hints to be rendered inline with scene root draw order so any later
        top-layer roots (for example active windows) naturally occlude the hint.
        """
        node = self._focused_node()
        if node is None:
            return
        if node.root() is not root_node:
            return
        if self._find_ancestor_window(node) is not None:
            return
        self._draw_dashed_rect(surface, node, theme=theme)

    def draw_hint_for_window(self, surface: pygame.Surface, theme: Theme, window_node: UiNode) -> None:
        """Draw hint when focused node belongs to the given window subtree."""
        node = self._focused_node()
        if node is None:
            return
        if self._find_ancestor_window(node) is not window_node:
            return
        rect = self._resolve_focus_rect(node)
        if rect is None:
            return
        rect = self._screen_rect_for(node, rect)

        controller = getattr(window_node, "shear_controller", None)
        window_rect = getattr(window_node, "rect", None)
        if (
            bool(getattr(window_node, "shear_active", False))
            and isinstance(window_rect, pygame.Rect)
            and controller is not None
            and callable(getattr(controller, "blit_sheared_overlay", None))
            and window_rect.width > 0
            and window_rect.height > 0
        ):
            # Draw hint in window-local coordinates, then shear-compose it with
            # the exact same deformation pass used by the dragged window.
            local_rect = rect.move(-window_rect.left, -window_rect.top)
            local_clip = local_rect.clip(pygame.Rect(0, 0, window_rect.width, window_rect.height))
            if local_clip.width <= 0 or local_clip.height <= 0:
                return

            overlay = self._window_overlay(window_rect.size)
            overlay.fill((0, 0, 0, 0), local_clip)
            self._draw_dashed_rectangle(overlay, local_rect, theme.highlight)

            max_shear = int(max(0, getattr(controller, "max_distort_px", 0)))
            overlap = int(max(0, getattr(controller, "overlap_px", 0)))
            local_bounds = local_clip.inflate((2 * max_shear) + (2 * overlap), 2 * overlap)
            local_bounds = local_bounds.clip(pygame.Rect(0, 0, window_rect.width, window_rect.height))
            try:
                composed = False
                try:
                    composed = controller.blit_sheared_overlay(surface, overlay, local_bounds=local_bounds)
                except TypeError:
                    # Backward-compatible path for controllers/stubs that only
                    # accept (surface, overlay).
                    composed = controller.blit_sheared_overlay(surface, overlay)
                if composed:
                    overlay.fill((0, 0, 0, 0), local_clip)
                    return
            except Exception:
                pass
            overlay.fill((0, 0, 0, 0), local_clip)

        self._draw_dashed_rectangle(surface, rect, theme.highlight)

    def draw_window_focus_hint(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        """Draw the window-focus hint (Ctrl+Tab cycling) around the focused window.

        Suppressed while the command palette overlay is open.
        """
        window_focus = getattr(self.app, "window_focus", None)
        if window_focus is None or not window_focus.should_draw_window_focus_hint():
            return
        window = window_focus.focused_window
        if window is None or not window.visible:
            return
        # Suppress while command palette is open.
        overlay = getattr(self.app, "overlay", None)
        if (
            overlay is not None
            and callable(getattr(overlay, "has_overlay", None))
            and overlay.has_overlay("__command_palette__")
        ):
            return
        self._draw_dashed_rect(surface, window, theme=theme)

    @staticmethod
    def _find_ancestor_window(node: UiNode) -> UiNode | None:
        current = node.parent
        while current is not None:
            if current.is_window():
                return current
            current = current.parent
        return None

    @staticmethod
    def _find_ancestor_scroll_view(node: UiNode) -> UiNode | None:
        current = node.parent
        while current is not None:
            if all(hasattr(current, name) for name in ("scroll_y", "set_scroll", "_viewport_w", "_viewport_h")):
                return current
            current = current.parent
        return None

    def _transition_active(self, window: UiNode) -> bool:
        controller = getattr(window, "visibility_transition_controller", None)
        return bool(controller is not None and getattr(controller, "is_active", False))

    def _screen_rect_for(self, node: UiNode, rect: pygame.Rect) -> pygame.Rect:
        """Map a node's window-space rect into the space it is *painted* in.

        Three cases: a window mid open/close animation paints from a scaled buffer (so
        the hint must follow that scale), a render-zoomed window paints at ``zoom``, and
        a scene-root control paints at its own rect.
        """
        window = self._find_ancestor_window(node)
        if window is None:
            is_window = getattr(node, "is_window", None)
            if not (callable(is_window) and is_window()):
                return rect
            window = node
            if not self._transition_active(window):
                display = getattr(window, "display_rect", None)
                return pygame.Rect(display) if display is not None else rect
            return pygame.Rect(cast("WindowControl", window).painted_rect)

        if self._transition_active(window):
            painted = pygame.Rect(cast("WindowControl", window).painted_rect)
            scale = float(getattr(window, "painted_scale", 1.0) or 1.0)
            origin = window.rect
            return pygame.Rect(
                painted.left + round((rect.left - origin.left) * scale),
                painted.top + round((rect.top - origin.top) * scale),
                max(1, round(rect.width * scale)),
                max(1, round(rect.height * scale)),
            )

        from ..app.view_transform import transform_for

        transform = transform_for(node)
        if not transform.is_identity:
            return transform.window_to_screen_rect(rect)
        return rect

    def _draw_dashed_rect(
        self,
        surface: pygame.Surface,
        node: UiNode,
        theme: ColorTheme,
    ) -> None:
        """Draw a dashed rectangle around a node's rect.

        No explicit occlusion handling is performed here.  Hints are drawn
        during the scene's per-root draw pass, so any windows rendered
        afterward will naturally overdraw them via normal painter's-order.
        """
        rect = self._resolve_focus_rect(node)
        if rect is None:
            return
        rect = self._screen_rect_for(node, rect)
        self._draw_dashed_rectangle(surface, rect, theme.highlight)

    def _resolve_focus_rect(self, node: UiNode) -> pygame.Rect | None:
        if not node.visible:
            return None

        rect = node.rect
        if rect.width < 2 or rect.height < 2:
            return None

        scroll_view = self._find_ancestor_scroll_view(node)
        if scroll_view is not None and not scroll_view.rect.contains(rect):
            # When focus is on an oversized descendant inside a scroll view,
            # show the hint on the visible scroll view control bounds.
            rect = scroll_view.rect

        return rect.inflate(2 * self.PADDING, 2 * self.PADDING)

    def _draw_dashed_rectangle(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        color: tuple[int, int, int],
    ) -> None:
        """Draw a dashed rectangle outline."""
        x, y, w, h = rect.x, rect.y, rect.width, rect.height
        if w <= 0 or h <= 0:
            return
        right = x + w - 1
        bottom = y + h - 1
        rgb = tuple(color[:3])

        # Keep rendering constrained to the target hint rectangle so hints
        # cannot spill to full-screen guide lines on some backends.
        previous_clip = surface.get_clip()
        clip_rect = previous_clip.clip(rect)
        if clip_rect.width <= 0 or clip_rect.height <= 0:
            return
        surface.set_clip(clip_rect)

        def draw_dashes(x1: int, y1: int, x2: int, y2: int) -> None:
            if x1 == x2:  # Vertical line
                start, end = min(y1, y2), max(y1, y2)
                pos = start
                while pos <= end:
                    next_pos = min(pos + self.DASH_WIDTH - 1, end)
                    pygame.draw.rect(surface, rgb, pygame.Rect(x1, pos, self.LINE_WIDTH, next_pos - pos + 1))
                    pos = next_pos + self.GAP_WIDTH + 1
            else:  # Horizontal line
                start, end = min(x1, x2), max(x1, x2)
                pos = start
                while pos <= end:
                    next_pos = min(pos + self.DASH_WIDTH - 1, end)
                    pygame.draw.rect(surface, rgb, pygame.Rect(pos, y1, next_pos - pos + 1, self.LINE_WIDTH))
                    pos = next_pos + self.GAP_WIDTH + 1

        # Draw four dashed lines (top, right, bottom, left)
        try:
            draw_dashes(x, y, right, y)  # Top
            draw_dashes(right, y, right, bottom)  # Right
            draw_dashes(right, bottom, x, bottom)  # Bottom
            draw_dashes(x, bottom, x, y)  # Left
        finally:
            surface.set_clip(previous_clip)
