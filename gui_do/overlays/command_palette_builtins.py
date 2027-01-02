"""Built-in palette entry seam: scene/window/custom collection and toggling mixin."""
from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from .command_palette_models import CommandEntry

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from ..app.gui_application import GuiApplication
    from ..controls.base.ui_node import UiNode
    from .command_palette_manager import _WindowPresentation

class _CommandPaletteBuiltinsMixin:
    """Collect built-in scene/window/custom entries and toggle builtin windows
    (mixin for CommandPaletteManager).
"""

    if TYPE_CHECKING:
        # Manager state this seam reads — declared for the type checker;
        # CommandPaletteManager owns the runtime attributes.
        _include_scene_entries: bool
        _include_window_entries: bool
        _group_order: tuple[str, ...]
        _custom_entries_provider: Callable[..., Sequence[CommandEntry]] | None
        _window_presentation: _WindowPresentation | None

        def clear(self) -> None: ...

        def register(self, entry: CommandEntry) -> None: ...

        @staticmethod
        def _selection_scene_key(app: GuiApplication) -> str: ...

    def _register_configured_builtin_entries(
        self,
        app: GuiApplication,
        *,
        on_scene_selected: Callable[[str], None] | None = None,
    ) -> None:
        self.clear()

        grouped_entries: dict[str, list[CommandEntry]] = {
            "scenes": self._collect_builtin_scene_entries(app, on_scene_selected=on_scene_selected)
            if self._include_scene_entries
            else [],
            "windows": self._collect_builtin_window_entries(app)
            if self._include_window_entries
            else [],
            "custom": self._collect_custom_entries(app),
        }
        for group_name in self._group_order:
            for entry in grouped_entries.get(group_name, ()):
                self.register(entry)

    def _make_scene_entry_action(
        self,
        app: GuiApplication,
        scene_name: str,
        on_scene_selected: Callable[[str], None] | None,
    ) -> Callable[[], None]:
        """Bind one scene entry's action to its scene name (closure factory)."""

        def _action() -> None:
            self._select_builtin_scene(app, scene_name, on_scene_selected)

        return _action

    def _make_window_entry_action(self, app: GuiApplication, window: UiNode) -> Callable[[], None]:
        """Bind one window entry's toggle action to its window (closure factory)."""

        def _action() -> None:
            self._toggle_builtin_window(app, window)

        return _action

    def _collect_builtin_scene_entries(
        self,
        app: GuiApplication,
        *,
        on_scene_selected: Callable[[str], None] | None = None,
    ) -> list[CommandEntry]:
        entries: list[CommandEntry] = []
        scene_pretty_name_fn = getattr(app, "scene_pretty_name", None)
        for scene_name in self._allowed_builtin_scene_names(app):
            pretty_name = str(scene_name)
            if callable(scene_pretty_name_fn):
                pretty_name = str(scene_pretty_name_fn(scene_name))
            entries.append(
                CommandEntry(
                    entry_id=f"scene:{scene_name}",
                    title=pretty_name,
                    action=self._make_scene_entry_action(app, scene_name, on_scene_selected),
                    category="Scenes",
                )
            )
        return entries

    def _collect_builtin_window_entries(self, app: GuiApplication) -> list[CommandEntry]:
        entries: list[CommandEntry] = []
        scene_key = self._selection_scene_key(app)
        windows = self._ordered_builtin_windows(app)
        for window in windows:
            control_id = str(getattr(window, "control_id", ""))
            window_title = str(getattr(window, "title", "") or control_id or "Window")
            entries.append(
                CommandEntry(
                    entry_id=f"window:{scene_key}:{control_id}",
                    title=window_title,
                    action=self._make_window_entry_action(app, window),
                    category="Windows",
                    render_kind="window_toggle",
                    window_visible=bool(getattr(window, "visible", False)),
                )
            )
        return entries

    def _ordered_builtin_windows(self, app: GuiApplication) -> list[UiNode]:
        active_scene = self._selection_scene_key(app)
        active_scene_windows = self._active_scene_window_set(app)
        presentation = self._window_presentation
        presentation_menu_windows = getattr(presentation, "menu_windows", None)
        if callable(presentation_menu_windows):
            try:
                pairs = tuple(
                    presentation_menu_windows(
                        scene_name=active_scene if active_scene else None
                    )
                    or ()
                )
            except Exception:
                pairs = None
            if pairs is not None:
                return [window for _binding, window in pairs]

        if presentation is not None and hasattr(presentation, "bindings"):
            bindings = tuple(presentation.bindings() or ())
            sorted_bindings = sorted(
                bindings,
                key=lambda b: (
                    10_000
                    if (slot := getattr(b, "task_panel_slot_index", None)) is None
                    else int(slot),
                    str(getattr(b, "key", "")),
                ),
            )
            ordered: list[UiNode] = []
            for binding in sorted_bindings:
                key = str(getattr(binding, "key", ""))
                window: UiNode | None = None
                get_window = getattr(presentation, "get_window", None)
                if callable(get_window) and key:
                    window = get_window(key)
                if window is None:
                    continue
                if active_scene_windows is not None and window not in active_scene_windows:
                    continue
                window_scene = str(getattr(window, "scene_name", "") or "")
                if active_scene and window_scene and window_scene != active_scene:
                    continue
                ordered.append(window)
            if ordered:
                return ordered

        windows = []
        scene = getattr(app, "scene", None)
        walk_nodes = getattr(scene, "_walk_nodes", None)
        if callable(walk_nodes):
            for node in walk_nodes():
                is_window = getattr(node, "is_window", None)
                if callable(is_window) and is_window():
                    windows.append(node)
        windows.sort(key=self._window_sort_key)
        return windows

    @staticmethod
    def _active_scene_window_set(app: GuiApplication) -> set[object] | None:
        scene = getattr(app, "scene", None)
        walk_nodes = getattr(scene, "_walk_nodes", None)
        if not callable(walk_nodes):
            return None
        scene_windows: set[object] = set()
        for node in walk_nodes():
            is_window = getattr(node, "is_window", None)
            if callable(is_window) and is_window():
                scene_windows.add(node)
        return scene_windows

    def _collect_custom_entries(self, app: GuiApplication) -> list[CommandEntry]:
        provider = self._custom_entries_provider
        if not callable(provider):
            return []
        entries: Sequence[CommandEntry] | None = None
        try:
            entries = provider(app)
        except TypeError:
            entries = provider()
        except Exception:
            return []
        if entries is None:
            return []
        return [entry for entry in tuple(entries) if isinstance(entry, CommandEntry)]

    @staticmethod
    def _allowed_builtin_scene_names(app: GuiApplication) -> list[str]:
        scene_names_fn = getattr(app, "scene_names", None)
        if not callable(scene_names_fn):
            return []
        active = str(getattr(app, "active_scene_name", ""))
        names = [str(name) for name in scene_names_fn()]
        features = getattr(app, "features", None)
        feature_map = getattr(features, "_features", None)
        if feature_map is None or not hasattr(feature_map, "values"):
            return [name for name in names if name != active]

        scene_counts: Counter[str] = Counter()
        for feature in feature_map.values():
            scene_name = getattr(feature, "scene_name", None)
            if isinstance(scene_name, str) and scene_name:
                scene_counts[scene_name] += 1

        allowed: list[str] = []
        for name in names:
            if name == active:
                continue
            if scene_counts and scene_counts.get(name, 0) <= 0:
                continue
            allowed.append(name)
        return allowed

    @staticmethod
    def _select_builtin_scene(
        app: GuiApplication,
        scene_name: str,
        on_scene_selected: Callable[[str], None] | None,
    ) -> None:
        if on_scene_selected is not None:
            on_scene_selected(scene_name)
            return
        switch_scene = getattr(app, "switch_scene", None)
        if callable(switch_scene):
            switch_scene(scene_name)

    def _toggle_builtin_window(self, app: GuiApplication, window: UiNode) -> None:
        # Route through the user's presentation model when one is connected so
        # that task panel toggle buttons and tile_windows stay in sync.
        if (
            self._window_presentation is not None
            and self._window_presentation.toggle_window(window)
        ):
            return
        next_visible = not bool(getattr(window, "visible", False))
        setter = self._resolve_builtin_visibility_setter(app, window)
        if setter is not None:
            setter(next_visible)
            return
        if next_visible:
            raise_window = getattr(app, "raise_window", None)
            if callable(raise_window):
                raise_window(window, relayout=False)
        window.visible = next_visible
        tile_windows = getattr(app, "tile_windows", None)
        if callable(tile_windows):
            if next_visible:
                tile_windows(
                    newly_visible=(window,), raised_windows=(window,), as_visibility_event=True
                )
            else:
                try:
                    tile_windows(as_visibility_event=True, force=True)
                except TypeError:
                    tile_windows()

    @staticmethod
    def _resolve_builtin_visibility_setter(
        app: GuiApplication, window: object
    ) -> Callable[[bool], None] | None:
        control_id = str(getattr(window, "control_id", "")).strip()
        if not control_id.endswith("_window"):
            return None
        window_key = control_id[: -len("_window")]
        if not window_key:
            return None
        method_name = f"set_{window_key}_window_visible"

        app_method = getattr(app, method_name, None)
        if callable(app_method):
            return app_method

        features = getattr(app, "features", None)
        feature_hosts = getattr(features, "_feature_hosts", None)
        if isinstance(feature_hosts, dict):
            for host in feature_hosts.values():
                host_method = getattr(host, method_name, None)
                if callable(host_method):
                    return host_method
        return None

    @staticmethod
    def _window_sort_key(window: object) -> tuple[str, str]:
        control_id = str(getattr(window, "control_id", "")).strip()
        title = str(getattr(window, "title", "")).strip()
        if control_id:
            return ("0", control_id.casefold())
        if title:
            return ("1", title.casefold())
        return ("2", str(id(window)))
