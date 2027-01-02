"""Window control visibility mixin: the visibility-transition controller, its
effects resolution and resource release.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from ...app.error_handling import logical_error
from ...graphics.window_visibility_transition import WindowVisibilityTransitionController


class _WindowControlVisibilityMixin:
    """Visibility-transition controller and effects resolution
    (mixin for WindowControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowControl owns the runtime attributes.
        visibility_transition_controller: WindowVisibilityTransitionController | None

    def ensure_visibility_transition_controller(self) -> WindowVisibilityTransitionController:
        controller = self.visibility_transition_controller
        if controller is None:
            controller = WindowVisibilityTransitionController(self)
            self.visibility_transition_controller = controller
        return controller

    def is_visibility_transition_active(self) -> bool:
        controller = self.visibility_transition_controller
        return bool(controller is not None and controller.is_active())

    def is_visibility_transition_renderable(self) -> bool:
        controller = self.visibility_transition_controller
        return bool(controller is not None and controller.should_render())

    def begin_visibility_transition(
        self, visible: bool, *, app: object = None, binding: object = None
    ) -> None:
        effects = self._resolved_window_effects()
        hide_show_enabled = bool(effects.get("hide_show_enabled", False))
        grow_shrink_enabled = bool(effects.get("grow_shrink_enabled", False))
        if hide_show_enabled and grow_shrink_enabled:
            raise logical_error(
                "window visibility transition must enable at most one of hide_show_enabled "
                "or grow_shrink_enabled",
                subsystem="gui.controls",
                operation="WindowControl.begin_visibility_transition",
                details={"window_effects": effects},
                source_skip_frames=1,
            )
        if not hide_show_enabled and not grow_shrink_enabled:
            return
        focus_manager = getattr(app, "focus", None) if app is not None else None
        if focus_manager is not None and hasattr(focus_manager, "clear_focus"):
            focus_manager.clear_focus()
        controller = self.ensure_visibility_transition_controller()
        transition_mode = "hide_show" if hide_show_enabled else "grow_shrink"
        controller.begin_transition(bool(visible), app=app, binding=binding, mode=transition_mode)

    def _resolved_window_effects(self) -> dict:
        raw = getattr(self, "window_effects", None)
        if isinstance(raw, dict):
            source = raw
        else:
            source = {
                "shear_enabled": getattr(raw, "shear_enabled", None),
                "hide_show_enabled": getattr(raw, "hide_show_enabled", None),
                "grow_shrink_enabled": getattr(raw, "grow_shrink_enabled", None),
            }
        return {
            "shear_enabled": True
            if source.get("shear_enabled") is None
            else bool(source.get("shear_enabled")),
            "hide_show_enabled": False
            if source.get("hide_show_enabled") is None
            else bool(source.get("hide_show_enabled")),
            "grow_shrink_enabled": False
            if source.get("grow_shrink_enabled") is None
            else bool(source.get("grow_shrink_enabled")),
        }

    def release_visibility_transition_resources(self) -> None:
        controller = self.visibility_transition_controller
        if controller is None:
            return
        controller.dispose()
        self.visibility_transition_controller = None
