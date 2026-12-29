"""ContextMenuManager — overlay-based contextual menus."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from collections.abc import Callable

from pygame import Rect

from .menu_overlay_panel_base import _MenuOverlayPanelBase

if TYPE_CHECKING:
    from ..actions.action_registry import ActionRegistry
    from ..app.gui_application import GuiApplication


_ITEM_HEIGHT = 28
_SEPARATOR_HEIGHT = 9
_MENU_PADDING = 4
_MIN_MENU_WIDTH = 140
_TEXT_INDENT = 12
_FONT_SIZE = 18


@dataclass
class ContextMenuItem:
    """A single entry in a context menu."""

    label: str
    action: Callable[[], None] | None = None
    enabled: bool = True
    separator: bool = False  # When True, renders as a horizontal divider
    icon: str | None = None  # Reserved for future icon support
    # Menu-strip markers: stamped by MenuStripControl on auto-built scene/window
    # items and read back (via getattr) by the overlay panel base to pick row
    # rendering. Plain context menus never set them.
    _menu_scene_compact: bool = False
    _menu_window_checkbox: bool = False
    _menu_window_visible: bool = False


@dataclass
class ContextMenuHandle:
    """Handle to a currently open context menu."""

    menu_id: str
    _manager: ContextMenuManager

    def dismiss(self) -> None:
        self._manager.dismiss(self.menu_id)

    @property
    def is_open(self) -> bool:
        return self._manager.has_menu(self.menu_id)


class _ContextMenuPanel(_MenuOverlayPanelBase):
    """Internal overlay panel that renders and handles one context menu."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ContextMenuItem],
        on_close: Callable[[], None],
        *,
        scale: float = 1.0,
    ) -> None:
        # The menu is a scene-level overlay: its rows, padding and text are
        # physical pixels, so the design constants resolve through the display
        # scale (exactly once, here) rather than staying at design size on a
        # high-resolution display.
        super().__init__(
            control_id,
            rect,
            items,
            on_close,
            **_context_menu_metrics(scale),
        )


def _context_menu_metrics(scale: float) -> dict:
    """Scaled design constants for one context menu (physical pixel metrics).

    Shared by the panel construction and the size measurement so the two can
    never disagree about the scale.
    """
    ratio = max(0.05, float(scale))
    return {
        "item_height": max(1, round(_ITEM_HEIGHT * ratio)),
        "separator_height": max(1, round(_SEPARATOR_HEIGHT * ratio)),
        "padding": max(1, round(_MENU_PADDING * ratio)),
        "text_padding": max(1, round(_TEXT_INDENT * ratio)),
        "min_width": max(1, round(_MIN_MENU_WIDTH * ratio)),
        "font_size": max(1, round(_FONT_SIZE * ratio)),
    }


class ContextMenuManager:
    """Builds and displays context menus via the :class:`OverlayManager`.

    Typical usage::

        cm = ContextMenuManager(app)
        handle = cm.show(
            (mouse_x, mouse_y),
            [
                ContextMenuItem("Cut",  action=on_cut),
                ContextMenuItem("Copy", action=on_copy),
                ContextMenuItem(separator=True, label=""),
                ContextMenuItem("Paste", action=on_paste),
            ],
        )
    """

    def __init__(self, app: GuiApplication) -> None:
        self._app = app
        self._next_id: int = 1
        self._open_ids: list[str] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show(
        self,
        pos: tuple[int, int],
        items: list[ContextMenuItem],
        *,
        on_dismiss: Callable[[], None] | None = None,
    ) -> ContextMenuHandle:
        """Display a context menu rooted at *pos*.

        The menu is automatically dismissed when the user clicks outside it
        or presses Escape.  Returns a :class:`ContextMenuHandle` that can be
        used to programmatically close the menu.
        """
        menu_id = f"__ctxmenu__{self._next_id}__"
        self._next_id += 1

        def _close() -> None:
            self._dismiss_id(menu_id)

        try:
            screen = self._app.surface.get_rect()
        except Exception:
            screen = Rect(0, 0, 1920, 1080)

        # Compute size at the app's display scale so the menu's rows and text
        # are physical pixels matching the rest of the UI on a 4K display.
        scale = self._display_scale()
        metrics = _context_menu_metrics(scale)
        # Measure with the same theme the panel draws under, so the measured
        # font metrics and the resolved width insets match the paint (PD-32).
        w, h = _ContextMenuPanel.measure(items, theme=getattr(self._app, "theme", None), **metrics)

        # Clamp to screen
        x = min(pos[0], screen.right - w - 4)
        y = min(pos[1], screen.bottom - h - 4)
        x = max(screen.left, x)
        y = max(screen.top, y)

        panel = _ContextMenuPanel(menu_id, Rect(x, y, w, h), items, _close, scale=scale)

        def _on_dismiss_outer() -> None:
            if menu_id in self._open_ids:
                self._open_ids.remove(menu_id)
            if on_dismiss is not None:
                try:
                    on_dismiss()
                except Exception:
                    pass

        self._open_ids.append(menu_id)
        self._app.overlay.show(
            menu_id,
            panel,
            dismiss_on_outside_click=True,
            dismiss_on_escape=True,
            on_dismiss=_on_dismiss_outer,
        )
        return ContextMenuHandle(menu_id, self)

    def show_actions(
        self,
        pos: tuple[int, int],
        action_registry: ActionRegistry,
        *,
        context: Any = None,
        category: str | None = None,
        on_dismiss: Callable[[], None] | None = None,
    ) -> ContextMenuHandle:
        """Display a context menu built from an ActionRegistry projection."""
        items = action_registry.context_menu_items(context=context, category=category)
        return self.show(pos, items, on_dismiss=on_dismiss)

    def dismiss(self, menu_id: str) -> bool:
        """Dismiss a specific context menu by id."""
        if menu_id in self._open_ids:
            return self._app.overlay.hide(menu_id)
        return False

    def dismiss_all(self) -> int:
        """Dismiss all open context menus."""
        ids = list(self._open_ids)
        count = 0
        for mid in ids:
            if self._app.overlay.hide(mid):
                count += 1
        return count

    def has_menu(self, menu_id: str) -> bool:
        return menu_id in self._open_ids

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _display_scale(self) -> float:
        """The app's display scale (virtual-resolution factor).

        Read from the theme's single storage (``FontManager.display_scale`` via
        ``ColorTheme.display_scale``); falls back to 1.0 when no theme is set.
        """
        theme = getattr(self._app, "theme", None)
        try:
            return max(0.05, float(getattr(theme, "display_scale", 1.0)))
        except (TypeError, ValueError):
            return 1.0

    def _dismiss_id(self, menu_id: str) -> bool:
        if menu_id in self._open_ids:
            self._open_ids.remove(menu_id)
        return self._app.overlay.hide(menu_id)
