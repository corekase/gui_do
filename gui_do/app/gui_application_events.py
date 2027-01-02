"""GuiApplication events mixin: runtime shutdown, capture release on hidden
owners, single-event normalization/dispatch routing and batch processing.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, cast

import pygame

from ..events.gui_event import EventType
from ..graphics.window_effect_scratch_pad import WindowEffectScratchPad
from ..telemetry.telemetry import telemetry_collector
from .input_event_kinds import POINTER_EVENT_KINDS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from typing import Any

    from pygame import Rect

    from ..actions.action_manager import ActionManager
    from ..controls.base.ui_node import UiNode
    from ..data.invalidation import InvalidationTracker
    from ..events.gui_event import GuiEvent
    from ..events.input_processing import EventManager, InputState
    from ..events.keyboard_manager import KeyboardManager
    from ..events.pointer_capture import PointerCapture
    from ..features.lifecycle.core import FeatureManager
    from ..focus.focus_manager import FocusManager
    from ..focus.task_panel_focus_manager import TaskPanelFocusManager
    from ..overlays.overlay_manager import OverlayManager
    from ..overlays.toast_manager import ToastManager
    from ..theme.color_theme import ColorTheme
    from .gui_application import GuiApplication
    from .runtime_entries import _FallthroughEntry, _SceneRuntime
    from .scene import Scene


class _GuiApplicationEventsMixin:
    """Event normalization, routing and shutdown
    (mixin for GuiApplication)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # GuiApplication owns the runtime attributes.
        features: FeatureManager
        _scenes: dict[str, _SceneRuntime]
        pointer_capture: PointerCapture
        event_manager: EventManager
        input_state: InputState
        running: bool
        _logical_pointer_pos: tuple[int, int]
        _pending_warp_target: tuple[int, int] | None
        _pending_warp_ignore_budget: int
        mouse_point_locked: bool
        lock_area: Rect | None
        lock_point_pos: tuple[int, int] | None
        actions: ActionManager
        toasts: ToastManager
        task_panel_focus: TaskPanelFocusManager
        overlay: OverlayManager
        focus: FocusManager
        keyboard: KeyboardManager
        scene: Scene
        theme: ColorTheme
        invalidation: InvalidationTracker
        _active_scene_name: str
        _screen_lifecycle_active: bool
        _screen_event_handler: Callable[[object], bool] | None
        _fallthrough_handlers: list[_FallthroughEntry]

        @staticmethod
        def _clamp_to_rect(pos: tuple[int, int], rect: Rect) -> tuple[int, int]: ...

        def control_by_id(self, control_id: str) -> UiNode | None: ...

        def set_logical_pointer_position(
            self, pos: tuple[int, int], *, apply_constraints: bool = True
        ) -> None: ...

        def _enforce_point_lock(self, event: GuiEvent) -> None: ...

        def _logicalize_pointer_event(self, event: GuiEvent) -> GuiEvent: ...

        def _reconcile_scene_hover_state(
            self,
            scene: Scene,
            *,
            pointer_pos: tuple[int, int] | None = None,
            force_idle: bool = False,
        ) -> None: ...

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

    def process_event(self, event: GuiEvent | pygame.event.Event) -> bool:
        """Process one event through normalization and scene dispatch."""
        collector = telemetry_collector()
        with collector.span("gui_application", "process_event"):
            gui_event = self.event_manager.to_gui_event(
                event, pointer_pos=self._logical_pointer_pos
            )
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
                        self.set_logical_pointer_position(
                            (int(hardware_pos[0]), int(hardware_pos[1]))
                        )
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
            self._logical_pointer_pos = (
                int(self._logical_pointer_pos[0]),
                int(self._logical_pointer_pos[1]),
            )
        elif (
            gui_event.kind == EventType.MOUSE_MOTION
            and self._pending_warp_target is not None
            and normalized_raw_pos is not None
        ):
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
            self._logical_pointer_pos = self._clamp_to_rect(
                self._logical_pointer_pos, self.lock_area
            )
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
            trigger_global_pointer = getattr(
                self.actions, "trigger_global_pointer_from_event", None
            )
            if callable(trigger_global_pointer) and trigger_global_pointer(logical_event, self):
                logical_event.prevent_default()
                logical_event.stop_propagation()
                self.invalidation.invalidate_all()
                return True

        # Toasts render above overlays/scene. Pointer hits on toast bounds are
        # consumed so pointer state does not fall through to underlying controls.
        if is_pointer_event and self.toasts.route_event(
            logical_event, cast("GuiApplication", self)
        ):
            self._reconcile_scene_hover_state(self.scene, force_idle=True)
            self.invalidation.invalidate_all()
            return True

        if self.task_panel_focus.should_exit_for_pointer_event(
            logical_event, cast("GuiApplication", self)
        ):
            self.task_panel_focus.exit(self.scene, cast("GuiApplication", self))

        pointer_event_in_window = False
        pointer_focus_target = None
        if is_pointer_event:
            pointer_event_in_window, pointer_focus_target = (
                self.scene.pointer_context_at(logical_event.pos)
            )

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
                if (
                    not pointer_in_palette
                    and callable(hide_overlay)
                    and hide_overlay("__command_palette__")
                ):
                    self.invalidation.invalidate_all()
            # IMPORTANT: for mouse-down clicks inside an open overlay, route the overlay
            # BEFORE changing scene-graph focus.  Setting focus first triggers
            # on_focus_changed(False) on the focused control (e.g. a menu bar), which
            # dismisses any open flyout before the click can reach it.
            click_in_overlay = (
                is_lmb_down
                and logical_event.pos is not None
                and self.overlay.point_in_any_overlay(logical_event.pos)
            )
            if click_in_overlay:
                # Overlay click: route to overlay first, defer focus change.
                overlay_consumed = self.overlay.route_event(
                    logical_event, cast("GuiApplication", self)
                )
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
                overlay_consumed = self.overlay.route_event(
                    logical_event, cast("GuiApplication", self)
                )
                if overlay_consumed:
                    self.invalidation.invalidate_all()
                    return True

        if self.keyboard.is_key_event(logical_event):
            # Give overlays first chance to handle key events (e.g. ESC to dismiss)
            if self.overlay.route_event(logical_event, cast("GuiApplication", self)):
                self.invalidation.invalidate_all()
                return True
            with collector.span("gui_application", "route_key_event"):
                consumed = self.keyboard.route_key_event(
                    self.scene,
                    logical_event,
                    cast("GuiApplication", self),
                    self._screen_event_handler,
                )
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
        if (
            not pointer_event_in_window
            and self._screen_lifecycle_active
            and self._screen_event_handler is not None
        ):
            screen_consumed = bool(self._screen_event_handler(logical_event))
        if screen_consumed or logical_event.default_prevented or logical_event.propagation_stopped:
            self.invalidation.invalidate_all()
            return True
        consumed = self.scene.dispatch(
            logical_event, cast("GuiApplication", self), theme=self.theme
        )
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

    def process_events(self, events: Iterable[GuiEvent | pygame.event.Event]) -> int:
        """Process a batch of events and return the number of consumed events."""
        consumed_count = 0
        for event in events:
            if self.process_event(event):
                consumed_count += 1
            if not self.running:
                break
        return consumed_count
