import os
from pathlib import Path
from time import perf_counter
from collections.abc import Callable
from typing import Any

import pygame
from pygame import Rect

from ..actions.action_manager import ActionManager
from ..data.invalidation import InvalidationTracker
from ..events.event_bus import EventBus
from ..events.input_processing import EventManager, InputState
from ..events.keyboard_manager import KeyboardManager
from ..events.pointer_capture import PointerCapture
from ..focus.focus_manager import FocusManager
from ..focus.focus_visualizer import FocusVisualizer
from ..focus.task_panel_focus_manager import TaskPanelFocusManager
from ..focus.window_focus_manager import WindowFocusManager
from ..features.lifecycle.core import Feature, FeatureManager
from ..graphics import load_pristine_surface
from ..graphics.frame_quality import begin_animation_frame
from ..layout.anchor_layout import AnchorLayout
from ..overlays.dialog_manager import DialogManager
from ..overlays.toast_manager import ToastManager
from ..persistence.workspace_persistence import (
    DEFAULT_WORKSPACE_STATE_PATH,
    WorkspacePersistenceManager,
    WorkspaceState,
)
from ..telemetry.telemetry import configure_telemetry, TelemetryCollector
from ..telemetry.telemetry import telemetry_collector
from ..theme.color_theme import ColorTheme
from ..theme.font_role_registry import FontRoleRegistry
from .display import detect_display_refresh_rate
from .error_handling import report_nonfatal_error
from .frame_governor import FrameQualityGovernor
from .first_frame_profiler import first_frame_profiler
from .gui_application_events import _GuiApplicationEventsMixin
from .gui_application_lifecycle import _GuiApplicationLifecycleMixin
from .gui_application_pointer import _GuiApplicationPointerMixin
from .gui_application_scenes import _GuiApplicationScenesMixin
from .gui_application_windows import _GuiApplicationWindowsMixin
from .renderer import Renderer
from .runtime_entries import _FallthroughEntry, _ScreenLifecycleEntry
from .virtual_resolution import VirtualResolution
from ..controls.base.ui_node import UiNode


class GuiApplication(
    _GuiApplicationScenesMixin,
    _GuiApplicationPointerMixin,
    _GuiApplicationWindowsMixin,
    _GuiApplicationLifecycleMixin,
    _GuiApplicationEventsMixin,
):
    """Application runtime coordinator for scene, input, capture, and rendering."""

    _SCHEDULER_DISPATCH_BUDGET_FRACTION = 0.10
    _SCHEDULER_DISPATCH_BUDGET_MIN_MS = 0.35
    _SCHEDULER_DISPATCH_BUDGET_MAX_MS = 2.5
    _DEFERRED_PREWARM_BUDGET_FRACTION = 0.02
    _DEFERRED_PREWARM_BUDGET_MIN_MS = 0.10
    _DEFERRED_PREWARM_BUDGET_MAX_MS = 0.35
    _DEFERRED_PREWARM_MAX_STEPS_PER_FRAME = 1

    def __init__(self, surface: pygame.Surface, font_roles: FontRoleRegistry | None = None,
                 virtual_resolution: VirtualResolution | None = None) -> None:
        self.surface = surface
        self.font_roles = font_roles
        # Resolution independence: the one virtual->physical profile every scene
        # theme/factory/font channel composes from. Defaults to the identity
        # (reference = display size), which is exactly today's behavior.
        self.virtual_resolution = (
            virtual_resolution
            if virtual_resolution is not None
            else VirtualResolution.for_display(surface.get_size())
        )
        self.input_state = InputState()
        self.event_manager = EventManager()
        self.pointer_capture = PointerCapture()
        self.keyboard = KeyboardManager()
        self.focus_visualizer = FocusVisualizer(self)
        self.focus = FocusManager()
        self.focus.add_focus_change_listener(self._on_focus_changed)
        self.window_focus = WindowFocusManager()
        self.task_panel_focus = TaskPanelFocusManager()
        self._last_active_window: UiNode | None = None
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
        self._pending_warp_target: tuple[int, int] | None = None
        self._pending_warp_ignore_budget = 0
        self.mouse_point_locked = False
        self.lock_point_pos: tuple[int, int] | None = None
        self.locking_object: UiNode | None = None
        self.lock_area: Rect | None = None
        self._point_lock_recenter_rect = self._build_point_lock_recenter_rect()
        self._lock_point_last_raw_pos: tuple[int, int] | None = None
        # Set when the pointer is warped back to the lock point; the motion
        # event pygame emits for that warp is not user movement.
        self._lock_point_warp_pending = False
        # Recentering the physical pointer is expensive and pygame reports the
        # warp as mouse motion, which leaks into locked drags (visible jump when
        # the pointer reaches the inner 80% box). Locked drags read relative
        # deltas, so the warp is unnecessary: off by default.
        self.lock_point_recenter_enabled = False
        self._cursor_assets: dict[str, tuple[pygame.Surface, tuple[int, int]]] = {}
        self._active_cursor_name: str | None = None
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
        self.configure_first_frame_profiling(
            enabled=os.getenv("GUI_DO_PROFILE_FIRST_OPEN", "").strip().lower()
            in {"1", "true", "yes", "on"}
        )
        self._sync_scene_scheduler_activity(self._active_scene_name)
        self._dialogs: DialogManager | None = None
        self._scheduler_backlog_ema: float = 0.0
        # Wire the invalidation tracker into the initial active scene so that
        # per-control invalidate() calls register dirty rects immediately.
        self.invalidation.set_screen_size(self.surface.get_size())
        self.scene.set_invalidation_tracker(self.invalidation)

    def _on_focus_changed(self, _previous: UiNode | None, current: UiNode | None) -> None:
        focused_id = current.control_id if current is not None else None
        dismissed = self.overlay.dismiss_for_focus(focused_id)
        if dismissed:
            self.invalidation.invalidate_all()

    def _should_restore_active_window_focus(self, active_window: UiNode | None) -> bool:
        if active_window is None:
            return False
        overlay = getattr(self, "overlay", None)
        has_overlay = getattr(overlay, "has_overlay", None)
        return not (callable(has_overlay) and has_overlay("__command_palette__"))

    @property
    def dialogs(self) -> "DialogManager":
        """Per-application dialog manager (lazy-initialised)."""
        if self._dialogs is None:
            self._dialogs = DialogManager(self)
        return self._dialogs

    def set_pristine(
        self, source: pygame.Surface | str | Path | None, scene_name: str | None = None
    ) -> None:
        runtime = (
            self._scenes[self._active_scene_name]
            if scene_name is None
            else self._scene_runtime(scene_name)
        )
        runtime.screen_pristine = load_pristine_surface(source)
        runtime.screen_pristine_scaled = None
        runtime.screen_pristine_scaled_size = (0, 0)

    def restore_pristine(
        self, scene_name: str | None = None, surface: pygame.Surface | None = None
    ) -> bool:
        runtime = (
            self._scenes[self._active_scene_name]
            if scene_name is None
            else self._scene_runtime(scene_name)
        )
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
        with collector.span(
            "gui_application", "update", metadata={"scene_name": self._active_scene_name}
        ):
            if self._screen_lifecycle_active and self._screen_preamble is not None:
                self._screen_preamble()
            self.focus.update(dt_seconds)
            self.window_focus.update(dt_seconds)
            self.timers.update(dt_seconds)
            self.tweens.update(dt_seconds)
            self.toasts.update(dt_seconds, self.tweens)
            self.scheduler.set_message_dispatch_time_budget_ms(
                self._compute_scheduler_dispatch_budget_ms(dt_seconds)
            )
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

    def draw(self) -> list[pygame.Rect] | None:
        """Render one frame. Returns list of dirty rects or None (full redraw)."""
        begin_animation_frame()
        collector = telemetry_collector()
        with collector.span(
            "gui_application", "draw", metadata={"scene_name": self._active_scene_name}
        ):
            first_frame_profiler().begin_frame(self._active_scene_name)
            runtime = self._scenes[self._active_scene_name]
            dirty = self.renderer.render(self.surface, runtime.scene, runtime.theme, app=self)
            self.features.draw(self.surface, runtime.theme)
            transition_mgr = getattr(self, "_scene_transition_manager", None)
            if transition_mgr is not None:
                transition_mgr.draw(self.surface)
            return dirty

    def draw_screen_features(self, surface: pygame.Surface, theme: ColorTheme) -> None:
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
        target_fps: int | None = None,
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

        *target_fps* defaults to the monitor's refresh rate: when omitted (``None``)
        the display's current refresh rate is detected
        (:func:`~gui_do.app.display.detect_display_refresh_rate`), falling back to
        60 when it cannot be determined. Pass an explicit value to override.
        """
        resolved_fps = detect_display_refresh_rate() if target_fps is None else int(target_fps)
        save_workspace = bool(WORKSPACE_SAVE)
        manager = (
            workspace_manager
            if workspace_manager is not None
            else WorkspacePersistenceManager()
        )
        exit_code = 0
        try:
            if save_workspace:
                try:
                    self.load_workspace(manager, workspace_path)
                except Exception:
                    # Missing/invalid workspace state should not block app startup.
                    pass
            self._run_loop(target_fps=resolved_fps)
        except Exception as exc:
            report_nonfatal_error(
                "top-level application run failed",
                kind="runtime",
                subsystem="app",
                operation="run",
                cause=exc,
                details={"target_fps": int(resolved_fps)},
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

    def capture_workspace(
        self, workspace_manager: WorkspacePersistenceManager, *, metadata: dict | None = None
    ) -> WorkspaceState:
        """Capture a coordinated workspace state using the registered features."""
        return workspace_manager.capture(self, feature_manager=self.features, metadata=metadata)

    def restore_workspace(
        self, workspace_manager: WorkspacePersistenceManager, state: WorkspaceState
    ) -> dict[str, Any]:
        """Restore workspace state and return the manager's structured report."""
        return workspace_manager.restore(state, self, feature_manager=self.features)

    def save_workspace(
        self,
        workspace_manager: WorkspacePersistenceManager,
        path: str | Path,
        *,
        metadata: dict | None = None,
    ) -> WorkspaceState:
        """Capture and save a workspace state to disk."""
        state = self.capture_workspace(workspace_manager, metadata=metadata)
        state.save(path)
        return state

    def load_workspace(
        self, workspace_manager: WorkspacePersistenceManager, path: str | Path
    ) -> dict[str, Any]:
        """Load and restore a workspace state from disk."""
        from ..persistence.workspace_persistence import WorkspaceState

        state = WorkspaceState.load(path)
        return self.restore_workspace(workspace_manager, state)

    def find(self, control_id: str, scene_name: str | None = None) -> UiNode | None:
        """Find the first node with *control_id* in the active (or named) scene.

        Shorthand for ``app.scene.find(control_id)``.
        Returns the node, or ``None`` if not found.
        """
        scene = self.scene if scene_name is None else self._scene_runtime(scene_name).scene
        return scene.find(control_id)

    def find_all(
        self, predicate: Callable[[UiNode], bool], scene_name: str | None = None
    ) -> list[UiNode]:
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

    def register_feature(self, feature: Feature, host: object | None = None) -> Feature:
        """Register a Feature with optional host context.

        Returns the registered feature instance.
        """
        return self.features.register(feature, host=host)

    def unregister_feature(self, name: str, host: object | None = None) -> bool:
        """Unregister a Feature by name, returning True when it existed."""
        return self.features.unregister(name, host=host)

    def get_feature(self, name: str) -> Feature | None:
        """Return a registered Feature by name, or None when absent."""
        return self.features.get(name)

    def feature_names(self) -> tuple[str, ...]:
        """Return registered Feature names in registration order."""
        return self.features.names()

    def send_feature_message(
        self, sender_name: str, target_feature_name: str, message: dict
    ) -> bool:
        """Send dictionary message between registered features by name."""
        return self.features.send_message(sender_name, target_feature_name, message)

    def register_feature_runnable(
        self, feature_name: str, runnable_name: str, runnable: Callable[..., Any]
    ) -> None:
        """Register a callable runnable under a registered feature name."""
        self.features.register_runnable(feature_name, runnable_name, runnable)

    def run_feature_runnable(
        self, feature_name: str, runnable_name: str, *args: Any, **kwargs: Any
    ) -> Any:
        """Execute a previously registered runnable for a feature."""
        return self.features.run(feature_name, runnable_name, *args, **kwargs)

    def build_features(self, host: object) -> None:
        """Call optional build(host) on all registered features."""
        collector = telemetry_collector()
        with collector.span("gui_application", "build_features"):
            self.features.build_features(host)
            self._initialize_scene_window_positions()

    def _initialize_scene_window_positions(self) -> None:
        """Seed per-scene window internal positions from immediate tiling targets."""
        for runtime in self._scenes.values():
            runtime.window_tiling.initialize_window_positions()

    def bind_features_runtime(self, host: object) -> None:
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
    ) -> TelemetryCollector:
        """Configure process-wide telemetry collection and optional file logging."""
        return configure_telemetry(
            enabled=enabled,
            live_analysis_enabled=live_analysis_enabled,
            file_logging_enabled=file_logging_enabled,
            min_duration_ms=min_duration_ms,
            log_directory=log_directory,
        )

    def configure_features_accessibility(self, host: object, tab_index_start: int) -> int:
        """Call optional configure_accessibility(host, index) on features in order."""
        return self.features.configure_accessibility(host, tab_index_start)
