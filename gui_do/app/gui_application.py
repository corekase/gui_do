import pygame
from collections import deque
from pathlib import Path
from dataclasses import replace
import os
from time import perf_counter
from typing import Optional
from collections.abc import Callable
from pygame import Rect

from ..events.gui_event import EventType
from ..events.input_processing import EventManager, InputState
from ..events.pointer_capture import PointerCapture
from ..events.keyboard_manager import KeyboardManager
from ..focus.focus_manager import FocusManager
from ..actions.action_manager import ActionManager
from ..events.event_bus import EventBus
from ..data.invalidation import InvalidationTracker
from . import view_transform
from .scene import Scene
from .renderer import Renderer
from .frame_governor import FrameQualityGovernor
from .first_frame_profiler import first_frame_profiler
from ..telemetry.telemetry import configure_telemetry
from ..telemetry.telemetry import telemetry_collector
from ..graphics.built_in_factory import BuiltInGraphicsFactory
from ..graphics import load_pristine_surface
from ..graphics.frame_quality import begin_animation_frame
from ..graphics.window_effect_scratch_pad import WindowEffectScratchPad
from ..focus.focus_visualizer import FocusVisualizer
from ..focus.window_focus_manager import WindowFocusManager
from ..focus.task_panel_focus_manager import TaskPanelFocusManager
from ..scheduling.task_scheduler import TaskScheduler
from ..scheduling.timers import Timers
from ..layout.anchor_layout import AnchorLayout
from ..layout.window_layout_handler import WindowLayoutHandler
from ..theme.color_theme import ColorTheme
from ..features.feature_lifecycle import FeatureManager
from .error_handling import logical_error, report_nonfatal_error
from .input_event_kinds import LOGICALIZE_KINDS, POINTER_EVENT_KINDS
from .runtime_entries import _FallthroughEntry, _SceneRuntime, _ScreenLifecycleEntry
from ..scheduling.tween_manager import TweenManager
from ..overlays.overlay_manager import OverlayManager
from ..overlays.toast_manager import ToastManager
from ..overlays.dialog_manager import DialogManager
from ..overlays.drag_drop_manager import DragDropManager
from ..persistence.workspace_persistence import WorkspacePersistenceManager, DEFAULT_WORKSPACE_STATE_PATH

class GuiApplication:
    """Application runtime coordinator for scene, input, capture, and rendering."""

    _SCHEDULER_DISPATCH_BUDGET_FRACTION = 0.10
    _SCHEDULER_DISPATCH_BUDGET_MIN_MS = 0.35
    _SCHEDULER_DISPATCH_BUDGET_MAX_MS = 2.5
    _DEFERRED_PREWARM_BUDGET_FRACTION = 0.02
    _DEFERRED_PREWARM_BUDGET_MIN_MS = 0.10
    _DEFERRED_PREWARM_BUDGET_MAX_MS = 0.35
    _DEFERRED_PREWARM_MAX_STEPS_PER_FRAME = 1

    def __init__(self, surface: pygame.Surface, font_roles=None) -> None:
        self.surface = surface
        self.font_roles = font_roles
        self.input_state = InputState()
        self.event_manager = EventManager()
        self.pointer_capture = PointerCapture()
        self.keyboard = KeyboardManager()
        self.focus_visualizer = FocusVisualizer(self)
        self.focus = FocusManager()
        self.focus.add_focus_change_listener(self._on_focus_changed)
        self.window_focus = WindowFocusManager()
        self.task_panel_focus = TaskPanelFocusManager()
        self._last_active_window = None
        self.actions = ActionManager()
        self.frame_governor = FrameQualityGovernor()
        quality_mode = os.environ.get("GUI_DO_ANIMATION_QUALITY", "").strip()
        if quality_mode:
            try:
                self.frame_governor.configure(mode=quality_mode)
            except ValueError:
                pass

        self.events = EventBus()
        self.invalidation = InvalidationTracker()
        self._scenes = {"default": self._create_scene_runtime()}
        self._scene_pretty_names = {"default": "default"}
        self._active_scene_name = "default"
        active_runtime = self._scenes[self._active_scene_name]
        self.scene = active_runtime.scene
        self.renderer = Renderer()
        self.scheduler = active_runtime.scheduler
        self.timers = active_runtime.timers
        self.tweens = active_runtime.tweens
        self.overlay = active_runtime.overlay
        self.drag_drop = active_runtime.drag_drop
        self.layout = AnchorLayout()
        self.window_tiling = active_runtime.window_tiling
        self.theme = active_runtime.theme
        self.graphics_factory = active_runtime.graphics_factory
        self.features = FeatureManager(self)
        self.toasts = ToastManager(self.surface.get_rect())
        self.events.subscribe("toast", self.toasts.on_event_bus_message)
        self.running = True
        self._logical_pointer_pos = (0, 0)
        self._last_dispatched_pointer_pos = self._logical_pointer_pos
        self._pending_warp_target = None
        self._pending_warp_ignore_budget = 0
        self.mouse_point_locked = False
        self.lock_point_pos = None
        self.locking_object = None
        self.lock_area = None
        self._point_lock_recenter_rect = self._build_point_lock_recenter_rect()
        self._lock_point_last_raw_pos = None
        # Set when the pointer is warped back to the lock point; the motion
        # event pygame emits for that warp is not user movement.
        self._lock_point_warp_pending = False
        # Recentering the physical pointer is expensive and pygame reports the
        # warp as mouse motion, which leaks into locked drags (visible jump when
        # the pointer reaches the inner 80% box). Locked drags read relative
        # deltas, so the warp is unnecessary: off by default.
        self.lock_point_recenter_enabled = False
        self._cursor_assets = {}
        self._active_cursor_name = None
        self._screen_preamble: Callable[[], None] | None = None
        self._screen_event_handler: Callable[[object], bool] | None = None
        self._screen_postamble: Callable[[], None] | None = None
        self._screen_lifecycle_base = _ScreenLifecycleEntry()
        self._screen_lifecycle_layers: list[_ScreenLifecycleEntry] = []
        self._screen_lifecycle_next_layer_id = 1
        self._screen_lifecycle_active = False
        self._fallthrough_handlers: list[_FallthroughEntry] = []
        self._fallthrough_next_id = 1
        self._init_cursor_system()
        self.configure_first_frame_profiling(enabled=os.getenv("GUI_DO_PROFILE_FIRST_OPEN", "").strip().lower() in {"1", "true", "yes", "on"})
        self._sync_scene_scheduler_activity(self._active_scene_name)
        self._dialogs: DialogManager | None = None
        self._scheduler_backlog_ema: float = 0.0
        # Wire the invalidation tracker into the initial active scene so that
        # per-control invalidate() calls register dirty rects immediately.
        self.invalidation.set_screen_size(self.surface.get_size())
        self.scene.set_invalidation_tracker(self.invalidation)

    @property
    def _draw_window_content_only(self, window, surface: pygame.Surface, theme: "ColorTheme") -> None:
        children = list(getattr(window, "children", ()) or ())
        if not children:
            draw = getattr(window, "draw", None)
            if callable(draw):
                draw(surface, theme)
            return

        previous_clip = surface.get_clip()
        content_rect_fn = getattr(window, "content_rect", None)
        if callable(content_rect_fn):
            clip_rect = previous_clip.clip(content_rect_fn())
            surface.set_clip(clip_rect)
        try:
            for child in children:
                if not bool(getattr(child, "visible", False)):
                    continue
                draw = getattr(child, "draw", None)
                if callable(draw):
                    draw(surface, theme)
        finally:
            surface.set_clip(previous_clip)

    def _on_focus_changed(self, _previous, current) -> None:
        focused_id = current.control_id if current is not None else None
        dismissed = self.overlay.dismiss_for_focus(focused_id)
        if dismissed:
            self.invalidation.invalidate_all()

    def _should_restore_active_window_focus(self, active_window) -> bool:
        if active_window is None:
            return False
        overlay = getattr(self, "overlay", None)
        has_overlay = getattr(overlay, "has_overlay", None)
        if callable(has_overlay) and has_overlay("__command_palette__"):
            return False
        return True

    @property
    def dialogs(self) -> "DialogManager":
        """Per-application dialog manager (lazy-initialised)."""
        if self._dialogs is None:
            self._dialogs = DialogManager(self)
        return self._dialogs

    def add(self, node, scene_name: str | None = None):
        """Add a root node to the application scene."""
        target_scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        self._normalize_scene_chrome_node(node, target_scene)
        self._validate_window_size_for_scene(node, scene_name=scene_name)
        return target_scene.add(node)

    def _validate_window_size_for_scene(self, node, *, scene_name: str | None = None) -> None:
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
    def _is_node_in_window_scope(node) -> bool:
        current = getattr(node, "parent", None)
        while current is not None:
            if current.is_window():
                return True
            current = current.parent
        return False

    def _scene_menu_bar_node(self, scene: Scene):
        for node in scene._walk_nodes():
            if node.is_menu_bar() and not self._is_node_in_window_scope(node):
                return node
        return None

    def _scene_task_panel_node(self, scene: Scene):
        for node in scene._walk_nodes():
            if node.is_task_panel() and not self._is_node_in_window_scope(node):
                return node
        return None

    def _normalize_scene_chrome_node(self, node, scene: Scene) -> None:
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

    def style_label(self, label, size: int = 16, role: str = "body"):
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
                self.font_roles.apply(self, scene_name=name)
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
            if callable(has_overlay) and callable(hide_overlay) and has_overlay("__command_palette__"):
                hide_overlay("__command_palette__")
            outgoing_scene = self.scene
            if self.task_panel_focus.is_active:
                # Exit task-panel focus mode before swapping runtime references so
                # remembered scope and hover teardown apply to the outgoing scene.
                self.task_panel_focus.exit(outgoing_scene, self)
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
                    self.font_roles.apply(self, scene_name=name)
                except Exception:
                    pass  # Don't block scene switch if font role registration fails
            self.toasts.restore_for_scene(name)
            self._reconcile_task_panel_hover_state(self.scene, pointer_pos=self._logical_pointer_pos)
            self._apply_screen_lifecycle_chain()

    def _reconcile_task_panel_hover_state(self, scene: Scene, *, pointer_pos=None, force_idle: bool = False) -> None:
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

    def _reconcile_scene_hover_state(self, scene: Scene, *, pointer_pos=None, force_idle: bool = False) -> None:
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

    def _snap_autohide_task_panels_lowered(self, scene) -> None:
        """Snap every autohide task panel in *scene* to its fully-lowered position.

        Called during scene transitions so a raised autohide panel does not
        visually linger mid-slide when the incoming scene is displayed.
        """
        if scene is None:
            return
        for node in scene._walk_nodes():
            if node.is_task_panel() and getattr(node, "auto_hide", False):
                node.snap_to_lowered()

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

    def _create_scene_runtime(self) -> "_SceneRuntime":
        scene = Scene()
        # Always use the global font_roles registry for every scene
        theme = ColorTheme()
        factory = BuiltInGraphicsFactory(theme)
        theme.graphics_factory = factory
        pristine = pygame.Surface(self.surface.get_size())
        pristine.fill((0, 0, 0))
        scheduler = TaskScheduler(max_workers=TaskScheduler.recommended_worker_count())
        # Seed with the nominal 60 FPS frame budget; update() recalculates per-frame.
        scheduler.set_message_dispatch_time_budget_ms(self._compute_scheduler_dispatch_budget_ms(1.0 / 60.0))
        return _SceneRuntime(
            scene=scene,
            scheduler=scheduler,
            timers=Timers(),
            theme=theme,
            graphics_factory=factory,
            window_tiling=WindowLayoutHandler(self, scene=scene),
            tweens=TweenManager(),
            overlay=OverlayManager(),
            drag_drop=DragDropManager(),
            screen_pristine=pristine,
            screen_pristine_scaled=None,
            screen_pristine_scaled_size=(0, 0),
            scene_auto_suspended=set(),
        )

    def _scene_runtime(self, name: str):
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

    def set_pristine(self, source, scene_name: str | None = None) -> None:
        runtime = self._scenes[self._active_scene_name] if scene_name is None else self._scene_runtime(scene_name)
        runtime.screen_pristine = load_pristine_surface(source)
        runtime.screen_pristine_scaled = None
        runtime.screen_pristine_scaled_size = (0, 0)

    def restore_pristine(self, scene_name: str | None = None, surface: pygame.Surface | None = None) -> bool:
        runtime = self._scenes[self._active_scene_name] if scene_name is None else self._scene_runtime(scene_name)
        pristine = runtime.screen_pristine
        if pristine is None:
            return False

        target = self.surface if surface is None else surface
        target_size = target.get_size()
        bitmap = pristine
        if pristine.get_size() != target_size:
            cached = runtime.screen_pristine_scaled
            cached_size = runtime.screen_pristine_scaled_size
            if cached is None or cached_size != target_size:
                scale_start = perf_counter()
                cached = pygame.transform.smoothscale(pristine, target_size)
                scale_elapsed_ms = (perf_counter() - scale_start) * 1000.0
                profiler = first_frame_profiler()
                profiler.record_once(
                    "pristine.scale",
                    f"{self._active_scene_name}:{target_size[0]}x{target_size[1]}",
                    scale_elapsed_ms,
                    detail="restore_pristine smoothscale",
                )
                runtime.screen_pristine_scaled = cached
                runtime.screen_pristine_scaled_size = target_size
            bitmap = cached
        target.blit(bitmap, (0, 0))
        return True

    def configure_first_frame_profiling(
        self,
        *,
        enabled: bool,
        min_ms: float = 0.25,
        logger: Callable[[str], None] | None = None,
    ) -> None:
        """Enable or disable first-open hotspot profiling.

        Profiling is low-overhead and records one-time expensive operations
        such as font loads and first visual-surface generation.
        """
        profiler = first_frame_profiler()
        profiler.configure(enabled=enabled, min_ms=min_ms, logger=logger)

    def update(self, dt_seconds: float) -> None:
        """Update current scene."""
        collector = telemetry_collector()
        with collector.span("gui_application", "update", metadata={"scene_name": self._active_scene_name}):
            if self._screen_lifecycle_active and self._screen_preamble is not None:
                self._screen_preamble()
            self.focus.update(dt_seconds)
            self.window_focus.update(dt_seconds)
            self.timers.update(dt_seconds)
            self.tweens.update(dt_seconds)
            self.toasts.update(dt_seconds, self.tweens)
            self.scheduler.set_message_dispatch_time_budget_ms(self._compute_scheduler_dispatch_budget_ms(dt_seconds))
            self.scheduler.update()
            self.features.update_direct_features(dt_seconds)
            self.scene.update(dt_seconds)
            self.scene.reconcile_pointer_occlusion(self._logical_pointer_pos)
            self.invalidation.invalidate_all()
            # Cache the full BFS walk once to use across all revalidation methods.
            # This eliminates redundant O(n_nodes) walks across focus, window_focus,
            # and task_panel_focus revalidation in a single frame.
            cached_walk = self.scene._get_cached_bfs_walk()
            self.focus.revalidate_focus(self.scene, cached_walk_nodes=cached_walk, app=self)
            self.window_focus.revalidate(self.scene, cached_walk_nodes=cached_walk)
            self.task_panel_focus.revalidate(self.scene, self)
            active_window = self.scene.active_window()
            if active_window is not self._last_active_window:
                if active_window is None:
                    self._last_active_window = None
                elif self._should_restore_active_window_focus(active_window):
                    self._last_active_window = active_window
                    self.focus.restore_remembered_focus_for_window(self.scene, active_window)
            if self._screen_lifecycle_active and self._screen_postamble is not None:
                self._screen_postamble()
            self.features.update_features()
            runtime = self._scenes[self._active_scene_name]

    def _compute_scheduler_dispatch_budget_ms(self, dt_seconds: float) -> float:
        dt_ms = (max(0.0, dt_seconds)) * 1000.0
        target_ms = dt_ms * self._SCHEDULER_DISPATCH_BUDGET_FRACTION
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            pressure = 0.0
            try:
                pending = float(scheduler.pending_count())
                running = float(scheduler.running_count())
                pressure = pending + max(0.0, running - 1.0)
            except Exception:
                pressure = 0.0
            self._scheduler_backlog_ema = (self._scheduler_backlog_ema * 0.8) + (pressure * 0.2)
            target_ms += min(1.0, self._scheduler_backlog_ema * 0.08)
        min_ms = self._SCHEDULER_DISPATCH_BUDGET_MIN_MS
        max_ms = self._SCHEDULER_DISPATCH_BUDGET_MAX_MS
        if target_ms < min_ms:
            return min_ms
        if target_ms > max_ms:
            return max_ms
        return target_ms

    def shutdown(self) -> None:
        """Release runtime services."""
        collector = telemetry_collector()
        with collector.span("gui_application", "shutdown"):
            self.features.shutdown_runtime()
            for runtime in self._scenes.values():
                scene = getattr(runtime, "scene", None)
                walk = getattr(scene, "_walk_nodes", None)
                if not callable(walk):
                    continue
                for node in walk():
                    release = getattr(node, "release_visibility_transition_resources", None)
                    if callable(release):
                        release()
            seen = set()
            for runtime in self._scenes.values():
                scheduler = runtime.scheduler
                marker = id(scheduler)
                if marker in seen:
                    continue
                seen.add(marker)
                scheduler.shutdown()
            WindowEffectScratchPad.dispose_all()
        collector.shutdown()


    def _release_capture_if_owner_hidden(self) -> None:
        """Drop pointer capture whose owner is no longer shown.

        A control can lose its ancestry between press and release (tab switch, page
        swap, window hide). Without this the capture outlives the drag, the thumb's
        motion handler never runs again, and the cursor stays pinned inside a cage
        nothing is drawing any more.
        """
        owner_id = self.pointer_capture.owner_id
        if not owner_id:
            return
        control = self.control_by_id(owner_id)
        node = control
        while node is not None:
            if not bool(getattr(node, "visible", False)) or bool(
                getattr(node, "_workspace_hidden", False)
            ):
                self.pointer_capture.end(owner_id)
                return
            node = getattr(node, "parent", None)
        if control is None:
            self.pointer_capture.end(owner_id)

    def process_event(self, event) -> bool:
        """Process one event through normalization and scene dispatch."""
        collector = telemetry_collector()
        with collector.span("gui_application", "process_event"):
            gui_event = self.event_manager.to_gui_event(event, pointer_pos=self._logical_pointer_pos)
            if gui_event.kind == EventType.QUIT:
                self.running = False
                return True
            self._release_capture_if_owner_hidden()
            self.input_state.update_from_event(gui_event)
            if gui_event.kind == EventType.MOUSE_WHEEL:
                can_sync_from_hardware = (
                    not self.mouse_point_locked
                    and not (
                        self.pointer_capture.lock_rect is not None
                        and self.pointer_capture.use_relative_motion
                    )
                )
                # Wheel packets may omit a reliable pointer position. Refresh logical
                # pointer from hardware cursor when not in lock/capture modes.
                if can_sync_from_hardware:
                    try:
                        hardware_pos = pygame.mouse.get_pos()
                    except Exception:
                        hardware_pos = None
                    if isinstance(hardware_pos, tuple) and len(hardware_pos) == 2:
                        self.set_logical_pointer_position((int(hardware_pos[0]), int(hardware_pos[1])))
                        gui_event = replace(gui_event, pos=self._logical_pointer_pos)
            raw_pos = gui_event.pos
            normalized_raw_pos = None
            if isinstance(raw_pos, tuple) and len(raw_pos) == 2:
                normalized_raw_pos = (int(raw_pos[0]), int(raw_pos[1]))
            if gui_event.kind == EventType.MOUSE_BUTTON_DOWN:
                self._pending_warp_target = None
                self._pending_warp_ignore_budget = 0

        if (
            gui_event.kind == EventType.MOUSE_MOTION
            and self.pointer_capture.lock_rect is not None
            and self.pointer_capture.use_relative_motion
            and isinstance(gui_event.rel, tuple)
            and len(gui_event.rel) == 2
        ):
            # During active pointer capture, treat logical cursor as a virtual cursor
            # advanced by deltas and clamped by lock bounds. This avoids raw absolute
            # overshoot movement debt while retaining lock-rect constraints.
            self._logical_pointer_pos = (
                int(self._logical_pointer_pos[0]) + int(gui_event.rel[0]),
                int(self._logical_pointer_pos[1]) + int(gui_event.rel[1]),
            )
        elif (
            gui_event.kind == EventType.MOUSE_BUTTON_UP
            and self.pointer_capture.lock_rect is not None
            and self.pointer_capture.use_relative_motion
        ):
            # In relative-motion capture mode, hardware cursor may be physically
            # offset from logical drag position. Keep logical position stable on
            # release so controls do not jump on drag-end.
            self._logical_pointer_pos = (int(self._logical_pointer_pos[0]), int(self._logical_pointer_pos[1]))
        elif gui_event.kind == EventType.MOUSE_MOTION and self._pending_warp_target is not None and normalized_raw_pos is not None:
            tx, ty = int(self._pending_warp_target[0]), int(self._pending_warp_target[1])
            rx, ry = normalized_raw_pos
            # After a release-time cursor warp, OS/event queues may emit several stale
            # absolute positions. Keep logical pointer pinned to the warp target
            # until packets converge (or budget expires) so no position debt accrues.
            if abs(rx - tx) <= 1 and abs(ry - ty) <= 1:
                self._pending_warp_target = None
                self._pending_warp_ignore_budget = 0
                self._logical_pointer_pos = (rx, ry)
            elif self._pending_warp_ignore_budget > 0:
                self._pending_warp_ignore_budget -= 1
                self._logical_pointer_pos = (tx, ty)
            else:
                self._pending_warp_target = None
                self._pending_warp_ignore_budget = 0
                self._logical_pointer_pos = (rx, ry)
        elif normalized_raw_pos is not None:
            self._logical_pointer_pos = normalized_raw_pos
        if self.lock_area is not None:
            self._logical_pointer_pos = self._clamp_to_rect(self._logical_pointer_pos, self.lock_area)
            self.input_state.pointer_pos = self._logical_pointer_pos
        if self.pointer_capture.lock_rect is not None:
            self._logical_pointer_pos = self.pointer_capture.clamp(self._logical_pointer_pos)
            self.input_state.pointer_pos = self._logical_pointer_pos
        if self.mouse_point_locked and self.lock_point_pos is not None:
            self._enforce_point_lock(gui_event)
            self._logical_pointer_pos = (int(self.lock_point_pos[0]), int(self.lock_point_pos[1]))
            self.input_state.pointer_pos = self._logical_pointer_pos

        logical_event = self._logicalize_pointer_event(gui_event)
        is_pointer_event = logical_event.kind in POINTER_EVENT_KINDS

        if is_pointer_event:
            trigger_global_pointer = getattr(self.actions, "trigger_global_pointer_from_event", None)
            if callable(trigger_global_pointer) and trigger_global_pointer(logical_event, self):
                logical_event.prevent_default()
                logical_event.stop_propagation()
                self.invalidation.invalidate_all()
                return True

        # Toasts render above overlays/scene. Pointer hits on toast bounds are
        # consumed so pointer state does not fall through to underlying controls.
        if is_pointer_event and self.toasts.route_event(logical_event, self):
            self._reconcile_scene_hover_state(self.scene, force_idle=True)
            self.invalidation.invalidate_all()
            return True

        if self.task_panel_focus.should_exit_for_pointer_event(logical_event, self):
            self.task_panel_focus.exit(self.scene, self)

        pointer_event_in_window = False
        pointer_focus_target = None
        if is_pointer_event:
            pointer_event_in_window, pointer_focus_target = self.scene.pointer_context_at(logical_event.pos)

        if is_pointer_event:
            is_lmb_down = logical_event.is_mouse_down(1)
            has_overlay = getattr(self.overlay, "has_overlay", None)
            hide_overlay = getattr(self.overlay, "hide", None)
            point_in_overlay = getattr(self.overlay, "point_in_overlay", None)
            if (
                is_lmb_down
                and callable(has_overlay)
                and has_overlay("__command_palette__")
            ):
                pointer_in_palette = bool(
                    callable(point_in_overlay)
                    and point_in_overlay("__command_palette__", logical_event.pos)
                )
                if not pointer_in_palette and callable(hide_overlay):
                    if hide_overlay("__command_palette__"):
                        self.invalidation.invalidate_all()
            # IMPORTANT: for mouse-down clicks inside an open overlay, route the overlay
            # BEFORE changing scene-graph focus.  Setting focus first triggers
            # on_focus_changed(False) on the focused control (e.g. a menu bar), which
            # dismisses any open flyout before the click can reach it.
            click_in_overlay = (
                is_lmb_down
                and self.overlay.point_in_any_overlay(logical_event.pos)
            )
            if click_in_overlay:
                # Overlay click: route to overlay first, defer focus change.
                overlay_consumed = self.overlay.route_event(logical_event, self)
                if overlay_consumed:
                    self.invalidation.invalidate_all()
                    return True
                # Click was inside overlay rect but not consumed (e.g. padding area);
                # fall through to normal focus change + scene dispatch.
                if pointer_focus_target is not None:
                    self.focus.set_focus(pointer_focus_target)
            else:
                # Normal path: for mouse-down, apply focus first (background clicks
                # intentionally do not mutate focus state).
                if is_lmb_down and pointer_focus_target is not None:
                    self.focus.set_focus(pointer_focus_target)
                overlay_consumed = self.overlay.route_event(logical_event, self)
                if overlay_consumed:
                    self.invalidation.invalidate_all()
                    return True

        if self.keyboard.is_key_event(logical_event):
            # Give overlays first chance to handle key events (e.g. ESC to dismiss)
            if self.overlay.route_event(logical_event, self):
                self.invalidation.invalidate_all()
                return True
            with collector.span("gui_application", "route_key_event"):
                consumed = self.keyboard.route_key_event(self.scene, logical_event, self, self._screen_event_handler)
            if consumed or logical_event.default_prevented or logical_event.propagation_stopped:
                self.invalidation.invalidate_all()
                return True

        screen_consumed = False
        if not pointer_event_in_window and self.features.handle_direct_event(logical_event):
            self.invalidation.invalidate_all()
            return True
        if self.features.handle_event(logical_event):
            self.invalidation.invalidate_all()
            return True
        if not pointer_event_in_window and self._screen_lifecycle_active and self._screen_event_handler is not None:
            screen_consumed = bool(self._screen_event_handler(logical_event))
        if screen_consumed or logical_event.default_prevented or logical_event.propagation_stopped:
            self.invalidation.invalidate_all()
            return True
        consumed = self.scene.dispatch(logical_event, self, theme=self.theme)
        if consumed or logical_event.default_prevented or logical_event.propagation_stopped:
            self.invalidation.invalidate_all()
            return True
        active_scene = self._active_scene_name
        for ft_entry in self._fallthrough_handlers:
            if ft_entry.scene_name is not None and ft_entry.scene_name != active_scene:
                continue
            if bool(ft_entry.event_handler(logical_event)):
                self.invalidation.invalidate_all()
                return True
        return False

    def process_events(self, events) -> int:
        """Process a batch of events and return the number of consumed events."""
        consumed_count = 0
        for event in events:
            if self.process_event(event):
                consumed_count += 1
            if not self.running:
                break
        return consumed_count

    def set_screen_lifecycle(self, preamble=None, event_handler=None, postamble=None, scene_name: str | None = None) -> None:
        self._screen_lifecycle_base = _ScreenLifecycleEntry(
            preamble=preamble,
            event_handler=event_handler,
            postamble=postamble,
            scene_name=scene_name,
        )
        self._screen_lifecycle_layers.clear()
        self._apply_screen_lifecycle_chain()

    def chain_screen_fallthrough(self, event_handler, *, scene_name: str | None = None):
        """Register a handler that fires only when no earlier handler consumed an event.

        The *event_handler* is called at the very end of :meth:`process_event`,
        after the scene graph dispatch, only if the event is still unconsumed.
        Returns a disposer callable that removes this handler when invoked.
        """
        layer_id = self._fallthrough_next_id
        self._fallthrough_next_id += 1
        entry = _FallthroughEntry(event_handler=event_handler, scene_name=scene_name, entry_id=layer_id)
        self._fallthrough_handlers.append(entry)

        def _dispose() -> bool:
            removed = False
            retained = []
            for h in self._fallthrough_handlers:
                if h.entry_id == layer_id:
                    removed = True
                    continue
                retained.append(h)
            if removed:
                self._fallthrough_handlers = retained
            return removed

        return _dispose

    def chain_screen_lifecycle(self, preamble=None, event_handler=None, postamble=None, scene_name: str | None = None):
        """Compose additional lifecycle callbacks without replacing existing ones.

        Returns a disposer callback that removes this layer when invoked.
        """
        layer_id = self._screen_lifecycle_next_layer_id
        self._screen_lifecycle_next_layer_id += 1
        self._screen_lifecycle_layers.append(
            _ScreenLifecycleEntry(
                preamble=preamble,
                event_handler=event_handler,
                postamble=postamble,
                scene_name=scene_name,
                entry_id=layer_id,
            )
        )
        self._apply_screen_lifecycle_chain()

        def _dispose() -> bool:
            removed = False
            retained_layers = []
            for layer in self._screen_lifecycle_layers:
                if layer.entry_id == layer_id:
                    removed = True
                    continue
                retained_layers.append(layer)
            if removed:
                self._screen_lifecycle_layers = retained_layers
                self._apply_screen_lifecycle_chain()
            return removed

        return _dispose

    def _apply_screen_lifecycle_chain(self) -> None:
        callbacks = [
            entry
            for entry in [self._screen_lifecycle_base, *self._screen_lifecycle_layers]
            if self._screen_callback_matches_scene(entry)
        ]

        preambles = [entry.preamble for entry in callbacks if callable(entry.preamble)]
        if not preambles:
            self._screen_preamble = None
        elif len(preambles) == 1:
            self._screen_preamble = preambles[0]
        else:
            def _composed_preamble() -> None:
                for callback in preambles:
                    callback()

            self._screen_preamble = _composed_preamble

        handlers = [entry.event_handler for entry in callbacks if callable(entry.event_handler)]
        if not handlers:
            self._screen_event_handler = None
        elif len(handlers) == 1:
            self._screen_event_handler = handlers[0]
        else:
            def _composed_event_handler(event) -> bool:
                for callback in handlers:
                    if bool(callback(event)):
                        return True
                return False

            self._screen_event_handler = _composed_event_handler

        postambles = [entry.postamble for entry in callbacks if callable(entry.postamble)]
        if not postambles:
            self._screen_postamble = None
        elif len(postambles) == 1:
            self._screen_postamble = postambles[0]
        else:
            def _composed_postamble() -> None:
                for callback in postambles:
                    callback()

            self._screen_postamble = _composed_postamble

        self._screen_lifecycle_active = bool(preambles or handlers or postambles)

    def _screen_callback_matches_scene(self, callback_entry: "_ScreenLifecycleEntry") -> bool:
        scene_name = callback_entry.scene_name
        if scene_name is None:
            return True
        return str(scene_name) == str(self._active_scene_name)

    @staticmethod
    def _clamp_to_rect(pos, rect: Rect):
        x = min(max(int(pos[0]), rect.left), rect.right - 1)
        y = min(max(int(pos[1]), rect.top), rect.bottom - 1)
        return (x, y)

    def _build_point_lock_recenter_rect(self) -> Rect:
        bounds = self.surface.get_rect()
        width = max(1, int(bounds.width * 0.8))
        height = max(1, int(bounds.height * 0.8))
        rect = Rect(0, 0, width, height)
        rect.center = bounds.center
        return rect

    def _enforce_point_lock(self, event) -> None:
        if self.lock_point_pos is None or not self.lock_point_recenter_enabled:
            return
        if not event.is_mouse_motion():
            return
        raw_pos = event.pos
        if not (isinstance(raw_pos, tuple) and len(raw_pos) == 2):
            return
        if self._point_lock_recenter_rect.collidepoint(raw_pos):
            return
        self._lock_point_warp_pending = True
        pygame.mouse.set_pos(self.lock_point_pos)

    def control_by_id(self, control_id):
        """Find a control by ``control_id`` anywhere in the active scene."""
        target = str(control_id)
        try:
            nodes = list(self.scene.nodes)
        except Exception:
            return None
        stack = list(nodes)
        while stack:
            node = stack.pop()
            if str(getattr(node, "control_id", "")) == target:
                return node
            stack.extend(getattr(node, "children", ()))
        return None

    def screen_rect_for_control(self, control, rect):
        """Map an owner-space rect into screen space for *control*'s window.

        The one conversion used by pointer-capture cages and by controls that
        place a scene-level popup: both need the geometry's on-screen position,
        and both were previously fed design-space rects (which put the capture
        cage and the popup where the control is *not* drawn once the window is
        render-zoomed).
        """
        if control is None or rect is None:
            return rect
        transform = view_transform.transform_for(control)
        if isinstance(rect, pygame.Rect):
            source = pygame.Rect(rect)
        else:
            source = pygame.Rect(int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        mapped = transform.window_to_screen_rect(source)
        return (mapped.left, mapped.top, mapped.width, mapped.height)

    def screen_rect_for_id(self, control_id, rect):
        control = self.control_by_id(control_id)
        if control is None or rect is None:
            return rect
        mapped = self.screen_rect_for_control(control, (rect.x, rect.y, rect.width, rect.height))
        return pygame.Rect(mapped) if isinstance(mapped, tuple) else rect

    def _render_zoom_for(self, control) -> float:
        """Render zoom of the window containing ``control`` (delegates)."""
        return view_transform.transform_for(control).zoom

    def _screen_point_for_control(self, control, point):
        """Map a window-space point into screen space (delegates)."""
        return view_transform.transform_for(control).window_to_screen_point(point)

    def set_lock_point(self, locking_object, point=None) -> None:
        if locking_object is None:
            if self.mouse_point_locked and self.lock_point_pos is not None:
                release_pos = (int(self.lock_point_pos[0]), int(self.lock_point_pos[1]))
                pygame.mouse.set_pos(release_pos)
                self._logical_pointer_pos = release_pos
                self.input_state.pointer_pos = release_pos
                self._last_dispatched_pointer_pos = release_pos
            self.mouse_point_locked = False
            self.lock_point_pos = None
            self.locking_object = None
            self._lock_point_last_raw_pos = None
            return
        self.locking_object = locking_object
        # ``point`` arrives in the locking control's own space; the lock point is
        # compared against raw hardware positions and used to draw the cursor, so
        # it must live in screen space.
        if point is not None:
            point = self._screen_point_for_control(locking_object, point)
        self._point_lock_recenter_rect = self._build_point_lock_recenter_rect()
        if point is None:
            point = self._point_lock_recenter_rect.center
        self.lock_point_pos = (int(point[0]), int(point[1]))
        self._logical_pointer_pos = self.lock_point_pos
        self.input_state.pointer_pos = self.lock_point_pos
        self._last_dispatched_pointer_pos = self.lock_point_pos
        self._lock_point_last_raw_pos = self.lock_point_pos
        self.mouse_point_locked = True

    def set_lock_area(self, lock_rect) -> None:
        if lock_rect is None:
            self.lock_area = None
            return
        self.lock_area = Rect(lock_rect)

    def convert_to_window(self, point, window):
        point_x = int(point[0])
        point_y = int(point[1])
        if window is None:
            return (point_x, point_y)
        rect = window.rect
        return (point_x - int(rect.left), point_y - int(rect.top))

    def get_lock_point_motion_delta(self, event):
        if not self.mouse_point_locked or self.lock_point_pos is None:
            return None
        if not event.is_mouse_motion():
            return None
        # Prefer the relative delta: the pointer is warped back to the lock point
        # while locked, so absolute position comparisons see a large jump every
        # warp and the pan "wraps". ``raw_rel`` is warp-free.
        if getattr(self, "_lock_point_warp_pending", False):
            # Drop the motion produced by the recenter warp.
            self._lock_point_warp_pending = False
            self._lock_point_last_raw_pos = event.raw_pos
            return (0, 0)
        rel = event.raw_rel
        if isinstance(rel, tuple) and len(rel) == 2 and (rel[0] or rel[1]):
            self._lock_point_last_raw_pos = event.raw_pos
            # ``rel``/``raw_rel`` were already mapped into the locking control's
            # space by the window; scaling again here double-applies the zoom.
            return (int(rel[0]), int(rel[1]))
        raw_pos = event.raw_pos
        if not (isinstance(raw_pos, tuple) and len(raw_pos) == 2):
            return None
        raw_pos = (int(raw_pos[0]), int(raw_pos[1]))
        # Deltas must be expressed in the locking control's space: the pointer
        # moves in screen pixels, a zoomed canvas consumes logical ones.
        if raw_pos == self.lock_point_pos:
            self._lock_point_last_raw_pos = raw_pos
            rel = event.raw_rel
            if isinstance(rel, tuple) and len(rel) == 2:
                return (int(rel[0]), int(rel[1]))
            return (0, 0)
        if self._lock_point_last_raw_pos is None:
            self._lock_point_last_raw_pos = raw_pos
        dx = raw_pos[0] - self._lock_point_last_raw_pos[0]
        dy = raw_pos[1] - self._lock_point_last_raw_pos[1]
        self._lock_point_last_raw_pos = raw_pos
        if dx != 0 or dy != 0:
            return (int(dx), int(dy))
        rel = event.raw_rel
        if isinstance(rel, tuple) and len(rel) == 2:
            return (int(rel[0]), int(rel[1]))
        return (0, 0)

    @property
    def logical_pointer_pos(self):
        return self._logical_pointer_pos

    def pointer_position_for(self, control):
        """The pointer in ``control``'s window space (delegates)."""
        transform = view_transform.transform_for(control)
        return transform.screen_to_window_point(self._logical_pointer_pos)

    def set_pointer_from_control(self, control, pos) -> None:
        """Publish a window-space pointer into screen space (delegates)."""
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return
        transform = view_transform.transform_for(control)
        self.set_logical_pointer_position(
            transform.window_to_screen_point(pos), apply_constraints=False
        )

    def set_logical_pointer_position(self, pos, *, apply_constraints: bool = True) -> None:
        """Set logical pointer position and input state pointer in one place."""
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return
        logical = (int(pos[0]), int(pos[1]))
        if apply_constraints:
            if self.lock_area is not None:
                logical = self._clamp_to_rect(logical, self.lock_area)
            if self.pointer_capture.lock_rect is not None:
                logical = self.pointer_capture.clamp(logical)
        self._logical_pointer_pos = logical
        self.input_state.pointer_pos = logical
        self._last_dispatched_pointer_pos = logical

    def sync_pointer_to_logical_position(self, pos) -> None:
        """Align both logical pointer state and hidden hardware cursor."""
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return
        logical = (int(pos[0]), int(pos[1]))
        # Release uses final in-drag logical position as source of truth.
        self.set_logical_pointer_position(logical, apply_constraints=False)
        self._pending_warp_target = logical
        # Ignore a short burst of stale absolute packets after warp.
        self._pending_warp_ignore_budget = 8
        try:
            pygame.mouse.set_pos(logical)
        except Exception as exc:
            report_nonfatal_error(
                "failed to sync hardware pointer to logical pointer position",
                kind="logical",
                subsystem="gui.application",
                operation="GuiApplication.sync_pointer_to_logical_position",
                cause=exc,
                details={"logical": logical},
                source_skip_frames=1,
            )

    def _logicalize_pointer_event(self, event):
        if event.kind not in LOGICALIZE_KINDS:
            return event
        raw_pos = event.pos
        if not (isinstance(raw_pos, tuple) and len(raw_pos) == 2):
            return event

        logical_pos = self._logical_pointer_pos
        if event.kind is EventType.MOUSE_MOTION:
            prev = self._last_dispatched_pointer_pos
            logical_event = replace(
                event,
                raw_pos=raw_pos,
                pos=logical_pos,
                raw_rel=event.rel,
                rel=(logical_pos[0] - prev[0], logical_pos[1] - prev[1]),
            )
        else:
            logical_event = replace(event, raw_pos=raw_pos, pos=logical_pos)
        self._last_dispatched_pointer_pos = logical_pos
        return logical_event

    def _init_cursor_system(self) -> None:
        if pygame.display.get_init():
            pygame.mouse.set_visible(False)

    def register_cursor(self, name: str, path: str | Path, hotspot=(0, 0)) -> None:
        """Register a named cursor image. *path* is resolved relative to the application CWD."""
        cursor_surface = None
        resolved_path = None
        try:
            resolved_path = Path(path) if Path(path).is_absolute() else Path.cwd() / path
            loaded = pygame.image.load(str(resolved_path))
            try:
                cursor_surface = loaded.convert_alpha()
            except pygame.error:
                cursor_surface = loaded
        except Exception as exc:
            report_nonfatal_error(
                "failed to load cursor asset; using fallback cursor",
                kind="io",
                subsystem="gui.application",
                operation="GuiApplication.register_cursor",
                cause=exc,
                path=None if resolved_path is None else str(resolved_path),
                details={"cursor_name": name, "path": str(path)},
                source_skip_frames=1,
            )
            cursor_surface = None
        if cursor_surface is None:
            cursor_surface = pygame.Surface((12, 12), pygame.SRCALPHA)
            pygame.draw.line(cursor_surface, self.theme.text, (0, 0), (0, 11), 2)
            pygame.draw.line(cursor_surface, self.theme.text, (0, 0), (8, 4), 2)
        self._cursor_assets[name] = (cursor_surface, (int(hotspot[0]), int(hotspot[1])))

    def set_cursor(self, name: str) -> None:
        if name in self._cursor_assets:
            self._active_cursor_name = name

    def get_active_cursor(self):
        if self._active_cursor_name is None:
            return None
        return self._cursor_assets.get(self._active_cursor_name)

    def draw(self):
        """Render one frame. Returns list of dirty rects or None (full redraw)."""
        begin_animation_frame()
        collector = telemetry_collector()
        with collector.span("gui_application", "draw", metadata={"scene_name": self._active_scene_name}):
            first_frame_profiler().begin_frame(self._active_scene_name)
            runtime = self._scenes[self._active_scene_name]
            dirty = self.renderer.render(self.surface, runtime.scene, runtime.theme, app=self)
            self.features.draw(self.surface, runtime.theme)
            transition_mgr = getattr(self, "_scene_transition_manager", None)
            if transition_mgr is not None:
                transition_mgr.draw(self.surface)
            return dirty

    def draw_screen_features(self, surface, theme) -> None:
        """Render dedicated screen features behind scene controls each frame."""
        self.features.draw_direct_features(surface, theme)

    def configure_animation_quality(
        self, mode: str = "auto", *, target_fps: int | None = None
    ) -> None:
        """Select automatic or fixed animation quality (full/balanced/low)."""
        self.frame_governor.configure(mode=mode, target_fps=target_fps)

    @property
    def animation_quality(self) -> str:
        """Currently effective animation quality level."""
        return self.frame_governor.quality_name

    def note_frame_cost(self, total_ms: float) -> None:
        """Feed measured update+draw time to the adaptive quality governor."""
        self.frame_governor.note_frame(total_ms)

    def set_window_layout_enabled(self, enabled: bool, relayout: bool = True, scene_name: str | None = None) -> None:
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        tiling.set_enabled(enabled, relayout=relayout)

    def is_window_layout_enabled(self, scene_name: str | None = None) -> bool:
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        return bool(getattr(tiling, "enabled", False))

    def toggle_window_layout_enabled(self, *, relayout: bool = True, scene_name: str | None = None) -> bool:
        next_enabled = not self.is_window_layout_enabled(scene_name=scene_name)
        self.set_window_layout_enabled(
            next_enabled,
            relayout=bool(relayout and next_enabled),
            scene_name=scene_name,
        )
        return next_enabled

    def set_window_tiling_enabled(self, enabled: bool, relayout: bool = True, scene_name: str | None = None) -> None:
        self.set_window_layout_enabled(enabled, relayout=relayout, scene_name=scene_name)

    def is_window_tiling_enabled(self, scene_name: str | None = None) -> bool:
        return self.is_window_layout_enabled(scene_name=scene_name)

    def toggle_window_tiling_enabled(self, *, relayout: bool = True, scene_name: str | None = None) -> bool:
        return self.toggle_window_layout_enabled(relayout=relayout, scene_name=scene_name)

    def configure_window_tiling(
        self,
        *,
        gap=None,
        padding=None,
        avoid_task_panel=None,
        auto_drain_enabled=None,
        relayout: bool = True,
        scene_name: str | None = None,
    ) -> None:
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        tiling.configure(
            gap=gap,
            padding=padding,
            avoid_task_panel=avoid_task_panel,
            auto_drain_enabled=auto_drain_enabled,
            relayout=relayout,
        )

    def snap_window_to_top_center(self, window) -> bool:
        """Snap one window to the top-centre row as if dragged there and released."""
        tiling = getattr(self, "window_tiling", None)
        if tiling is None or not bool(getattr(tiling, "enabled", False)):
            return False
        if window is None or not bool(getattr(window, "visible", True)) or not bool(
            getattr(window, "enabled", True)
        ):
            return False
        work = tiling._work_area_rect(tiling._scene_layout_snapshot())
        if work.width <= 0 or work.height <= 0:
            return False
        point = (int(work.centerx), int(work.top) + 1)
        # A top snap computes the same layout as a drag, but the window is not being
        # dragged: it must not adopt the fit's preview scale.
        tiling.arrange_windows_during_drag(window, point, show_scale=False)
        if bool(getattr(tiling, "row_engine", False)):
            # An explicit action means "a new row at the top", not "join whatever row is there".
            tiling.row_drop(window, point, immediate=False, new_row="top")
            tiling._set_window_zoom(window, 1.0)
        else:
            tiling.arrange_windows_for_drop(
                window,
                point,
                promoted_windows=(window,),
                pin_first_row=True,
            )
        # A snap means "this window is the main window": it belongs in the top row at full size.
        # A small floating neighbour can otherwise squeeze it to a sliver through the fit (a lone
        # window opened at 10-15% of its size), so the snap restores full size explicitly.
        pending_zoom = getattr(window, "_window_zoom_animation_target", None)
        effective_zoom = (
            float(pending_zoom)
            if isinstance(pending_zoom, (int, float))
            else float(getattr(window, "zoom", 1.0) or 1.0)
        )
        if effective_zoom < float(tiling.min_zoom) - 1e-6:
            # The drop started a scale tween toward the squeezed size; it would keep overwriting
            # the zoom frame by frame, so stop it before restoring the main-window size.
            cancel_motion = getattr(tiling, "_cancel_window_motion", None)
            if callable(cancel_motion):
                cancel_motion(window)
            # Size belongs to the window, not to the snap: only the scale is restored here.
            tiling._set_window_zoom(window, 1.0)
        # Remember the main window explicitly: closing a peer must keep this one in the
        # top row at full size, and remembering the intent beats guessing from geometry.
        self._top_snap_window_id = str(getattr(window, "control_id", ""))
        return True

    def top_snap_window(self):
        """The window holding the top row (the user's main window), if any.

        Prefers the window the top-snap action last placed; falls back to a geometric
        read so a window that reached the top row by another path is preserved too.
        """
        window_id = getattr(self, "_top_snap_window_id", "")
        if window_id:
            remembered = self.control_by_id(window_id)
            if (
                remembered is not None
                and bool(getattr(remembered, "visible", False))
                and bool(getattr(remembered, "enabled", True))
            ):
                return remembered
        tiling = getattr(self, "window_tiling", None)
        snapshot = getattr(tiling, "visible_windows_snapshot", None)
        if not callable(snapshot):
            return None
        windows = [window for window in snapshot() if bool(getattr(window, "visible", False))]
        if len(windows) < 2:
            return None
        full_scale = [
            window
            for window in windows
            if abs(float(getattr(window, "zoom", 1.0) or 1.0) - 1.0) <= 1e-6
        ]
        if not full_scale:
            return None
        full_scale.sort(key=lambda w: (int(w.rect.top), -int(w.rect.width)))
        candidate = full_scale[0]
        top = int(candidate.rect.top)
        if any(other is not candidate and abs(int(other.rect.top) - top) <= 2 for other in full_scale):
            return None
        if any(int(window.rect.top) <= top for window in windows if window is not candidate):
            return None
        return candidate

    def _mutate_window_z_order(self, window, *, to_front: bool, scene_name: str | None = None) -> tuple[object, bool]:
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

    def _iter_window_presentations(self):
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

    def close_window_for_layout_drain(self, window) -> bool:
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
            except Exception:  # noqa: BLE001 - a failing presentation must not break layout
                continue
        return False

    def raise_window(self, window, *, relayout: bool = True, scene_name: str | None = None) -> bool:
        if window is None:
            return False
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        # Raising a window from another workspace switches to it first: the task
        # bar lists every window, so clicking one must bring its workspace up.
        workspace_of = getattr(tiling, "workspace_of", None)
        if callable(workspace_of) and bool(getattr(window, "_workspace_hidden", False)):
            set_workspace = getattr(tiling, "set_workspace", None)
            if callable(set_workspace):
                set_workspace(int(workspace_of(window)))
        parent, reordered = self._mutate_window_z_order(window, to_front=True, scene_name=scene_name)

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

    def workspace_count(self, scene_name: str | None = None) -> int:
        """Number of workspaces the current window set is split into."""
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        return int(getattr(tiling, "last_workspace_count", 1))

    def current_workspace(self, scene_name: str | None = None) -> int:
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        return int(getattr(tiling, "current_workspace", 0))

    def set_workspace(self, index: int, *, immediate: bool = False, scene_name: str | None = None) -> int:
        """Select a workspace (clamped) and re-lay it out."""
        tiling = self._scenes[self._active_scene_name].window_tiling if scene_name is None else self._scene_runtime(scene_name).window_tiling
        setter = getattr(tiling, "set_workspace", None)
        if callable(setter):
            setter(int(index), immediate=immediate)
        return int(getattr(tiling, "current_workspace", 0))

    def switch_workspace(self, delta: int = 1, *, immediate: bool = False, scene_name: str | None = None) -> int:
        """Cycle forwards/backwards through the available workspaces."""
        count = max(1, self.workspace_count(scene_name=scene_name))
        target = (self.current_workspace(scene_name=scene_name) + int(delta)) % count
        return self.set_workspace(target, immediate=immediate, scene_name=scene_name)

    def tile_windows(
        self,
        newly_visible=None,
        *,
        raised_windows=None,
        as_visibility_event: bool = False,
        force: bool = False,
        immediate: bool = False,
        immediate_windows=None,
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

    def register_font_role(
        self,
        role_name: str,
        *,
        size: int,
        file_path: str | None = None,
        system_name: str | None = None,
        bold: bool = False,
        italic: bool = False,
        scene_name: str | None = None,
    ) -> None:
        # Always update the FontManager for the correct scene
        if scene_name is not None:
            runtime = self._scene_runtime(scene_name)
        else:
            runtime = self._scenes[self._active_scene_name]
        runtime.theme.register_font_role(
            role_name,
            size=size,
            file_path=file_path,
            system_name=system_name,
            bold=bold,
            italic=italic,
        )
        self.invalidation.invalidate_all()

    # --- Convenience helpers ---

    def _run_loop(self, target_fps: int = 60, max_frames: int | None = None) -> int:
        """Run the managed GUI lifecycle loop via UiEngine.

        Private: :meth:`run` is the entrypoint callers use, because only it owns the
        final-layer exception reporting and pygame shutdown.
        """
        from .ui_engine import UiEngine

        return UiEngine(self, target_fps=target_fps).run(max_frames=max_frames)

    def run(
        self,
        target_fps: int = 120,
        *,
        WORKSPACE_SAVE: bool = False,
        workspace_manager: WorkspacePersistenceManager | None = None,
        workspace_path: str | Path = DEFAULT_WORKSPACE_STATE_PATH,
    ) -> int:
        """Run the application: the loop, its error reporting, and pygame shutdown.

        The single entrypoint for top-level scripts. Any unhandled runtime error is
        routed through gui_do's nonfatal error reporting and returned as a non-zero
        exit code, and pygame is shut down on the way out. The frame loop itself is
        :meth:`_run_loop`.
        """
        save_workspace = bool(WORKSPACE_SAVE)
        manager = workspace_manager if workspace_manager is not None else WorkspacePersistenceManager()
        exit_code = 0
        try:
            if save_workspace:
                try:
                    self.load_workspace(manager, workspace_path)
                except Exception:
                    # Missing/invalid workspace state should not block app startup.
                    pass
            self._run_loop(target_fps=target_fps)
        except Exception as exc:
            report_nonfatal_error(
                "top-level application run failed",
                kind="runtime",
                subsystem="app",
                operation="run",
                cause=exc,
                details={"target_fps": int(target_fps)},
            )
            exit_code = 1
        finally:
            if save_workspace:
                try:
                    self.save_workspace(manager, workspace_path)
                except Exception:
                    pass
            pygame.quit()
        raise SystemExit(exit_code)

    def quit(self) -> None:
        """Signal the engine to exit the run loop at the end of the current frame."""
        self.running = False

    def capture_workspace(self, workspace_manager, *, metadata: dict | None = None):
        """Capture a coordinated workspace state using the registered features."""
        return workspace_manager.capture(self, feature_manager=self.features, metadata=metadata)

    def restore_workspace(self, workspace_manager, state):
        """Restore workspace state and return the manager's structured report."""
        return workspace_manager.restore(state, self, feature_manager=self.features)

    def save_workspace(self, workspace_manager, path: str | Path, *, metadata: dict | None = None):
        """Capture and save a workspace state to disk."""
        state = self.capture_workspace(workspace_manager, metadata=metadata)
        state.save(path)
        return state

    def load_workspace(self, workspace_manager, path: str | Path):
        """Load and restore a workspace state from disk."""
        from ..persistence.workspace_persistence import WorkspaceState

        state = WorkspaceState.load(path)
        return self.restore_workspace(workspace_manager, state)

    def find(self, control_id: str, scene_name: str | None = None):
        """Find the first node with *control_id* in the active (or named) scene.

        Shorthand for ``app.scene.find(control_id)``.
        Returns the node, or ``None`` if not found.
        """
        scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        return scene.find(control_id)

    def find_all(self, predicate, scene_name: str | None = None) -> list:
        """Return all nodes in the active (or named) scene that satisfy *predicate*.

        Shorthand for ``app.scene.find_all(predicate)``.
        """
        scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        return scene.find_all(predicate)

    def focus_on(self, control_id: str, scene_name: str | None = None) -> bool:
        """Focus the first focusable node with *control_id* in the active (or named) scene.

        Shorthand for ``app.focus.set_focus_by_id(app.scene, control_id)``.
        Returns ``True`` when a matching focusable node was found and focused.
        """
        scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        return self.focus.set_focus_by_id(scene, control_id)

    # --- Feature helpers ---

    def register_feature(self, feature, host=None):
        """Register a Feature with optional host context.

        Returns the registered feature instance.
        """
        return self.features.register(feature, host=host)

    def unregister_feature(self, name: str, host=None) -> bool:
        """Unregister a Feature by name, returning True when it existed."""
        return self.features.unregister(name, host=host)

    def get_feature(self, name: str):
        """Return a registered Feature by name, or None when absent."""
        return self.features.get(name)

    def feature_names(self) -> tuple[str, ...]:
        """Return registered Feature names in registration order."""
        return self.features.names()

    def send_feature_message(self, sender_name: str, target_feature_name: str, message: dict) -> bool:
        """Send dictionary message between registered features by name."""
        return self.features.send_message(sender_name, target_feature_name, message)

    def register_feature_runnable(self, feature_name: str, runnable_name: str, runnable) -> None:
        """Register a callable runnable under a registered feature name."""
        self.features.register_runnable(feature_name, runnable_name, runnable)

    def run_feature_runnable(self, feature_name: str, runnable_name: str, *args, **kwargs):
        """Execute a previously registered runnable for a feature."""
        return self.features.run(feature_name, runnable_name, *args, **kwargs)

    def build_features(self, host) -> None:
        """Call optional build(host) on all registered features."""
        collector = telemetry_collector()
        with collector.span("gui_application", "build_features"):
            self.features.build_features(host)
            self._initialize_scene_window_positions()

    def _initialize_scene_window_positions(self) -> None:
        """Seed per-scene window internal positions from immediate tiling targets."""
        for runtime in self._scenes.values():
            runtime.window_tiling.initialize_window_positions()

    def bind_features_runtime(self, host) -> None:
        """Call optional bind_runtime(host) on all registered features."""
        with telemetry_collector().span("gui_application", "bind_features_runtime"):
            self.features.bind_runtime(host)

    def configure_telemetry(
        self,
        *,
        enabled: bool | None = None,
        live_analysis_enabled: bool | None = None,
        file_logging_enabled: bool | None = None,
        min_duration_ms: float | None = None,
        log_directory: str | None = None,
    ):
        """Configure process-wide telemetry collection and optional file logging."""
        return configure_telemetry(
            enabled=enabled,
            live_analysis_enabled=live_analysis_enabled,
            file_logging_enabled=file_logging_enabled,
            min_duration_ms=min_duration_ms,
            log_directory=log_directory,
        )

    def configure_features_accessibility(self, host, tab_index_start: int) -> int:
        """Call optional configure_accessibility(host, index) on features in order."""
        return self.features.configure_accessibility(host, tab_index_start)
