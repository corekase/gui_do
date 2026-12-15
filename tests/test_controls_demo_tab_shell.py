"""Controls Demo window: category tab bar, one page per tab, active-page switching.

Pins the stage-1 requirements S-11..S-14 and S-16 of
``plans/controls-demo-scaling/03-subplan-01-demo-tab-shell.md``:
the bar matches the showcase's category bar, every tab owns the full area below
it, exactly one page is shown, and focus never stays on a hidden page.
"""

from __future__ import annotations

import unittest

from pygame import Rect

from features.controls_demo.controls_demo_pages import (
    ControlsDemoPage,
    controls_demo_page_classes,
)
from features.controls_demo.controls_demo_presenter import shown_in_tree
from features.controls_demo.controls_demo_presenter import ControlsDemoPresenter
from features.controls_demo.controls_demo_specs import (
    CONTROLS_DEMO_DEFAULT_TAB,
    CONTROLS_DEMO_PAGE_PADDING,
    CONTROLS_DEMO_TABS,
    CONTROLS_DEMO_TAB_STRIP_GAP,
    CONTROLS_DEMO_TAB_STRIP_HEIGHT,
    controls_demo_layout,
)
from features.showcase.showcase_specs import (
    SHOWCASE_CATEGORY_TAB_STRIP_GAP,
    SHOWCASE_CATEGORY_TAB_STRIP_HEIGHT,
    SHOWCASE_CATEGORY_TABS,
)


class _StubWindow:
    """Minimal window surface for presenter structure (no chrome, no theme)."""

    def __init__(self, content: Rect) -> None:
        self._content = Rect(content)
        self.visible = True
        self.children: list[object] = []

    def content_rect(self) -> Rect:
        return Rect(self._content)

    def add(self, control):
        self.children.append(control)
        return control


class _StubFocus:
    def __init__(self) -> None:
        self.focused = None
        self.trail: list[object] = []

    def set_focus(self, control) -> None:
        self.focused = control
        self.trail.append(control)


class _StubApp:
    def __init__(self) -> None:
        self.focus = _StubFocus()


class _StubHost:
    def __init__(self) -> None:
        self.app = _StubApp()


def _presenter(content: Rect | None = None, host=None) -> ControlsDemoPresenter:
    presenter = ControlsDemoPresenter(feature=None, host=host)
    presenter.window = _StubWindow(Rect(0, 40, 800, 600) if content is None else content)
    presenter.on_create()
    return presenter


def _page(presenter: ControlsDemoPresenter, key: str) -> ControlsDemoPage:
    page = presenter.page(key)
    assert page is not None, f"missing page for {key}"
    return page


class TestTabBarMatchesShowcase(unittest.TestCase):
    """S-11: the demo bar is the showcase bar."""

    def test_tab_keys_labels_and_order_match_showcase(self):
        self.assertEqual(tuple(SHOWCASE_CATEGORY_TABS), tuple(CONTROLS_DEMO_TABS))

    def test_strip_metrics_match_showcase(self):
        self.assertEqual(SHOWCASE_CATEGORY_TAB_STRIP_HEIGHT, CONTROLS_DEMO_TAB_STRIP_HEIGHT)
        self.assertEqual(SHOWCASE_CATEGORY_TAB_STRIP_GAP, CONTROLS_DEMO_TAB_STRIP_GAP)

    def test_tab_control_carries_every_tab(self):
        presenter = _presenter()
        tabs = presenter.tabs
        assert tabs is not None
        self.assertEqual(
            tuple(CONTROLS_DEMO_TABS),
            tuple((item.key, item.label) for item in tabs.items()),
        )
        self.assertEqual(CONTROLS_DEMO_DEFAULT_TAB, tabs.selected_key)


class TestPagePerTab(unittest.TestCase):
    """S-12/S-13: one page per tab, one visible page, all sharing the body rect."""

    def test_one_page_class_per_tab(self):
        keys = [page_cls.key for page_cls in controls_demo_page_classes()]
        self.assertEqual([key for key, _label in CONTROLS_DEMO_TABS], keys)

    def test_pages_fill_the_area_below_the_strip(self):
        content = Rect(0, 40, 800, 600)
        presenter = _presenter(content)
        _strip_rect, page_rect = controls_demo_layout(content)
        self.assertEqual(800, page_rect.width)
        self.assertEqual(
            40 + CONTROLS_DEMO_TAB_STRIP_HEIGHT + CONTROLS_DEMO_TAB_STRIP_GAP, page_rect.top
        )
        self.assertEqual(content.bottom - page_rect.top, page_rect.height)
        for key, _label in CONTROLS_DEMO_TABS:
            page = _page(presenter, key)
            self.assertEqual(tuple(page_rect), tuple(page.panel.rect), f"page {key} rect")

    def test_every_page_shares_one_rect(self):
        presenter = _presenter()
        rects = {tuple(_page(presenter, key).panel.rect) for key, _label in CONTROLS_DEMO_TABS}
        self.assertEqual(1, len(rects), "pages must share one rect, not tile")

    def test_exactly_one_page_is_visible_initially(self):
        presenter = _presenter()
        visible = [
            key for key, _label in CONTROLS_DEMO_TABS if _page(presenter, key).panel.visible
        ]
        self.assertEqual([CONTROLS_DEMO_DEFAULT_TAB], visible)

    def test_hidden_pages_are_disabled(self):
        presenter = _presenter()
        for key, _label in CONTROLS_DEMO_TABS:
            panel = _page(presenter, key).panel
            self.assertEqual(panel.visible, panel.enabled, f"page {key} visible/enabled must agree")

    def test_selecting_a_tab_swaps_the_visible_page(self):
        presenter = _presenter()
        tabs = presenter.tabs
        assert tabs is not None
        tabs.select("composite")
        self.assertEqual("composite", presenter.active_page_key)
        visible = [
            key for key, _label in CONTROLS_DEMO_TABS if _page(presenter, key).panel.visible
        ]
        self.assertEqual(["composite"], visible)

    def test_unknown_tab_key_is_rejected(self):
        presenter = _presenter()
        self.assertFalse(presenter.show_page("nope"))
        self.assertEqual(CONTROLS_DEMO_DEFAULT_TAB, presenter.active_page_key)

    def test_reselecting_the_active_tab_is_a_no_op(self):
        presenter = _presenter()
        self.assertTrue(presenter.show_page(CONTROLS_DEMO_DEFAULT_TAB))
        self.assertEqual(CONTROLS_DEMO_DEFAULT_TAB, presenter.active_page_key)


class TestFocusLeavesHiddenPage(unittest.TestCase):
    """S-14: focus does not stay on a control whose page was hidden."""

    def test_focus_moves_to_tab_strip_when_page_hidden(self):
        host = _StubHost()
        presenter = _presenter(host=host)
        hidden_child = _page(presenter, CONTROLS_DEMO_DEFAULT_TAB).panel.children[0]
        host.app.focus.focused = hidden_child
        self.assertTrue(shown_in_tree(hidden_child))

        presenter.show_page("display")

        self.assertFalse(shown_in_tree(hidden_child))
        self.assertIs(presenter.tabs, host.app.focus.focused)

    def test_focus_untouched_while_it_stays_shown(self):
        host = _StubHost()
        presenter = _presenter(host=host)
        caption = _page(presenter, "display").panel.children[0]
        host.app.focus.focused = caption

        presenter.show_page("display")

        self.assertIs(caption, host.app.focus.focused)

    def test_shown_in_tree_reads_ancestors(self):
        presenter = _presenter()
        page = _page(presenter, "chrome").panel
        child = page.children[0]
        self.assertFalse(shown_in_tree(child))
        page.visible = True
        page.enabled = True
        self.assertTrue(shown_in_tree(child))
        self.assertTrue(shown_in_tree(None))


class TestShellLayout(unittest.TestCase):
    """S-12/S-16: layout comes from the window's content rect, in design pixels."""

    def test_resize_relays_out_the_strip_and_pages(self):
        presenter = _presenter(Rect(0, 40, 800, 600))
        new_content = Rect(10, 60, 500, 300)
        presenter.window._content = Rect(new_content)

        presenter.on_resize(Rect(10, 20, 500, 300))

        strip_rect, page_rect = controls_demo_layout(new_content)
        tabs = presenter.tabs
        assert tabs is not None
        self.assertEqual(tuple(strip_rect), tuple(tabs.rect))
        for key, _label in CONTROLS_DEMO_TABS:
            self.assertEqual(tuple(page_rect), tuple(_page(presenter, key).panel.rect))

    def test_page_children_stay_inside_their_page(self):
        presenter = _presenter(Rect(0, 40, 800, 600))
        for key, _label in CONTROLS_DEMO_TABS:
            page = _page(presenter, key).panel
            for child in page.children:
                self.assertTrue(
                    page.rect.contains(child.rect),
                    f"child {child.rect} escapes page {page.rect}",
                )

    def test_children_reflow_with_a_resize(self):
        presenter = _presenter(Rect(0, 40, 800, 600))
        before = tuple(_page(presenter, CONTROLS_DEMO_DEFAULT_TAB).panel.children[0].rect)
        presenter.window._content = Rect(100, 200, 640, 480)

        presenter.on_resize(Rect(100, 160, 640, 480))

        after = tuple(_page(presenter, CONTROLS_DEMO_DEFAULT_TAB).panel.children[0].rect)
        self.assertNotEqual(before, after, "children must follow their page")
        for key, _label in CONTROLS_DEMO_TABS:
            page = _page(presenter, key).panel
            for child in page.children:
                self.assertTrue(page.rect.contains(child.rect))

    def test_padding_is_design_pixels(self):
        presenter = _presenter(Rect(0, 40, 800, 600))
        panel = _page(presenter, CONTROLS_DEMO_DEFAULT_TAB).panel
        caption = panel.children[0]
        self.assertEqual(panel.rect.left + CONTROLS_DEMO_PAGE_PADDING, caption.rect.left)
        self.assertEqual(panel.rect.top + CONTROLS_DEMO_PAGE_PADDING, caption.rect.top)


if __name__ == "__main__":
    unittest.main()
