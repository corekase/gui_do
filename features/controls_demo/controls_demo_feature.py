"""Empty Controls Demo feature replacing the former Systems window."""

from __future__ import annotations

from typing import ClassVar

from gui_do import Feature, WindowControl
from gui_do.features.data_driven_runtime import create_feature_presented_window

from .controls_demo_presenter import ControlsDemoPresenter
from .controls_demo_specs import CONTROLS_DEMO_WINDOW_SPEC


class ControlsDemoFeature(Feature):
    """Own the Controls Demo window.

    The window intentionally has no content yet. It keeps the former Systems
    window's footprint and task-bar slot so future controls can be added here
    without changing the app shell again.
    """

    HOST_REQUIREMENTS: ClassVar[dict[str, tuple[str, ...]]] = {
        "build": ("app", "root"),
    }

    def __init__(self) -> None:
        super().__init__("controls_demo_feature", scene_name="main")
        self.window: WindowControl | None = None

    def build(self, host: object) -> None:
        self.window = create_feature_presented_window(
            host,
            feature=self,
            presenter_cls=ControlsDemoPresenter,
            spec=CONTROLS_DEMO_WINDOW_SPEC,
            window_control_cls=WindowControl,
        )


__all__ = ["ControlsDemoFeature"]
