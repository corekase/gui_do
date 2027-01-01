"""Press clears when the pointer leaves a window or moves to its titlebar.

A window refuses pointer events whose position falls outside its rect
(``WindowControl._accepts_event_scope``) or outside its content rect — the
titlebar (``WindowControl._accepts_content_scope``) — so its content controls
never receive the motion or release that would clear their press state.
Without a reconcile at the refusal points, a control pressed when the pointer
jumped out of either region keeps its pressed visual — and, for controls with
press side effects (ArrowBox's repeat-activation timer), keeps running them.
This is the stuck-press regression reported for the arrow boxes (and buttons)
when the pointer is held down and dragged quickly out of the window into the
work area. Companion to ``test_window_hover_leave_reconcile`` (hover only).
"""

import unittest

import pygame
from pygame import Rect

from gui_do import GuiApplication
from gui_do.controls.chrome.toolbar_control import ToolbarControl, ToolbarItem
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.controls.composite.panel_control import PanelControl
from gui_do.controls.composite.splitter_control import SplitterControl
from gui_do.controls.display.arrow_box_control import ArrowBoxControl
from gui_do.controls.input.button_control import ButtonControl
from gui_do.controls.input.color_picker_control import ColorPickerControl
from gui_do.controls.input.split_button_control import SplitButtonControl
from gui_do.controls.input.text_input_control import TextInputControl
from gui_do.events.gui_event import EventType, GuiEvent

pygame.init()

# The harness window sits at the origin with size (200, 150); its content
# starts at y=24 (titlebar above).
_OUTSIDE = (300, 250)  # work area: outside the window rect
_TITLEBAR = (50, 10)  # inside the window rect, above the content rect


class _SceneRoot(PanelControl):
    """Plain panel used as the scene root (never a task panel)."""

    def is_task_panel(self) -> bool:
        return False


def _motion(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_MOTION,
        type=pygame.MOUSEMOTION,
        pos=(int(pos[0]), int(pos[1])),
        rel=(0, 0),
    )


def _down(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_DOWN,
        type=pygame.MOUSEBUTTONDOWN,
        pos=(int(pos[0]), int(pos[1])),
        button=1,
    )


def _up(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_UP,
        type=pygame.MOUSEBUTTONUP,
        pos=(int(pos[0]), int(pos[1])),
        button=1,
    )


class TestWindowPressLeaveReconcile(unittest.TestCase):
    def _build(self, control):
        app = GuiApplication(pygame.Surface((400, 300)))
        # The harness theme carries no font roles; controls that resolve their
        # font through the routed theme (toolbar, text input) need "body".
        app.register_font_role("body", size=16)
        panel = _SceneRoot("root", Rect(0, 0, 400, 300))
        app.scene.add(panel)
        window = WindowControl("win", (200, 150), "Win")
        panel.add(window)
        window.add(control)
        return app, panel, control

    @staticmethod
    def _dispatch(panel: PanelControl, event: GuiEvent, app: GuiApplication) -> bool:
        """Drive one event through the panel the way ``Scene.dispatch`` does."""
        if panel.on_event_capture(event, app):
            return True
        return panel.handle_event(event, app)

    # ------------------------------------------------------------------
    # ArrowBox — the reported control: stuck press AND stuck repeat timer
    # ------------------------------------------------------------------

    def test_arrow_box_press_leaving_window_clears_press_and_timer(self):
        activations: list[int] = []
        arrow = ArrowBoxControl(
            "arrow", Rect(10, 40, 40, 30), 0,
            on_activate=lambda: activations.append(1),
        )
        app, panel, arrow = self._build(arrow)
        self._dispatch(panel, _down(arrow.rect.center), app)
        self.assertTrue(arrow.pressed, "press latches on mouse-down over the control")
        self.assertTrue(app.timers.has_timer(arrow._timer_id))
        self.assertEqual(activations, [1], "the press itself activates once")

        # Quick drag out of the window into the work area (button held): the
        # window refuses the motion, so the reconcile must clear the press and
        # stop the repeat timer instead of leaving them stuck.
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(arrow.pressed, "press must clear when the pointer leaves the window")
        self.assertFalse(app.timers.has_timer(arrow._timer_id), "the repeat timer must stop")

        # Functional: ticking the timer service must not re-activate.
        app.timers.update(0.2)
        self.assertEqual(activations, [1], "no repeat activation may fire after the pointer left")

    def test_arrow_box_press_moving_to_titlebar_clears_press_and_timer(self):
        activations: list[int] = []
        arrow = ArrowBoxControl(
            "arrow", Rect(10, 40, 40, 30), 0,
            on_activate=lambda: activations.append(1),
        )
        app, panel, arrow = self._build(arrow)
        self._dispatch(panel, _down(arrow.rect.center), app)
        self.assertTrue(arrow.pressed)

        # Jump from the content up to the titlebar (inside the window rect,
        # outside the content rect): content-scope refusal must clear the
        # press and the timer just like the window-scope refusal.
        self._dispatch(panel, _motion(_TITLEBAR), app)
        self.assertFalse(arrow.pressed, "press must clear when the pointer moves to the titlebar")
        self.assertFalse(app.timers.has_timer(arrow._timer_id))
        app.timers.update(0.2)
        self.assertEqual(activations, [1])

    # ------------------------------------------------------------------
    # Button — stuck press turns into a phantom click on the way back
    # ------------------------------------------------------------------

    def test_button_press_leaving_window_no_phantom_click(self):
        clicks: list[int] = []
        button = ButtonControl(
            "btn", Rect(10, 40, 80, 30), "Reset",
            on_click=lambda: clicks.append(1),
        )
        app, panel, button = self._build(button)
        self._dispatch(panel, _down(button.rect.center), app)
        self.assertTrue(button.pressed)

        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(button.pressed, "press must clear when the pointer leaves the window")

        # Return over the button (button still held) and release: the press
        # was cleared on the way out, so the release must not click.
        self._dispatch(panel, _motion(button.rect.center), app)
        self._dispatch(panel, _up(button.rect.center), app)
        self.assertEqual(clicks, [], "a stuck press must not fire a phantom click on return")
        self.assertFalse(button.pressed)

    def test_press_rearms_after_leaving_window(self):
        button = ButtonControl("btn", Rect(10, 40, 80, 30), "Reset")
        app, panel, button = self._build(button)
        self._dispatch(panel, _down(button.rect.center), app)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(button.pressed)
        # A fresh press within the window latches again and releases normally.
        self._dispatch(panel, _down(button.rect.center), app)
        self.assertTrue(button.pressed, "a fresh press within the window latches again")
        self._dispatch(panel, _up(button.rect.center), app)
        self.assertFalse(button.pressed)

    # ------------------------------------------------------------------
    # Guard: the reconcile must not over-clear
    # ------------------------------------------------------------------

    def test_press_survives_motion_within_window(self):
        clicks: list[int] = []
        button = ButtonControl(
            "btn", Rect(10, 40, 80, 30), "Reset",
            on_click=lambda: clicks.append(1),
        )
        app, panel, button = self._build(button)
        self._dispatch(panel, _down(button.rect.center), app)
        self.assertTrue(button.pressed)
        # In-window motion over the control: scope accepted, no reconcile —
        # the press holds until the release.
        self._dispatch(panel, _motion(button.rect.center), app)
        self.assertTrue(button.pressed, "press must survive in-window motion over the control")
        self._dispatch(panel, _up(button.rect.center), app)
        self.assertEqual(clicks, [1], "the in-window press+release still clicks")
        self.assertFalse(button.pressed)

    # ------------------------------------------------------------------
    # The other controls carrying transient press/drag state
    # ------------------------------------------------------------------

    def test_split_button_press_leaving_window_clears(self):
        split = SplitButtonControl("split", Rect(10, 40, 120, 30), label="Run")
        app, panel, split = self._build(split)
        main_rect, _arrow_rect = split._split_rects(split._arrow_btn_w(None))
        self._dispatch(panel, _down(main_rect.center), app)
        self.assertTrue(split._main_pressed)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(split._main_pressed, "split-button press must clear on scope refusal")

    def test_toolbar_press_leaving_window_clears(self):
        toolbar = ToolbarControl(
            "tb", Rect(10, 40, 180, 30),
            items=[ToolbarItem(label="New"), ToolbarItem(label="Open")],
        )
        app, panel, toolbar = self._build(toolbar)
        # The routed theme is what handle_event hit-tests against; lay the
        # first item out with that same theme so the press point matches.
        first_item = toolbar._item_layout(app.theme)[0]
        self.assertIsNotNone(first_item.rect)
        self._dispatch(panel, _down(first_item.rect.center), app)
        self.assertEqual(toolbar._pressed_index, 0)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertEqual(toolbar._pressed_index, -1, "toolbar press must clear on scope refusal")

    def test_color_picker_drag_leaving_window_clears(self):
        picker = ColorPickerControl("cp", Rect(10, 40, 180, 100), color=(255, 0, 0))
        app, panel, picker = self._build(picker)
        sv_rect, _hue_rect, _preview_rect, _hex_rect = picker._layout_rects(None)
        self._dispatch(panel, _down(sv_rect.center), app)
        self.assertTrue(picker._dragging_sv)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(picker._dragging_sv, "color-picker drag must clear on scope refusal")

    def test_splitter_drag_and_hover_leaving_window_clear(self):
        splitter = SplitterControl("splitter", Rect(10, 40, 180, 100))
        app, panel, splitter = self._build(splitter)
        divider = splitter.divider_rect
        self._dispatch(panel, _motion(divider.center), app)
        self.assertTrue(splitter._hovered)
        self._dispatch(panel, _down(divider.center), app)
        self.assertTrue(splitter._dragging)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(splitter._dragging, "splitter drag must clear on scope refusal")
        self.assertFalse(splitter._hovered, "splitter hover must clear on scope refusal")

    def test_text_input_drag_selecting_leaving_window_clears(self):
        text = TextInputControl("ti", Rect(10, 40, 150, 30), value="hello")
        app, panel, text = self._build(text)
        self._dispatch(panel, _down(text.rect.center), app)
        self.assertTrue(text._drag_selecting)
        self._dispatch(panel, _motion(_OUTSIDE), app)
        self.assertFalse(
            text._drag_selecting,
            "text-input selection drag must clear on scope refusal",
        )


if __name__ == "__main__":
    unittest.main()
