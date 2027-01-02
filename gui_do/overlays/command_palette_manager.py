"""CommandPaletteManager — list-based command launcher using an overlay."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ..controls.data.list_view_control import ListItem
from .command_palette_activation import _CommandPaletteActivationMixin
from .command_palette_builtins import _CommandPaletteBuiltinsMixin
from .command_palette_models import CommandEntry, CommandPaletteHandle
from .command_palette_views import (
    _CommandPaletteListView,
    _CommandPalettePanel,
    _MAX_VISIBLE_ROWS,
    _PAD,
    _ROW_H,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any, Protocol

    from ..actions.action_registry import ActionRegistry
    from ..app.gui_application import GuiApplication
    from ..controls.base.ui_node import UiNode
    from ..controls.data.list_view_control import ListViewControl
    from .overlay_manager import OverlayHandle, OverlayManager

    class _WindowPresentation(Protocol):
        """Contract CommandPaletteManager needs from a window-presentation model.

        The runtime model is FeatureWindowPresentationModel (features tier —
        not importable from overlays); stubs satisfy it duck-typed.
        """

        def toggle_window(self, window: UiNode) -> bool: ...

        def bindings(self) -> tuple[object, ...]: ...


class CommandPaletteManager(_CommandPaletteActivationMixin, _CommandPaletteBuiltinsMixin):
    """List-based command palette backed by :class:`OverlayManager`.

    Register named commands via :meth:`register`, then call :meth:`show` to
    display the palette. Selecting a command invokes its
    :attr:`~CommandEntry.action` and closes the palette.

    Usage::

        palette = CommandPaletteManager(app.overlays)
        palette.register(CommandEntry(
            entry_id="new_file",
            title="New File",
            action=lambda: open_new_file(),
            category="File",
        ))
        # Open from a keyboard shortcut handler:
        handle = palette.show(app)
    """

    _OWNER_ID = "__command_palette__"
    _BUILTIN_TOGGLE_ACTION_ID = "command_palette_toggle_builtin"

    def __init__(
        self,
        overlay_manager: OverlayManager,
        app: GuiApplication | None = None,
        *,
        action_registry: ActionRegistry | None = None,
    ) -> None:
        self._overlays = overlay_manager
        self._app = app
        self._entries: dict[str, CommandEntry] = {}
        self._entry_snapshot: list[CommandEntry] = []
        self._entry_items: list[ListItem] = []
        self._entry_index_by_id: dict[str, int] = {}
        self._entries_dirty: bool = True
        self._handle: OverlayHandle | None = None
        self._open_listview: _CommandPaletteListView | None = None
        self._open_rect: Rect | None = None
        self._previous_focus = None
        self._action_registry = action_registry
        self._before_show_callback: Callable[[], None] | None = None
        self._selection_provider: Callable[[], str | None] | None = None
        self._entry_selected_callback: Callable[[CommandEntry], None] | None = None
        self._selected_entry_id_by_scene: dict[str, str] = {}
        self._window_presentation: _WindowPresentation | None = None
        self._include_scene_entries: bool = True
        self._include_window_entries: bool = True
        self._group_order: tuple[str, ...] = ("scenes", "windows", "custom")
        self._custom_entries_provider: Callable[..., Sequence[CommandEntry]] | None = None
        self._suppressed_select_entry_id: str | None = None
        self._suppressed_window_select_entry_id: str | None = None
        self._suppressed_command_toggle_select_entry_id: str | None = None
        self._suppressed_command_button_select_entry_id: str | None = None

    def _invalidate_entry_projection(self) -> None:
        self._entries_dirty = True
        self._entry_snapshot = []
        self._entry_items = []
        self._entry_index_by_id = {}

    def _project_entries(self) -> tuple[list[CommandEntry], list[ListItem], dict[str, int]]:
        if self._entries_dirty:
            app = self._app
            entries = [
                entry for entry in self._entries.values()
                if self._entry_is_visible_for_scene(entry, app)
            ]
            self._entry_snapshot = entries
            self._entry_items = self._build_items(entries)
            self._entry_index_by_id = {
                str(entry.entry_id): index
                for index, entry in enumerate(entries)
            }
            self._entries_dirty = False
        return self._entry_snapshot, self._entry_items, self._entry_index_by_id

    # ------------------------------------------------------------------
    # Registry API
    # ------------------------------------------------------------------

    def register(self, entry: CommandEntry) -> None:
        """Register a command entry.  Replaces any existing entry with the same id."""
        self._entries[str(entry.entry_id)] = entry
        self._invalidate_entry_projection()

    def clear(self) -> None:
        """Remove all registered entries."""
        self._entries.clear()
        self._invalidate_entry_projection()

    def register_action_registry(
        self,
        action_registry: ActionRegistry,
        *,
        context: Any = None,
        category: str | None = None,
        clear_existing: bool = False,
    ) -> None:
        """Register entries projected from an ActionRegistry."""
        if clear_existing:
            self._entries.clear()
        for entry in action_registry.command_entries(context=context):
            if category is not None and str(entry.category) != str(category):
                continue
            self.register(entry)

    def unregister(self, entry_id: str) -> bool:
        """Remove a registered entry. Returns ``True`` if it existed."""
        removed = bool(self._entries.pop(str(entry_id), None))
        if removed:
            self._invalidate_entry_projection()
        return removed

    def entry_count(self) -> int:
        """Return the number of registered entries."""
        return len(self._entries)

    def entries(self) -> list[CommandEntry]:
        """Return a snapshot list of entries visible in the active scene."""
        app = self._app
        return [
            entry for entry in self._entries.values()
            if self._entry_is_visible_for_scene(entry, app)
        ]

    def set_before_show(self, callback: Callable[[], None] | None) -> None:
        """Set a callback invoked immediately before the palette opens."""
        self._before_show_callback = callback

    def set_selection_provider(self, provider: Callable[[], str | None] | None) -> None:
        """Set a provider returning the entry id to preselect when the palette opens."""
        self._selection_provider = provider

    def set_on_entry_selected(self, callback: Callable[[CommandEntry], None] | None) -> None:
        """Set a callback invoked when a palette entry is selected."""
        self._entry_selected_callback = callback

    def enable_builtin_scene_and_window_entries(
        self,
        app: GuiApplication,
        *,
        on_scene_selected: Callable[[str], None] | None = None,
        window_presentation: _WindowPresentation | None = None,
    ) -> None:
        """Populate built-in scene/window entries and remember selection per scene.

        This opt-in helper rebuilds palette entries immediately before open using:
        - scene entries for all non-active, non-``default`` scenes
        - window entries for the active scene using window titles

        Selection is remembered per active scene and restored on reopen.

        When *window_presentation* (a ``FeatureWindowPresentationModel``) is
        provided, window toggle actions route through it so that task panel
        toggle buttons and tile_windows stay in sync with the palette.
        """
        self.configure_builtin_entry_groups(
            app,
            on_scene_selected=on_scene_selected,
            window_presentation=window_presentation,
            include_scene_entries=True,
            include_window_entries=True,
            group_order=("scenes", "windows", "custom"),
            custom_entries_provider=None,
        )

    def configure_builtin_entry_groups(
        self,
        app: GuiApplication,
        *,
        on_scene_selected: Callable[[str], None] | None = None,
        window_presentation: _WindowPresentation | None = None,
        include_scene_entries: bool = True,
        include_window_entries: bool = True,
        group_order: Sequence[str] = ("scenes", "windows", "custom"),
        custom_entries_provider: Callable[..., Sequence[CommandEntry]] | None = None,
    ) -> None:
        """Configure built-in palette groups and their placement order.

        ``group_order`` may include any of ``"scenes"``, ``"windows"``, and
        ``"custom"`` in any order, allowing built-in groups to appear before,
        after, or between custom entries.

        ``custom_entries_provider`` is a user-defined callable returning a
        sequence of :class:`CommandEntry` objects. It may accept zero arguments
        or a single ``app`` argument.
        """
        self._app = app
        self._window_presentation = window_presentation
        self._include_scene_entries = bool(include_scene_entries)
        self._include_window_entries = bool(include_window_entries)
        self._group_order = self._normalize_group_order(group_order)
        self._custom_entries_provider = custom_entries_provider

        def _before_show() -> None:
            self._register_configured_builtin_entries(app, on_scene_selected=on_scene_selected)

        def _selected_entry_id() -> str | None:
            return self._selected_entry_id_for_scene(app)

        def _remember_selection(entry: CommandEntry) -> None:
            self._remember_selection_for_scene(app, entry)

        self.set_before_show(_before_show)
        self.set_selection_provider(_selected_entry_id)
        self.set_on_entry_selected(_remember_selection)

    # ------------------------------------------------------------------
    # Palette lifecycle
    # ------------------------------------------------------------------

    @property
    def is_open(self) -> bool:
        return self._overlays.has_overlay(self._OWNER_ID)

    def contains_point(self, pos: tuple[int, int] | None) -> bool:
        """True when *pos* is inside the open palette panel."""
        if not self.is_open or self._open_rect is None:
            return False
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return False
        return bool(self._open_rect.collidepoint((int(pos[0]), int(pos[1]))))

    def _display_scale(self) -> float:
        """The app theme's display scale — the composition factor the panel's
        painted rows carry. Panel chrome sized from raw design constants leaves
        the panel smaller than its painted rows at display scale != 1."""
        theme = getattr(getattr(self, "_app", None), "theme", None)
        scale = getattr(theme, "display_scale", 1.0)
        return float(scale) if isinstance(scale, (int, float)) else 1.0

    def show(
        self,
        app: GuiApplication,
        *,
        rect: Rect | None = None,
        selected_entry_id: str | None = None,
    ) -> CommandPaletteHandle:
        """Open the command palette overlay and return a handle.

        If the palette is already open, repeated calls are ignored and the
        existing open session remains visible. If *rect* is not given, the
        palette is centered horizontally in the current window at the top third
        of the screen.
        """
        # Always sync to the current scene's overlay manager so scene switches
        # don't leave the palette on a stale overlay.
        self._app = app
        self._overlays = app.overlay

        # Idempotent open: ignore repeated activation while already visible.
        if self.is_open:
            return CommandPaletteHandle(self)

        if callable(self._before_show_callback):
            self._before_show_callback()

        current_entries, current_items, entry_index_by_id = self._project_entries()
        if not current_entries:
            return CommandPaletteHandle(self)
        if selected_entry_id is None and callable(self._selection_provider):
            selected_entry_id = self._selection_provider()

        if rect is None:
            screen = pygame.display.get_surface()
            sw = screen.get_width() if screen else 800
            sh = screen.get_height() if screen else 600
            # The panel is drawn through the app theme, whose factory composes
            # the display scale; raw design chrome would leave the panel smaller
            # than its painted rows at display scale != 1.
            ds = self._display_scale()
            pad = max(1, round(_PAD * ds))
            row_h = max(1, round(_ROW_H * ds))
            pw = min(round(600 * ds), sw - round(40 * ds))
            visible_rows = max(1, min(len(current_entries), _MAX_VISIBLE_ROWS))
            ph = pad * 2 + row_h * visible_rows
            rect = Rect((sw - pw) // 2, (sh - ph) // 2, pw, ph)
        self._open_rect = Rect(rect)

        # Results list
        pad = max(1, round(_PAD * self._display_scale()))
        list_rect = Rect(
            rect.x + pad,
            rect.y + pad,
            rect.width - pad * 2,
            rect.height - pad * 2,
        )
        selected_index = self._selected_index_for_entry_id(
            current_entries, selected_entry_id, entry_index_by_id
        )
        listview = _CommandPaletteListView(
            self._OWNER_ID + "_list",
            list_rect,
            items=list(current_items),
            row_height=_ROW_H,
            selected_index=selected_index,
        )
        self._open_listview = listview
        if 0 <= selected_index < listview.item_count():
            listview.scroll_to_item(selected_index)

        # Wire list selection → action + close
        def _on_select(idx: int, item: ListItem) -> None:
            entry = item.data
            if (
                isinstance(entry, CommandEntry)
                and str(entry.entry_id) == str(self._suppressed_select_entry_id or "")
            ):
                self._suppressed_select_entry_id = None
                return
            if (
                isinstance(entry, CommandEntry)
                and entry.render_kind == "window_toggle"
                and str(entry.entry_id) == str(self._suppressed_window_select_entry_id or "")
            ):
                self._suppressed_window_select_entry_id = None
                return
            suppressed_toggle = str(self._suppressed_command_toggle_select_entry_id or "")
            if (
                isinstance(entry, CommandEntry)
                and entry.render_kind == "command_toggle"
                and str(entry.entry_id) == suppressed_toggle
            ):
                self._suppressed_command_toggle_select_entry_id = None
                return
            suppressed_button = str(self._suppressed_command_button_select_entry_id or "")
            if (
                isinstance(entry, CommandEntry)
                and entry.render_kind == "command_button"
                and str(entry.entry_id) == suppressed_button
            ):
                self._suppressed_command_button_select_entry_id = None
                return
            if entry is not None and callable(self._entry_selected_callback):
                try:
                    self._entry_selected_callback(entry)
                except Exception:
                    pass
            self.hide()
            if entry is not None and callable(entry.action):
                try:
                    entry.action()
                except Exception:
                    pass
            if isinstance(entry, CommandEntry) and entry.render_kind == "window_toggle":
                entry.window_visible = not entry.window_visible

        def _activate_selected_without_close(idx: int) -> bool:
            if idx < 0 or idx >= listview.item_count():
                return False
            item = listview._items[idx]
            entry = item.data
            if not isinstance(entry, CommandEntry):
                return False
            handled = self._activate_entry(
                idx,
                entry,
                suppress_followup_select=False,
            )
            if handled:
                listview.selected_index = idx
                listview.scroll_to_item(idx)
            return handled

        listview._on_select = _on_select

        panel = _CommandPalettePanel(
            self._OWNER_ID + "_panel",
            rect,
            listview=listview,
            activate_without_close=_activate_selected_without_close,
        )

        panel.add(listview)

        self._handle = self._overlays.show(
            self._OWNER_ID,
            panel,
            dismiss_on_outside_click=True,
            dismiss_on_escape=True,
            dismiss_on_focus_lost=True,
            focus_owner_id=listview.control_id,
            on_dismiss=self._on_dismissed,
        )
        focus = getattr(app, "focus", None)
        if focus is not None and hasattr(focus, "set_focus"):
            self._previous_focus = getattr(focus, "focused_node", None)
            focus.set_focus(listview)
        return CommandPaletteHandle(self)

    def hide(self) -> None:
        """Close the palette if open."""
        self._overlays.hide(self._OWNER_ID)
        self._handle = None
        self._open_listview = None
        self._open_rect = None
        self._suppressed_select_entry_id = None
        self._suppressed_window_select_entry_id = None
        self._suppressed_command_toggle_select_entry_id = None
        self._suppressed_command_button_select_entry_id = None

    def try_activate_action_at(self, pos: tuple, *, suppress_followup_select: bool = True) -> bool:
        """Activate a palette entry under *pos* without closing the palette.

        ``suppress_followup_select`` is used by callers that may route the same
        physical click through both action-bind activation and list selection.
        Set it ``False`` when activation is triggered from a distinct input path
        (for example, a non-left-click action bind) so the next left-click
        selection behaves normally.
        """
        if not self.is_open or self._open_listview is None:
            return False
        listview = self._open_listview
        if not listview.rect.collidepoint(pos):
            return False
        # The palette list is drawn with the application theme: pass it so the row
        # hit resolves at the display scale (a themeless call stays in design space).
        theme = getattr(self._app, "theme", None)
        rel_y = pos[1] - listview.rect.y
        idx = listview._row_at_y(rel_y, theme)
        if idx < 0 or idx >= len(listview._items):
            return False
        item = listview._items[idx]
        entry = item.data
        if not isinstance(entry, CommandEntry):
            return False
        handled = self._activate_entry(
            idx, entry, suppress_followup_select=suppress_followup_select
        )
        if handled:
            listview.selected_index = idx
            listview.scroll_to_item(idx)
        return handled

    def bind_toggle_key(
        self,
        app: GuiApplication,
        key: int,
        *,
        scene: str | None = None,
        action_id: str = "command_palette_toggle",
        on_before_show: Callable[[], None] | None = None,
    ) -> None:
        """Bind *key* so it toggles this palette in the given scene(s).

        *scene* may be a single scene name, a list of scene names, or ``None``
        to bind globally (all scenes).  *action_id* is the internal action name
        registered with :attr:`~GuiApplication.actions`; override it only when
        multiple palettes share the same application.

        Example::

            palette.bind_toggle_key(app, pygame.K_F5, scene=["main", "editor"])
        """
        def _toggle(_event: object) -> bool:
            if callable(on_before_show):
                on_before_show()
            self.show(app)
            return True

        app.actions.register_action(action_id, _toggle)

        scenes = [scene] if isinstance(scene, str) else (scene or [None])
        for s in scenes:
            if s is None:
                app.actions.bind_key(key, action_id)
            else:
                app.actions.bind_key(key, action_id, scene=s)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_dismissed(self) -> None:
        previous_focus = self._previous_focus
        app = self._app
        focus = getattr(app, "focus", None) if app is not None else None
        current_focus = getattr(focus, "focused_node", None) if focus is not None else None
        if (
            focus is not None
            and hasattr(focus, "set_focus")
            and current_focus is self._open_listview
        ):
            focus.set_focus(previous_focus)
        self._handle = None
        self._open_listview = None
        self._open_rect = None
        self._previous_focus = None
        self._suppressed_select_entry_id = None
        self._suppressed_window_select_entry_id = None
        self._suppressed_command_toggle_select_entry_id = None
        self._suppressed_command_button_select_entry_id = None

    @staticmethod
    def _entry_is_visible_for_scene(entry: CommandEntry, app: GuiApplication | None) -> bool:
        entry_scene_name = str(getattr(entry, "scene_name", "") or "")
        if not entry_scene_name:
            return True
        if app is None:
            return False
        return entry_scene_name == str(getattr(app, "active_scene_name", "") or "")

    @staticmethod
    def _normalize_group_order(group_order: Sequence[str]) -> tuple[str, ...]:
        allowed = ("scenes", "windows", "custom")
        remaining = list(allowed)
        normalized: list[str] = []
        for item in tuple(group_order or ()):
            name = str(item).strip().casefold()
            if name in remaining:
                normalized.append(name)
                remaining.remove(name)
        normalized.extend(remaining)
        return tuple(normalized)

    @staticmethod
    def _selection_scene_key(app: GuiApplication) -> str:
        return str(getattr(app, "active_scene_name", "")).strip()

    def _selected_entry_id_for_scene(self, app: GuiApplication) -> str | None:
        scene_key = self._selection_scene_key(app)
        if not scene_key:
            return None
        return self._selected_entry_id_by_scene.get(scene_key)

    def _remember_selection_for_scene(self, app: GuiApplication, entry: CommandEntry) -> None:
        scene_key = self._selection_scene_key(app)
        if not scene_key:
            return
        self._selected_entry_id_by_scene[scene_key] = str(entry.entry_id)

    @staticmethod
    def _build_items(entries: list[CommandEntry]) -> list[ListItem]:
        return [
            ListItem(
                label=f"{e.category}: {e.title}" if e.category else e.title,
                value=e.entry_id,
                data=e,
            )
            for e in entries
        ]

    @staticmethod
    def _selected_index_for_entry_id(
        entries: list[CommandEntry],
        entry_id: str | None,
        entry_index_by_id: dict[str, int] | None = None,
    ) -> int:
        if not entry_id:
            return 0 if entries else -1
        if entry_index_by_id is not None:
            index = entry_index_by_id.get(str(entry_id))
            if index is not None:
                return index
        for index, entry in enumerate(entries):
            if str(entry.entry_id) == str(entry_id):
                return index
        return 0 if entries else -1
