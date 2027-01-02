"""Window presenter for Mandelbrot demo controls."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from pygame import Rect

from gui_do import ButtonControl, CanvasControl, LabelControl
from gui_do.app.virtual_resolution import virtual_resolution_for
from gui_do.controls.chrome.window_presenter import WindowPresenter

from .mandelbrot_specs import (
    _BTN_GAP,
    _BTN_H,
    _CANVAS_H,
    _CANVAS_W,
    _PAD,
    _ROW_PAD,
    _SPLIT_GAP,
    _STATUS_H,
    MANDEL_SPLIT_KEYS,
)



# --- Refactored: Use gui_do presenter control builder and layout helpers ---
from gui_do.features.scene.presenter_control_builders import ControlFactory, PanelPresenterMixin
from gui_do.features.scene.layout_geometry import VerticalGridSequencePlacer

class MandelbrotPresenter(WindowPresenter, PanelPresenterMixin):
    """Constructs the Mandelbrot window controls and wires them to the feature."""

    def __init__(self, feature: object, host: object) -> None:
        super().__init__(None)
        self.feature = feature
        self.host = host

    def on_create(self) -> None:
        feature = self.feature
        host = self.host
        window = self.window
        if window is None:
            return
        content_rect = window.content_rect()
        # Layout constants are design-px; resolve them through the host's
        # virtual resolution (identity when none is configured).
        vr = virtual_resolution_for(host)
        pad = vr.resolve(_PAD)
        canvas_w = vr.resolve(_CANVAS_W)
        canvas_h = vr.resolve(_CANVAS_H)
        btn_w = vr.resolve(120)
        btn_h = vr.resolve(_BTN_H)
        btn_gap = vr.resolve(_BTN_GAP)
        row_pad = vr.resolve(_ROW_PAD)
        status_h = vr.resolve(_STATUS_H)
        split_gap = vr.resolve(_SPLIT_GAP)
        canvas_btn_gap = vr.resolve(9)
        btn_status_gap = vr.resolve(6)

        canvas_y = content_rect.top + pad
        buttons_y = canvas_y + canvas_h + canvas_btn_gap
        status_y = buttons_y + btn_h + btn_status_gap

        # Canvas controls
        setattr(feature, "primary_canvas", self.add_control(CanvasControl("mandel_canvas", Rect(content_rect.left + pad, canvas_y, canvas_w, canvas_h), max_events=128)))
        setattr(feature, "split_canvases", {})
        split_w = canvas_w // 2 - split_gap
        split_h = canvas_h // 2 - split_gap
        placer = VerticalGridSequencePlacer(2, (split_w, split_h), padding=split_gap)
        for key in MANDEL_SPLIT_KEYS:
            x, y = placer.next()
            canvas = CanvasControl(key, Rect(content_rect.left + pad + x, canvas_y + y, split_w, split_h), max_events=32)
            canvas.visible = False
            self.add_control(canvas)
            split_canvases = getattr(feature, "split_canvases")
            split_canvases[key] = canvas

        # Button row
        btn_defs = [
            {"type": "button", "id": "mandel_reset", "label": "Reset", "rect": Rect(content_rect.left + row_pad, buttons_y, btn_w, btn_h), "callback": lambda: getattr(feature, "clear")(host), "style": "angle", "accessibility": ("button", "Clear Mandelbrot surfaces")},
            {"type": "button", "id": "mandel_iter", "label": "Iterative", "rect": Rect(0, 0, btn_w, btn_h), "callback": lambda: getattr(feature, "launch_iterative")(host), "style": "round", "accessibility": ("button", "Run iterative")},
            {"type": "button", "id": "mandel_recur", "label": "Recursive", "rect": Rect(0, 0, btn_w, btn_h), "callback": lambda: getattr(feature, "launch_recursive")(host), "style": "round", "accessibility": ("button", "Run recursive")},
            {"type": "button", "id": "mandel_one_split", "label": "1M 4Tasks", "rect": Rect(0, 0, btn_w, btn_h), "callback": lambda: getattr(feature, "launch_one_split")(host), "style": "round", "accessibility": ("button", "Run 1-canvas 4-task split")},
            {"type": "button", "id": "mandel_four_split", "label": "4M 4Tasks", "rect": Rect(0, 0, btn_w, btn_h), "callback": lambda: getattr(feature, "launch_four_split")(host), "style": "round", "accessibility": ("button", "Run 4-canvas 4-task split")},
        ]
        factory = ControlFactory({
            "button": lambda id, label, rect, callback, style, accessibility: self._add_btn(id, label, rect, callback, style, accessibility)
        })
        setattr(feature, "reset_button", factory.create(btn_defs[0]))
        setattr(feature, "task_buttons", tuple(factory.create(spec) for spec in btn_defs[1:]))

        # Place buttons in a row
        btn_x = content_rect.left + row_pad
        reset_button = getattr(feature, "reset_button")
        task_buttons = getattr(feature, "task_buttons")
        for i, btn in enumerate((reset_button, *task_buttons)):
            btn.rect = Rect(btn_x + i * (btn_w + btn_gap), buttons_y, btn_w, btn_h)

        # Status label
        status_text = getattr(feature, "status_text")
        setattr(feature, "status_label", self.add_control(LabelControl(
            "mandel_status",
            Rect(content_rect.left + pad, status_y, canvas_w, status_h),
            status_text,
        )))

        setattr(feature, "window", window)
        setattr(feature, "demo", host)
        getattr(feature, "clear")(host)
        window.visible = False

    def _add_btn(self, id: str, label: str, rect: Rect, callback: Callable[[], object], style: str, accessibility: tuple[str, str]) -> ButtonControl:
        # Declarative specs carry Callable[[], object] callbacks; ButtonControl
        # consumes them as Callable[[], None] and discards the return value.
        btn = ButtonControl(id, rect, label, cast(Callable[[], None] | None, callback), style=style)
        role, acc_label = accessibility
        btn.set_accessibility(role=role, label=acc_label)
        self.add_control(btn)
        return btn


__all__ = [
    "MandelbrotPresenter",
]
