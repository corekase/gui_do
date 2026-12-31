"""Window presenter for the Life demo feature."""

from __future__ import annotations

from pygame import Rect

from typing import cast

from gui_do import (
    ButtonControl,
    CanvasControl,
    SliderControl,
    ToggleControl,
    FlexLayout,
    LayoutAxis,
    UiNode,
)
from gui_do.app.virtual_resolution import (
    resolve_virtual_metric,
    resolve_virtual_offset,
)
from gui_do.controls.chrome.window_presenter import WindowPresenter
from gui_do.events.gui_event import GuiEvent

from .life_specs import (
    _LIFE_CANVAS_CONTROL_SPEC,
    _LIFE_CANVAS_SIZE,
    _LIFE_CTRL_GAP,
    _LIFE_CTRL_H,
    _LIFE_CTRL_SPACING,
    _LIFE_PAD,
    _LIFE_STRIP_CONTROL_SPECS,
    _LIFE_ZOOM_SLIDER_SPEC,
)


class LifePresenter(WindowPresenter):
    """Window presenter for the Conway's Game of Life window."""

    def __init__(self, feature: object, host: object) -> None:
        super().__init__(None)
        self.feature = feature
        self.host = host
        self.canvas: CanvasControl | None = None
        self.reset_button: ButtonControl | None = None
        self.toggle: ToggleControl | None = None
        self.zoom_slider: SliderControl | None = None

    def on_create(self) -> None:
        # Layout constants are authored in virtual-resolution space; resolve
        # them once against the window's own reference calibration (the
        # feature's declared virtual resolution), so the content scales with
        # the feature's authoring reference rather than the session's.
        window = self.window
        if window is None:
            return
        pad = resolve_virtual_offset(window, _LIFE_PAD)
        ctrl_gap = resolve_virtual_offset(window, _LIFE_CTRL_GAP)
        ctrl_h = resolve_virtual_metric(window, _LIFE_CTRL_H)
        canvas_size = resolve_virtual_metric(window, _LIFE_CANVAS_SIZE)
        ctrl_spacing = resolve_virtual_offset(window, _LIFE_CTRL_SPACING)
        content_rect = window.content_rect()
        inner_rect = Rect(
            content_rect.left + pad,
            content_rect.top + pad,
            max(1, content_rect.width - pad * 2),
            max(1, content_rect.height - pad * 2),
        )
        canvas_area_h = max(1, inner_rect.height - ctrl_gap - ctrl_h)
        canvas_area = Rect(inner_rect.left, inner_rect.top, inner_rect.width, canvas_area_h)
        # Canvas control (flex grow=1)
        canvas_control = CanvasControl(
            str(_LIFE_CANVAS_CONTROL_SPEC["control_id"]),
            Rect(0, 0, canvas_area.width, canvas_size),
            max_events=int(cast(int, _LIFE_CANVAS_CONTROL_SPEC["max_events"])),
        )
        canvas_layout = FlexLayout(direction="column", gap=0, padding=0)
        canvas_layout.add(canvas_control, grow=1, basis=canvas_size)
        canvas_layout.apply(canvas_area)
        canvas = cast(CanvasControl, self._add_presenter_control(canvas_control))
        self.canvas = canvas
        # Pin the logical (backend) drawing size at build time. A later
        # set_virtual_size / window resize changes the physical rect, but the
        # pinned logical space stays stable, so user code sized against the
        # initial logical space (life_origin, cell_size, hit-math) never
        # desyncs; presentation scales the fixed buffer to the new rect.
        canvas.set_logical_size(canvas.logical_size[0], canvas.logical_size[1])
        setattr(self.feature, "canvas", canvas)

        # Control strip (horizontal flex)
        strip_layout = FlexLayout(
            direction="row",
            gap=ctrl_spacing,
            align="center",
            padding=0,
        )
        # Add controls from spec
        for control_spec in _LIFE_STRIP_CONTROL_SPECS:
            slot_control = self._build_strip_control_from_spec(control_spec)
            self._add_presenter_control(slot_control)
            strip_layout.add(slot_control, grow=0)

        # Zoom slider (spans two slots)
        on_change = getattr(self.feature, str(_LIFE_ZOOM_SLIDER_SPEC["on_change_attr"]))
        zoom_slider = SliderControl(
            str(_LIFE_ZOOM_SLIDER_SPEC["control_id"]),
            Rect(0, 0, resolve_virtual_metric(window, float(cast(float, _LIFE_ZOOM_SLIDER_SPEC["min_width"]))), resolve_virtual_metric(window, float(cast(float, _LIFE_ZOOM_SLIDER_SPEC["height"])))),
            cast(LayoutAxis, _LIFE_ZOOM_SLIDER_SPEC["axis"]),
            float(cast(float, _LIFE_ZOOM_SLIDER_SPEC["min"])),
            float(cast(float, _LIFE_ZOOM_SLIDER_SPEC["max"])),
            float(cast(float, _LIFE_ZOOM_SLIDER_SPEC["value"])),
            on_change=on_change,
        )
        strip_layout.add(zoom_slider, grow=1)
        zoom_slider_typed = cast(SliderControl, self._add_presenter_control(zoom_slider))
        self.zoom_slider = zoom_slider_typed
        zoom_slider_typed.set_accessibility(
            role=str(_LIFE_ZOOM_SLIDER_SPEC["accessibility_role"]),
            label=str(_LIFE_ZOOM_SLIDER_SPEC["accessibility_label"]),
        )
        self._bind_control_refs(_LIFE_ZOOM_SLIDER_SPEC, zoom_slider_typed)

        # Apply strip layout below the canvas area.
        strip_rect = Rect(inner_rect.left, canvas_area.bottom + ctrl_gap, inner_rect.width, ctrl_h)
        strip_layout.apply(strip_rect)

        setattr(self.feature, "demo", self.host)
        setattr(self.feature, "window", window)
        # The canvas draws in its logical (virtual) space; origin and cell size
        # live in that same virtual space, so the feature is resolution-
        # independent without per-resolution math.
        setattr(self.feature, "life_origin", [canvas.logical_size[0] / 2.0, canvas.logical_size[1] / 2.0])
        # Cell size is design-valued — the zoom model's space (range 2..24,
        # step 2, slider mapping (value+1)*2). Design units equal virtual units
        # in the canvas' logical space, so no resolution conversion is needed.
        setattr(self.feature, "life_cell_size", 12)
        setattr(self.feature, "life_zoom_slider_last_value", round(zoom_slider_typed.value))
        setattr(self.feature, "life_dragging", False)
        getattr(self.feature, "_send_life_logic_command")("snapshot")
        window.visible = False

    def _add_presenter_control(self, control: UiNode) -> UiNode:
        self.add_control(control)
        return control

    def _build_strip_control_from_spec(self, control_spec: dict[str, object]) -> UiNode:
        kind = str(control_spec["kind"])
        button_w = resolve_virtual_metric(self.window, 80)
        ctrl_h = resolve_virtual_metric(self.window, _LIFE_CTRL_H)
        control: UiNode
        if kind == "button":
            handler = getattr(self.feature, str(control_spec["handler_attr"]))
            control = ButtonControl(
                str(control_spec["control_id"]),
                Rect(0, 0, button_w, ctrl_h),
                str(control_spec["label"]),
                handler,
                style=str(control_spec["style"]),
            )
        elif kind == "toggle":
            control = ToggleControl(
                str(control_spec["control_id"]),
                Rect(0, 0, button_w, ctrl_h),
                str(control_spec["off_text"]),
                str(control_spec["on_text"]),
                pushed=bool(control_spec["pushed"]),
                style=str(control_spec["style"]),
            )
        else:
            raise ValueError(f"Unsupported life strip control kind: {kind}")

        control.set_accessibility(
            role=str(control_spec["accessibility_role"]),
            label=str(control_spec["accessibility_label"]),
        )
        self._bind_control_refs(control_spec, control)
        return control

    def _bind_control_refs(self, control_spec: dict[str, object], control: UiNode) -> None:
        presenter_attr = control_spec.get("presenter_attr")
        feature_attr = control_spec.get("feature_attr")
        if presenter_attr:
            setattr(self, str(presenter_attr), control)
        if feature_attr:
            setattr(self.feature, str(feature_attr), control)

    def handle_event(self, event: GuiEvent) -> bool:
        return self._event_handler_impl(event)

    def before_update(self, dt_seconds: float) -> None:
        _ = dt_seconds
        self._preamble_impl()

    def after_update(self, dt_seconds: float) -> None:
        _ = dt_seconds
        self._postamble_impl()

    def _event_handler_impl(self, event: GuiEvent) -> bool:
        canvas = self.canvas
        window = self.window
        if canvas is None or window is None:
            return False
        app = getattr(self.host, "app")

        if event.is_mouse_down(3) and event.collides(canvas.rect):
            pos = event.pos
            if pos is not None:
                setattr(self.feature, "life_dragging", True)
                app.set_cursor("hand")
                app.set_lock_point(canvas, pos)
                return True

        if event.is_mouse_up(3) and getattr(self.feature, "life_dragging"):
            setattr(self.feature, "life_dragging", False)
            app.set_cursor("normal")
            app.set_lock_point(None)
            return True

        if event.is_mouse_motion() and getattr(self.feature, "life_dragging"):
            delta = app.get_lock_point_motion_delta(event)
            if delta is None:
                rel = event.rel
                delta = (rel[0], rel[1]) if isinstance(rel, tuple) and len(rel) == 2 else (0, 0)
            # The lock-point delta is in physical pixels; the origin lives in
            # the canvas' logical (virtual) space, so convert before applying.
            delta_logical = canvas.delta_to_logical(delta)
            origin = getattr(self.feature, "life_origin")
            origin[0] -= delta_logical[0]
            origin[1] -= delta_logical[1]
            return True

        if event.is_mouse_wheel():
            locked = getattr(app, "mouse_point_locked", False)
            lock_pos = getattr(app, "lock_point_pos", None)
            pointer_pos = lock_pos if locked and lock_pos is not None else event.pos
            if pointer_pos is not None and canvas.rect.collidepoint(pointer_pos):
                if locked and lock_pos is not None:
                    lp = app.convert_to_window(lock_pos, window)
                    anchor_local = (lp[0] - (canvas.rect.left - window.rect.left), lp[1] - (canvas.rect.top - window.rect.top))
                else:
                    anchor_local = (pointer_pos[0] - canvas.rect.left, pointer_pos[1] - canvas.rect.top)
                # The anchor is measured in physical rect space; zoom_life_view_about
                # works in the canvas' logical (virtual) space, so map it.
                anchor_local = canvas.local_to_logical(anchor_local)
                getattr(self.feature, "zoom_life_view_about")(
                    anchor_local,
                    getattr(self.feature, "life_cell_size") - (event.wheel_delta * 2),
                )
                return True

        return False

    def _preamble_impl(self) -> None:
        # While the user drags the slider, leave the value alone: this sync rounds
        # to integers, which would re-quantise (and appear to reset) the drag.
        zoom_slider = self.zoom_slider
        if zoom_slider is None:
            return
        if getattr(zoom_slider, "dragging", False):
            return
        slider_value = max(0, min(11, round(zoom_slider.value)))
        getattr(self.feature, "sync_life_zoom_from_slider")(slider_value)

    def _postamble_impl(self) -> None:
        self._update_life()

    def _update_life(self) -> None:
        getattr(self.feature, "_update_life_frame_core")(self.host, self.canvas, self.toggle)


__all__ = ["LifePresenter"]
