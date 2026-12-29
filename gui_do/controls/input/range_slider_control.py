"""RangeSliderControl — two-handle slider for selecting a min/max range."""
from __future__ import annotations

from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base._focus_activatable_control_base import _FocusActivatableControlBase
from ...theme.design_metrics import resolve_design_size
from ...events.value_change import ValueChangeReason

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme

_HANDLE_R = 8   # handle radius in pixels
_TRACK_H = 4    # track bar height in pixels


class RangeSliderControl(_FocusActivatableControlBase):
    """Horizontal two-handle range slider.

    Provides a ``low_value`` and a ``high_value`` handle that can be dragged
    independently.  The invariant ``low_value <= high_value`` is always
    maintained; dragging one handle past the other snaps both together.

    Usage::

        rs = RangeSliderControl(
            "price_range",
            Rect(20, 20, 300, 28),
            min_value=0,
            max_value=1000,
            low_value=100,
            high_value=800,
            step=10,
            on_change=lambda lo, hi, reason: print(lo, hi),
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        *,
        min_value: float = 0,
        max_value: float = 100,
        low_value: float | None = None,
        high_value: float | None = None,
        step: float = 1,
        on_change: Callable[[int | float, int | float, ValueChangeReason], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._min = float(min_value)
        self._max = float(max_value)
        if self._max <= self._min:
            self._max = self._min + 1.0
        self._step = float(step) if step else 1.0
        self._low = float(low_value if low_value is not None else self._min)
        self._high = float(high_value if high_value is not None else self._max)
        self.on_change = on_change
        self.tab_index = 0
        self._clamp_values()
        # Drag state: 0=none, 1=low handle, 2=high handle
        self._dragging: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def low_value(self) -> int | float:
        return self._low

    @property
    def high_value(self) -> int | float:
        return self._high

    def set_values(self, low: float, high: float) -> None:
        """Set both handles programmatically."""
        self._low = float(low)
        self._high = float(high)
        self._clamp_values()
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def update(self, dt_seconds: float) -> None:
        pass

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None or not self.rect.collidepoint(pos):
                return False
            radius = self._hit_radius(theme)
            lx = self._value_to_x(self._low, radius)
            hx = self._value_to_x(self._high, radius)
            px = pos[0]
            dist_low = abs(px - lx)
            dist_high = abs(px - hx)
            if dist_low <= dist_high:
                self._dragging = 1
            else:
                self._dragging = 2
            self._drag_to(px, radius)
            # Owner-space cage + a mapper: the capture converts once, in clamp, so
            # the drawn cursor stays inside the band the control is painted in.
            # The cage is the *track* on the drag axis (inset by the handle radius,
            # one pixel tall on the cross axis), so the pointer stops where the
            # handles stop instead of sliding to the control's edge.
            self._drag_cage = self._axis_cage(pos, radius)
            from ...app.view_transform import ViewTransform

            # Relative motion + a transform snapshot, exactly like the slider and
            # scrollbar: the capture keeps a virtual cursor advanced by the hand's
            # *deltas*, so overshooting an end is not debt the user has to pay back
            # before the handle responds again.
            self._drag_view_transform = ViewTransform(
                zoom=float(event.view_zoom or 1.0),
                origin=event.view_origin or (0, 0),
            )
            app.pointer_capture.begin(
                self.control_id,
                self._drag_cage,
                use_relative_motion=True,
                screen_rect_for=self._screen_rect_mapper(app),
            )
            return True

        if event.kind == EventType.MOUSE_MOTION and self._dragging:
            pointer_pos = self._drag_pointer_pos(app)
            if pointer_pos is not None:
                self._drag_to(self._clamped_drag_x(pointer_pos), self._hit_radius(theme))
            return True

        if event.kind == EventType.MOUSE_BUTTON_UP and event.button == 1 and self._dragging:
            pos = self._drag_pointer_pos(app)
            if pos is not None:
                self._drag_to(self._clamped_drag_x(pos), self._hit_radius(theme))
            self._dragging = 0
            if app.pointer_capture.is_owned_by(self.control_id):
                app.pointer_capture.end(self.control_id)
            # The pointer was clamped into the track for the whole drag; warping
            # the hardware cursor to where the drawn cursor is keeps it from
            # jumping back to the (possibly far away) physical position.
            self._sync_pointer(app)
            return True

        if event.kind == EventType.KEY_DOWN and self._focused and event.key is not None:
            return self._handle_key(event.key)

        return False

    def _handle_key(self, key: int) -> bool:
        if key == pygame.K_LEFT:
            new_low = self._snap(self._low - self._step)
            self._set_low(new_low, ValueChangeReason.KEYBOARD)
            return True
        if key == pygame.K_RIGHT:
            new_low = self._snap(self._low + self._step)
            self._set_low(new_low, ValueChangeReason.KEYBOARD)
            return True
        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self.visible:
            return

        # Track
        track_color = getattr(theme, "scrollbar_track", getattr(theme, "panel", (60, 60, 60)))
        if hasattr(track_color, "value"):
            track_color = track_color.value
        fill_color = getattr(theme, "highlight", (0, 120, 215))
        if hasattr(fill_color, "value"):
            fill_color = fill_color.value
        handle_color = getattr(theme, "button_bg", (200, 200, 200))
        if hasattr(handle_color, "value"):
            handle_color = handle_color.value

        # Handle radius and bar thickness are design constants: resolved for this
        # draw, or they keep their design size inside a zoomed window (handles
        # bigger than the track they sit on).
        handle_r = resolve_design_size(theme, _HANDLE_R)
        track_h = max(1, resolve_design_size(theme, _TRACK_H))
        corner = max(1, resolve_design_size(theme, 2))

        cy = self.rect.centery
        track_rect = Rect(
            self.rect.x + handle_r,
            cy - track_h // 2,
            max(1, self.rect.width - handle_r * 2),
            track_h,
        )
        pygame.draw.rect(surface, track_color, track_rect, border_radius=corner)

        # Filled range between handles
        lx = self._value_to_x(self._low, handle_r)
        hx = self._value_to_x(self._high, handle_r)
        if hx > lx:
            fill_rect = Rect(lx, cy - track_h // 2, hx - lx, track_h)
            pygame.draw.rect(surface, fill_color, fill_rect, border_radius=corner)

        # Handles
        pygame.draw.circle(surface, handle_color, (lx, cy), handle_r)
        pygame.draw.circle(surface, handle_color, (hx, cy), handle_r)
        border = getattr(theme, "border", (120, 120, 120))
        if hasattr(border, "value"):
            border = border.value
        # Handle borders and the focus ring are design hairlines (PD-23):
        # resolve the stroke weight with the theme or the frame stays
        # hairline-thin inside resolved chrome at display scale != 1.
        hairline = resolve_design_size(theme, 1)
        pygame.draw.circle(surface, border, (lx, cy), handle_r, width=hairline)
        pygame.draw.circle(surface, border, (hx, cy), handle_r, width=hairline)

        # Focus ring
        if self._focused:
            focus_color = getattr(theme, "focus_ring", (0, 150, 255))
            if hasattr(focus_color, "value"):
                focus_color = focus_color.value
            pygame.draw.rect(surface, focus_color, self.rect, width=hairline, border_radius=corner + 1)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clamp_values(self) -> None:
        self._low = max(self._min, min(self._low, self._max))
        self._high = max(self._min, min(self._high, self._max))
        if self._low > self._high:
            self._low, self._high = self._high, self._low

    def _snap(self, v: float) -> float:
        snapped = round(v / self._step) * self._step if self._step > 0 else v
        return max(self._min, min(snapped, self._max))

    def _hit_radius(self, theme: ColorTheme | None = None) -> int:
        """Handle radius in the event's rect space (design with no theme).

        The draw resolves the radius through the theme's factory; the hit path
        must use the same radius or handle grabs and drag mapping disagree with
        the paint once the display scale departs from 1.0.
        """
        return _HANDLE_R if theme is None else resolve_design_size(theme, _HANDLE_R)

    def _value_to_x(self, v: float, handle_r: int | None = None) -> int:
        """Handle centre for *v*, inset by the radius used in this rect space.

        The inset must be the *same* radius the track is inset by: mixing the
        resolved radius (track span) with the design radius (offset) shifted the
        handles right by the difference, which pushed the right handle past the
        control and left a strip of bar visible at the left end.
        """
        radius = _HANDLE_R if handle_r is None else int(handle_r)
        track_w = max(1, self.rect.width - radius * 2)
        frac = (v - self._min) / max(1e-9, self._max - self._min)
        return self.rect.x + radius + round(frac * track_w)

    def _x_to_value(self, x: int, handle_r: int | None = None) -> float:
        radius = _HANDLE_R if handle_r is None else int(handle_r)
        track_w = max(1, self.rect.width - radius * 2)
        frac = (x - self.rect.x - radius) / track_w
        return self._snap(self._min + frac * (self._max - self._min))

    def _drag_pointer_pos(self, app: GuiApplication) -> tuple[int, int] | None:
        """The captured pointer, in this control's rect space.

        During relative-motion capture ``app.logical_pointer_pos`` is the virtual
        cursor (the hardware pointer is warped into a cage, so its absolute
        position is meaningless); it is converted once through the transform
        snapshotted at press.
        """
        position = getattr(app, "logical_pointer_pos", None)
        if not (isinstance(position, tuple) and len(position) == 2):
            return None
        transform = getattr(self, "_drag_view_transform", None)
        if transform is None:
            return (int(position[0]), int(position[1]))
        mapped = transform.screen_to_window_point((int(position[0]), int(position[1])))
        return (int(mapped[0]), int(mapped[1]))

    def _clamped_drag_x(self, pointer_pos: tuple[int, int]) -> int:
        """Drag axis position, clamped to the cage the pointer is confined to.

        Driving the value from the *raw* pointer let it accumulate past the end:
        the handle stopped at the limit (and the drawn cursor with it) while the
        event position kept going, so the user had to move back the whole overshoot
        before the value responded again.
        """
        cage = getattr(self, "_drag_cage", None)
        x = int(pointer_pos[0])
        if cage is None:
            return x
        return min(max(x, cage.left), cage.right - 1)

    def _sync_pointer(self, app: GuiApplication) -> None:
        sync = getattr(app, "sync_pointer_to_logical_position", None)
        position = getattr(app, "logical_pointer_pos", None)
        if callable(sync) and isinstance(position, tuple) and len(position) == 2:
            sync((int(position[0]), int(position[1])))

    def _axis_cage(self, pointer_pos: tuple[int, int], handle_r: int | None = None) -> pygame.Rect:
        """Pointer cage for a drag: the handle's travel along the axis.

        One pixel tall (or wide) on the cross axis so the pointer is pinned to
        the row it was grabbed on, exactly like the slider and scrollbar cages.
        """
        radius = _HANDLE_R if handle_r is None else int(handle_r)
        track_left = self.rect.left + radius
        track_w = max(1, self.rect.width - radius * 2)
        # +1 so the clamp's last pixel (right - 1) is the handle's end position:
        # without it the drag stopped one pixel short of the endpoint value.
        return pygame.Rect(int(track_left), int(pointer_pos[1]), track_w + 1, 1)

    def _screen_rect_mapper(self, app: GuiApplication) -> Callable[[tuple[int, int, int, int]], pygame.Rect]:
        """Map this control's owner-space rects into screen space for the capture."""
        def _map(rect: tuple[int, int, int, int]) -> pygame.Rect:
            mapped = app.screen_rect_for_control(self, rect)
            return pygame.Rect(mapped) if isinstance(mapped, tuple) else mapped

        return _map

    def _drag_to(self, px: int, handle_r: int | None = None) -> None:
        v = self._x_to_value(px, handle_r)
        if self._dragging == 1:
            self._set_low(min(v, self._high), ValueChangeReason.MOUSE_DRAG)
        elif self._dragging == 2:
            self._set_high(max(v, self._low), ValueChangeReason.MOUSE_DRAG)

    def _set_low(self, v: float, reason: ValueChangeReason) -> None:
        new_low = max(self._min, min(float(v), self._high))
        if new_low == self._low:
            return
        self._low = new_low
        self.invalidate()
        self._fire_change(reason)

    def _set_high(self, v: float, reason: ValueChangeReason) -> None:
        new_high = min(self._max, max(float(v), self._low))
        if new_high == self._high:
            return
        self._high = new_high
        self.invalidate()
        self._fire_change(reason)

    def _fire_change(self, reason: ValueChangeReason) -> None:
        if self.on_change is not None:
            try:
                self.on_change(self._low, self._high, reason)
            except Exception:
                pass
