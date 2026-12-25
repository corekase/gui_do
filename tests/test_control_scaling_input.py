"""The input tab inside a render-zoomed window (stage 3).

Every input-tier control is hosted on the demo's input page and driven at ratios
below 1: the page must contain its controls at any window size, drawing must not
raise, and a click or drag must reach the control where it is painted.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_input_page import InputPage
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> InputPage:
    return InputPage(PAGE_RECT, caption="Input")


def _windowed_page(zoom: float) -> tuple[object, InputPage]:
    page = _page()
    window = probe.make_window(zoom, size=(1536, 900))
    window.add_child(page.panel)
    # inside the window's own rect, as the presenter places it in the content area
    page.panel.set_rect(
        Rect(window.rect.left + 20, window.rect.top + 30, PAGE_RECT.width, PAGE_RECT.height)
    )
    page.layout(page.panel.rect)
    probe.draw(window, probe.theme())
    return window, page


def _drawn_rect(page_control, window, theme) -> Rect:
    """The rect *page_control* used during the last draw (canvas space)."""
    box: dict[str, Rect] = {}
    original = page_control.draw

    def recording(surface, theme_):
        box["rect"] = Rect(page_control.rect)
        original(surface, theme_)

    page_control.draw = recording
    try:
        probe.draw(window, theme)
    finally:
        page_control.draw = original
    return box["rect"]


def _capture(control, window, theme, inner):
    """Draw once and return (control rect, inner geometry) as they were painted."""
    box: dict[str, object] = {}
    original = control.draw

    def recording(surface, theme_):
        box["outer"] = Rect(control.rect)
        box["inner"] = inner(control, theme_)
        original(surface, theme_)

    control.draw = recording
    try:
        probe.draw(window, theme)
    finally:
        control.draw = original
    return box["outer"], box["inner"]


def _window_point(window, drawn: Rect, zoom: float) -> tuple[int, int]:
    screen = probe.screen_point_for(window, drawn, zoom)
    return probe.window_point_for(window, screen, zoom)


def _press_at(window, drawn: Rect, zoom: float, control, theme, kind=EventType.MOUSE_BUTTON_DOWN, app=None) -> bool:
    point = _window_point(window, drawn, zoom)
    stamped = probe.event(
        kind, point, view_zoom=window.zoom, view_origin=(window.rect.x, window.rect.y)
    )
    return bool(control.handle_event(stamped, app, theme))


class TestInputPageHosting(unittest.TestCase):
    def test_page_hosts_every_input_control(self):
        page = _page()
        ids = sorted(control.control_id for control in page.controls())
        expected = [
            "demo_input_button",
            "demo_input_chip_input",
            "demo_input_color_picker",
            "demo_input_date_picker",
            "demo_input_dropdown",
            "demo_input_group",
            "demo_input_group_b",
            "demo_input_image_button",
            "demo_input_range_slider",
            "demo_input_scrollbar",
            "demo_input_slider",
            "demo_input_spinner",
            "demo_input_split_button",
            "demo_input_text_area",
            "demo_input_text_input",
            "demo_input_time_picker",
            "demo_input_toggle",
            "demo_input_window_toggle",
        ]
        self.assertEqual(expected, ids)

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = InputPage(Rect(0, 0, *rect_size), caption="Input")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))

    def test_small_page_flows_into_more_columns(self):
        wide = InputPage(Rect(0, 0, 1536, 822), caption="Input")
        narrow = InputPage(Rect(0, 0, 1536, 500), caption="Input")
        wide_columns = {control.rect.left for control in wide.controls()}
        narrow_columns = {control.rect.left for control in narrow.controls()}
        self.assertGreater(len(narrow_columns), len(wide_columns))


class TestInputPageAtZoom(unittest.TestCase):
    def test_every_zoom_draws_without_raising(self):
        for zoom in ZOOMS:
            window, _page = _windowed_page(zoom)
            surface = probe.draw(window, probe.theme())
            self.assertGreater(probe.painted_pixels(surface), 0, f"nothing painted at zoom {zoom}")

    def test_page_caption_text_shrinks_with_the_zoom(self):
        theme = probe.theme()
        page = _page()
        page.panel.draw(pygame.Surface((1536, 822), pygame.SRCALPHA), theme)
        base_width = page._title._rendered_surface.get_width()
        for zoom in (0.5, 0.35):
            scaled = _page()
            scaled.panel.draw(
                pygame.Surface((1536, 822), pygame.SRCALPHA), theme.scaled(zoom)
            )
            width = scaled._title._rendered_surface.get_width()
            self.assertLessEqual(
                abs(width / base_width - zoom),
                0.15,
                f"caption text ratio {width / base_width:.2f} at zoom {zoom}",
            )


class TestInputInteractionsAtZoom(unittest.TestCase):
    def test_button_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            drawn = _drawn_rect(page.button, window, theme)
            self.assertTrue(_press_at(window, drawn, zoom, page.button, theme))
            self.assertTrue(
                _press_at(window, drawn, zoom, page.button, theme, kind=EventType.MOUSE_BUTTON_UP)
            )
            self.assertIn("button clicked", page.status.text, f"zoom {zoom}")

    def test_toggle_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            drawn = _drawn_rect(page.toggle, window, theme)
            self.assertTrue(_press_at(window, drawn, zoom, page.toggle, theme))
            self.assertIn("toggle on", page.status.text, f"zoom {zoom}")

    def _drag(self, control, window, page, zoom: float, share: float):
        """Press the painted thumb and drag to *share* of the track width."""
        theme = probe.theme()
        _drawn_control, handle = _capture(control, window, theme, lambda c, th: Rect(c.handle_rect(th)))
        app = probe.StubApp()
        pressed = _press_at(window, handle, zoom, control, theme, app=app)
        self.assertTrue(pressed, f"press on the thumb must latch at zoom {zoom}")
        target_axis = control.rect.left + int(control.rect.width * share)
        target = (target_axis, control.rect.centery)
        app.logical_pointer_pos = target
        control.handle_event(probe.event(EventType.MOUSE_MOTION, target), app, theme)
        return app

    def test_slider_drag_changes_the_value(self):
        for zoom in (0.5, 0.35):
            window, page = _windowed_page(zoom)
            before = page.slider.value
            self._drag(page.slider, window, page, zoom, 0.85)
            self.assertGreater(page.slider.value, before, f"zoom {zoom}")

    def test_scrollbar_drag_changes_the_offset(self):
        for zoom in (0.5, 0.35):
            window, page = _windowed_page(zoom)
            self._drag(page.scrollbar, window, page, zoom, 0.7)
            self.assertGreater(page.scrollbar.offset, 0, f"zoom {zoom}")

    def test_range_slider_drag_moves_a_thumb(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            slider = page.range_slider
            before = (slider.low_value, slider.high_value)
            drawn = _drawn_rect(slider, window, theme)
            app = probe.StubApp()
            self.assertTrue(_press_at(window, drawn, zoom, slider, theme, app=app))
            target = (slider.rect.left + int(slider.rect.width * 0.9), slider.rect.centery)
            app.logical_pointer_pos = target
            slider.handle_event(probe.event(EventType.MOUSE_MOTION, target), app, theme)
            self.assertNotEqual(before, (slider.low_value, slider.high_value), f"zoom {zoom}")

    def test_split_button_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            drawn = _drawn_rect(page.split_button, window, theme)
            main = Rect(drawn.left, drawn.top, max(1, drawn.width - 24), drawn.height)
            self.assertTrue(_press_at(window, main, zoom, page.split_button, theme))
            self.assertTrue(
                _press_at(window, main, zoom, page.split_button, theme, kind=EventType.MOUSE_BUTTON_UP)
            )
            self.assertIn("split button", page.status.text, f"zoom {zoom}")

    def test_text_input_accepts_typing(self):
        from gui_do.events.gui_event import GuiEvent

        theme = probe.theme()
        _window, page = _windowed_page(0.5)
        field = page.text_input
        field._focused = True
        field.handle_event(
            GuiEvent(kind=EventType.TEXT_INPUT, type=0, text="hi"), None, theme.scaled(0.5)
        )
        self.assertIn("text input", page.status.text)
        self.assertEqual("hi", field.value)

    def test_chip_close_click_removes_a_chip(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            chips = page.chip_input
            before = len(chips.values)
            _outer, closes = _capture(
                chips, window, theme, lambda c, th: c._close_layout(th)
            )
            target = closes[-1]
            self.assertIsNotNone(target)
            self.assertTrue(_press_at(window, target, zoom, chips, theme.scaled(zoom)))
            self.assertEqual(before - 1, len(chips.values), f"zoom {zoom}")


class _RecordingOverlay:
    """Overlay manager stub: records where a popup was anchored."""

    def __init__(self) -> None:
        self.anchored: list[tuple[tuple[int, int], Rect, tuple[int, int]]] = []
        self.shown: list[str] = []
        self.themes: list[object] = []
        self.controls: list[object] = []

    def anchor_position(self, control_size, target_rect, *, side="below", align="left", screen_rect=None):
        target = Rect(target_rect)
        position = (target.left, target.bottom)
        self.anchored.append((tuple(control_size), target, position))
        return position

    def show(self, owner_id, control, **kwargs):
        self.shown.append(str(owner_id))
        self.themes.append(kwargs.get("theme"))
        self.controls.append(control)

    def hide(self, owner_id) -> bool:
        return True


class TestPopupRowsFillThePanel(unittest.TestCase):
    """The popup's list gets DESIGN row metrics; the draw projects them once."""

    def test_rows_cover_the_panel_with_no_blank_band(self):
        for zoom in (1.0, 0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            dropdown = page.dropdown
            overlay = _RecordingOverlay()
            app = probe.StubApp()
            app.overlay = overlay

            self.assertTrue(_press_at(window, _drawn_rect(dropdown, window, theme), zoom, dropdown, theme, app=app))
            self.assertTrue(dropdown._is_open, "the popup never opened")

            panel = overlay.controls[-1]
            list_ctrl = next(
                (child for child in panel.children if hasattr(child, "_draw_row_height")), None
            )
            self.assertIsNotNone(list_ctrl, "the popup has no list control")
            view = theme.scaled(zoom)
            row_h = list_ctrl._draw_row_height(view)
            rows_h = len(list_ctrl._items) * row_h
            self.assertEqual(
                rows_h,
                list_ctrl.rect.height,
                f"popup rows {rows_h}px vs panel {list_ctrl.rect.height}px at zoom {zoom}",
            )
            self.assertEqual(
                list_ctrl._row_height,
                28,
                f"the popup list was handed pre-scaled row metrics at zoom {zoom}",
            )


class TestPopupRowsFillThePanelAtDisplayScale(unittest.TestCase):
    """4K regression: the overlay draws the popup list with the app theme scaled
    by the window zoom, and that view's factory composes the app display scale on
    top (``factory_for`` effective = display × ratio), so painted rows are design
    × zoom × display. The panel must be sized to that or the rows overflow it."""

    def test_rows_cover_the_panel_at_display_scale(self):
        for zoom in (1.0, 0.5):
            theme = probe.scaled_theme(2.0)
            window, page = _windowed_page(zoom)
            dropdown = page.dropdown
            overlay = _RecordingOverlay()
            app = probe.StubApp()
            app.theme = theme  # the app theme carries the display scale
            app.overlay = overlay

            self.assertTrue(_press_at(window, _drawn_rect(dropdown, window, theme), zoom, dropdown, theme, app=app))
            self.assertTrue(dropdown._is_open, "the popup never opened")

            panel = overlay.controls[-1]
            list_ctrl = next(
                (child for child in panel.children if hasattr(child, "_draw_row_height")), None
            )
            self.assertIsNotNone(list_ctrl, "the popup has no list control")
            view = theme.scaled(zoom)
            row_h = list_ctrl._draw_row_height(view)
            rows_h = len(list_ctrl._items) * row_h
            self.assertEqual(
                rows_h,
                list_ctrl.rect.height,
                f"popup rows {rows_h}px vs panel {list_ctrl.rect.height}px at zoom {zoom}, display scale 2.0",
            )


class TestPopupAnchoringAtZoom(unittest.TestCase):
    """A scene-level popup must open where the control is *drawn*, not in design space."""

    def test_dropdown_anchors_to_the_painted_rect(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            dropdown = page.dropdown
            overlay = _RecordingOverlay()
            app = probe.StubApp()
            app.overlay = overlay

            drawn = _drawn_rect(dropdown, window, theme)
            painted = Rect(
                window.display_rect.left + drawn.left,
                window.display_rect.top + drawn.top,
                drawn.width,
                drawn.height,
            )
            self.assertTrue(_press_at(window, drawn, zoom, dropdown, theme, app=app))
            self.assertTrue(dropdown._is_open)
            self.assertTrue(overlay.anchored, "the popup was never positioned")
            size, _target, position = overlay.anchored[-1]
            self.assertLessEqual(
                abs(position[1] - painted.bottom), 1,
                f"popup top {position[1]} vs painted bottom {painted.bottom}",
            )
            self.assertLessEqual(abs(position[0] - painted.left), 1)
            handed_theme = overlay.themes[-1]
            self.assertIsNotNone(handed_theme, "the popup must be handed the window's scaled theme")
            self.assertAlmostEqual(zoom, float(getattr(handed_theme, "text_scale", 1.0)), places=3)
            # Content scales with the window: the overlay is handed that window's
            # scaled theme, so rows, text and width all follow the zoom.
            self.assertLessEqual(abs(size[0] - painted.width), 2)
            self.assertLess(size[1], min(dropdown._max_visible_items, len(dropdown._options)) * 28)


class TestRangeSliderEdges(unittest.TestCase):
    """Handles must sit flush with both ends at every zoom (no shift, no bar strip)."""

    def test_handles_touch_both_edges(self):
        from gui_do.controls.input.range_slider_control import RangeSliderControl
        from gui_do.theme.design_metrics import resolve_design_size

        theme = probe.theme()
        for zoom in (1.0, 0.5, 0.35):
            view = theme.scaled(zoom)
            radius = resolve_design_size(view, 8)
            slider = RangeSliderControl(
                "rs", Rect(0, 0, round(750 * zoom), max(1, round(24 * zoom))),
                min_value=0, max_value=100, low_value=0, high_value=100,
            )
            left = slider._value_to_x(slider.low_value, radius)
            right = slider._value_to_x(slider.high_value, radius)
            self.assertEqual(radius, left, f"left handle centre off at zoom {zoom}")
            self.assertEqual(slider.rect.right - radius, right, f"right handle centre off at zoom {zoom}")


class TestRangeSliderDragLimits(unittest.TestCase):
    """Dragging past an end pins the value there; coming back responds at once.

    The control reads the captured *virtual cursor* (``app.logical_pointer_pos``),
    which is how relative-motion capture delivers motion: overshoot is discarded
    by the cage instead of accumulating into debt.
    """

    def _drag(self, value_attr: str, overshoot_sign: int, grab_fraction: float):
        theme = probe.theme()
        window, page = _windowed_page(0.5)
        slider = page.range_slider
        app = probe.StubApp()

        drawn = _drawn_rect(slider, window, theme)
        grab_canvas = Rect(drawn.left + int(drawn.width * grab_fraction), drawn.centery, 1, 1)
        grab_screen = probe.screen_point_for(window, grab_canvas, 0.5)
        app.logical_pointer_pos = grab_screen
        self.assertTrue(_press_at(window, grab_canvas, zoom=0.5, control=slider, theme=theme, app=app))

        cage = slider._drag_cage
        far_window = (
            (cage.right + 400) if overshoot_sign > 0 else (cage.left - 400),
            cage.centery,
        )
        far_screen = probe.screen_from_window_point(window, far_window, 0.5)
        app.logical_pointer_pos = far_screen
        slider.handle_event(probe.event(EventType.MOUSE_MOTION, far_screen), app, theme)
        limit = 100.0 if overshoot_sign > 0 else 0.0
        self.assertEqual(limit, getattr(slider, value_attr), "the drag must clamp at the end")

        # A small move back inside must be felt at once: no overshoot to pay back.
        back_window = ((cage.right - 25) if overshoot_sign > 0 else (cage.left + 25), cage.centery)
        back_screen = probe.screen_from_window_point(window, back_window, 0.5)
        app.logical_pointer_pos = back_screen
        slider.handle_event(probe.event(EventType.MOUSE_MOTION, back_screen), app, theme)
        moved = getattr(slider, value_attr)
        self.assertNotEqual(limit, moved, "the value did not respond after coming back inside")
        if overshoot_sign > 0:
            self.assertLess(moved, limit)
        else:
            self.assertGreater(moved, limit)

    def test_right_end(self):
        self._drag("high_value", +1, 0.8)

    def test_left_end(self):
        self._drag("low_value", -1, 0.2)


class TestRangeSliderRelease(unittest.TestCase):
    """Release must end the drag at once and leave the cursor where it was drawn."""

    def test_release_ends_capture_and_syncs_the_pointer(self):
        theme = probe.theme()
        window, page = _windowed_page(0.5)
        slider = page.range_slider
        stored = probe.StubPointerCapture()
        app = probe.StubApp()
        app.pointer_capture = stored

        drawn = _drawn_rect(slider, window, theme)
        grab = Rect(drawn.left + int(drawn.width * 0.8), drawn.centery, 1, 1)
        app.logical_pointer_pos = probe.screen_point_for(window, grab, 0.5)
        self.assertTrue(_press_at(window, grab, zoom=0.5, control=slider, theme=theme, app=app))
        self.assertTrue(stored.is_owned_by(slider.control_id))
        self.assertTrue(stored.use_relative_motion, "a drag captures relative motion")

        moved = (app.logical_pointer_pos[0] - 30, app.logical_pointer_pos[1])
        app.logical_pointer_pos = moved
        slider.handle_event(probe.event(EventType.MOUSE_MOTION, moved), app, theme)

        clamped = app.logical_pointer_pos
        self.assertTrue(
            _press_at(window, grab, zoom=0.5, control=slider, theme=theme, app=app,
                      kind=EventType.MOUSE_BUTTON_UP)
        )
        self.assertFalse(stored.is_owned_by(slider.control_id), "release must end the capture")
        self.assertEqual(0, slider._dragging)
        self.assertEqual([tuple(clamped)], [tuple(p) for p in app.synced_positions])


class TestRangeSliderCaptureCage(unittest.TestCase):
    """The capture cage must follow the zoom, or the drawn cursor is clamped below the band."""

    def test_capture_clamps_into_the_painted_band(self):
        for zoom in (0.5, 0.35):
            from gui_do.events.pointer_capture import PointerCapture

            theme = probe.theme()
            window, page = _windowed_page(zoom)
            slider = page.range_slider
            app = probe.StubApp()
            app.pointer_capture = PointerCapture()

            drawn = _drawn_rect(slider, window, theme)
            band = Rect(
                window.display_rect.left + drawn.left,
                window.display_rect.top + drawn.top,
                drawn.width,
                drawn.height,
            )
            self.assertTrue(_press_at(window, drawn, zoom, slider, theme, app=app))
            self.assertEqual(slider.control_id, app.pointer_capture.owner_id)

            cage = app.pointer_capture.screen_lock_rect()
            self.assertIsNotNone(cage)
            # The cage is the handle's travel: one pixel tall on the cross axis and
            # inset by the handle radius, so the pointer stops where the handle stops.
            self.assertEqual(1, cage.height, f"cage must be axis-thin at zoom {zoom}")
            self.assertTrue(band.top <= cage.top < band.bottom, f"cage {tuple(cage)} off band {tuple(band)}")
            self.assertGreater(cage.left, band.left, "cage must be inset at the left end")
            self.assertLess(cage.right, band.right, "cage must be inset at the right end")

            below = (band.centerx, band.bottom + 80)
            clamped = app.pointer_capture.clamp(below)
            self.assertTrue(
                band.collidepoint(clamped), f"clamped pointer {clamped} left the painted band {tuple(band)}"
            )
            far_right = (band.right + 200, band.centery)
            clamped_right = app.pointer_capture.clamp(far_right)
            self.assertLessEqual(clamped_right[0], cage.right, "the pointer must stop at the track end")


if __name__ == "__main__":
    unittest.main()
