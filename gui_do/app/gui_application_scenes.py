"""GuiApplication scene mixin: scene registry, scene-runtime creation,
scene chrome normalization, scene switching and scheduler activity sync.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pygame
from pygame import Rect

from ..graphics.built_in_factory import BuiltInGraphicsFactory
from ..layout.window_layout_handler import WindowLayoutHandler
from ..overlays.drag_drop_manager import DragDropManager
from ..overlays.overlay_manager import OverlayManager
from ..scheduling.task_scheduler import TaskScheduler
from ..scheduling.timers import Timers
from ..scheduling.tween_manager import TweenManager
from ..telemetry.telemetry import telemetry_collector
from ..theme.color_theme import ColorTheme
from .error_handling import logical_error, report_nonfatal_error
from .runtime_entries import _SceneRuntime
from .scene import Scene

if TYPE_CHECKING:
    from ..controls.base.ui_node import UiNode
    from ..controls.display.label_control import LabelControl
    from ..data.invalidation import InvalidationTracker
    from ..focus.task_panel_focus_manager import TaskPanelFocusManager
    from ..overlays.toast_manager import ToastManager
    from ..theme.font_role_registry import FontRoleRegistry
    from .gui_application import GuiApplication
    from .virtual_resolution import VirtualResolution


class _GuiApplicationScenesMixin:
    """Scene registry, runtime creation, chrome normalization and scene
    switching (mixin for GuiApplication)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # GuiApplication owns the runtime attributes.
        surface: pygame.Surface
        scene: Scene
        _scenes: dict[str, _SceneRuntime]
        _scene_pretty_names: dict[str, str]
        _active_scene_name: str
        font_roles: FontRoleRegistry | None
        virtual_resolution: VirtualResolution
        task_panel_focus: TaskPanelFocusManager
        toasts: ToastManager
        invalidation: InvalidationTracker
        overlay: OverlayManager
        drag_drop: DragDropManager
        window_tiling: WindowLayoutHandler
        theme: ColorTheme
        graphics_factory: BuiltInGraphicsFactory
        scheduler: TaskScheduler
        timers: Timers
        tweens: TweenManager
        _logical_pointer_pos: tuple[int, int]

        def _compute_scheduler_dispatch_budget_ms(self, dt_seconds: float) -> float: ...

        def _apply_screen_lifecycle_chain(self) -> None: ...

    def add(self, node: UiNode, scene_name: str | None = None) -> UiNode:
        """Add a root node to the application scene."""
        target_scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        self._normalize_scene_chrome_node(node, target_scene)
        self._validate_window_size_for_scene(node, scene_name=scene_name)
        return target_scene.add(node)

    def _validate_window_size_for_scene(
        self, node: UiNode, *, scene_name: str | None = None
    ) -> None:
        if not bool(getattr(node, "is_window", lambda: False)()):
            return
        rect = getattr(node, "rect", None)
        if rect is None:
            return
        bounded = self.bounded_area_rect(scene_name=scene_name)
        if int(rect.width) <= int(bounded.width) and int(rect.height) <= int(bounded.height):
            return
        raise logical_error(
            "Window area is too large to fit within available screen area",
            subsystem="gui.application",
            operation="GuiApplication.add",
            details={
                "window_width": int(rect.width),
                "window_height": int(rect.height),
                "bounded_width": int(bounded.width),
                "bounded_height": int(bounded.height),
                "scene_name": self._active_scene_name if scene_name is None else str(scene_name),
            },
            source_skip_frames=1,
        )

    @staticmethod
    def _is_node_in_window_scope(node: UiNode) -> bool:
        current = getattr(node, "parent", None)
        while current is not None:
            if current.is_window():
                return True
            current = current.parent
        return False

    def _scene_menu_bar_node(self, scene: Scene) -> UiNode | None:
        for node in scene._walk_nodes():
            if node.is_menu_bar() and not self._is_node_in_window_scope(node):
                return node
        return None

    def _scene_task_panel_node(self, scene: Scene) -> UiNode | None:
        for node in scene._walk_nodes():
            if node.is_task_panel() and not self._is_node_in_window_scope(node):
                return node
        return None

    def _normalize_scene_chrome_node(self, node: UiNode, scene: Scene) -> None:
        screen_rect = self.surface.get_rect()

        if node.is_menu_bar():
            existing = self._scene_menu_bar_node(scene)
            if existing is not None and existing is not node:
                raise logical_error(
                    "can only have one menu bar in this scope",
                    subsystem="gui.application",
                    operation="GuiApplication.add",
                    details={"scene": self._active_scene_name, "existing": existing.control_id},
                    source_skip_frames=1,
                )
            bar_height = int(node.rect.height)
            preferred_height = getattr(node.__class__, "preferred_height", None)
            if callable(preferred_height):
                try:
                    bar_height = int(preferred_height(self.virtual_resolution.scale_factor))
                except TypeError:
                    # Custom chrome nodes may declare preferred_height() with no
                    # scale parameter; fall back to the unscaled design height.
                    bar_height = int(preferred_height())
            node.set_rect(Rect(0, 0, int(screen_rect.width), max(1, bar_height)))

        if node.is_task_panel():
            existing = self._scene_task_panel_node(scene)
            if existing is not None and existing is not node:
                raise logical_error(
                    "can only have one task panel in this scope",
                    subsystem="gui.application",
                    operation="GuiApplication.add",
                    details={"scene": self._active_scene_name, "existing": existing.control_id},
                    source_skip_frames=1,
                )
            if hasattr(node, "dock_bottom"):
                node.dock_bottom = True
            panel_height = max(1, int(node.rect.height))
            node.set_rect(
                Rect(
                    0,
                    int(screen_rect.height) - panel_height,
                    int(screen_rect.width),
                    panel_height,
                )
            )

    def scene_menu_bar_height(self, scene_name: str | None = None) -> int:
        target_scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        menu_bar = self._scene_menu_bar_node(target_scene)
        if menu_bar is None or not menu_bar.visible or not menu_bar.enabled:
            return 0
        return max(0, int(menu_bar.rect.height))

    def scene_task_panel_height(self, scene_name: str | None = None) -> int:
        target_scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        task_panel = self._scene_task_panel_node(target_scene)
        if task_panel is None or not task_panel.visible or not task_panel.enabled:
            return 0
        reserved_height = getattr(task_panel, "reserved_height", None)
        if callable(reserved_height):
            return max(0, int(reserved_height()))
        return max(0, int(task_panel.rect.height))

    def bounded_area_rect(self, scene_name: str | None = None) -> Rect:
        """Return full-width screen area excluding scene menu/task panel chrome."""
        screen_rect = self.surface.get_rect()
        top_reserved = self.scene_menu_bar_height(scene_name)
        bottom_reserved = self.scene_task_panel_height(scene_name)
        bounded_height = max(0, int(screen_rect.height) - int(top_reserved) - int(bottom_reserved))
        return Rect(0, int(top_reserved), int(screen_rect.width), int(bounded_height))

    def style_label(self, label: LabelControl, size: int = 16, role: str = "body") -> LabelControl:
        """Apply consistent demo-friendly defaults to a label-like control."""
        label.font_role = str(role)
        label.font_size = int(size)
        return label

    def create_scene(self, name: str, *, pretty_name: str | None = None) -> Scene:
        runtime = self._scene_runtime(name)
        if pretty_name is not None:
            normalized = str(pretty_name).strip()
            self._scene_pretty_names[name] = normalized if normalized else name
        elif name not in self._scene_pretty_names:
            self._scene_pretty_names[name] = name
        # --- Automatically apply all font roles for this scene if a registry exists ---
        if self.font_roles is not None:
            try:
                self.font_roles.apply(cast("GuiApplication", self), scene_name=name)
            except Exception:
                pass  # Don't block scene creation if font role registration fails
        return runtime.scene

    def switch_scene(self, name: str) -> None:
        collector = telemetry_collector()
        runtime = self._scenes.get(name)
        if runtime is None:
            raise logical_error(
                f"unknown scene: {name}",
                subsystem="gui.application",
                operation="GuiApplication.switch_scene",
                exc_type=ValueError,
                details={"scene_name": name},
                source_skip_frames=1,
            )
        with collector.span("gui_application", "switch_scene", metadata={"scene_name": str(name)}):
            overlay = getattr(self, "overlay", None)
            has_overlay = getattr(overlay, "has_overlay", None)
            hide_overlay = getattr(overlay, "hide", None)
            if (
                callable(has_overlay)
                and callable(hide_overlay)
                and has_overlay("__command_palette__")
            ):
                hide_overlay("__command_palette__")
            outgoing_scene = self.scene
            if self.task_panel_focus.is_active:
                # Exit task-panel focus mode before swapping runtime references so
                # remembered scope and hover teardown apply to the outgoing scene.
                self.task_panel_focus.exit(outgoing_scene, cast("GuiApplication", self))
            self._reconcile_task_panel_hover_state(outgoing_scene, force_idle=True)
            self._snap_autohide_task_panels_lowered(outgoing_scene)
            self.toasts.suspend_for_scene(self._active_scene_name)
            self._active_scene_name = name
            self._sync_scene_scheduler_activity(name)
            self.scene = runtime.scene
            self.scheduler = runtime.scheduler
            self.timers = runtime.timers
            self.tweens = runtime.tweens
            if self.overlay is not runtime.overlay:
                self.overlay.hide_all()
            self.overlay = runtime.overlay
            self.drag_drop = runtime.drag_drop
            self.window_tiling = runtime.window_tiling
            self.theme = runtime.theme
            self.graphics_factory = runtime.graphics_factory
            # Re-wire the global invalidation tracker into the incoming scene so
            # that all nodes registered to it emit dirty rects on invalidate().
            self.scene.set_invalidation_tracker(self.invalidation)
            # --- Automatically apply all font roles for this scene if a registry exists ---
            if self.font_roles is not None:
                try:
                    self.font_roles.apply(cast("GuiApplication", self), scene_name=name)
                except Exception:
                    pass  # Don't block scene switch if font role registration fails
            self.toasts.restore_for_scene(name)
            self._reconcile_task_panel_hover_state(
                self.scene, pointer_pos=self._logical_pointer_pos
            )
            self._apply_screen_lifecycle_chain()

    def _reconcile_task_panel_hover_state(
        self,
        scene: Scene,
        *,
        pointer_pos: tuple[int, int] | None = None,
        force_idle: bool = False,
    ) -> None:
        if scene is None:
            return
        probe = None
        if not force_idle and isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
            probe = (int(pointer_pos[0]), int(pointer_pos[1]))
        for node in scene._walk_nodes():
            if not node.is_task_panel():
                continue
            wants_hover = False
            if probe is not None and node.visible and node.enabled:
                wants_hover = bool(node.rect.collidepoint(probe))
            node.reconcile_hover(wants_hover)
            # Walk the subtree inline (BFS) without materializing a result list.
            queue = list(node.children)
            i = 0
            while i < len(queue):
                child = queue[i]
                i += 1
                child_wants_hover = False
                if probe is not None and child.visible and child.enabled:
                    child_wants_hover = bool(child.rect.collidepoint(probe))
                child.reconcile_hover(child_wants_hover)
                if child.children:
                    queue.extend(child.children)

    def _reconcile_scene_hover_state(
        self,
        scene: Scene,
        *,
        pointer_pos: tuple[int, int] | None = None,
        force_idle: bool = False,
    ) -> None:
        """Normalize scene-wide hover flags for all nodes.

        Used by top-layer input consumers (for example toasts) to keep
        underlying controls from retaining stale hover visuals when pointer
        events are intentionally intercepted before scene dispatch.
        """
        if scene is None:
            return
        probe = None
        if not force_idle and isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
            probe = (int(pointer_pos[0]), int(pointer_pos[1]))
        for node in scene._walk_nodes():
            wants_hover = False
            if probe is not None and node.visible and node.enabled:
                wants_hover = bool(node.rect.collidepoint(probe))
            node.reconcile_hover(wants_hover)

    def _snap_autohide_task_panels_lowered(self, scene: Scene | None) -> None:
        """Snap every autohide task panel in *scene* to its fully-lowered position.

        Called during scene transitions so a raised autohide panel does not
        visually linger mid-slide when the incoming scene is displayed.
        """
        if scene is None:
            return
        for node in scene._walk_nodes():
            if node.is_task_panel() and getattr(node, "auto_hide", False):
                snap = getattr(node, "snap_to_lowered", None)
                if callable(snap):
                    snap()

    @property
    def active_scene_name(self) -> str:
        return self._active_scene_name

    def scene_names(self) -> list:
        """Return a list of all registered scene names (including the active one)."""
        return list(self._scenes.keys())

    def scene_pretty_name(self, name: str) -> str:
        """Return display-friendly scene label for *name*."""
        return str(self._scene_pretty_names.get(name, name))

    def has_scene(self, name: str) -> bool:
        """Return True when a scene with *name* has been registered or accessed."""
        return name in self._scenes

    def remove_scene(self, name: str) -> bool:
        """Remove a non-active scene and shut down its scheduler.

        Returns False if the scene does not exist or is the currently active scene
        (active scenes cannot be removed).
        """
        if name not in self._scenes:
            return False
        if name == self._active_scene_name:
            return False
        runtime = self._scenes.pop(name)
        try:
            runtime.scheduler.shutdown()
        except Exception as exc:
            report_nonfatal_error(
                "scene scheduler shutdown failed during remove_scene",
                kind="logical",
                subsystem="gui.application",
                operation="GuiApplication.remove_scene",
                cause=exc,
                details={"scene_name": name},
                source_skip_frames=1,
            )
        self.toasts.discard_scene_state(name)
        return True

    def get_scene_scheduler(self, name: str) -> TaskScheduler:
        return self._scene_runtime(name).scheduler

    def _create_scene_runtime(self) -> _SceneRuntime:
        scene = Scene()
        # Always use the global font_roles registry for every scene
        theme = ColorTheme()
        # The display scale is the base of every scale channel: chrome metrics
        # resolve through the factory, fonts through the font manager, and
        # window zoom composes on top via ``theme.scaled(ratio)``.
        display_scale = self.virtual_resolution.scale_factor
        theme.display_scale = display_scale
        factory = BuiltInGraphicsFactory(theme, scale=display_scale)
        theme.graphics_factory = factory
        # Stamp the display scale onto the scene so every node that joins it
        # (and its subtree) inherits the virtual -> physical mapping. Controls
        # with a resolution-independent drawing space (CanvasControl) derive
        # their virtual dimensions from it.
        scene.set_display_scale(display_scale)
        pristine = pygame.Surface(self.surface.get_size())
        pristine.fill((0, 0, 0))
        scheduler = TaskScheduler(max_workers=TaskScheduler.recommended_worker_count())
        # Seed with the nominal 60 FPS frame budget; update() recalculates per-frame.
        scheduler.set_message_dispatch_time_budget_ms(
            self._compute_scheduler_dispatch_budget_ms(1.0 / 60.0)
        )
        return _SceneRuntime(
            scene=scene,
            scheduler=scheduler,
            timers=Timers(),
            theme=theme,
            graphics_factory=factory,
            window_tiling=WindowLayoutHandler(cast("GuiApplication", self), scene=scene),
            tweens=TweenManager(),
            overlay=OverlayManager(),
            drag_drop=DragDropManager(),
            screen_pristine=pristine,
            screen_pristine_scaled=None,
            screen_pristine_scaled_size=(0, 0),
            scene_auto_suspended=set(),
        )

    def _scene_runtime(self, name: str) -> _SceneRuntime:
        runtime = self._scenes.get(name)
        if runtime is None:
            runtime = self._create_scene_runtime()
            self._scenes[name] = runtime
            self._scene_pretty_names.setdefault(name, name)
        return runtime

    def _sync_scene_scheduler_activity(self, active_scene_name: str) -> None:
        for scene_name, runtime in self._scenes.items():
            scheduler = runtime.scheduler
            auto_suspended = runtime.scene_auto_suspended
            if scene_name == active_scene_name:
                scheduler.set_execution_paused(False)
                if auto_suspended:
                    scheduler.resume_tasks(*tuple(auto_suspended))
                    auto_suspended.clear()
                continue

            scheduler.set_execution_paused(True)
            before = set(scheduler.read_suspended())
            scheduler.suspend_all()
            after = set(scheduler.read_suspended())
            auto_suspended.update(after.difference(before))
