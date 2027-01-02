"""ToastManager — app-level toast notifications."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any, TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..controls.base._hit_space import draw_ratio

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..events.gui_event import GuiEvent
    from ..theme.color_theme import ColorTheme
    from ..scheduling.tween_manager import TweenManager
    from ..theme.font_manager import _FontInstance


_TOAST_FONT_SIZE = 18
_PADDING_X = 16
_PADDING_Y = 10
_TITLE_GAP = 6
_MIN_WIDTH = 120
_MIN_HEIGHT = 40
_CORNER_RADIUS = 4
_OUTLINE_WIDTH = 2


class ToastSeverity(Enum):
    INFO = auto()
    SUCCESS = auto()
    WARNING = auto()
    ERROR = auto()


@dataclass
class ToastHandle:
    toast_id: int
    _manager: ToastManager

    def dismiss(self) -> None:
        self._manager.dismiss(self)

    @property
    def is_visible(self) -> bool:
        return self._manager._has_toast(self.toast_id)


@dataclass
class _ToastEntry:
    toast_id: int
    message: str
    title: str | None
    severity: ToastSeverity
    duration_seconds: float | None  # None = persistent
    background_color: tuple | None = None
    outline_color: tuple | None = None
    on_click: Callable[[], None] | None = None
    elapsed: float = 0.0
    alpha: float = 1.0


@dataclass
class _SuspendedToastState:
    scene_name: str
    entries: list[_ToastEntry]


class ToastManager:
    """App-level service for showing transient toast notifications."""

    def __init__(
        self,
        screen_rect: Rect,
        *,
        position: str = "bottom_right",
        max_visible: int = 5,
        default_duration_seconds: float = 3.0,
        toast_width: int = 280,
        margin: int = 16,
        gap: int = 8,
    ) -> None:
        self._screen_rect = Rect(screen_rect)
        self._position = position
        self._max_visible = max(1, int(max_visible))
        self._default_duration = float(default_duration_seconds)
        self._toast_width = int(toast_width)
        self._margin = int(margin)
        self._gap = int(gap)
        self._toasts: deque[_ToastEntry] = deque(maxlen=self._max_visible)
        self._suspended_toasts: dict[str, _SuspendedToastState] = {}
        self._next_id: int = 1
        self._draw_font: _FontInstance | None = None  # cached themed font instance
        self._draw_font_theme: object = None
        self._draw_font_size: int | None = None
        self._layout_cache_key: tuple | None = None
        self._layout_cache: list[tuple[_ToastEntry, Rect]] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show(
        self,
        message: str,
        *,
        title: str | None = None,
        severity: ToastSeverity = ToastSeverity.INFO,
        duration_seconds: float | None = None,
        background_color: tuple | None = None,
        outline_color: tuple | None = None,
        on_click: Callable[[], None] | None = None,
    ) -> ToastHandle:
        toast_id = self._next_id
        self._next_id += 1
        duration = duration_seconds if duration_seconds is not None else self._default_duration
        entry = _ToastEntry(
            toast_id=toast_id,
            message=message,
            title=title,
            severity=severity,
            duration_seconds=duration,
            background_color=background_color,
            outline_color=outline_color,
            on_click=on_click,
        )
        self._toasts.append(entry)
        self._invalidate_layout_cache()
        return ToastHandle(toast_id, self)

    def show_persistent(
        self,
        message: str,
        *,
        title: str | None = None,
        severity: ToastSeverity = ToastSeverity.INFO,
        background_color: tuple | None = None,
        outline_color: tuple | None = None,
        on_click: Callable[[], None] | None = None,
    ) -> ToastHandle:
        toast_id = self._next_id
        self._next_id += 1
        entry = _ToastEntry(
            toast_id=toast_id,
            message=message,
            title=title,
            severity=severity,
            duration_seconds=None,  # persistent
            background_color=background_color,
            outline_color=outline_color,
            on_click=on_click,
        )
        self._toasts.append(entry)
        self._invalidate_layout_cache()
        return ToastHandle(toast_id, self)

    def dismiss(self, handle: ToastHandle) -> None:
        self._remove_toast(handle.toast_id)

    def dismiss_all(self) -> int:
        count = len(self._toasts)
        self._toasts.clear()
        self._invalidate_layout_cache()
        return count

    def suspend_for_scene(self, scene_name: str) -> int:
        """Save the active toasts for *scene_name* and clear the visible list."""
        scene_name = str(scene_name)
        entries = list(self._toasts)
        if not entries:
            self._suspended_toasts.pop(scene_name, None)
            return 0
        self._suspended_toasts[scene_name] = _SuspendedToastState(
            scene_name=scene_name,
            entries=entries,
        )
        count = len(entries)
        self._toasts.clear()
        self._invalidate_layout_cache()
        return count

    def restore_for_scene(self, scene_name: str) -> int:
        """Restore any toasts previously suspended for *scene_name*."""
        scene_name = str(scene_name)
        state = self._suspended_toasts.pop(scene_name, None)
        if state is None or not state.entries:
            return 0
        self._toasts = deque(state.entries, maxlen=self._max_visible)
        self._invalidate_layout_cache()
        return len(self._toasts)

    def discard_scene_state(self, scene_name: str) -> None:
        """Forget suspended toast state for a scene that is going away."""
        self._suspended_toasts.pop(str(scene_name), None)

    @property
    def visible_count(self) -> int:
        return len(self._toasts)

    def _has_toast(self, toast_id: int) -> bool:
        return any(t.toast_id == toast_id for t in self._toasts)

    def _remove_toast(self, toast_id: int) -> bool:
        removed = False
        filtered = [entry for entry in self._toasts if entry.toast_id != toast_id]
        if len(filtered) != len(self._toasts):
            self._toasts = deque(filtered, maxlen=self._max_visible)
            removed = True

        for scene_name, state in list(self._suspended_toasts.items()):
            entries = [entry for entry in state.entries if entry.toast_id != toast_id]
            if len(entries) == len(state.entries):
                continue
            removed = True
            if entries:
                self._suspended_toasts[scene_name] = _SuspendedToastState(
                    scene_name=scene_name,
                    entries=entries,
                )
            else:
                self._suspended_toasts.pop(scene_name, None)
        if removed:
            self._invalidate_layout_cache()
        return removed

    def _invalidate_layout_cache(self) -> None:
        self._layout_cache_key = None
        self._layout_cache = []

    # ------------------------------------------------------------------
    # Update / draw
    # ------------------------------------------------------------------

    def update(self, dt_seconds: float, tweens: TweenManager | None = None) -> None:
        """Advance toast timers and remove expired ones."""
        expired = []
        for entry in self._toasts:
            if entry.duration_seconds is not None:
                entry.elapsed += dt_seconds
                if entry.elapsed >= entry.duration_seconds:
                    expired.append(entry.toast_id)
        if expired:
            expired_ids = set(expired)
            self._toasts = deque(
                (t for t in self._toasts if t.toast_id not in expired_ids),
                maxlen=self._max_visible,
            )

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self._toasts:
            return
        font = self._ensure_draw_font(theme)

        default_background_color = getattr(theme, "medium", (0, 150, 150))
        default_outline_color = getattr(theme, "shadow", (0, 0, 0))
        if hasattr(theme, "none"):
            default_outline_color = theme.none
        text_color = (240, 240, 240)
        layout = self._layout_toasts(font, theme)

        # PD-29: chrome metrics are design pixels; resolve them through the
        # draw ratio so a 4K session paints 2x weight (identity keeps the raw
        # values byte-exact). The insets must equal the layout's padding so the
        # text sits where the box was measured for.
        ratio = draw_ratio(theme)
        radius = max(1, round(_CORNER_RADIUS * ratio))
        outline_width = max(1, round(_OUTLINE_WIDTH * ratio))
        pad_x = max(1, round(_PADDING_X * ratio))
        pad_y = max(1, round(_PADDING_Y * ratio))
        title_gap = max(1, round(_TITLE_GAP * ratio))

        # Draw each toast
        for entry, rect in layout:
            color = (
                entry.background_color
                if entry.background_color is not None
                else default_background_color
            )
            outline = (
                entry.outline_color
                if entry.outline_color is not None
                else default_outline_color
            )
            pygame.draw.rect(surface, color, rect, border_radius=radius)
            pygame.draw.rect(surface, outline, rect, width=outline_width, border_radius=radius)
            draw_y = rect.y + pad_y
            if entry.title:
                title_surf = theme.render_text(
                    entry.title,
                    role="toast.text",
                    size=font.point_size,
                    color=text_color,
                )
                surface.blit(title_surf, (rect.x + pad_x, draw_y))
                draw_y += title_surf.get_height() + title_gap
            msg_surf = theme.render_text(
                entry.message,
                role="toast.text",
                size=font.point_size,
                color=text_color,
            )
            surface.blit(msg_surf, (rect.x + pad_x, draw_y))

    def route_event(self, event: GuiEvent, app: GuiApplication) -> bool:
        """Consume pointer events over toast bounds and invoke optional click callbacks."""
        if not self._toasts:
            return False
        from ..events.gui_event import EventType

        kind = getattr(event, "kind", None)
        if kind not in (
            pygame.MOUSEBUTTONDOWN,
            pygame.MOUSEBUTTONUP,
            pygame.MOUSEMOTION,
            pygame.MOUSEWHEEL,
            EventType.MOUSE_BUTTON_DOWN,
            EventType.MOUSE_BUTTON_UP,
            EventType.MOUSE_MOTION,
            EventType.MOUSE_WHEEL,
        ):
            return False
        pos = getattr(event, "pos", None)
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return False

        theme = getattr(app, "theme", None)
        if theme is None:
            return False
        font = self._ensure_draw_font(theme)
        # The hit area is the painted rect: the same resolved layout the draw
        # used, so a toast consumes events over its area at every scale.
        for entry, rect in self._layout_toasts(font, theme):
            if rect.collidepoint(pos):
                if (
                    kind in (pygame.MOUSEBUTTONDOWN, EventType.MOUSE_BUTTON_DOWN)
                    and int(getattr(event, "button", 0) or 0) == 1
                ):
                    callback = entry.on_click
                    if callable(callback):
                        try:
                            callback()
                        except Exception:
                            pass
                return True
        return False

    def _ensure_draw_font(self, theme: ColorTheme) -> _FontInstance:
        # PD-29: the toast font is a design size rendered verbatim (an explicit
        # size bypasses display scaling), so resolve it through the theme's
        # draw ratio — a 4K session paints 2x glyphs. The cache keys on the
        # resolved size: a "first draw wins" cache goes stale when the scale
        # changes under the same theme object.
        ratio = draw_ratio(theme)
        size = max(8, round(_TOAST_FONT_SIZE * ratio))
        if (
            self._draw_font is not None
            and self._draw_font_theme is theme
            and self._draw_font_size == size
        ):
            return self._draw_font
        if not hasattr(theme, "fonts"):
            raise RuntimeError("ToastManager requires theme with centralized font roles.")
        self._draw_font = theme.fonts.font_instance("toast.text", size=size)
        self._draw_font_theme = theme
        self._draw_font_size = size
        self._invalidate_layout_cache()
        return self._draw_font

    def _layout_toasts(
        self,
        font: _FontInstance,
        theme: ColorTheme | None = None,
    ) -> list[tuple[_ToastEntry, Rect]]:
        # PD-29: the layout metrics are design pixels; a theme resolves them for
        # this draw so the box, its margins and the text inset grow with the
        # display scale. theme=None keeps the design contract for themeless
        # callers. The cache keys on the ratio: the resolved metrics derive
        # from it, and the font id alone can repeat across ratios.
        ratio = 1.0 if theme is None else draw_ratio(theme)
        gap = max(1, round(self._gap * ratio))
        margin = max(1, round(self._margin * ratio))
        toast_width = max(1, round(self._toast_width * ratio))
        sr = self._screen_rect
        padding_x = max(1, round(_PADDING_X * ratio))
        padding_y = max(1, round(_PADDING_Y * ratio))
        title_gap = max(1, round(_TITLE_GAP * ratio))
        min_width = max(1, round(_MIN_WIDTH * ratio))
        min_height = max(1, round(_MIN_HEIGHT * ratio))

        cache_key = (
            id(font),
            round(ratio, 6),
            int(self._screen_rect.left),
            int(self._screen_rect.top),
            int(self._screen_rect.width),
            int(self._screen_rect.height),
            str(self._position),
            int(self._toast_width),
            int(self._margin),
            int(self._gap),
            tuple(
                (int(entry.toast_id), str(entry.title or ""), str(entry.message))
                for entry in self._toasts
            ),
        )
        if self._layout_cache_key == cache_key:
            return self._layout_cache

        toast_rects = []
        ordered_entries = list(reversed(self._toasts))
        for entry in ordered_entries:
            title_w = title_h = 0
            if entry.title:
                title_w, title_h = font.text_size(entry.title)
            msg_w, msg_h = font.text_size(entry.message)
            content_w = max(title_w, msg_w)
            content_h = title_h + msg_h if entry.title else msg_h
            w = max(content_w + 2 * padding_x, min_width, toast_width)
            h = max(content_h + 2 * padding_y + (title_gap if entry.title else 0), min_height)
            toast_rects.append((w, h))

        rects: list[Rect] = []
        y_offset = 0
        for w, h in toast_rects:
            if "right" in self._position:
                x = sr.right - w - margin
            elif "left" in self._position:
                x = sr.left + margin
            else:
                x = sr.centerx - w // 2

            if "bottom" in self._position:
                y = sr.bottom - margin - y_offset - h
            else:
                y = sr.top + margin + y_offset
            rects.append(Rect(int(x), int(y), int(w), int(h)))
            y_offset += h + gap

        layout = list(zip(ordered_entries, rects))
        self._layout_cache_key = cache_key
        self._layout_cache = layout
        return layout

    def on_event_bus_message(self, payload: Any) -> None:
        """Handle event bus messages with keys: message, title, severity, duration,
        background_color, outline_color."""
        if not isinstance(payload, dict):
            return
        message = payload.get("message", "")
        title = payload.get("title")
        severity_name = payload.get("severity", "INFO").upper()
        severity = getattr(ToastSeverity, severity_name, ToastSeverity.INFO)
        duration = payload.get("duration_seconds")
        background_color = payload.get("background_color")
        outline_color = payload.get("outline_color")
        self.show(
            message,
            title=title,
            severity=severity,
            duration_seconds=duration,
            background_color=background_color,
            outline_color=outline_color,
        )
