"""Window control titlebar mixin: titlebar geometry, the hide control button,
titlebar-control request plumbing and titlebar/content mouse dispatch.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from ...app.error_handling import logical_error
from ...events.gui_event import EventPhase

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...events.gui_event import GuiEvent
    from ...theme.color_theme import ColorTheme, Theme
    from ..base.ui_node import UiNode
    from ..input.image_button_control import ImageButtonControl


class _WindowControlTitlebarMixin:
    """Titlebar geometry, hide control and titlebar mouse dispatch
    (mixin for WindowControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowControl owns the runtime attributes.
        rect: Rect
        zoom: float
        titlebar_height: int
        visible: bool
        enabled: bool

        @property
        def display_rect(self) -> Rect: ...
        _content_size: tuple[int, int]
        _hide_control_button: ImageButtonControl
        _hide_control_visual_size: tuple[int, int] | tuple[int, str]
        _titlebar_control_requests: list[str]
        _TITLEBAR_VERTICAL_PADDING: int

        def _active_render_zoom(self) -> float: ...

        def _scaled_titlebar_min_height(self, zoom: float | None = None) -> int: ...

        def _mark_content_host_rect_dirty(self) -> None: ...

        def _sync_content_host_rect(self) -> None: ...

        def _notify_presenter_resized(self) -> None: ...

        def _stamp_view_transform(self, event: GuiEvent) -> None: ...

        def _map_event_to_natural(self, event: GuiEvent) -> tuple: ...

        @staticmethod
        def _restore_event(event: GuiEvent, saved: tuple) -> None: ...

        def _dispatch_children(
            self, event: GuiEvent, app: GuiApplication, *, reverse: bool, theme: Theme | None = None
        ) -> bool: ...

    @property
    def title_font_role(self) -> str:
        return self._title_font_role

    @title_font_role.setter
    def title_font_role(self, value: str) -> None:
        next_role = str(value).strip()
        if not next_role:
            raise logical_error(
                "title_font_role must be a non-empty string",
                subsystem="gui.controls",
                operation="WindowControl.title_font_role",
                source_skip_frames=1,
            )
        self._title_font_role = next_role

    def title_bar_rect(self) -> Rect:
        # Reserve trailing titlebar controls so drag starts only in free title area.
        # The button presents the bitmap scaled to its slot, so the slot stays
        # exactly bar-height.
        reserved_width = 0
        if self._include_window_hide_image_button():
            # Reserve the slot (a square of the bar height), never the icon bitmap:
            # the bitmap is built at design size and scaled on blit.
            slot = max(1, int(self.titlebar_height))
            reserved_width += min(slot, max(1, int(self.rect.width)))
        width = max(0, self.rect.width - reserved_width)
        return Rect(self.rect.left, self.rect.top, width, self.titlebar_height)

    def is_in_titlebar(self, pos: tuple[int, int]) -> bool:
        """True when *pos* is in the free titlebar area after render zoom."""
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return False
        titlebar = self.title_bar_rect()
        display = self.display_rect
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        screen_titlebar = Rect(
            int(display.left) + round((titlebar.x - self.rect.x) * zoom),
            int(display.top) + round((titlebar.y - self.rect.y) * zoom),
            max(0, round(titlebar.width * zoom)),
            max(0, round(titlebar.height * zoom)),
        )
        return bool(screen_titlebar.collidepoint((int(pos[0]), int(pos[1]))))

    @staticmethod
    def _normalize_titlebar_controls(spec: dict | object | None) -> dict:
        if spec is None:
            return {
                "include_window_hide_image_button": True,
            }
        if isinstance(spec, dict):
            raw = spec
        else:
            raw = {
                "include_window_hide_image_button": getattr(
                    spec, "include_window_hide_image_button", None
                ),
            }
        hide_value = raw.get("include_window_hide_image_button")
        return {
            "include_window_hide_image_button": True if hide_value is None else bool(hide_value),
        }

    def set_titlebar_controls(self, spec: dict | object | None) -> None:
        self.titlebar_controls = self._normalize_titlebar_controls(spec)

    def _include_window_hide_image_button(self) -> bool:
        return bool(self.titlebar_controls.get("include_window_hide_image_button", True))

    def _fit_titlebar_height_to_font(self, theme: ColorTheme) -> None:
        """Keep titlebar height aligned to title font metrics for vertical centering."""
        try:
            font_instance = theme.fonts.font_instance(self.title_font_role)
            line_height = int(font_instance.line_height)
        except Exception:
            return

        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        padding = max(1, round(self._TITLEBAR_VERTICAL_PADDING * zoom))
        fitted_height = max(
            self._scaled_titlebar_min_height(),
            line_height + padding,
        )
        if fitted_height == self.titlebar_height:
            return
        previous_total_height = int(self.rect.height)
        self.titlebar_height = fitted_height
        self.rect.height = int(self._content_size[1] + self.titlebar_height)
        self._mark_content_host_rect_dirty()
        self._sync_content_host_rect()
        if int(self.rect.height) != previous_total_height:
            self._notify_presenter_resized()

    def content_rect(self) -> Rect:
        return Rect(
            self.rect.left,
            self.rect.top + self.titlebar_height,
            max(1, int(self._content_size[0])),
            max(1, int(self._content_size[1])),
        )

    def hide_control_rect(self) -> Rect:
        """Square slot for the hide widget: side = titlebar height."""
        if not self._include_window_hide_image_button():
            return Rect(self.rect.right, self.rect.top, 0, 0)
        size = max(1, min(int(self.titlebar_height), max(1, int(self.rect.width))))
        return Rect(self.rect.right - size, self.rect.top, size, size)

    def _on_hide_control_click(self) -> None:
        if not self._include_window_hide_image_button():
            return
        self._titlebar_control_requests.append("hide")

    def consume_titlebar_control_requests(self) -> tuple[str, ...]:
        if not self._titlebar_control_requests:
            return ()
        requests = tuple(self._titlebar_control_requests)
        self._titlebar_control_requests.clear()
        return requests

    def _pop_titlebar_control_request(self, request_kind: str) -> bool:
        for idx, request in enumerate(self._titlebar_control_requests):
            if request == request_kind:
                del self._titlebar_control_requests[idx]
                return True
        return False

    def consume_hide_control_click_request(self) -> bool:
        return self._pop_titlebar_control_request("hide")

    def is_titlebar_control_pressed(self) -> bool:
        return bool(
            self._include_window_hide_image_button()
            and bool(getattr(self._hide_control_button, "pressed", False))
        )

    def clear_titlebar_control_hover(self) -> None:
        if self._include_window_hide_image_button():
            self._hide_control_button.reconcile_hover(False)

    def _sync_hide_control_button_rect(self) -> None:
        if self._hide_control_button is None or not self._include_window_hide_image_button():
            return
        target = self.hide_control_rect()
        if self._hide_control_button.rect != target:
            self._hide_control_button.set_rect(target)

    def _ensure_hide_control_button_visuals(self, theme: Theme) -> None:
        """Build the hide icon once, at design size, from the unscaled factory.

        Rasterising window chrome at postage-stamp sizes produces half-height,
        black artwork (the icon's bands truncate to 1-2 px). The bitmap is built
        at the design size instead and ``ImageButtonControl.draw`` scales it into
        the slot, which is the titlebar height.
        """
        if not self._include_window_hide_image_button():
            return
        factory_for = getattr(theme, "factory_for", None)
        factory = factory_for(1.0) if callable(factory_for) else theme.graphics_factory
        zoom = self._active_render_zoom()
        design_size = max(12, round(int(self.titlebar_height) / zoom))
        visual_key = (design_size, "design")
        if self._hide_control_visual_size == visual_key:
            return
        visuals = factory.build_window_hide_control_visuals(design_size)
        self._hide_control_button.set_bitmaps(
            visuals.idle, visuals.hover, visuals.armed, factory=factory
        )
        self._hide_control_visual_size = visual_key

    def handle_titlebar_control_event(
        self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None
    ) -> bool:
        # The panel dispatches titlebar-control events directly (bypassing
        # ``handle_event``), so the positions arrive in SCREEN space: map them into
        # window space here or a scaled window's button hit-test always misses.
        self._stamp_view_transform(event)
        saved = self._map_event_to_natural(event)
        try:
            return self._handle_titlebar_control_event_native(event, app, theme)
        finally:
            self._restore_event(event, saved)

    def dispatch_content_mouse_event(
        self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None
    ) -> bool:
        """Dispatch a press to the window contents and report control consumption.

        Used by the panel before deciding whether a click on a scaled-down
        window is a navigation click (focus/grow) or an ordinary control click.
        The event is mapped into window space and forced to the target phase;
        only the content children are probed, so the window's bounds fallback
        does not masquerade as control consumption.
        """
        self._stamp_view_transform(event)
        saved = self._map_event_to_natural(event)
        old_phase = event.phase
        event.phase = EventPhase.TARGET
        try:
            return bool(self._dispatch_children(event, app, reverse=True, theme=theme))
        finally:
            event.phase = old_phase
            self._restore_event(event, saved)

    def _handle_titlebar_control_event_native(
        self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None
    ) -> bool:
        if not (self.visible and self.enabled):
            self._hide_control_button.hovered = False
            self._hide_control_button.pressed = False
            return False
        include_hide = self._include_window_hide_image_button()
        if not include_hide:
            self._hide_control_button.hovered = False
            self._hide_control_button.pressed = False
            return False
        if theme is not None:
            self._ensure_hide_control_button_visuals(theme)
        self._sync_hide_control_button_rect()
        self._hide_control_button.enabled = self.enabled
        self._hide_control_button.visible = self.visible
        return bool(self._hide_control_button.handle_event(event, app, theme))
