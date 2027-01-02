"""GuiApplication pointer mixin: logical pointer state, point lock,
lock area, screen-space geometry delegates, pointer event logicalization
and the cursor asset system.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ..events.gui_event import EventType
from . import view_transform
from .error_handling import report_nonfatal_error
from .input_event_kinds import LOGICALIZE_KINDS

if TYPE_CHECKING:
    from ..controls.base.ui_node import UiNode
    from ..events.gui_event import GuiEvent
    from ..events.input_processing import InputState
    from ..events.pointer_capture import PointerCapture
    from ..theme.color_theme import ColorTheme
    from .scene import Scene


class _GuiApplicationPointerMixin:
    """Logical pointer, point lock and cursor assets
    (mixin for GuiApplication)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # GuiApplication owns the runtime attributes.
        surface: pygame.Surface
        scene: Scene
        input_state: InputState
        pointer_capture: PointerCapture
        theme: ColorTheme
        _logical_pointer_pos: tuple[int, int]
        _last_dispatched_pointer_pos: tuple[int, int]
        _pending_warp_target: tuple[int, int] | None
        _pending_warp_ignore_budget: int
        mouse_point_locked: bool
        lock_point_pos: tuple[int, int] | None
        locking_object: UiNode | None
        lock_area: Rect | None
        _point_lock_recenter_rect: Rect
        _lock_point_last_raw_pos: tuple[int, int] | None
        _lock_point_warp_pending: bool
        lock_point_recenter_enabled: bool
        _cursor_assets: dict[str, tuple[pygame.Surface, tuple[int, int]]]
        _active_cursor_name: str | None

    @staticmethod
    def _clamp_to_rect(pos: tuple[int, int], rect: Rect) -> tuple[int, int]:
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

    def _enforce_point_lock(self, event: GuiEvent) -> None:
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

    def control_by_id(self, control_id: str) -> UiNode | None:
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

    def screen_rect_for_control(
        self, control: UiNode, rect: pygame.Rect | tuple[int, int, int, int]
    ) -> pygame.Rect | tuple[int, int, int, int]:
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

    def screen_rect_for_id(self, control_id: str, rect: pygame.Rect) -> pygame.Rect:
        control = self.control_by_id(control_id)
        if control is None or rect is None:
            return rect
        mapped = self.screen_rect_for_control(control, (rect.x, rect.y, rect.width, rect.height))
        return pygame.Rect(mapped) if isinstance(mapped, tuple) else rect

    def _render_zoom_for(self, control: UiNode) -> float:
        """Render zoom of the window containing ``control`` (delegates)."""
        return view_transform.transform_for(control).zoom

    def _screen_point_for_control(self, control: UiNode, point: tuple[int, int]) -> tuple[int, int]:
        """Map a window-space point into screen space (delegates)."""
        return view_transform.transform_for(control).window_to_screen_point(point)

    def set_lock_point(
        self, locking_object: UiNode | None, point: tuple[int, int] | None = None
    ) -> None:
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

    def set_lock_area(self, lock_rect: pygame.Rect | None) -> None:
        if lock_rect is None:
            self.lock_area = None
            return
        self.lock_area = Rect(lock_rect)

    def convert_to_window(self, point: tuple[int, int], window: UiNode | None) -> tuple[int, int]:
        point_x = int(point[0])
        point_y = int(point[1])
        if window is None:
            return (point_x, point_y)
        rect = window.rect
        return (point_x - int(rect.left), point_y - int(rect.top))

    def get_lock_point_motion_delta(self, event: GuiEvent) -> tuple[int, int] | None:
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
    def logical_pointer_pos(self) -> tuple[int, int]:
        return self._logical_pointer_pos

    def pointer_position_for(self, control: UiNode) -> tuple[int, int]:
        """The pointer in ``control``'s window space (delegates)."""
        transform = view_transform.transform_for(control)
        return transform.screen_to_window_point(self._logical_pointer_pos)

    def set_pointer_from_control(self, control: UiNode, pos: tuple[int, int]) -> None:
        """Publish a window-space pointer into screen space (delegates)."""
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return
        transform = view_transform.transform_for(control)
        self.set_logical_pointer_position(
            transform.window_to_screen_point(pos), apply_constraints=False
        )

    def set_logical_pointer_position(
        self, pos: tuple[int, int], *, apply_constraints: bool = True
    ) -> None:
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

    def sync_pointer_to_logical_position(self, pos: tuple[int, int] | None) -> None:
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

    def _logicalize_pointer_event(self, event: GuiEvent) -> GuiEvent:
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

    def register_cursor(
        self, name: str, path: str | Path, hotspot: tuple[int, int] = (0, 0)
    ) -> None:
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

    def get_active_cursor(self) -> tuple[pygame.Surface, tuple[int, int]] | None:
        if self._active_cursor_name is None:
            return None
        return self._cursor_assets.get(self._active_cursor_name)
