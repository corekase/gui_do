"""Window presenter for the empty Controls Demo window."""

from __future__ import annotations

from gui_do.controls.chrome.window_presenter import WindowPresenter


class ControlsDemoPresenter(WindowPresenter):
    """Presenter shell for the Controls Demo window.

    The window is intentionally empty for now; future controls can be built
    here without changing the demo bootstrap wiring.
    """

    def __init__(self, feature, host) -> None:
        super().__init__(None)
        self.feature = feature
        self.host = host

    def on_create(self) -> None:
        # The window is managed by the task bar and must start hidden.
        self.window.visible = False


__all__ = ["ControlsDemoPresenter"]
