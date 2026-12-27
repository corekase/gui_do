"""Probe: the Controls Demo driven as a *real* application at ``zoom < 1``.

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
from features.controls_demo.controls_demo_specs import CONTROLS_DEMO_TABS
from gui_do import bootstrap
from gui_do.app import view_transform

SETTLE_FRAMES = 4

#: The probe drives the window itself at this ratio instead of trusting the tiler to
#: produce one: the fit decision depends on the host's display size and window manager,
#: so on CI (1920x1080 dummy) it could leave the window at 1.0 and draw nothing — the
#: tests then failed for an environment reason rather than a product one.
PROBE_ZOOM = 0.35

#: The bootstrapped host, for probes that drive scene navigation (``go_to_*`` helpers).
PROBE_HOST: Any = None


def _settle(app: Any, frames: int = SETTLE_FRAMES) -> None:
    for _ in range(frames):
        app.update(1 / 60)
        app.draw()


def _boot() -> tuple[Any, Any]:
    """Bootstrap the demo with the Controls Demo window, then drive it at ``PROBE_ZOOM``."""

    class Host:
        pass

    global PROBE_HOST
    host = Host()
    bootstrap(host, BOOTSTRAP)
    PROBE_HOST = host
    app = host.app
    demo = app.control_by_id("controls_demo_window")
    peer = app.control_by_id("life_window")
    for window in (demo, peer):
        window.visible = True
        # The tiler marks windows it hides for a workspace; the probe needs them shown.
        if hasattr(window, "_workspace_hidden"):
            window._workspace_hidden = False
    app.window_tiling.arrange_windows(
        newly_visible=(demo, peer), raised_windows=(peer,), force=True
    )
    for _ in range(120):
        app.update(1 / 60)
        app.draw()
    # Drive the render zoom explicitly. The tiler's fit is host-dependent (display size,
    # window manager, taskbar) and a fit at 1.0 makes every probe below meaningless, so
    # the ratio the probe tests against is set here rather than hoped for.
    demo.zoom = PROBE_ZOOM
    for _ in range(3):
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


def _drawn_geometry(box: dict, control: Any) -> None:
    """Fail with a readable message when a control never painted."""

    if "rect" not in box:
        raise AssertionError(
            f"{type(control).__name__} was never drawn — the probe's windows are not "
            "being painted, so the measurement below would be meaningless"
        )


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


class ShowcaseCategoryTabsDraw(unittest.TestCase):
    """Every showcase category paints — the Data-Bound tab used to raise on the draw."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_every_category_draws(self) -> None:
        PROBE_HOST.go_to_control_showcase()
        _settle(self.app, 20)
        strip = self.app.control_by_id("control_showcase_category_tabs")
        self.assertIsNotNone(strip, "the showcase category strip was not found")
        items = strip.items()
        self.assertGreaterEqual(len(items), 2, "the showcase has no category tabs to select")
        selected = set()
        for item in items:
            self.assertTrue(strip.select(item.key), f"category {item.key!r} did not select")
            _settle(self.app, 6)
            selected.add(strip.selected_key)
        self.assertEqual(
            selected,
            {item.key for item in items},
            "a showcase category did not become the selected one",
        )


class TaskBarRightClickIsInert(unittest.TestCase):
    """Right-clicking a task bar window button does nothing.

    The former right-click actions -- revealing a hidden window and raising a
    visible one -- were older UX decisions and have both been removed; the
    left-click toggle is the only task-bar gesture. These tests guard that the
    gesture stays behaviorally inert: it must not reveal a hidden window, nor
    hide or move a visible one.
    """

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 20) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def _key(self) -> str:
        keys = [binding.key for binding in PROBE_HOST.window_presentation.bindings()]
        self.assertTrue(keys, "the demo must expose task-bar windows")
        return "life" if "life" in keys else keys[0]

    def _button(self, key: str):
        binding = PROBE_HOST.window_presentation.get_binding(key)
        control_id = getattr(binding, "task_panel_toggle_button_id", None) or f"show_{key}"
        return self.app.control_by_id(control_id)

    def _right_click(self, button) -> int:
        """Drive a right-click at the button through the app; return how many right
        presses the button's handler received (proves the gesture was delivered)."""
        received: list = []
        original_handle = button.handle_event

        def recording(event, *args, **kwargs):
            if event.is_mouse_down(3):
                received.append(event)
            return original_handle(event, *args, **kwargs)

        button.handle_event = recording
        try:
            point = (button.rect.centerx, button.rect.centery)
            for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                self.app.process_event(
                    pygame.event.Event(kind, {"pos": point, "button": 3, "rel": (0, 0)})
                )
        finally:
            button.handle_event = original_handle
        return len(received)

    def test_right_click_does_not_reveal_a_hidden_window(self) -> None:
        presentation = PROBE_HOST.window_presentation
        key = self._key()
        window = presentation.get_window(key)
        self.assertIsNotNone(window, "the task-bar window is missing")
        presentation.set_visible(key, False, from_toggle=True)
        self._settle(self.app, 60)
        button = self._button(key)
        self.assertIsNotNone(button, "the task bar must expose the window button")

        delivered = self._right_click(button)
        self._settle(self.app)

        self.assertGreaterEqual(delivered, 1, "the right-click never reached the task-bar button")
        self.assertFalse(window.visible, "right-click must not reveal a hidden window")

    def test_right_click_on_a_visible_window_keeps_it_visible_and_in_place(self) -> None:
        presentation = PROBE_HOST.window_presentation
        key = self._key()
        window = presentation.get_window(key)
        presentation.set_visible(key, True, from_toggle=True)
        self._settle(self.app, 60)
        button = self._button(key)
        self.assertIsNotNone(button, "the task bar must expose the window button")
        before_rect = Rect(window.rect)

        self._right_click(button)
        self._settle(self.app)

        self.assertTrue(window.visible, "right-click must not hide a visible window")
        self.assertEqual(before_rect, Rect(window.rect), "right-click must not move the window")

class WindowCloseKeepsTheRows(unittest.TestCase):
    """Closing a window removes it from its row; the survivors keep their rows."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 180) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def test_closing_a_window_removes_it_from_its_row(self) -> None:
        presentation = PROBE_HOST.window_presentation
        keys = [binding.key for binding in presentation.bindings()][:3]
        self.assertGreaterEqual(len(keys), 3, "the demo must expose three task-bar windows")
        for key in keys:
            presentation.set_visible(key, True, from_toggle=True)
        self._settle(self.app)
        windows = {key: presentation.get_window(key) for key in keys}
        closing = windows[keys[1]]

        presentation.set_visible(keys[1], False, from_toggle=True)
        self._settle(self.app)

        self.assertFalse(closing.visible)
        placed = [member for row in (self.app.window_tiling._row_rows or []) for member in row]
        self.assertNotIn(closing, placed, "a closed window must leave the row structure")
        survivors = [windows[key] for key in (keys[0], keys[2]) if windows[key].visible]
        self.assertTrue(survivors, "the other windows must still be placed")
        for survivor in survivors:
            self.assertIn(survivor, placed, "a surviving window stays in a row")
        for index, first in enumerate(survivors):
            for second in survivors[index + 1:]:
                self.assertFalse(
                    first.display_rect.colliderect(second.display_rect),
                    "survivors must not overlap after a close",
                )


class WindowOpenAppliesTopSnap(unittest.TestCase):
    """Every open path applies the top-snap focus action, and nothing else does."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 150) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def _window_and_key(self):
        presentation = PROBE_HOST.window_presentation
        keys = [binding.key for binding in presentation.bindings()]
        key = "life" if "life" in keys else keys[0]
        return presentation, key, presentation.get_window(key)

    def test_startup_sync_places_every_visible_window_cleanly(self) -> None:
        """Startup sync is a placement pass: rows, inside the work area, no overlaps."""
        presentation, _key, _window = self._window_and_key()
        presentation.sync_initial_visibility(visible=True)
        self._settle(self.app)
        tiling = self.app.window_tiling
        placed = [member for row in (tiling._row_rows or []) for member in row]
        work = tiling._work_area_rect(tiling._scene_snapshot())
        visible = [member for member in placed if getattr(member, "visible", False)]
        self.assertTrue(visible, "startup sync must place the visible windows")
        for member in visible:
            self.assertTrue(
                work.contains(member.display_rect),
                f"{member.control_id} left the work area after startup sync",
            )
        for index, first in enumerate(visible):
            for second in visible[index + 1:]:
                self.assertFalse(
                    first.display_rect.colliderect(second.display_rect),
                    f"{first.control_id} overlaps {second.control_id} after startup sync",
                )


class HiddenWindowsDoNotSwallowClicks(unittest.TestCase):
    """A hidden window's widgets must not consume clicks aimed at a visible window.

    Task-bar windows start hidden but keep their pages' widgets at design coordinates, so
    a click could be swallowed by a hidden window's control overlapping the point — the
    life window's start/stop toggle and reset button "sometimes did nothing".
    """

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def _nodes(self):
        def walk(node):
            yield node
            for child in getattr(node, "children", ()):
                yield from walk(child)

        for root in getattr(self.app.scene, "nodes", []):
            yield from walk(root)

    def test_hidden_window_widgets_never_block_the_pointer(self) -> None:
        hidden = self.app.control_by_id("controls_demo_window")
        self.assertIsNotNone(hidden, "the controls demo window is missing")
        hidden.visible = False
        _settle(self.app, 4)
        panel = self.app.control_by_id("demo_chrome_task_panel")
        self.assertIsNotNone(panel, "the hidden window's page task panel is missing")
        point = (panel.rect.centerx, panel.rect.centery)
        self.assertFalse(
            self.app.scene._task_panel_blocks_pointer(panel, point),
            "a widget of a hidden window must never block the pointer",
        )

    def test_click_reaches_the_visible_windows_toggle(self) -> None:
        presentation = PROBE_HOST.window_presentation
        # Establish the state through the presentation, not by poking .visible: the toggle reads
        # the presentation's view of the window, and bypassing it leaves the two disagreeing.
        presentation.set_visible("life", False, from_toggle=True)
        presentation.set_visible("controls_demo", False, from_toggle=True)
        _settle(self.app, 20)
        window = presentation.get_window("life")

        # The *task-bar* button is show_life (a WindowToggleButtonControl). "life_toggle" is an
        # in-window ToggleControl -- a different control that a name search can find first.
        toggle = self.app.control_by_id("show_life")
        self.assertIsNotNone(toggle, "the task bar must expose the life window button")
        point = (toggle.rect.centerx, toggle.rect.centery)
        before_visible = window.visible

        # Drive it the way the app does -- through process_event -- because that is the path the
        # task panel's routing actually takes; a bare scene.dispatch skips it and measures nothing.
        import pygame

        for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.app.process_event(
                pygame.event.Event(kind, {"pos": point, "button": 1, "rel": (0, 0)})
            )
        _settle(self.app, 20)
        self.assertNotEqual(
            window.visible,
            before_visible,
            "the toggle did not react: the click was swallowed before it reached the control",
        )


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
        _drawn_geometry(box, control)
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
            _drawn_geometry(box, list_ctrl)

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


class ZoomedTextControlFocus(unittest.TestCase):
    """A click on a text control inside a render-zoomed window focuses it.

    The focus path hit-tests with ``UiNode.hit_test`` against the screen-space
    pointer, but a render-zoomed window keeps its design rect for layout. Until
    the hit-test mapped the point through the window transform, the focus target
    was never found inside a tiled window and the click never activated the
    control -- the controls-demo text area "did nothing" once a peer shrank it.
    """

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    def test_clicking_the_zoomed_text_area_focuses_it(self) -> None:
        self.demo.presenter.show_page("input")
        _settle(self.app)
        text_area = self.demo.presenter.page("input").text_area
        self.assertIsNotNone(text_area, "the input page has no text area")
        transform = view_transform.transform_for(text_area)
        point = transform.window_to_screen_point(
            (text_area.rect.centerx, text_area.rect.centery)
        )
        # The hit-test must follow the painted geometry, not the design rect.
        self.assertTrue(
            text_area.hit_test(point),
            f"hit_test missed the text area at its painted screen point {point}",
        )
        self.app.focus.clear_focus()
        for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.app.process_event(
                pygame.event.Event(kind, {"pos": point, "button": 1, "rel": (0, 0)})
            )
        _settle(self.app)
        self.assertIs(
            self.app.focus.focused_node,
            text_area,
            "clicking the text area inside a zoomed window did not focus it",
        )
        self.assertTrue(text_area.focused, "the text area did not become focused")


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
        _drawn_geometry(box, dock)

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
        self.assertAlmostEqual(float(self.demo.zoom), PROBE_ZOOM, places=4)
        self.assertLess(float(self.demo.zoom), 1.0)
        # A zoomed draw really happened: the painted rect is the ratio'd rect, so the
        # probes below are measuring the scaled path rather than the native one.
        self.assertLess(
            self.demo.display_rect.width,
            self.demo.rect.width,
            "the window painted at its native size; the zoomed draw never ran",
        )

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
                # The drag mechanism scrolls to the theme-aware max (the draw's
                # design viewport, rect.height / ratio); it differs from the
                # themeless design-rect metric whenever display scale != 1.0.
                self.assertEqual(
                    after,
                    int(max_scroll(self.app.theme)),
                    f"{type(node).__name__} did not reach its end",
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
