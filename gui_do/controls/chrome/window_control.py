from typing import TYPE_CHECKING, cast
import pygame
from pygame import Rect

from ...events.gui_event import GuiEvent
from ..base.ui_node import ControlContainer, UiNode
from ..input.image_button_control import ImageButtonControl
from ...graphics import load_pristine_surface
from ...graphics.window_visibility_transition import WindowVisibilityTransitionController
from .window_control_motion import _WindowControlMotionMixin
from .window_control_paint import _WindowControlPaintMixin
from .window_control_titlebar import _WindowControlTitlebarMixin
from .window_control_visibility import _WindowControlVisibilityMixin

if TYPE_CHECKING:
    from pathlib import Path

    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme
    from ..composite.panel_control import PanelControl
    from ...graphics.built_in_factory import InteractiveVisuals, WindowChromeVisuals
    from .window_presenter import WindowPresenter


class _WindowContentHost(UiNode):
    """Content-layer host mounted inside a window's body area."""

    def add(self, child: UiNode) -> UiNode:
        return self.add_child(child)

    def remove(self, child: UiNode, *, dispose: bool = False) -> bool:
        return self.remove_child(child, dispose=dispose)

    def clear(self, *, dispose: bool = False) -> int:
        return self.clear_children(dispose=dispose)

    def update(self, dt_seconds: float) -> None:
        for child in self.children:
            if child.visible:
                child.update(dt_seconds)

    def on_event_capture(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        return self._dispatch_children(event, app, reverse=False, theme=theme)

    def handle_event(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def on_event_bubble(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def draw(self, surface: pygame.Surface, theme: "Theme") -> None:
        for child in self.children:
            if child.visible:
                child.draw(surface, theme)



class WindowControl(
    _WindowControlMotionMixin,
    _WindowControlPaintMixin,
    _WindowControlVisibilityMixin,
    _WindowControlTitlebarMixin,
    UiNode,
    ControlContainer,
):

    """Window container with title bar and child controls."""

    presenter: object | None = None
    _TITLEBAR_MIN_HEIGHT = 14

    _TITLEBAR_VERTICAL_PADDING = 8

    def set_presenter(self, presenter: "WindowPresenter | None") -> None:
        """Attach a presenter/controller to this window."""
        if self.presenter is presenter:
            return
        previous = self.presenter
        self.presenter = presenter
        if previous is not None and hasattr(previous, "on_detach"):
            previous.on_detach(self)
        if presenter is None:
            return
        presenter.window = self
        if hasattr(presenter, "on_attach"):
            presenter.on_attach(self)
        if hasattr(presenter, "on_create"):
            presenter.on_create()

    def __init__(
        self,
        control_id: str,
        size: tuple[int, int],
        title: str,
        titlebar_height: int = 24,
        title_font_role: str = "title",
        use_frame_backdrop: bool = False,
        titlebar_controls: dict | object | None = None,
    ) -> None:
        # Window size represents content/body size; titlebar height is added on top.
        content_width = max(1, int(size[0]))
        content_height = max(1, int(size[1]))
        self._content_size = (content_width, content_height)
        # Render zoom: the window keeps its natural rect and draws its contents
        # scaled into ``display_rect`` (no reflow, fonts and bitmaps scale).
        self.zoom: float = 1.0
        total_height = content_height + max(self._TITLEBAR_MIN_HEIGHT, int(titlebar_height))
        rect = Rect(0, 0, content_width, total_height)
        super().__init__(control_id, rect)
        self.title = title
        self.titlebar_height = max(self._TITLEBAR_MIN_HEIGHT, int(titlebar_height))
        self.title_font_role = title_font_role
        self._active = False
        self.parent: UiNode | None = None
        self._chrome: WindowChromeVisuals | None = None
        self._chrome_size: object = (0, 0, "")
        # Set while a zoomed draw temporarily rescales the subtree: layout
        # side effects (content-host sync, presenter resize) must not run then,
        # or they would compute positions from scaled rects and persist them.
        self._render_zoom_active = False
        self._render_zoom_value: float | None = None
        # Reused offscreen canvas for the zoomed draw (avoid a per-frame surface).
        self._zoom_canvas: pygame.Surface | None = None
        self._zoom_canvas_size: tuple[int, int] = (0, 0)
        self._zoom_canvas_token: object | None = None
        # Set when the subtree needs a repaint; cleared by the zoomed draw.
        self._zoom_needs_repaint = True
        # Set by the tiler while a focus/size tween is running: the window is
        # drawn at the tween's starting scale and that canvas is scaled per
        # frame, avoiding per-frame re-rasterisation of every control at a new
        # pixel size.
        self._window_zoom_animating = False
        self._window_zoom_animation_reference: float | None = None
        self._window_zoom_animation_target: float | None = None
        self._window_zoom_warm_at: float | None = None
        # Set by the window tiler (WindowLayoutHandler) and the drag preview while a
        # layout/zoom tween runs; read back defensively via getattr elsewhere. Declared
        # here (defaults match the getattr fallbacks) so the tiler's direct writes type-check.
        self._window_tiling_animating: bool = False
        self._window_tiling_animation_deadline: float | None = None
        self._window_tiling_target_rect: Rect | None = None
        self._window_layout_natural_size: tuple[int, int] | None = None
        self._drag_blocked_edges: set[str] = set()
        # Grab record stamped by PanelControl's titlebar drag and read by the window
        # layout handler (via getattr) to keep the window under the pointer across
        # rescales. Declared here so the drag's direct writes type-check.
        self._drag_grab_fraction: tuple[float, float] | None = None
        self._drag_grab_pointer: tuple[int, int] | None = None
        self._animated_zoom_scaled: pygame.Surface | None = None
        self._animated_zoom_scaled_size: tuple[int, int] = (0, 0)
        self._disabled_overlay: pygame.Surface | None = None
        self._disabled_overlay_size = (0, 0)
        # No surface is allocated here: a zoomed window is re-fitted constantly,
        # so construction-time bitmaps are usually thrown away unused. The black
        # backdrop is created on first restore instead.
        self._pristine: pygame.Surface | None = None
        self._frame_backdrop_disabled = not use_frame_backdrop
        self._pristine_scaled: pygame.Surface | None = None
        self._pristine_scaled_size = (0, 0)
        self._frame_visuals: InteractiveVisuals | None = None
        self._frame_visual_size: tuple[int, int] | tuple[int, int, float] = (0, 0)
        placeholder = pygame.Surface((1, 1), pygame.SRCALPHA)
        self._hide_control_button = ImageButtonControl(
            f"{control_id}__hide",
            Rect(0, 0, 1, 1),
            placeholder,
            placeholder,
            placeholder,
            on_click=self._on_hide_control_click,
        )
        self._hide_control_visual_size: tuple[int, int] | tuple[int, str] = (0, 0)
        self._titlebar_control_requests: list[str] = []
        self.set_titlebar_controls(titlebar_controls)
        self._content_host = _WindowContentHost(f"{self.control_id}__content", self.content_rect())
        self._content_host_rect_dirty = False
        super().add_child(self._content_host)

        # Shear effect: initialize controller if enabled in spec (integration to be completed)
        self.shear_controller = None
        self.shear_active = False
        self.visibility_transition_controller: WindowVisibilityTransitionController | None = None
        # Actual instantiation and event hookup will be handled in drag logic

    def resize(self, width: int, height: int) -> None:
        previous = Rect(self.rect)
        content_width = max(1, int(width))
        content_height = max(1, int(height))
        self._content_size = (content_width, content_height)
        total_height = content_height + self.titlebar_height
        super().resize(content_width, total_height)
        self._mark_content_host_rect_dirty()
        self._sync_content_host_rect()
        if self.rect.size != previous.size:
            self._notify_presenter_resized()

    def is_window(self) -> bool:
        return True

    def set_active(self, value: bool) -> None:
        self._active = bool(value)

    def set_pristine(self, source: "pygame.Surface | str | Path | None") -> None:
        self._pristine = load_pristine_surface(source)
        self._pristine_scaled = None
        self._pristine_scaled_size = (0, 0)

    def restore_pristine(self, surface: pygame.Surface) -> bool:
        if self._pristine is None:
            if not self._frame_backdrop_disabled:
                return False
            self._pristine = pygame.Surface((self.rect.width, self.rect.height))
            self._pristine.fill((0, 0, 0))
        target_size = (self.rect.width, self.rect.height)
        bitmap = self._pristine
        if bitmap.get_size() != target_size:
            if self._pristine_scaled is None or self._pristine_scaled_size != target_size:
                self._pristine_scaled = pygame.transform.smoothscale(bitmap, target_size)
                self._pristine_scaled_size = target_size
            bitmap = self._pristine_scaled
        surface.blit(bitmap, self.rect.topleft)
        return True

    @property
    def active(self) -> bool:
        return self._active

    @active.setter
    def active(self, value: bool) -> None:
        is_active = bool(value)
        if self._active == is_active:
            return
        if is_active:
            if not (self.visible and self.enabled):
                self._active = False
                return
            parent = self.parent
            if parent is not None:
                cast("PanelControl", parent)._set_active_window(self)
                return
        self._active = is_active

    def _on_visibility_changed(self, old_visible: bool, new_visible: bool) -> None:
        if self.presenter is not None:
            if new_visible and hasattr(self.presenter, "on_show"):
                self.presenter.on_show()
            if not new_visible and hasattr(self.presenter, "on_hide"):
                self.presenter.on_hide()
            if not new_visible and hasattr(self.presenter, "on_close"):
                self.presenter.on_close()
        parent = self.parent
        if parent is None:
            return
        cast("PanelControl", parent)._on_window_visibility_changed(self, old_visible, new_visible)

    def _on_enabled_changed(self, old_enabled: bool, new_enabled: bool) -> None:
        parent = self.parent
        if parent is None:
            return
        cast("PanelControl", parent)._on_window_enabled_changed(self, old_enabled, new_enabled)

    def close(self) -> None:
        """Hide this window, releasing active state and drag ownership.

        Equivalent to setting ``visible = False`` but provides a clear,
        intent-revealing API consistent with standard GUI window semantics.
        """
        self.visible = False

    def add(self, child: UiNode) -> UiNode:
        return self._content_host.add(child)

    def add_child(self, child: UiNode) -> UiNode:
        if child is self._content_host:
            return super().add_child(child)
        return self._content_host.add(child)

    def remove(self, child: UiNode, *, dispose: bool = False) -> bool:
        return self._content_host.remove(child, dispose=dispose)

    def remove_child(self, child: UiNode, *, dispose: bool = False) -> bool:
        if child is self._content_host:
            return super().remove_child(child, dispose=dispose)
        return self._content_host.remove(child, dispose=dispose)

    def clear_children(self, *, dispose: bool = False) -> int:
        """Remove all direct children and return the count removed.

        Pass ``dispose=True`` to also call ``dispose()`` on every removed child.
        """
        return self._content_host.clear(dispose=dispose)

    def update(self, dt_seconds: float) -> None:
        self._sync_content_host_rect()
        transition_controller = self.visibility_transition_controller
        if transition_controller is not None:
            transition_controller.update(dt_seconds)
        if self.presenter is not None and hasattr(self.presenter, "before_update"):
            self.presenter.before_update(dt_seconds)
        for child in self.children:
            if child.visible:
                child.update(dt_seconds)
        if self.presenter is not None and hasattr(self.presenter, "update"):
            self.presenter.update(dt_seconds)
        if self.presenter is not None and hasattr(self.presenter, "after_update"):
            self.presenter.after_update(dt_seconds)

    def _owns_node(self, target: UiNode | None) -> bool:
        if target is None:
            return False
        if target is self:
            return True
        pending = list(self.children)
        while pending:
            node = pending.pop()
            if node is target:
                return True
            pending.extend(node.children)
        return False

    def _accepts_event_scope(self, event: GuiEvent, app: "GuiApplication") -> bool:
        raw = event.pos
        if isinstance(raw, tuple) and len(raw) == 2 and not self.rect.collidepoint(raw):
            lock_object = app.locking_object
            lock_active = bool(app.mouse_point_locked and app.lock_point_pos is not None)
            if not (lock_active and self._owns_node(lock_object)):
                return False
        return True

    def _accepts_content_scope(self, event: GuiEvent, app: "GuiApplication") -> bool:
        raw = event.pos
        content = self.content_rect()
        if isinstance(raw, tuple) and len(raw) == 2 and not content.collidepoint(raw):
            lock_object = app.locking_object
            lock_active = bool(app.mouse_point_locked and app.lock_point_pos is not None)
            if not (lock_active and self._owns_node(lock_object)):
                return False
        return True

    def _clear_descendant_transient_state(self, app: "GuiApplication") -> None:
        """Clear hover and transient press state on every descendant of this window.

        The window refuses pointer events whose position falls outside its rect
        (``_accepts_event_scope``) or outside its content rect — the titlebar
        (``_accepts_content_scope``) — so its content controls never receive the
        motion or release that would clear their hover/press. A control pressed
        or hovered when the pointer jumped out of either region would otherwise
        keep its armed visual (and any press side effect, e.g. a repeat timer)
        stuck. This only clears (never sets) state, so composite controls reset
        their sub-region state correctly; each control invalidates itself only if
        its state actually changed. Controls whose drags own pointer capture or a
        lock point keep receiving events (the cage/lock keeps the pointer in
        scope) and are never interrupted here. Titlebar controls are not
        descendants (the panel dispatches them directly), so they are never
        touched here.
        """
        pending = list(self.children)
        while pending:
            node = pending.pop()
            node.reconcile_hover(False)
            node.reconcile_press(False, app)
            pending.extend(node.children)

    def _dispatch_window_handler(self, event: GuiEvent) -> bool:
        if (
            self.presenter is not None
            and hasattr(self.presenter, "handle_event")
            and self.presenter.handle_event(event)
        ):
            event.prevent_default()
            event.stop_propagation()
            return True
        return False

    def _is_position_in_window_bounds(self, event: GuiEvent) -> bool:
        """Return True when the event carries a position that falls inside this window's rect.

        Windows are opaque to position-based mouse input: any mouse event whose
        position is within ``self.rect`` must be consumed by this window so that it
        does not fall through to windows rendered underneath.
        """
        raw = event.pos
        return isinstance(raw, tuple) and len(raw) == 2 and self.rect.collidepoint(raw)

    def invalidate(self) -> None:
        """Zoomed windows are drawn from a canvas at their display rect.

        Children invalidate with window-space rects, which never match the screen,
        so dirty-region rendering would repaint the wrong area (a moving child was
        not redrawn). Register the screen-space display rect instead.
        """
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        if abs(zoom - 1.0) < 1e-6:
            super().invalidate()
            return
        if self._dirty:
            return
        self._dirty = True
        self._zoom_needs_repaint = True
        if self._invalidation_tracker is not None:
            self._invalidation_tracker.invalidate_rect(self.display_rect)
        if self.parent is not None:
            self.parent.invalidate()

    def _stamp_view_transform(self, event: GuiEvent) -> None:
        """Record this window's render transform on the event for its controls."""
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        event.view_zoom = zoom
        event.view_origin = (int(self.rect.x), int(self.rect.y))

    def _map_event_to_natural(self, event: GuiEvent) -> tuple:
        """Save and rewrite event positions into the window's natural space."""
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        saved = (event.pos, event.rel, event.raw_pos, event.raw_rel)
        if abs(zoom - 1.0) < 1e-6:
            return saved
        origin_x, origin_y = int(self.rect.x), int(self.rect.y)

        def point(value: tuple[int, int] | None) -> tuple[int, int] | None:
            if value is None:
                return None
            return (
                int(origin_x + (value[0] - origin_x) / zoom),
                int(origin_y + (value[1] - origin_y) / zoom),
            )

        def delta(value: tuple[int, int] | None) -> tuple[int, int] | None:
            if value is None:
                return None
            return (int(value[0] / zoom), int(value[1] / zoom))

        event.pos = point(event.pos)
        event.raw_pos = point(event.raw_pos)
        event.rel = delta(event.rel)
        event.raw_rel = delta(event.raw_rel)
        return saved

    @staticmethod
    def _restore_event(event: GuiEvent, saved: tuple) -> None:
        event.pos, event.rel, event.raw_pos, event.raw_rel = saved

    def on_event_capture(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        # Capture phase: propagate normally without opaque-window clamping.
        # Returning True here would prevent the scene from ever reaching the target
        # phase, so child controls would never receive events.
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_transient_state(app)
            return False
        if not self._accepts_content_scope(event, app):
            self._clear_descendant_transient_state(app)
            return False
        return self._dispatch_children(event, app, reverse=False, theme=theme)

    def handle_event(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        # Only the *event* is mapped into this window's space; the application's
        # logical pointer stays in screen space (OS cursor, capture lock rects and
        # other windows all read it).
        self._stamp_view_transform(event)
        saved = self._map_event_to_natural(event)
        try:
            result = self._handle_event_native(event, app, theme)
            return result
        finally:
            self._restore_event(event, saved)

    def _handle_event_native(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_transient_state(app)
            return False
        if self._dispatch_window_handler(event):
            return True
        in_bounds = self._is_position_in_window_bounds(event)
        if not self._accepts_content_scope(event, app):
            # Chrome/titlebar area: consume position-based events to prevent fall-through.
            self._clear_descendant_transient_state(app)
            return in_bounds
        child_handled = self._dispatch_children(event, app, reverse=True, theme=theme)
        return child_handled or in_bounds

    def on_event_bubble(
        self, event: GuiEvent, app: "GuiApplication", theme: "Theme | None" = None
    ) -> bool:
        # Bubble phase: propagate normally without opaque-window clamping.
        # The target phase (handle_event) already ensures fall-through prevention.
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_transient_state(app)
            return False
        if not self._accepts_content_scope(event, app):
            self._clear_descendant_transient_state(app)
            return False
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def dispose(self) -> None:
        self.release_visibility_transition_resources()
        controller = self.shear_controller
        if controller is not None:
            release = getattr(controller, "dispose", None)
            if callable(release):
                release()
        self.shear_controller = None
        self.shear_active = False
        super().dispose()
