from typing import TYPE_CHECKING

from pygame import Rect
from ..base.ui_node import UiNode
from .window_control import WindowControl

if TYPE_CHECKING:
    from ...events.gui_event import GuiEvent


class WindowPresenter:
    """
    Presenter/controller for a WindowControl.

    The presenter owns window content controls and window-level behavior while
    WindowControl owns chrome and host-level routing concerns.
    """

    def __init__(self, window: WindowControl | None = None):
        self.window = window
        self.controls: list[UiNode] = []

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    def on_attach(self, window: WindowControl) -> None:
        """Called when this presenter is attached to a window."""

    def on_detach(self, window: WindowControl) -> None:
        """Called when this presenter is detached from a window."""

    def on_create(self) -> None:
        """Called once when presenter wiring is complete. Override to build controls."""
        return

    def on_show(self) -> None:
        """Called when the window becomes visible."""

    def on_close(self) -> None:
        """Called when the window closes or is hidden."""

    def on_hide(self) -> None:
        """Called when the window becomes hidden."""

    def on_resize(self, new_rect: Rect) -> None:
        """Called when the window's outer rect size changes."""

    def on_virtual_size_changed(self, width: int, height: int) -> None:
        """Called when the window's virtual size changes via ``set_virtual_size``.

        The window's physical rect has already been updated when this fires.
        Override to re-sync user code (canvas logical space, hit-math, feature
        state) after a programmatic virtual resize. Features that pin their
        canvas logical size (via :meth:`~gui_do.CanvasControl.set_logical_size`)
        do not need this hook — their logical space is stable by construction;
        it exists for features whose user code tracks the window's virtual size.
        """

    def before_update(self, dt_seconds: float) -> None:
        """Called before window child updates run for this frame."""

    def after_update(self, dt_seconds: float) -> None:
        """Called after window child updates run for this frame."""

    def add_control(self, control: UiNode) -> UiNode:
        if self.window is None:
            raise RuntimeError("WindowPresenter.add_control called before attach")
        self.window.add(control)
        self.controls.append(control)
        return control

    def remove_control(self, control: UiNode) -> bool:
        if self.window is None:
            return False
        removed = self.window.remove(control)
        if removed and control in self.controls:
            self.controls.remove(control)
        return removed

    def clear_controls(self, *, dispose: bool = False) -> int:
        if self.window is None:
            self.controls.clear()
            return 0
        removed = self.window.clear_children(dispose=dispose)
        self.controls.clear()
        return removed

    def handle_event(self, event: "GuiEvent") -> bool:
        """Override to handle window-level events before child dispatch."""
        return False

    def update(self, dt_seconds: float) -> None:
        """Override to update presenter-level state per frame."""
