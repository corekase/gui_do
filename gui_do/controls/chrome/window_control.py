from typing import TYPE_CHECKING, cast
from time import perf_counter
import pygame
from pygame import Rect
from pygame.draw import rect as draw_rect

from ...events.gui_event import EventPhase, GuiEvent
from ...app.first_frame_profiler import first_frame_profiler
from ..base.ui_node import ControlContainer, UiNode
from ..input.image_button_control import ImageButtonControl
from ...graphics import load_pristine_surface
from ...graphics.frame_quality import animation_frame_serial, current_animation_quality
from ...graphics.window_visibility_transition import WindowVisibilityTransitionController
from ...app.error_handling import logical_error
from ...app.virtual_resolution import virtual_resolution_for

if TYPE_CHECKING:
    from pathlib import Path

    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ..composite.panel_control import PanelControl
    from ...graphics.built_in_factory import BuiltInGraphicsFactory, InteractiveVisuals, WindowChromeVisuals
    from ...graphics.shear_window import ShearWindowController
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

    def on_event_capture(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        return self._dispatch_children(event, app, reverse=False, theme=theme)

    def handle_event(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def on_event_bubble(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def draw(self, surface: pygame.Surface, theme: "ColorTheme") -> None:
        for child in self.children:
            if child.visible:
                child.draw(surface, theme)



class WindowControl(UiNode, ControlContainer):

    # Shear-effect controller; lazily created on the first titlebar drag
    # (see ``on_titlebar_drag_start``). Declared at class level because the
    # lazy creation site precedes ``__init__`` in class-body order.
    shear_controller: "ShearWindowController | None"

    # --- Shear window effects drag event hooks ---
    def on_titlebar_drag_start(self, mouse_pos: tuple[int, int], surface: pygame.Surface | None = None) -> None:
        """
        Called when the user starts dragging the window via the title bar.
        If shear_enabled is enabled, start the shear effect.
        """
        effects = self._resolved_window_effects()
        if effects.get('shear_enabled', True):
            if self.shear_controller is None:
                # Lazy import to avoid circular dependency
                from ...graphics.shear_window import ShearWindowController
                self.shear_controller = ShearWindowController(self)
            self.shear_controller.start_drag(mouse_pos, surface)
            self.shear_active = True
        else:
            self.shear_active = False
        # Existing drag logic continues here

    def on_titlebar_drag_update(self, mouse_pos: tuple[int, int] | None, *, blocked: bool = False) -> None:
        """
        Called on each drag update (mouse move) while dragging the title bar.
        """
        if self.shear_active and self.shear_controller:
            update_drag = getattr(self.shear_controller, "update_drag", None)
            if update_drag is not None:
                try:
                    update_drag(mouse_pos, blocked=blocked)
                except TypeError:
                    update_drag(mouse_pos)
        # Existing drag update logic continues here

    def on_titlebar_drag_end(self, mouse_pos: tuple[int, int] | None = None, *, blocked: bool = False) -> None:
        """
        Called when the user releases the drag on the title bar.
        """
        if self.shear_active and self.shear_controller:
            end_drag = getattr(self.shear_controller, "end_drag", None)
            if end_drag is not None:
                try:
                    end_drag(mouse_pos, blocked=blocked)
                except TypeError:
                    end_drag(mouse_pos)
            self.shear_active = self.shear_controller.is_active()
        # Existing drag end logic continues here

    """Window container with title bar and child controls."""

    presenter: object | None = None
    _TITLEBAR_MIN_HEIGHT = 14

    def _active_render_zoom(self) -> float:
        """The zoom the current draw pass renders at.

        During a buffered animation frame the subtree is rendered at the canvas
        ``render_zoom`` and then scaled to the live display rect. Chrome bitmaps
        must be designed against that same ratio: using the live tween zoom made
        the titlebar and hide icon grow at a different rate than the window.
        """
        if bool(getattr(self, "_render_zoom_active", False)):
            value = getattr(self, "_render_zoom_value", None)
            if isinstance(value, (int, float)) and float(value) > 0.0:
                return float(value)
        return float(getattr(self, "zoom", 1.0) or 1.0)

    def _feature_zoom(self, theme: "ColorTheme") -> float:
        """This window's feature-reference ratio relative to the session display scale.

        The window's geometry resolves through its own virtual-resolution
        profile (the feature's reference calibration); fonts and paint resolve
        through the session-level theme factory. This ratio is the factor that
        brings the font/paint channel into agreement with the geometry channel
        so controls scale uniformly. Returns 1.0 when the window carries no
        profile (session calibration) or the two scales already agree.
        """
        profile = self.virtual_resolution
        if profile is None:
            return 1.0
        display_scale = max(0.05, float(getattr(theme, "display_scale", 1.0) or 1.0))
        return float(profile.scale_factor) / display_scale

    def _scaled_titlebar_min_height(self, zoom: float | None = None) -> int:
        """Design minimum titlebar height at a given render zoom.

        ``zoom`` defaults to the window's live render zoom. Pass the canvas
        ``render_zoom`` when rendering a buffered animation frame: using the
        live (animating) zoom there made the titlebar and its text grow at a
        different rate than the scaled subtree.
        """
        render_zoom = float(getattr(self, "zoom", 1.0) or 1.0) if zoom is None else float(zoom)
        return max(1, round(self._TITLEBAR_MIN_HEIGHT * render_zoom))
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

    def begin_visibility_transition(self, visible: bool, *, app: object = None, binding: object = None) -> None:
        effects = self._resolved_window_effects()
        hide_show_enabled = bool(effects.get("hide_show_enabled", False))
        grow_shrink_enabled = bool(effects.get("grow_shrink_enabled", False))
        if hide_show_enabled and grow_shrink_enabled:
            raise logical_error(
                "window visibility transition must enable at most one of hide_show_enabled or grow_shrink_enabled",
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
            "shear_enabled": True if source.get("shear_enabled") is None else bool(source.get("shear_enabled")),
            "hide_show_enabled": False if source.get("hide_show_enabled") is None else bool(source.get("hide_show_enabled")),
            "grow_shrink_enabled": False if source.get("grow_shrink_enabled") is None else bool(source.get("grow_shrink_enabled")),
        }

    def release_visibility_transition_resources(self) -> None:
        controller = self.visibility_transition_controller
        if controller is None:
            return
        controller.dispose()
        self.visibility_transition_controller = None

    def _mark_content_host_rect_dirty(self) -> None:
        self._content_host_rect_dirty = True

    def _sync_content_host_rect(self) -> None:
        if getattr(self, "_render_zoom_active", False):
            return
        if not self._content_host_rect_dirty:
            return
        previous_rect = Rect(self._content_host.rect)
        content_rect = self.content_rect()
        if previous_rect != content_rect:
            delta_x = int(content_rect.x - previous_rect.x)
            delta_y = int(content_rect.y - previous_rect.y)
            if delta_x != 0 or delta_y != 0:
                self._translate_subtree(self._content_host, delta_x, delta_y)
            self._content_host.rect = Rect(content_rect)
        self._content_host_rect_dirty = False

    @staticmethod
    def _translate_subtree(node: UiNode, dx: int, dy: int) -> None:
        for child in node.children:
            child.rect.x += int(dx)
            child.rect.y += int(dy)
            WindowControl._translate_subtree(child, dx, dy)

    def _notify_presenter_resized(self) -> None:
        if getattr(self, "_render_zoom_active", False):
            return
        if self.presenter is not None and hasattr(self.presenter, "on_resize"):
            self.presenter.on_resize(Rect(self.rect))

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

    def set_virtual_size(self, width: int, height: int) -> None:
        """Resize this window in virtual (authoring) space.

        The virtual size is converted to physical pixels through this window's
        own virtual-resolution profile (the feature's reference calibration,
        set by ``attach_feature_virtual_resolution``), then the window is
        resized in physical pixels via :meth:`resize`. The presenter's
        :meth:`~gui_do.WindowPresenter.on_virtual_size_changed` hook fires
        afterwards with the virtual size so user code can re-sync.

        This is the runtime grow/shrink knob expressed in the feature's
        authoring space; callers never apply a scale factor by hand. The
        window's physical rect is updated by the resize. A canvas whose logical
        size was pinned with :meth:`~gui_do.CanvasControl.set_logical_size`
        keeps its drawing space stable — presentation scales the fixed logical
        buffer to the new physical rect.
        """
        profile = virtual_resolution_for(self)
        virtual_w = max(1, int(width))
        virtual_h = max(1, int(height))
        physical_w, physical_h = profile.virtual_to_physical_size((virtual_w, virtual_h))
        self.resize(physical_w, physical_h)
        if self.presenter is not None and hasattr(self.presenter, "on_virtual_size_changed"):
            self.presenter.on_virtual_size_changed(virtual_w, virtual_h)

    # set_pos is removed; window position is managed by the tiler only.

    # set_rect is removed; window rect is managed by the tiler only.

    @property
    def title_font_role(self) -> str:
        return self._title_font_role

    @title_font_role.setter
    def title_font_role(self, value: str) -> None:
        next_role = str(value).strip()
        if not next_role:
            raise logical_error("title_font_role must be a non-empty string", subsystem="gui.controls", operation="WindowControl.title_font_role", source_skip_frames=1)
        self._title_font_role = next_role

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

    def _draw_default_window_background(
        self, surface: pygame.Surface, theme: "ColorTheme", factory: "BuiltInGraphicsFactory", *, visible_for_visuals: bool
    ) -> None:
        visual_size = (
            self.rect.width,
            self.rect.height,
            round(float(getattr(factory, "scale", 1.0)), 4),
        )
        if self._frame_visuals is None or self._frame_visual_size != visual_size:
            self._frame_visuals = factory.build_frame_visuals(self.rect)
            self._frame_visual_size = visual_size
        selected = factory.resolve_visual_state(
            self._frame_visuals,
            visible=bool(visible_for_visuals),
            enabled=self.enabled,
            armed=False,
            hovered=False,
        )
        surface.blit(selected, self.rect)

    @property
    def display_rect(self) -> Rect:
        """Screen rect the window occupies after render zoom (one transform)."""
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        if abs(zoom - 1.0) < 1e-6:
            return Rect(self.rect)
        return Rect(
            int(self.rect.x),
            int(self.rect.y),
            max(1, round(int(self.rect.width) * zoom)),
            max(1, round(int(self.rect.height) * zoom)),
        )

    @property
    def painted_rect(self) -> Rect:
        """Screen rect the window is *actually* painted into this frame.

        A visibility transition composites the window from a natural-size buffer
        scaled by its progress, so during an open/close animation this is smaller than
        ``display_rect``. Anything drawn in screen space over the window (focus hints)
        must use this rect or it stays at the settled size while the window grows.
        """
        controller = self.visibility_transition_controller
        if controller is not None:
            rect = controller.painted_rect()
            if rect is not None:
                return Rect(rect)
        return self.display_rect

    @property
    def painted_scale(self) -> float:
        """Scale applied to this window's content in the current frame."""
        base = self.rect
        fallback = float(getattr(self, "zoom", 1.0) or 1.0)
        if base.width <= 0:
            return fallback
        return float(self.painted_rect.width) / float(base.width)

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
                "include_window_hide_image_button": getattr(spec, "include_window_hide_image_button", None),
            }
        hide_value = raw.get("include_window_hide_image_button")
        return {
            "include_window_hide_image_button": True if hide_value is None else bool(hide_value),
        }

    def set_titlebar_controls(self, spec: dict | object | None) -> None:
        self.titlebar_controls = self._normalize_titlebar_controls(spec)

    def _include_window_hide_image_button(self) -> bool:
        return bool(self.titlebar_controls.get("include_window_hide_image_button", True))

    def _fit_titlebar_height_to_font(self, theme: "ColorTheme") -> None:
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

    def _ensure_hide_control_button_visuals(self, theme: "ColorTheme") -> None:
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
        self._hide_control_button.set_bitmaps(visuals.idle, visuals.hover, visuals.armed, factory=factory)
        self._hide_control_visual_size = visual_key

    def handle_titlebar_control_event(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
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
        self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None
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

    def _handle_titlebar_control_event_native(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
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

    def move_by(self, dx: int, dy: int) -> None:
        if dx == 0 and dy == 0:
            return
        self.rect.x += int(dx)
        self.rect.y += int(dy)

        def _move_subtree(node: UiNode) -> None:
            node.rect.x += int(dx)
            node.rect.y += int(dy)
            for descendant in node.children:
                _move_subtree(descendant)

        for child in self.children:
            _move_subtree(child)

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

    def _clear_descendant_hovers(self) -> None:
        """Clear hover on every hover-capable descendant of this window.

        The window refuses pointer events whose position falls outside its rect
        (``_accepts_event_scope``) or outside its content rect — the titlebar
        (``_accepts_content_scope``) — so its content controls never receive the
        motion that would clear their hover. A control hovered when the pointer
        jumped out of either region would otherwise keep its hover visual (stuck
        hover). This only clears (never sets) hover, so composite controls reset
        their sub-region hover correctly; each control invalidates itself only if
        its hover actually changed. Titlebar controls are not descendants (the
        panel dispatches them directly), so they are never touched here.
        """
        pending = list(self.children)
        while pending:
            node = pending.pop()
            node.reconcile_hover(False)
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

    def on_event_capture(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        # Capture phase: propagate normally without opaque-window clamping.
        # Returning True here would prevent the scene from ever reaching the target
        # phase, so child controls would never receive events.
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_hovers()
            return False
        if not self._accepts_content_scope(event, app):
            self._clear_descendant_hovers()
            return False
        return self._dispatch_children(event, app, reverse=False, theme=theme)

    def handle_event(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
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

    def _handle_event_native(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_hovers()
            return False
        if self._dispatch_window_handler(event):
            return True
        in_bounds = self._is_position_in_window_bounds(event)
        if not self._accepts_content_scope(event, app):
            # Chrome/titlebar area: consume position-based events to prevent fall-through.
            self._clear_descendant_hovers()
            return in_bounds
        child_handled = self._dispatch_children(event, app, reverse=True, theme=theme)
        return child_handled or in_bounds

    def on_event_bubble(self, event: GuiEvent, app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        # Bubble phase: propagate normally without opaque-window clamping.
        # The target phase (handle_event) already ensures fall-through prevention.
        if not self._accepts_event_scope(event, app):
            self._clear_descendant_hovers()
            return False
        if not self._accepts_content_scope(event, app):
            self._clear_descendant_hovers()
            return False
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def _draw_standard(
        self,
        surface: pygame.Surface,
        theme: "ColorTheme",
        *,
        force_visible_visuals: bool = False,
    ) -> None:
        self._sync_content_host_rect()
        visible_for_visuals = bool(self.visible or force_visible_visuals)
        factory = theme.graphics_factory
        if not self.restore_pristine(surface):
            self._draw_default_window_background(
                surface,
                theme,
                factory,
                visible_for_visuals=visible_for_visuals,
            )
        self.ensure_chrome_layout(theme, record_profile=True)
        chrome = cast("WindowChromeVisuals", self._chrome)
        title_bitmap = chrome.title_bar_active if self.active else chrome.title_bar_inactive
        # Blit the bar at the bitmap's own size: the bitmap centres the title for
        # *its* height, so using a different rect height pushed the text down.
        bar_rect = self.title_bar_rect()
        target = (max(1, int(bar_rect.width)), max(1, int(bar_rect.height)))
        if title_bitmap.get_size() != target:
            key = (id(title_bitmap), target)
            if getattr(self, "_bar_scaled_key", None) != key:
                from pygame.transform import smoothscale

                self._bar_scaled = smoothscale(title_bitmap, target)
                self._bar_scaled_key = key
            surface.blit(self._bar_scaled, bar_rect.topleft)
        else:
            surface.blit(title_bitmap, bar_rect.topleft)
        border_width = max(1, round(2 * self._active_render_zoom()))
        draw_rect(surface, theme.dark, self.rect, border_width)
        include_hide = self._include_window_hide_image_button()
        if include_hide:
            self._ensure_hide_control_button_visuals(theme)
            self._sync_hide_control_button_rect()
        self._hide_control_button.enabled = self.enabled
        self._hide_control_button.visible = visible_for_visuals and include_hide
        if include_hide:
            self._hide_control_button.draw(surface, theme)

        # Debug overlay removed; normal rendering restored.

        if not self.enabled:
            overlay_size = (self.rect.width, self.rect.height)
            if self._disabled_overlay is None or self._disabled_overlay_size != overlay_size:
                wash = pygame.Surface((self.rect.width, self.rect.height), pygame.SRCALPHA)
                wash.fill((50, 50, 50, 120))
                self._disabled_overlay = wash
                self._disabled_overlay_size = overlay_size
            surface.blit(self._disabled_overlay, self.rect.topleft)
        previous_clip = surface.get_clip()
        content_clip = self.content_rect()
        clip_rect = previous_clip.clip(content_clip)
        surface.set_clip(clip_rect)
        try:
            # The window's geometry resolves through its feature-reference
            # profile while fonts/paint resolve through the session-level theme.
            # Compose the feature zoom into the theme handed to content children
            # so their text and bitmaps scale with their rects. During animation
            # ``theme`` is already ``theme.scaled(render_zoom)``; the composed
            # ``scaled()`` layers the feature ratio on top without losing it.
            feature_zoom = self._feature_zoom(theme)
            content_theme = (
                theme.scaled(feature_zoom)
                if abs(feature_zoom - 1.0) > 1e-6 and hasattr(theme, "scaled")
                else theme
            )
            for child in self.children:
                if child.visible:
                    # ``content_theme`` may be a ScaledThemeView, which
                    # duck-types ColorTheme at runtime but is not statically
                    # compatible. See the theme-typing note in AGENTS.md
                    # (protocol refactor is tracked future work).
                    child.draw(surface, content_theme)  # type: ignore[arg-type]
        finally:
            surface.set_clip(previous_clip)

    def ensure_chrome_layout(self, theme: "ColorTheme", *, record_profile: bool = False) -> None:
        """Build the title bar at design size and let the blit scale it.

        Chrome rasterised at postage-stamp sizes loses its bands and colours; the
        bitmap is therefore always generated at natural size from the unscaled
        factory and scaled into the drawn bar with ``smoothscale``.
        """
        zoom = self._active_render_zoom()
        factory_for = getattr(theme, "factory_for", None)
        factory = factory_for(1.0) if callable(factory_for) else theme.graphics_factory
        font_revision = factory.font_revision()
        design_width = max(1, round(int(self.rect.width) / zoom))
        # ``titlebar_height`` is a physical pixel count, but the factory
        # resolves sizes through its scale (the display scale for the
        # assigned factory). Feed *design* pixels in, or the resolved bar
        # height written back below doubles on every rebuild at display
        # scales above 1 — an unbounded titlebar growth loop that grows
        # the window taller every frame.
        factory_scale = max(0.05, float(getattr(factory, "scale", 1.0)))
        design_bar = max(1, round(int(self.titlebar_height) / (zoom * factory_scale)))
        chrome_key = (design_width, design_bar, self.title, self.title_font_role, font_revision)
        if self._chrome is not None and self._chrome_size == chrome_key:
            return

        start = perf_counter()
        chrome_visuals = factory.build_window_chrome_visuals(
            design_width,
            design_bar,
            self.title,
            title_font_role=self.title_font_role,
        )
        self._chrome = chrome_visuals
        old_titlebar_height = self.titlebar_height
        old_total_height = int(self.rect.height)
        chrome_height = chrome_visuals.title_bar_active.get_height()
        self.titlebar_height = max(
            self._scaled_titlebar_min_height(), max(1, round(chrome_height * zoom))
        )
        self.rect.height = int(self._content_size[1] + self.titlebar_height)
        if self.titlebar_height != old_titlebar_height:
            self._mark_content_host_rect_dirty()
            self._sync_content_host_rect()
        if self.titlebar_height != old_titlebar_height or int(self.rect.height) != old_total_height:
            self._notify_presenter_resized()
        self._chrome_size = chrome_key
        if record_profile:
            first_frame_profiler().record_once(
                "control.first_draw",
                f"window:{self.control_id}",
                (perf_counter() - start) * 1000.0,
                detail=f"title={self.title}",
            )

    def draw(self, surface: pygame.Surface, theme: "ColorTheme") -> None:
        # Workspace suppression: a window outside the current workspace must not be
        # drawn by ANY path (visibility transitions and prewarm bypass the scene's
        # own filtering and painted it at its stale, overlapping position).
        if bool(getattr(self, "_workspace_hidden", False)):
            return
        # A visibility transition owns the draw: render it directly in screen space.
        # Routing through the zoom canvas would composite the transition's
        # screen-space ``painted_rect`` into the local-space canvas, clipping the
        # grow/fade. The transition's ``render`` already accounts for the live zoom
        # via ``painted_rect`` (``progress * zoom`` scaling around the slot centre),
        # so the zoom tween's visual effect is preserved without the zoom canvas.
        controller = self.visibility_transition_controller
        if controller is not None and controller.should_render():
            self._draw_at_native(surface, theme)
            return
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        # A zoom tween must stay on the animation path even as it approaches 1.0,
        # otherwise it snaps to a full native rebuild for the last frames.
        animating = bool(getattr(self, "_window_zoom_animating", False))
        if abs(zoom - 1.0) < 1e-6 and not animating:
            self._draw_at_native(surface, theme)
            return
        self._draw_zoomed(surface, theme, zoom)

    def _draw_zoomed(self, surface: pygame.Surface, theme: "ColorTheme", zoom: float) -> None:
        """Draw the window with its whole subtree laid out at ``zoom``.

        Every rect in the subtree is re-placed relative to the window origin and
        scaled by ``zoom``, then drawn into a display-sized canvas with a theme
        whose graphics factory resolves sizes at the same ratio. Text, frames and
        bitmaps are therefore rasterised at their final size (no down-blit), and
        the original geometry is restored afterwards.

        While a size tween is in flight the subtree is instead drawn once at
        natural size and the finished buffer is scaled to the animation frame:
        scaling geometry every frame forces every control to rebuild its
        bitmaps (rounded buttons flood-fill their background) at a new pixel
        size, which is far more expensive than one smoothscale. The crisp native
        pass returns as soon as the tween settles.
        """
        if self._should_use_buffered_zoom():
            self._draw_zoomed_buffered(surface, theme, zoom)
            return
        display = self.display_rect
        canvas = self._render_zoomed_canvas(theme, zoom)
        surface.blit(canvas, display.topleft)
        # Keep the window dirty while zoomed. Child invalidate() calls can early-out on
        # a stale ``_dirty`` flag (verified: the window stayed clean when a slider
        # invalidated), so relying on the subtree to mark the window leaves moving
        # children unrepainted. The ``invalidate`` override maps this to the display
        # rect, so the cost is this window only.
        self.invalidate()
        self._zoom_needs_repaint = False

    def _render_zoomed_canvas(
        self, theme: "ColorTheme", render_zoom: float
    ) -> pygame.Surface:
        """Render the subtree at ``render_zoom`` into the reusable zoom canvas."""
        size = (
            max(1, round(int(self.rect.width) * render_zoom)),
            max(1, round(int(self.rect.height) * render_zoom)),
        )
        if self._zoom_canvas is None or self._zoom_canvas_size != size:
            self._zoom_canvas = pygame.Surface(size, pygame.SRCALPHA)
            self._zoom_canvas_size = size
        canvas = self._zoom_canvas
        canvas.fill((0, 0, 0, 0))
        origin_x, origin_y = int(self.rect.x), int(self.rect.y)
        entries = self._subtree_rects()
        old_titlebar_height = int(self.titlebar_height)
        previous_render_zoom = getattr(self, "_render_zoom_value", None)
        self._render_zoom_active = True
        self._render_zoom_value = float(render_zoom)
        try:
            self._scale_rects(entries, render_zoom, origin_x, origin_y)
            # The titlebar is chrome measured in design pixels: scale its real
            # current height with the subtree. Using the *minimum* design height
            # (or the live tween zoom) made the bar shorter than the window's
            # actual bar during buffered animation, then jump at settle.
            self.titlebar_height = max(
                1, round(old_titlebar_height * render_zoom)
            )
            scaled_theme = theme.scaled(render_zoom) if hasattr(theme, "scaled") else theme
            # ScaledThemeView is a duck-typed proxy for ColorTheme, not a static
            # subtype; the handoff is safe at runtime. See AGENTS.md "Theme-typing debt".
            self._draw_at_native(canvas, scaled_theme)  # type: ignore[arg-type]
        finally:
            self._restore_rects(entries)
            self.titlebar_height = old_titlebar_height
            self._render_zoom_active = False
            self._render_zoom_value = previous_render_zoom
            # The titlebar buttons are positioned by ``hide_control_rect`` in WINDOW
            # space; the scaled pass leaves them in canvas coordinates, so a click
            # in window space never hit them (hide worked only unscaled).
            self._sync_hide_control_button_rect()
        return canvas

    def _should_use_buffered_zoom(self) -> bool:
        """True while a size tween runs and no visibility/shear effect owns the draw."""
        if not bool(getattr(self, "_window_zoom_animating", False)):
            return False
        if self._render_zoom_active:
            return False
        controller = self.visibility_transition_controller
        return not (controller is not None and controller.should_render())

    def _draw_zoomed_buffered(
        self, surface: pygame.Surface, theme: "ColorTheme", zoom: float
    ) -> None:
        """Render at the tween's starting scale, then scale to the live frame.

        Controls keep the bitmaps they built at rest, so an animation frame costs
        one window draw plus one ``smoothscale`` instead of re-rasterising every
        control at a new pixel size. Rendering (rather than snapshotting once)
        keeps live content updating during the tween.
        """
        reference = getattr(self, "_window_zoom_animation_reference", None)
        if not isinstance(reference, (int, float)) or float(reference) <= 0.0:
            reference = float(zoom)
            self._window_zoom_animation_reference = reference
        target = getattr(self, "_window_zoom_animation_target", None)
        warm_at = getattr(self, "_window_zoom_warm_at", None)
        if (
            isinstance(target, (int, float))
            and isinstance(warm_at, (int, float))
            and abs(float(target) - float(reference)) > 1e-6
        ):
            progress = (float(zoom) - float(reference)) / (float(target) - float(reference))
            if progress >= float(warm_at):
                # Move the reference onto the final scale so this window's
                # controls rebuild once, spread across the tween, and the native
                # frame at settle time hits warm caches.
                reference = float(target)
                self._window_zoom_animation_reference = reference
        quality = current_animation_quality()
        render_zoom = float(reference) * quality.buffer_scale
        render_size = (
            max(1, round(int(self.rect.width) * render_zoom)),
            max(1, round(int(self.rect.height) * render_zoom)),
        )
        at_target = (
            isinstance(target, (int, float))
            and abs(float(reference) - float(target)) <= 1e-6
        )
        hold_target = bool(at_target and quality.freeze_target_phase)
        bucket = animation_frame_serial() // max(1, quality.buffer_redraw_divisor)
        cache_token = (
            (round(render_zoom, 4), "settle")
            if hold_target
            else (round(render_zoom, 4), bucket)
        )
        canvas = self._zoom_canvas
        cache_valid = (
            self._zoom_canvas_token == cache_token
            and canvas is not None
            and canvas.get_size() == render_size
        )
        if (
            canvas is None
            or (not hold_target and quality.buffer_redraw_divisor <= 1)
            or not cache_valid
        ):
            canvas = self._render_zoomed_canvas(theme, render_zoom)
            self._zoom_canvas_token = cache_token

        display = self.display_rect
        target_size = (max(1, int(display.width)), max(1, int(display.height)))
        source_size = canvas.get_size()
        if target_size == source_size:
            surface.blit(canvas, display.topleft)
        else:
            scaled = self._animated_zoom_scaled
            width, height = target_size
            if scaled is None or width > scaled.get_width() or height > scaled.get_height():
                capacity = (
                    max(width, int((scaled.get_width() if scaled is not None else width) * 1.5)),
                    max(height, int((scaled.get_height() if scaled is not None else height) * 1.5)),
                )
                scaled = pygame.Surface(capacity, pygame.SRCALPHA)
                self._animated_zoom_scaled = scaled
                self._animated_zoom_scaled_size = capacity
            target = scaled.subsurface(pygame.Rect(0, 0, width, height))
            transform = (
                pygame.transform.smoothscale
                if quality.smooth_scale
                else pygame.transform.scale
            )
            transform(canvas, target_size, target)
            surface.blit(target, display.topleft)
        self.invalidate()
        self._zoom_needs_repaint = False

    def _subtree_rects(self) -> list[tuple[UiNode, Rect]]:
        """Snapshot every rect in this window's subtree (for scaling/restore)."""
        entries: list[tuple[UiNode, Rect]] = [(self, Rect(self.rect))]
        stack = list(self.children)
        while stack:
            node = stack.pop()
            rect = getattr(node, "rect", None)
            if isinstance(rect, Rect):
                entries.append((node, Rect(rect)))
            stack.extend(getattr(node, "children", ()))
        return entries

    @staticmethod
    def _scale_rects(
        entries: list[tuple[UiNode, Rect]], zoom: float, origin_x: int, origin_y: int
    ) -> None:
        """Re-place each rect relative to the window origin, scaled by ``zoom``."""
        for node, rect in entries:
            scaled = node.rect
            scaled.x = round((rect.x - origin_x) * zoom)
            scaled.y = round((rect.y - origin_y) * zoom)
            scaled.width = max(1, round(rect.width * zoom))
            scaled.height = max(1, round(rect.height * zoom))

    @staticmethod
    def _restore_rects(entries: list[tuple[UiNode, Rect]], ) -> None:
        for node, rect in entries:
            node.rect = Rect(rect)

    def _draw_at_native(self, surface: pygame.Surface, theme: "ColorTheme") -> None:
        transition_controller = self.visibility_transition_controller
        if transition_controller is not None and transition_controller.should_render():
            transition_controller.render(
                surface,
                theme,
                lambda s, t: self._draw_standard(s, t, force_visible_visuals=True),
            )
            return
        # If shear effect is active, render from a fresh per-frame snapshot.
        if self.shear_active and self.shear_controller:
            self.shear_controller.render(surface, theme, self._draw_standard)
            self.shear_active = self.shear_controller.is_active()
            return
        self._draw_standard(surface, theme)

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
