"""Stage-10 probe: the Controls Demo driven as a *real* application at ``zoom < 1``.

The unit suite pins internal contracts; this file drives the bootstrapped demo the way a
user does — switch tabs, press and drag scroll thumbs — and asserts the settled state.
The desktop demo tiles windows, so the Controls Demo window renders at ``zoom < 1``
whenever a peer is open; a probe at ``zoom == 1.0`` would prove nothing.

Headless by design: run under ``SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy``.
"""

from __future__ import annotations

import unittest
from typing import Any

import pygame
from pygame import Rect

from features.config import BOOTSTRAP
from features.controls_demo.controls_demo_pages import ControlsDemoPage
from features.controls_demo.controls_demo_specs import CONTROLS_DEMO_TABS
from gui_do import bootstrap

SETTLE_FRAMES = 4


def _settle(app: Any, frames: int = SETTLE_FRAMES) -> None:
    for _ in range(frames):
        app.update(1 / 60)
        app.draw()


def _boot() -> tuple[Any, Any]:
    """Bootstrap the demo with the Controls Demo window plus one peer (forces zoom < 1)."""

    class Host:
        pass

    host = Host()
    bootstrap(host, BOOTSTRAP)
    app = host.app
    demo = app.control_by_id("controls_demo_window")
    peer = app.control_by_id("life_window")
    demo.visible = True
    peer.visible = True
    app.window_tiling.arrange_windows(
        newly_visible=(demo, peer), raised_windows=(peer,), force=True
    )
    for _ in range(120):
        app.update(1 / 60)
        app.draw()
    return app, demo


def _walk(node: Any):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


def _pages(demo: Any) -> list:
    """Every page the presenter built, in tab order (pages are not widgets themselves)."""

    presenter = demo.presenter
    return [presenter.page(key) for key, _label in CONTROLS_DEMO_TABS]


def _thumb_screen_point(app: Any, demo: Any, control: Any) -> tuple[int, int] | None:
    """Screen point on the thumb as *painted* (canvas space), or None when not shown."""

    app.draw()  # refresh every control's recorded drawn handle
    drawn = getattr(control, "_drawn_handle", None)
    if drawn is None:
        return None
    display = demo.display_rect
    return (
        display.left + int(drawn.centerx),
        display.top + int(drawn.y) + max(1, int(drawn.height) // 2),
    )


def _drag(app: Any, point: tuple[int, int], dy: int = 700) -> None:
    app.process_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=point))
    app.process_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(point[0], point[1] + dy), rel=(0, dy), buttons=(1, 0, 0)))
    app.process_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(point[0], point[1] + dy)))


#: Every exported control class and the tab that must host it (the inventory the
#: tab shell was built against). A control that loses its host is a regression.
INVENTORY: dict[str, tuple[str, ...]] = {
    "input": (
        "ButtonControl", "ToggleControl", "ButtonGroupControl", "SliderControl",
        "RangeSliderControl", "ScrollbarControl", "SpinnerControl", "TextInputControl",
        "TextAreaControl", "DropdownControl", "ChipInputControl", "SplitButtonControl",
        "ImageButtonControl", "ColorPickerControl", "DatePickerControl", "TimePickerControl",
        "WindowToggleButtonControl",
    ),
    "display": (
        "LabelControl", "RichLabelControl", "ImageControl", "AnimatedImageControl",
        "ProgressBarControl", "BreadcrumbControl", "ArrowBoxControl", "FrameControl",
    ),
    "chrome": (
        "MenuStripControl", "ToolbarControl", "StatusBarControl", "NotificationPanelControl",
        "TaskPanelControl",
    ),
    "composite": (
        "PanelControl", "ScrollViewControl", "SplitterControl", "ExpanderControl",
        "OverlayPanelControl", "DockWorkspacePanel", "ErrorBoundary",
    ),
    "data_bound": (
        "DataGridControl", "ListViewControl", "TreeControl", "TabControl", "CanvasControl",
    ),
}


class ControlsDemoInventoryProbe(unittest.TestCase):
    """Every control the demo exports is hosted in exactly one tab."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_every_control_in_the_inventory_is_hosted(self) -> None:
        missing: list[str] = []
        for key, names in INVENTORY.items():
            self.demo.presenter.show_page(key)
            _settle(self.app)
            page = self.demo.presenter.page(key)
            present = {type(node).__name__ for node in _walk(page.panel)}
            missing.extend(f"{key}:{name}" for name in names if name not in present)
        self.assertEqual(missing, [], f"controls without a host: {missing}")


class ClosedExpanderPaintsItsOwnSurface(unittest.TestCase):
    """A closed expander shows its own surface, not the container colour, under its header."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def _canvas_geometry(self, control) -> tuple[object, int]:
        """(canvas rect, header height) as the scaled draw produced them."""

        box: dict[str, object] = {}
        original = control.draw

        def recording(surface, theme_, control=control, box=box, original=original):
            box["rect"] = Rect(control.rect)
            box["header"] = control._header_h(theme_.fonts)
            original(surface, theme_)

        control.draw = recording
        try:
            self.app.draw()
        finally:
            control.draw = original
        return box["rect"], int(box["header"])

    def test_band_under_the_header_is_the_expander_surface(self):
        self.demo.presenter.show_page("composite")
        _settle(self.app)
        expander = self.demo.presenter.page("composite").expander
        display = self.demo.display_rect
        body_colour = tuple(self.app.theme.background[:3])

        for expanded in (True, False):
            expander.expanded = expanded
            _settle(self.app, 30)
            rect, header = self._canvas_geometry(expander)
            sample_y = rect.top + header + 2
            if sample_y >= rect.bottom:
                continue  # the header fills the whole drawn control at this zoom
            colour = self.app.surface.get_at(
                (display.left + rect.left + rect.width // 2, display.top + sample_y)
            )[:3]
            self.assertEqual(
                colour,
                body_colour,
                f"expanded={expanded}: container colour visible under the header: {colour}",
            )


class DropdownPopupClicksAtSmallScale(unittest.TestCase):
    """Clicks land on the row that is painted, not on the first row."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_each_painted_row_selects_its_own_option(self) -> None:
        self.demo.presenter.show_page("input")
        _settle(self.app)
        dropdown = self.demo.presenter.page("input").dropdown
        options = dropdown._options
        self.assertGreaterEqual(len(options), 2, "need at least two options to tell rows apart")

        for index in range(len(options)):
            dropdown._show_overlay(self.app)
            _settle(self.app, 3)
            record = self.app.overlay._record_by_owner.get(dropdown._overlay_id())
            self.assertIsNotNone(record, "the popup was not shown")
            panel = record.control
            list_ctrl = next(
                (child for child in panel.children if hasattr(child, "_draw_row_height")), None
            )
            self.assertIsNotNone(list_ctrl, "the popup has no list control")

            box: dict[str, object] = {}
            original = list_ctrl.draw

            def recording(surface, theme_, list_ctrl=list_ctrl, box=box, original=original):
                box["rect"] = Rect(list_ctrl.rect)
                box["row_h"] = list_ctrl._draw_row_height(theme_)
                original(surface, theme_)

            list_ctrl.draw = recording
            try:
                self.app.draw()
            finally:
                list_ctrl.draw = original

            rect = box["rect"]
            row_h = int(box["row_h"])
            self.assertEqual(
                row_h * len(options),
                rect.height,
                "the popup rows do not cover the panel",
            )
            y = rect.top + index * row_h + max(1, row_h // 2)
            self.app.process_event(
                pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(rect.left + 5, y))
            )
            _settle(self.app, 2)
            self.assertEqual(
                dropdown._selected_index,
                index,
                f"clicking row {index} selected option {dropdown._selected_index}",
            )


class DockWorkspaceAtSmallScale(unittest.TestCase):
    """Dock tabs stay inside their control when scaled, and a click still switches panes."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_tabs_fit_the_control_and_a_click_switches_the_pane(self) -> None:
        self.demo.presenter.show_page("composite")
        _settle(self.app)
        dock = self.demo.presenter.page("composite").dock_workspace
        tabs = dock._active_tabs()
        self.assertIsNotNone(tabs, "the demo dock has no tab set")
        self.assertGreaterEqual(len(tabs.panes), 2, "need two panes to switch between")

        box: dict[str, object] = {}
        original = dock.draw

        def recording(surface, theme_, dock=dock, box=box, original=original):
            box["rect"] = Rect(dock.rect)                       # canvas rect
            box["tabs"] = dock._tab_rects(dock._active_tabs(), theme_)
            original(surface, theme_)

        dock.draw = recording
        try:
            self.app.draw()
        finally:
            dock.draw = original

        rect = box["rect"]
        drawn_tabs = box["tabs"]
        self.assertEqual(len(drawn_tabs), len(tabs.panes))
        for tab_rect in drawn_tabs:
            self.assertTrue(
                rect.contains(tab_rect),
                f"drawn tab {tuple(tab_rect)} spills outside the control {tuple(rect)}",
            )

        # A click where the second tab is drawn must select it.
        display = self.demo.display_rect
        target = drawn_tabs[1]
        before = tabs.active_pane_id
        self.app.process_event(
            pygame.event.Event(
                pygame.MOUSEBUTTONDOWN,
                button=1,
                pos=(display.left + target.centerx, display.top + target.centery),
            )
        )
        _settle(self.app)
        self.assertNotEqual(tabs.active_pane_id, before, "clicking the drawn tab did not switch")


class NotificationPanelAtSmallScale(unittest.TestCase):
    """Scrolled to its end, the last notification row is fully inside the list."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_last_notification_row_fits_when_scrolled_to_the_end(self) -> None:
        from gui_do import NotificationRecord
        from gui_do.controls.base._virtualized_scroll_list_base import project_scroll_offset

        self.demo.presenter.show_page("chrome")
        _settle(self.app)
        panel = self.demo.presenter.page("chrome").notification_panel
        for index in range(12):
            panel._center.add(NotificationRecord(f"Probe message {index}", title=f"Item {index}"))
        panel._scroll_offset = 10 ** 6
        _settle(self.app)

        ratio = float(self.demo.zoom)
        row_h = panel._metrics(self.app.theme.scaled(ratio))[0]
        list_rect = panel._list_rect(self.app.theme.scaled(ratio))
        rows_h = len(panel._center.all_records) * row_h
        scrolled = project_scroll_offset(panel._scroll_offset, rows_h, int(list_rect.height), ratio)
        self.assertLessEqual(
            rows_h - scrolled,
            int(list_rect.height),
            f"last notification row {rows_h - scrolled}px exceeds the {list_rect.height}px list",
        )


class ControlsDemoRealAppProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_the_demo_window_is_render_zoomed(self) -> None:
        zoom = float(self.demo.zoom)
        self.assertLess(zoom, 1.0, f"probe is not zoomed (zoom={zoom}); it would prove nothing")

    def test_every_tab_has_a_page_and_exactly_one_is_visible(self) -> None:
        pages = _pages(self.demo)
        self.assertEqual(len(pages), len(CONTROLS_DEMO_TABS), "every tab must have a page")
        self.assertTrue(all(page is not None for page in pages), "a tab is missing its page")
        for key, _label in CONTROLS_DEMO_TABS:
            self.assertTrue(self.demo.presenter.show_page(key), f"tab {key} did not activate")
            _settle(self.app)
            visible = [page for page in pages if page.panel.visible]
            self.assertEqual(len(visible), 1, f"tab {key} showed {len(visible)} pages")
            self.assertIs(visible[0], self.demo.presenter.page(key))
            page_rect = visible[0].panel.rect
            for node in _walk(visible[0].panel):
                if not getattr(node, "visible", True) or node is visible[0].panel:
                    continue
                pill = node.rect
                self.assertTrue(
                    page_rect.contains(pill) or page_rect.colliderect(pill),
                    f"{type(node).__name__} escaped its page at tab {key}: "
                    f"{tuple(pill)} vs {tuple(page_rect)}",
                )

    def test_thumb_drags_move_the_model_and_release_capture(self) -> None:
        dragged = 0
        for key, _label in CONTROLS_DEMO_TABS:
            self.demo.presenter.show_page(key)
            _settle(self.app)
            page = self.demo.presenter.page(key)
            for node in _walk(page.panel):
                if not getattr(node, "visible", True):
                    continue
                max_scroll = getattr(node, "_max_scroll", None)
                if not callable(max_scroll) or max_scroll() <= 0:
                    continue
                point = _thumb_screen_point(self.app, self.demo, node)
                if point is None:
                    continue
                before = int(getattr(node, "_scroll_offset", 0))
                _drag(self.app, point)
                _settle(self.app)
                after = int(getattr(node, "_scroll_offset", 0))
                self.assertIsNone(
                    self.app.pointer_capture.owner_id,
                    f"{type(node).__name__} kept pointer capture after release",
                )
                self.assertEqual(
                    after, int(max_scroll()), f"{type(node).__name__} did not reach its end"
                )
                self.assertGreaterEqual(after, before)
                dragged += 1
        self.assertGreater(dragged, 0, "probe dragged nothing; the walk found no scroll thumb")

    def test_tab_switch_mid_drag_releases_the_pointer(self) -> None:
        self.demo.presenter.show_page("data_bound")
        _settle(self.app)
        page = self.demo.presenter.page("data_bound")
        control = next(
            (
                node
                for node in _walk(page.panel)
                if callable(getattr(node, "_max_scroll", None)) and node._max_scroll() > 0
            ),
            None,
        )
        self.assertIsNotNone(control, "data-bound page has no scrollable control")
        point = _thumb_screen_point(self.app, self.demo, control)
        self.assertIsNotNone(point, "data-bound scroll thumb is not shown")
        self.app.process_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=point))
        self.demo.presenter.show_page("input")
        _settle(self.app)
        self.app.process_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=point))
        _settle(self.app)
        self.assertIsNone(
            self.app.pointer_capture.owner_id,
            "switching tabs mid-drag left the pointer captured",
        )


if __name__ == "__main__":
    unittest.main()
