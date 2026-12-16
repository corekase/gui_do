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
