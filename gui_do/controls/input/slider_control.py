import pygame
from typing import TYPE_CHECKING, cast

from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ...events.value_change import ValueChangeCallback
from ...events.value_change import ValueChangeReason
from ...events.value_change import dispatch_value_change
from ...events.value_change import validate_value_change_callback
from ..base._axis_drag_control_base import _AxisDragControlBase
from ...layout.layout_axis import LayoutAxis
from ...theme.design_metrics import resolve_design_size
from ..base._hit_space import display_scale, to_drawn_space

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme
    from ...graphics.built_in_factory import InteractiveVisuals


_SLIDER_FOCUS_KEYS: frozenset[int] = frozenset((
    pygame.K_HOME,
    pygame.K_END,
    pygame.K_LEFT,
    pygame.K_RIGHT,
    pygame.K_DOWN,
    pygame.K_UP,
))


class SliderControl(_AxisDragControlBase):
    """Single-value slider with capture-locked drag behavior."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        axis: LayoutAxis,
        minimum: float,
        maximum: float,
        value: float,
        on_change: ValueChangeCallback[float] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self.axis = axis
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.value = float(value)
        self.on_change = on_change
        validate_value_change_callback(self.on_change)
        self._init_axis_drag_state()
        self.handle_size = 16
        self._track_visuals: InteractiveVisuals | None = None
        self._handle_visuals: InteractiveVisuals | None = None
        self._track_visuals_size: tuple[int, int] | None = None
        self._handle_visuals_size: tuple[int, int] | None = None
        # Thumb rect and ratio of the last draw (see handle_event's press path).
        self._drawn_handle: Rect | None = None
        self._drawn_zoom: float = 1.0
        self._clamp_value()

    def set_on_change_callback(
        self,
        callback: ValueChangeCallback[float] | None,
    ) -> ValueChangeCallback[float] | None:
        """Update callback at runtime."""
        validate_value_change_callback(callback)
        self.on_change = callback
        return self.on_change

    def _normalize_range(self) -> None:
        if self.maximum < self.minimum:
            self.minimum, self.maximum = self.maximum, self.minimum

    def _clamp_value(self) -> None:
        self._normalize_range()
        self.value = min(max(self.value, self.minimum), self.maximum)

    def _handle_length(self, theme: "Theme | None" = None) -> int:
        """Thumb width, in the rect space of the draw the theme belongs to.

        ``handle_size`` is a design value: returned raw it kept the thumb at design
        size while a zoomed draw shrank the track around it.
        """
        if theme is None:
            return max(1, int(self.handle_size))
        return max(1, resolve_design_size(theme, int(self.handle_size)))

    def _to_pixel(self, value: float, handle_len: int) -> int:
        self._normalize_range()
        span = self.maximum - self.minimum
        ratio = 0.0 if span <= 0 else (value - self.minimum) / span
        is_h = self.axis == LayoutAxis.HORIZONTAL
        origin = self.rect.left if is_h else self.rect.top
        travel_span = max(0, (self.rect.width if is_h else self.rect.height) - handle_len)
        return round(origin + (handle_len / 2.0) + (ratio * travel_span))

    def _to_value(self, pixel: int, handle_len: int) -> float:
        self._normalize_range()
        is_h = self.axis == LayoutAxis.HORIZONTAL
        span_pixels = max(0, (self.rect.width if is_h else self.rect.height) - handle_len)
        origin = self.rect.left if is_h else self.rect.top
        ratio = (
            0.0
            if span_pixels <= 0
            else (pixel - (origin + (handle_len / 2.0))) / float(span_pixels)
        )
        ratio = min(max(ratio, 0.0), 1.0)
        return self.minimum + ((self.maximum - self.minimum) * ratio)

    def _keyboard_step(self) -> float:
        span = self.maximum - self.minimum
        return max(1.0, abs(span) * 0.05)

    def should_arm_focus_activation_for_event(self, event: GuiEvent) -> bool:
        """Return True when this key event should arm the handle visual.

        Supports accessibility-style less/more and home/end keyboard adjustments.
        """
        if event.is_key_down(pygame.K_HOME) or event.is_key_down(pygame.K_END):
            return True
        if self.axis == LayoutAxis.HORIZONTAL:
            return bool(event.is_key_down(pygame.K_LEFT) or event.is_key_down(pygame.K_RIGHT))
        return bool(event.is_key_down(pygame.K_DOWN) or event.is_key_down(pygame.K_UP))

    def _invoke_click(self) -> None:
        """Keyboard-activation entry point used by the focus manager's armed-visual path."""
        # Sliders activate visually on focus key activation; value changes remain
        # driven by directional/home/end keys and pointer interaction.
        return

    def set_value(self, value: float) -> bool:
        """Set value programmatically with clamp and on_change callback semantics."""
        return self._set_value(value, reason=ValueChangeReason.PROGRAMMATIC)

    def adjust_value(self, delta: float) -> bool:
        """Adjust value programmatically by a delta with clamp and callbacks."""
        return self._set_value(self.value + float(delta), reason=ValueChangeReason.PROGRAMMATIC)

    @property
    def normalized(self) -> float:
        """Return the current value as a normalized 0.0–1.0 ratio within the slider range.

        Returns 0.0 when minimum equals maximum.
        """
        span = self.maximum - self.minimum
        if span <= 0:
            return 0.0
        return min(max((self.value - self.minimum) / span, 0.0), 1.0)

    def set_normalized(self, ratio: float) -> bool:
        """Set value from a normalized 0.0–1.0 ratio. Clamped to the valid range."""
        clamped = min(max(float(ratio), 0.0), 1.0)
        return self.set_value(self.minimum + clamped * (self.maximum - self.minimum))

    def _set_value(
        self,
        new_value: float,
        reason: ValueChangeReason = ValueChangeReason.PROGRAMMATIC,
    ) -> bool:
        old_value = self.value
        self.value = float(new_value)
        self._clamp_value()
        changed = self.value != old_value
        if changed and reason == ValueChangeReason.PROGRAMMATIC:
            self._programmatic_change_epoch += 1
        if changed:
            dispatch_value_change(self.on_change, self.value, reason)
            # The handle moves with the value: mark the control dirty or a frame
            # that only redraws invalidated regions keeps the old thumb (it looked
            # like the handle vanished until release).
            self.invalidate()
        return changed

    def handle_rect(self, theme: "Theme | None" = None) -> Rect:
        """Thumb rect in the rect space of the current draw (derived from ``value``)."""
        self._normalize_range()
        handle_len = self._handle_length(theme)
        # Always derive the handle from the value, in the CURRENT rect space.
        # The drag pixel is captured in window space at press time; using it while
        # a zoomed draw has scaled ``self.rect`` mixed two spaces and put the thumb
        # outside the canvas (invisible for the whole drag). The value already
        # tracks the pointer exactly, so this is both simpler and space-safe.
        pixel = self._to_pixel(self.value, handle_len)
        if self.axis == LayoutAxis.HORIZONTAL:
            return Rect(
                round(pixel - (handle_len / 2.0)),
                self.rect.y,
                handle_len,
                self.rect.height,
            )
        return Rect(self.rect.x, round(pixel - (handle_len / 2.0)), self.rect.width, handle_len)

    def _build_lock_rect(self, pointer_pos: tuple[int, int], handle_len: int) -> Rect:
        is_h = self.axis == LayoutAxis.HORIZONTAL
        travel_span = max(0, (self.rect.width if is_h else self.rect.height) - handle_len)
        if is_h:
            min_pointer = self.rect.left + self._drag_anchor_offset
            max_pointer = self.rect.left + travel_span + self._drag_anchor_offset
            return Rect(min_pointer, pointer_pos[1], max(1, (max_pointer - min_pointer) + 1), 1)
        min_pointer = self.rect.top + self._drag_anchor_offset
        max_pointer = self.rect.top + travel_span + self._drag_anchor_offset
        return Rect(pointer_pos[0], min_pointer, 1, max(1, (max_pointer - min_pointer) + 1))

    def _lock_area_axis_rect(
        self,
        app: "GuiApplication",
        pointer_pos: tuple[int, int],
        handle_len: int,
    ) -> Rect | None:
        if app.lock_area is None:
            return None
        lock = Rect(app.lock_area)
        if self.axis == LayoutAxis.HORIZONTAL:
            # Keep pointer/anchor relationship stable while enforcing lock-area limits
            # for the full handle footprint.
            min_pointer = int(lock.left + self._drag_anchor_offset)
            max_pointer = int((lock.right - handle_len) + self._drag_anchor_offset)
            max_pointer = max(max_pointer, min_pointer)
            return Rect(
                min_pointer,
                int(pointer_pos[1]),
                max(1, (max_pointer - min_pointer) + 1),
                1,
            )
        min_pointer = int(lock.top + self._drag_anchor_offset)
        max_pointer = int((lock.bottom - handle_len) + self._drag_anchor_offset)
        max_pointer = max(max_pointer, min_pointer)
        return Rect(int(pointer_pos[0]), min_pointer, 1, max(1, (max_pointer - min_pointer) + 1))

    def _refresh_drag_lock_rect(
        self,
        app: "GuiApplication",
        pointer_pos: tuple[int, int],
        handle_len: int,
        *,
        view_event: GuiEvent | None = None,
    ) -> None:
        # Anchor-adjusted band in OWNER space: it must offset the pointer by the
        # grab point, otherwise reaching the cage edge drives the handle past the
        # track end (value snapping to the minimum). Mapping to screen happens
        # exactly once, below.
        lock_rect = self._build_lock_rect(pointer_pos, handle_len)
        axis_lock = self._lock_area_axis_rect(app, pointer_pos, handle_len)
        if axis_lock is not None:
            clipped = lock_rect.clip(axis_lock)
            lock_rect = clipped if clipped.width > 0 and clipped.height > 0 else axis_lock
        # Two consumers, two spaces: the control clamps its own (owner-space)
        # rect, while the capture clamps the screen-space pointer it renders.
        # Owner space for this control's maths, screen space for the capture:
        # ``clamp`` compares against the screen pointer, so it must be screen.
        self._drag_lock_rect = Rect(lock_rect)
        app.pointer_capture.lock_rect = Rect(lock_rect)

    def _constrained_drag_pointer(
        self,
        app: "GuiApplication",
        pointer_pos: tuple[int, int],
        handle_len: int,
        *,
        view_event: GuiEvent | None = None,
    ) -> tuple[tuple[int, int], int]:
        self._refresh_drag_lock_rect(app, pointer_pos, handle_len, view_event=view_event)
        lock = getattr(self, "_drag_lock_rect", None) or app.pointer_capture.lock_rect
        if lock is None:
            pointer_axis = (
                int(pointer_pos[0])
                if self.axis == LayoutAxis.HORIZONTAL
                else int(pointer_pos[1])
            )
            return pointer_pos, pointer_axis
        if self.axis == LayoutAxis.HORIZONTAL:
            pointer_axis = min(max(int(pointer_pos[0]), lock.left), lock.right - 1)
            pointer_pos = (int(pointer_axis), int(lock.top))
        else:
            pointer_axis = min(max(int(pointer_pos[1]), lock.top), lock.bottom - 1)
            pointer_pos = (int(lock.left), int(pointer_axis))
        # Keep rendered cursor anchored without warping hardware every motion event.
        publish = getattr(app, "set_pointer_from_control", None)
        if callable(publish):
            publish(self, pointer_pos)
        else:
            app.set_logical_pointer_position(pointer_pos, apply_constraints=False)
        return pointer_pos, pointer_axis

    def _update_drag_handle_pixel(self, pointer_axis: int, handle_len: int) -> int:
        """Axis pixel for *pointer_axis*, offset by the grab point, in the current rect space."""
        return pointer_axis - self._drag_anchor_offset + (handle_len // 2)

    def handle_event(
        self,
        event: GuiEvent,
        app: "GuiApplication",
        theme: "Theme | None" = None,
    ) -> bool:
        if not self.visible or not self.enabled:
            if self.dragging:
                self._end_drag(app)
            return False

        if self.dragging and self._drag_start_programmatic_epoch != self._programmatic_change_epoch:
            self._end_drag(app)
            return False

        if (
            not self.focused
            and event.kind is EventType.KEY_DOWN
            and event.key in _SLIDER_FOCUS_KEYS
        ):
            return False

        step = self._keyboard_step()
        if event.is_key_down(pygame.K_HOME):
            return self._set_value(self.minimum, reason=ValueChangeReason.KEYBOARD)
        if event.is_key_down(pygame.K_END):
            return self._set_value(self.maximum, reason=ValueChangeReason.KEYBOARD)
        if self.axis == LayoutAxis.HORIZONTAL:
            if event.is_key_down(pygame.K_LEFT):
                return self._set_value(self.value - step, reason=ValueChangeReason.KEYBOARD)
            if event.is_key_down(pygame.K_RIGHT):
                return self._set_value(self.value + step, reason=ValueChangeReason.KEYBOARD)
        else:
            if event.is_key_down(pygame.K_DOWN):
                return self._set_value(self.value + step, reason=ValueChangeReason.KEYBOARD)
            if event.is_key_down(pygame.K_UP):
                return self._set_value(self.value - step, reason=ValueChangeReason.KEYBOARD)

        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        # Prefer the event position: the window maps it into this control's space.
        # ``app.logical_pointer_pos`` is screen space, so hit-testing a control-space
        # handle rect against it fails whenever the window is render-zoomed.
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos
        if event.is_mouse_down(1) and isinstance(pointer, tuple) and len(pointer) == 2:
            handle = self.handle_rect(theme)
            if self._press_hits_handle(pointer, theme):
                if self.axis == LayoutAxis.HORIZONTAL:
                    self._drag_anchor_offset = pointer[0] - handle.x
                else:
                    self._drag_anchor_offset = pointer[1] - handle.y
                handle_len = self._handle_length(theme)
                self._refresh_drag_lock_rect(app, pointer, handle_len, view_event=event)
                # Owner-space band + a mapper snapshot from the event's stamped
                # transform: the capture converts once per clamp, so a band that
                # changes during the drag cannot drift out of space.
                from ...app.view_transform import ViewTransform

                transform: ViewTransform | None = ViewTransform(
                    zoom=float(event.view_zoom or 1.0),
                    origin=event.view_origin or (0, 0),
                )

                self._drag_view_transform = transform

                # _t freezes the press-branch transform (non-None here); the
                # motion/up branches rebind the name, so the default-arg capture
                # keeps this closure on the snapshot it was created with.
                def _to_screen(
                    rect: tuple[int, int, int, int],
                    _t: ViewTransform | None = transform,
                ) -> tuple[int, int, int, int]:
                    converted = cast(ViewTransform, _t).window_to_screen_rect(pygame.Rect(rect))
                    return (converted.left, converted.top, converted.width, converted.height)

                app.pointer_capture.begin(
                    self.control_id,
                    self._drag_lock_rect,
                    use_relative_motion=True,
                    screen_rect_for=_to_screen,
                )
                pointer_pos = app.logical_pointer_pos
                pointer_axis = (
                    int(pointer_pos[0])
                    if self.axis == LayoutAxis.HORIZONTAL
                    else int(pointer_pos[1])
                )
                self._update_drag_handle_pixel(pointer_axis, handle_len)
                self._drag_start_programmatic_epoch = self._programmatic_change_epoch
                self.dragging = True
                return True

        if (
            event.is_mouse_motion()
            and self.dragging
            and app.pointer_capture.is_owned_by(self.control_id)
        ):
            # Captured motion carries the SCREEN pointer; convert with the transform
            # snapshotted at press (captured events have no window stamp).
            transform = getattr(self, "_drag_view_transform", None)
            if transform is None:
                from ...app.view_transform import IDENTITY as _IDENTITY

                transform = _IDENTITY
            pointer_pos = transform.screen_to_window_point(app.logical_pointer_pos)
            if (
                self._ancestor_window() is None
                and isinstance(pointer_pos, tuple)
                and len(pointer_pos) == 2
                and app.scene._point_in_window(pointer_pos)
            ):
                self._end_drag(app, sync_pointer=True, release_pos=pointer_pos)
                return False
            handle_len = self._handle_length(theme)
            pointer_pos, pointer_axis = self._constrained_drag_pointer(
                app,
                pointer_pos,
                handle_len,
                view_event=event,
            )
            axis_pixel = self._update_drag_handle_pixel(pointer_axis, handle_len)
            return self._set_value(
                self._to_value(axis_pixel, handle_len),
                reason=ValueChangeReason.MOUSE_DRAG,
            )

        if event.is_mouse_up(1) and self.dragging:
            from ...app.view_transform import ViewTransform

            transform = getattr(self, "_drag_view_transform", None)
            if transform is None:
                from ...app.view_transform import IDENTITY

                transform = IDENTITY
            pointer_pos = transform.screen_to_window_point(app.logical_pointer_pos)
            handle_len = self._handle_length(theme)
            pointer_pos, pointer_axis = self._constrained_drag_pointer(
                app,
                pointer_pos,
                handle_len,
                view_event=event,
            )
            axis_pixel = self._update_drag_handle_pixel(pointer_axis, handle_len)
            self._set_value(
                self._to_value(axis_pixel, handle_len),
                reason=ValueChangeReason.MOUSE_DRAG,
            )
            self._end_drag(app, sync_pointer=True)
            return True

        logical_pointer = (
            app.logical_pointer_pos
            if isinstance(app.logical_pointer_pos, tuple) and len(app.logical_pointer_pos) == 2
            else None
        )
        wheel_hit = (
            isinstance(event_pointer, tuple)
            and self.rect.collidepoint(event_pointer)
        ) or (
            isinstance(logical_pointer, tuple)
            and self.rect.collidepoint(logical_pointer)
        )
        if event.is_mouse_wheel() and wheel_hit:
            return self._set_value(
                self.value - (float(event.wheel_delta) * ((self.maximum - self.minimum) * 0.05)),
                reason=ValueChangeReason.WHEEL,
            )
        return False

    def capture_state(self) -> dict:  # type: ignore[override]
        """Return current slider value and bounds as a serializable dict."""
        return {
            "value": float(self.value),
            "minimum": float(self.minimum),
            "maximum": float(self.maximum),
        }

    def restore_state(self, state: dict) -> None:  # type: ignore[override]
        """Restore slider value from a previously captured state dict."""
        if "value" in state:
            self._set_value(float(state["value"]))

    def _press_hits_handle(self, pointer: tuple[int, int], theme: "Theme | None" = None) -> bool:
        """True when *pointer* lands on the thumb as it was painted.

        The press must match the paint (a zoomed draw puts the thumb somewhere the
        design-space rect does not describe); the drag maths below still runs in
        window space, so only the hit decision uses the drawn rect. The fallback
        resolves the thumb at *theme*'s ratio: a design-size thumb rect tested
        against a physical pointer misses the painted thumb at display scale != 1.
        """
        point = to_drawn_space(self, pointer, self._drawn_zoom)
        if point is not None and self._drawn_handle is not None:
            return self._drawn_handle.collidepoint(point)
        return self.handle_rect(theme).collidepoint(pointer)

    def drawn_handle_rect(self, pos: tuple[int, int]) -> Rect | None:
        """The painted thumb, if the click space still matches the last draw."""
        point = to_drawn_space(self, pos, self._drawn_zoom)
        if point is None or self._drawn_handle is None:
            return None
        return Rect(self._drawn_handle)

    def draw(self, surface: "pygame.Surface", theme: "Theme") -> None:
        handle = self.handle_rect(theme)
        self._drawn_handle = Rect(handle)
        self._drawn_zoom = display_scale(self)
        factory = theme.graphics_factory
        travel_size = (self.rect.width, self.rect.height)
        handle_size = (handle.width, handle.height)
        if self._track_visuals is None or self._track_visuals_size != travel_size:
            # Build at the origin: the factory rasterises the rect's offset into the
            # bitmap, so passing the live rect puts the frame outside the surface.
            self._track_visuals = factory.build_frame_visuals(
                pygame.Rect(0, 0, self.rect.width, self.rect.height)
            )
            self._track_visuals_size = travel_size
        if self._handle_visuals is None or self._handle_visuals_size != handle_size:
            self._handle_visuals = factory.build_frame_visuals(
                pygame.Rect(0, 0, handle.width, handle.height)
            )
            self._handle_visuals_size = handle_size
        track_selected = factory.resolve_visual_state(
            self._track_visuals,
            visible=self.visible,
            enabled=self.enabled,
            armed=False,
            hovered=False,
        )
        # Never ask for an "armed" handle: sliders build idle/hovered/disabled
        # only, and a missing state resolves to an empty bitmap — the thumb
        # vanished for the whole drag. Dragging uses the hovered look instead.
        handle_selected = factory.resolve_visual_state(
            self._handle_visuals,
            visible=self.visible,
            enabled=self.enabled,
            armed=self._focus_activation_armed,
            hovered=True,
        )
        surface.blit(track_selected, self.rect)
        surface.blit(handle_selected, handle)
