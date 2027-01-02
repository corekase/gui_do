"""GuiApplication window mixin: window layout/tiling toggles, z-order
mutation, layout-drain close, raise, workspace queries and tiling.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from typing import Any

    from ..controls.base.ui_node import UiNode
    from ..controls.chrome.window_control import WindowControl
    from ..features.lifecycle.core import FeatureManager
    from ..layout.window_layout_handler import WindowLayoutHandler
    from .runtime_entries import _SceneRuntime
    from .scene import Scene


class _GuiApplicationWindowsMixin:
    """Window layout/tiling entry points (mixin for GuiApplication)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # GuiApplication owns the runtime attributes.
        _scenes: dict[str, _SceneRuntime]
        _active_scene_name: str
        scene: Scene
        window_tiling: WindowLayoutHandler
        features: FeatureManager

        def _scene_runtime(self, name: str) -> _SceneRuntime: ...

    def set_window_layout_enabled(
        self, enabled: bool, relayout: bool = True, scene_name: str | None = None
    ) -> None:
        tiling = (
            self._scenes[self._active_scene_name].window_tiling
            if scene_name is None
            else self._scene_runtime(scene_name).window_tiling
        )
        tiling.set_enabled(enabled, relayout=relayout)

    def is_window_layout_enabled(self, scene_name: str | None = None) -> bool:
        tiling = (
            self._scenes[self._active_scene_name].window_tiling
            if scene_name is None
            else self._scene_runtime(scene_name).window_tiling
        )
        return bool(getattr(tiling, "enabled", False))

    def toggle_window_layout_enabled(
        self, *, relayout: bool = True, scene_name: str | None = None
    ) -> bool:
        next_enabled = not self.is_window_layout_enabled(scene_name=scene_name)
        self.set_window_layout_enabled(
            next_enabled,
            relayout=bool(relayout and next_enabled),
            scene_name=scene_name,
        )
        return next_enabled

    def set_window_tiling_enabled(
        self, enabled: bool, relayout: bool = True, scene_name: str | None = None
    ) -> None:
        self.set_window_layout_enabled(enabled, relayout=relayout, scene_name=scene_name)

    def is_window_tiling_enabled(self, scene_name: str | None = None) -> bool:
        return self.is_window_layout_enabled(scene_name=scene_name)

    def toggle_window_tiling_enabled(
        self, *, relayout: bool = True, scene_name: str | None = None
    ) -> bool:
        return self.toggle_window_layout_enabled(relayout=relayout, scene_name=scene_name)

    def configure_window_tiling(
        self,
        *,
        gap: int | None = None,
        padding: int | None = None,
        avoid_task_panel: bool | None = None,
        auto_drain_enabled: bool | None = None,
        relayout: bool = True,
        scene_name: str | None = None,
    ) -> None:
        tiling = (
            self._scenes[self._active_scene_name].window_tiling
            if scene_name is None
            else self._scene_runtime(scene_name).window_tiling
        )
        tiling.configure(
            gap=gap,
            padding=padding,
            avoid_task_panel=avoid_task_panel,
            auto_drain_enabled=auto_drain_enabled,
            relayout=relayout,
        )

    def _mutate_window_z_order(
        self, window: UiNode, *, to_front: bool, scene_name: str | None = None
    ) -> tuple[object, bool]:
        parent = getattr(window, "parent", None)
        method_name = "_raise_window"
        reorder = getattr(parent, method_name, None) if to_front else None
        if not callable(reorder):
            parent_children = getattr(parent, "children", None)
            if isinstance(parent_children, list) and window in parent_children:
                parent_children.remove(window)
                if to_front:
                    parent_children.append(window)
                else:
                    parent_children.insert(0, window)
                return parent, True
            scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
            nodes = getattr(scene, "nodes", None)
            if not isinstance(nodes, list) or window not in nodes:
                return parent, False
            nodes.remove(window)
            if to_front:
                nodes.append(window)
            else:
                nodes.insert(0, window)
            return parent if parent is not None else scene, True
        reorder(window)
        return parent, True

    def _iter_window_presentations(self) -> Iterator[Any]:
        """Presentations that can manage feature windows (app-level + hosts)."""
        app_presentation = getattr(self, "window_presentation", None)
        if app_presentation is not None:
            yield app_presentation
        features = getattr(self, "features", None)
        feature_hosts = getattr(features, "_feature_hosts", None)
        if isinstance(feature_hosts, dict):
            for host in feature_hosts.values():
                presentation = getattr(host, "window_presentation", None)
                if presentation is not None and presentation is not app_presentation:
                    yield presentation

    def close_window_for_layout_drain(self, window: WindowControl) -> bool:
        """Close a task-bar window as part of automatic layout drain.

        Returns False for windows outside the shared window menu/task bar list;
        the layout handler skips those victims.
        """
        for presentation in self._iter_window_presentations():
            closer = getattr(presentation, "close_for_layout_drain", None)
            if not callable(closer):
                continue
            try:
                if closer(window):
                    return True
            except Exception:
                continue
        return False

    def raise_window(
        self, window: WindowControl, *, relayout: bool = True, scene_name: str | None = None
    ) -> bool:
        if window is None:
            return False
        tiling = (
            self._scenes[self._active_scene_name].window_tiling
            if scene_name is None
            else self._scene_runtime(scene_name).window_tiling
        )
        # Raising a window from another workspace switches to it first: the task
        # bar lists every window, so clicking one must bring its workspace up.
        workspace_of = getattr(tiling, "workspace_of", None)
        if callable(workspace_of) and bool(getattr(window, "_workspace_hidden", False)):
            set_workspace = getattr(tiling, "set_workspace", None)
            if callable(set_workspace):
                set_workspace(int(workspace_of(window)))
        parent, reordered = self._mutate_window_z_order(
            window, to_front=True, scene_name=scene_name
        )

        is_layout_enabled = bool(relayout) and self.is_window_layout_enabled(scene_name=scene_name)
        if is_layout_enabled:
            arrange_windows = getattr(tiling, "arrange_windows", None)
            if callable(arrange_windows):
                arrange_windows(raised_windows=(window,), focused_window=window, force=True)
                set_active = getattr(parent, "_set_active_window", None)
                if callable(set_active):
                    set_active(window)
                return True
        return bool(reordered)

    def current_workspace(self, scene_name: str | None = None) -> int:
        tiling = (
            self._scenes[self._active_scene_name].window_tiling
            if scene_name is None
            else self._scene_runtime(scene_name).window_tiling
        )
        return int(getattr(tiling, "current_workspace", 0))

    def switch_workspace(
        self, delta: int = 1, *, immediate: bool = False, scene_name: str | None = None
    ) -> int:
        """Cycle forwards/backwards through the available workspaces.

        The window layout handler has no workspace pagination (LAY-035:
        "there are no pages or workspaces"), so the available count is
        always one and cycling is the identity: the current workspace
        index is returned unchanged. Kept as a stable entry point for
        callers written against the earlier workspace API.
        """
        return self.current_workspace(scene_name=scene_name)

    def tile_windows(
        self,
        newly_visible: Iterable[WindowControl] | None = None,
        *,
        raised_windows: Iterable[WindowControl] | None = None,
        as_visibility_event: bool = False,
        force: bool = False,
        immediate: bool = False,
        immediate_windows: Iterable[WindowControl] | None = None,
    ) -> None:
        if as_visibility_event and not force and newly_visible is None and raised_windows is None:
            snapshot_fn = getattr(self.window_tiling, "visible_windows_snapshot", None)
            if callable(snapshot_fn):
                newly_visible = snapshot_fn()
        if force and raised_windows is None and newly_visible is None:
            snapshot_fn = getattr(self.window_tiling, "visible_windows_snapshot", None)
            if callable(snapshot_fn):
                visible_windows = tuple(snapshot_fn())
                if visible_windows:
                    # Keep explicit tile-now consistent with the most recent
                    # graph z-order intent by promoting the current top window.
                    raised_windows = (visible_windows[-1],)
        if not force and not self.is_window_layout_enabled():
            return
        self.window_tiling.arrange_windows(
            newly_visible=newly_visible,
            raised_windows=raised_windows,
            immediate=bool(immediate),
            immediate_windows=immediate_windows,
            force=bool(force),
            preserve_existing_rows=bool(as_visibility_event),
            as_visibility_event=bool(as_visibility_event),
        )
