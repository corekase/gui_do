"""Window control motion mixin: titlebar shear-drag hooks, content-host rect
synchronization, subtree translation and virtual-size resize.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from ...app.virtual_resolution import virtual_resolution_for

if TYPE_CHECKING:
    import pygame

    from ...graphics.shear_window import ShearWindowController
    from ..base.ui_node import UiNode
    from .window_control import _WindowContentHost


class _WindowControlMotionMixin:
    """Drag hooks and content-host geometry synchronization
    (mixin for WindowControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowControl owns the runtime attributes.
        rect: Rect
        children: list[UiNode]
        titlebar_height: int
        presenter: object | None
        shear_active: bool
        _content_host: _WindowContentHost
        _content_host_rect_dirty: bool
        _content_size: tuple[int, int]
        _render_zoom_active: bool

        def _resolved_window_effects(self) -> dict: ...

        def content_rect(self) -> Rect: ...

        def resize(self, width: int, height: int) -> None: ...

    # Shear-effect controller; lazily created on the first titlebar drag
    # (see ``on_titlebar_drag_start``). Declared at class level because the
    # lazy creation site precedes ``__init__`` in class-body order.
    shear_controller: ShearWindowController | None

    # --- Shear window effects drag event hooks ---
    def on_titlebar_drag_start(
        self, mouse_pos: tuple[int, int], surface: pygame.Surface | None = None
    ) -> None:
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

    def on_titlebar_drag_update(
        self, mouse_pos: tuple[int, int] | None, *, blocked: bool = False
    ) -> None:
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

    def on_titlebar_drag_end(
        self, mouse_pos: tuple[int, int] | None = None, *, blocked: bool = False
    ) -> None:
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
            _WindowControlMotionMixin._translate_subtree(child, dx, dy)

    def _notify_presenter_resized(self) -> None:
        if getattr(self, "_render_zoom_active", False):
            return
        if self.presenter is not None and hasattr(self.presenter, "on_resize"):
            self.presenter.on_resize(Rect(self.rect))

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
