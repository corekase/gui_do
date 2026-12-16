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


class TaskBarRightClickFocus(unittest.TestCase):
    """Right-clicking a task bar window button snaps *and* focuses that window."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 160) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def _button(self, key: str):
        presentation = PROBE_HOST.window_presentation
        binding = presentation.get_binding(key)
        control_id = getattr(binding, "task_panel_toggle_button_id", None) or f"show_{key}"

        def walk(node):
            yield node
            for child in getattr(node, "children", ()):
                yield from walk(child)

        for root in getattr(self.app.scene, "nodes", []):
            for node in walk(root):
                if getattr(node, "control_id", "") == control_id:
                    return node
        return None

    def test_right_click_focuses_and_top_snaps(self) -> None:
        presentation = PROBE_HOST.window_presentation
        keys = [binding.key for binding in presentation.bindings()]
        target_key = keys[1] if len(keys) > 1 else keys[0]
        for key in keys[:3]:
            presentation.set_visible(key, True, from_toggle=True)
            self._settle(self.app, 40)
        self._settle(self.app)

        target = presentation.get_window(target_key)
        self.assertIsNotNone(target)
        button = self._button(target_key)
        self.assertIsNotNone(button, "the task bar button is missing")
        # Focus something else first, so the right click has to move focus.
        other_keys = [key for key in keys if key != target_key]
        if other_keys:
            presentation.get_window(other_keys[0]).active = True
            self._settle(self.app, 20)

        point = (button.rect.centerx, button.rect.centery)
        self.app.process_event(
            pygame.event.Event(pygame.MOUSEMOTION, pos=point, rel=(0, 0), buttons=(0, 0, 0))
        )
        self.app.process_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=point))
        self.app.process_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=point))
        self._settle(self.app)

        self.assertIs(
            self.app.window_tiling.focused_window,
            target,
            "the right click did not give the window focus",
        )
        self.assertTrue(target.active, "the window is not marked active")
        self.assertAlmostEqual(float(target.zoom), 1.0, places=6)
        self.assertTrue(target.visible)


class ListDoubleClickInAScaledWindow(unittest.TestCase):
    """A double-click on a control selects the row *and* still grows the window."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 8) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def test_double_click_selects_the_row_and_grows(self) -> None:
        demo = self.app.control_by_id("controls_demo_window")
        demo.visible = True
        demo.presenter.show_page("data_bound")
        self._settle(self.app, 40)
        list_view = demo.presenter.page("data_bound").list_view
        self.assertIsNotNone(list_view)

        zoom = float(demo.zoom)
        base = Rect(demo.rect)                      # design rect of the window
        design = Rect(list_view.rect)               # design rect of the list
        row_h = int(list_view._row_height)
        row_index = 3
        natural = (design.left + 8, design.top + row_index * row_h + row_h // 2)
        self.assertTrue(design.collidepoint(natural), "the probe point is not inside the list")
        point = (
            base.left + round((natural[0] - base.left) * zoom),
            base.top + round((natural[1] - base.top) * zoom),
        )

        window_before = Rect(demo.rect)
        zoom_before = zoom
        for _ in range(2):
            self.app.process_event(
                pygame.event.Event(
                    pygame.MOUSEMOTION, pos=point, rel=(0, 0), buttons=(0, 0, 0)
                )
            )
            self.app.process_event(
                pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=point)
            )
            self.app.process_event(
                pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=point)
            )
            self._settle(self.app)
        self._settle(self.app, 60)

        self.assertEqual(
            list(list_view._selected_indices),
            [row_index],
            "the double click did not select the row it landed on",
        )
        self.assertNotEqual(
            tuple(demo.rect),
            tuple(window_before),
            "the double click must still grow the window",
        )
        self.assertGreater(
            float(demo.zoom), zoom_before, "the window did not grow to full scale"
        )


class WindowClosePreservesTopSnap(unittest.TestCase):
    """Closing a peer keeps the user's main window in the top row at full size."""

    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.app, cls.demo = _boot()

    @staticmethod
    def _settle(app, frames: int = 180) -> None:
        for _ in range(frames):
            app.update(1 / 60)
            app.draw()

    def _open(self, keys) -> dict:
        presentation = PROBE_HOST.window_presentation
        windows = {key: presentation.get_window(key) for key in keys}
        for key in keys:
            presentation.set_visible(key, True, from_toggle=True)
        self._settle(self.app)
        return windows

    def test_closing_a_peer_keeps_the_main_window_pinned(self) -> None:
        presentation = PROBE_HOST.window_presentation
        keys = [
            binding.key
            for binding in presentation.bindings()
            if binding.key != "controls_demo"
        ][:3]
        self.assertGreaterEqual(len(keys), 3, "the demo must expose three task-bar windows")
        windows = self._open(keys)
        main = windows[keys[0]]
        peer = windows[keys[1]]
        other = windows[keys[2]]

        self.assertTrue(self.app.snap_window_to_top_center(main), "the main window was not pinned")
        self._settle(self.app)
        pinned_rect = Rect(main.rect)
        self.assertAlmostEqual(float(main.zoom), 1.0, places=6)
        self.assertIs(self.app.top_snap_window(), main, "the main window was not remembered")

        presentation.set_visible(keys[2], False, from_toggle=True)
        self._settle(self.app)

        self.assertFalse(other.visible)
        self.assertTrue(main.visible)
        self.assertTrue(peer.visible)
        self.assertEqual(
            tuple(main.rect), tuple(pinned_rect), "closing a peer moved the main window"
        )
        self.assertAlmostEqual(
            float(main.zoom), 1.0, places=6, msg="the main window lost its full size"
        )
        self.assertLessEqual(
            main.rect.top,
            peer.rect.top,
            "the main window must stay above the remaining windows",
        )
        self.assertIs(self.app.top_snap_window(), main)

    def test_closing_a_peer_does_not_push_the_main_window_down(self) -> None:
        """The reported sequence: three windows, main on top, close a peer below it.

        A larger window in the lower row used to take the top row on the next solve,
        because an ordinary re-tile prefers the canonical packing.
        """
        presentation = PROBE_HOST.window_presentation
        keys = [binding.key for binding in presentation.bindings()]
        big = "controls_demo" if "controls_demo" in keys else keys[0]
        rest = [key for key in keys if key != big][:2]
        self.assertEqual(len(rest), 2, "the demo must expose two more task-bar windows")
        windows = self._open([big] + rest)
        main = windows[rest[1]]
        peer_to_close = windows[rest[0]]

        self.assertTrue(self.app.snap_window_to_top_center(main), "the main window was not pinned")
        self._settle(self.app)
        pinned_rect = Rect(main.rect)
        self.assertAlmostEqual(float(main.zoom), 1.0, places=6)
        for other in (windows[big], peer_to_close):
            self.assertGreater(
                other.rect.top, main.rect.top, "a peer shares the top row before the close"
            )

        presentation.set_visible(rest[0], False, from_toggle=True)
        self._settle(self.app)

        self.assertFalse(peer_to_close.visible)
        self.assertEqual(
            tuple(main.rect),
            tuple(pinned_rect),
            "closing a lower-row peer pushed the main window out of the top row",
        )
        self.assertAlmostEqual(float(main.zoom), 1.0, places=6)
        self.assertGreater(
            windows[big].rect.top,
            main.rect.top,
            "the surviving large window took the top row from the main window",
        )

    def test_closing_the_main_window_leaves_the_peers_arranged(self) -> None:
        presentation = PROBE_HOST.window_presentation
        keys = [binding.key for binding in presentation.bindings() if binding.key != "controls_demo"][:2]
        windows = self._open(keys)
        main = windows[keys[0]]
        peer = windows[keys[1]]
        self.app.snap_window_to_top_center(main)
        self._settle(self.app)

        presentation.set_visible(keys[0], False, from_toggle=True)
        self._settle(self.app)

        self.assertFalse(main.visible)
        self.assertTrue(peer.visible, "closing the main window must not hide its peers")
        self.assertIsNot(self.app.top_snap_window(), main, "a closed window cannot stay the main one")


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

    def test_task_bar_menu_and_palette_opens_snap(self) -> None:
        presentation, key, window = self._window_and_key()
        self.assertIsNotNone(window, "the probe window is not registered")

        snaps: list[str] = []
        original = self.app.snap_window_to_top_center

        def counting(target):
            snaps.append(getattr(target, "control_id", ""))
            return original(target)

        self.app.snap_window_to_top_center = counting
        try:
            presentation.set_visible(key, False, from_toggle=True)
            self._settle(self.app)
            snaps.clear()
            presentation.set_visible(key, True, from_toggle=True)
            self._settle(self.app)
            # One pin before the transition (born there) and one re-pin after its
            # post-solve tile; either way the open must have applied the action.
            self.assertGreaterEqual(len(snaps), 1, "task bar open did not apply the top snap")

            presentation.set_visible(key, False, from_toggle=True)
            self._settle(self.app)
            snaps.clear()
            presentation.toggle_window(window)
            self._settle(self.app)
            self.assertGreaterEqual(len(snaps), 1, "menu/palette open did not apply the top snap")
        finally:
            self.app.snap_window_to_top_center = original

    def test_startup_sync_leaves_the_layout_alone(self) -> None:
        presentation, _key, _window = self._window_and_key()
        snaps: list[str] = []
        original = self.app.snap_window_to_top_center

        def counting(target):
            snaps.append(getattr(target, "control_id", ""))
            return original(target)

        self.app.snap_window_to_top_center = counting
        try:
            presentation.sync_initial_visibility(visible=True)
            self._settle(self.app)
            self.assertEqual(snaps, [], "startup sync must not apply the top snap")
        finally:
            self.app.snap_window_to_top_center = original

    def test_window_grows_in_place_at_the_snapped_position(self) -> None:
        presentation, key, window = self._window_and_key()

        # Start from a settled closed state so the measurement is self-contained.
        presentation.set_visible(key, False, from_toggle=True)
        self._settle(self.app, 160)
        presentation.set_visible(key, True, from_toggle=True)

        centres: list[int] = []
        for _ in range(160):
            self.app.update(1 / 60)
            self.app.draw()
            controller = window.visibility_transition_controller
            if controller is not None and getattr(controller, "is_active", False):
                centres.append(window.painted_rect.center[1])

        self.assertGreater(len(centres), 5, "the probe never observed the open animation")
        drift = max(centres) - min(centres)
        self.assertLessEqual(
            drift,
            4,
            f"the window moved {drift}px during open; it must grow in place at the snap position",
        )
        settled = Rect(window.rect)
        self.assertLessEqual(
            abs(centres[0] - settled.centery),
            6,
            "the animation did not start at the position it settled in (the snap row)",
        )

    def test_open_lands_where_a_double_click_snap_lands(self) -> None:
        presentation, key, window = self._window_and_key()

        # Open without the open-snap, then snap by double-clicking the title bar.
        presentation.set_visible(key, False, from_toggle=True)
        self._settle(self.app)
        presentation.set_visible(key, True, from_toggle=True, focus_on_open=False)
        self._settle(self.app)
        before = Rect(window.rect)
        title_point = (before.centerx, before.top + 12)
        for _ in range(2):
            self.app.process_event(
                pygame.event.Event(
                    pygame.MOUSEMOTION, pos=title_point, rel=(0, 0), buttons=(0, 0, 0)
                )
            )
            self.app.process_event(
                pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=title_point)
            )
            self.app.process_event(
                pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=title_point)
            )
            self._settle(self.app, 8)
        self._settle(self.app)
        double_clicked = Rect(window.rect)

        # Reopen through a user path, which applies the snap on open.
        presentation.set_visible(key, False, from_toggle=True)
        self._settle(self.app)
        presentation.set_visible(key, True, from_toggle=True)
        self._settle(self.app)
        opened = Rect(window.rect)

        self.assertNotEqual(
            tuple(before), tuple(double_clicked), "the double-click snap did not move the window"
        )
        self.assertEqual(
            tuple(opened),
            tuple(double_clicked),
            "opening must land exactly where the top-snap focus action lands",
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
        window = self.app.control_by_id("life_window")
        window.visible = True
        hidden = self.app.control_by_id("controls_demo_window")
        if hidden is not None:
            hidden.visible = False
        _settle(self.app, 20)

        toggle = next(n for n in self._nodes() if getattr(n, "control_id", "") == "life_toggle")
        design_point = (toggle.rect.centerx, toggle.rect.centery)
        before = toggle.pushed

        # Dispatch in design space (the space controls hit-test in) so the probe measures
        # the dispatch rule itself, not the tiler's screen mapping.
        from gui_do.events.gui_event import EventType, GuiEvent

        def scene_event(kind):
            return GuiEvent(kind=kind, type=0, pos=design_point, raw_pos=design_point, button=1)

        self.app.scene.dispatch(scene_event(EventType.MOUSE_BUTTON_DOWN), self.app, theme=self.app.theme)
        self.app.scene.dispatch(scene_event(EventType.MOUSE_BUTTON_UP), self.app, theme=self.app.theme)
        _settle(self.app, 4)
        self.assertNotEqual(
            toggle.pushed,
            before,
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
