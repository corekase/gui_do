"""The data-bound tab inside a render-zoomed window (stage 7).

Virtualized lists, a tab strip and a canvas are hosted and driven at ratios below 1:
row metrics must resolve with the draw, thumbs must latch where painted, and the
canvas must present its logical buffer at the drawn rect while keeping its own pixel
space.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_data_page import DataBoundPage
from gui_do.theme.design_metrics import resolve_design_size
from gui_do import (
    CanvasControl,
    DataGridControl,
    ListItem,
    ListViewControl,
    ScrollViewControl,
    TabControl,
    TreeControl,
)
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> DataBoundPage:
    return DataBoundPage(PAGE_RECT, caption="Data-Bound")


def _windowed_page(zoom: float) -> tuple[object, DataBoundPage]:
    page = _page()
    window = probe.make_window(zoom, size=(1536, 900))
    window.add_child(page.panel)
    page.panel.set_rect(
        Rect(window.rect.left + 20, window.rect.top + 30, PAGE_RECT.width, PAGE_RECT.height)
    )
    page.layout(page.panel.rect)
    probe.draw(window, probe.theme())
    return window, page


def _draw_and_locate(window, control, theme) -> tuple[pygame.Surface, Rect]:
    """Draw once and return (surface, the control's painted rect in screen space)."""
    box: dict[str, Rect] = {}
    original = control.draw

    def recording(surface, theme_):
        box["rect"] = Rect(control.rect)
        original(surface, theme_)

    control.draw = recording
    try:
        surface = probe.draw(window, theme)
    finally:
        control.draw = original
    drawn = box["rect"]
    band = Rect(
        window.display_rect.left + drawn.left,
        window.display_rect.top + drawn.top,
        drawn.width,
        drawn.height,
    )
    return surface, band


def _press(window, control, screen_point, zoom: float, theme, app=None) -> bool:
    point = probe.window_point_for(window, screen_point, zoom)
    event = probe.event(
        EventType.MOUSE_BUTTON_DOWN, point,
        view_zoom=zoom, view_origin=(window.rect.x, window.rect.y),
    )
    return bool(control.handle_event(event, app, theme))


class TestDataPageHosting(unittest.TestCase):
    def test_page_hosts_every_data_control(self):
        page = _page()
        kinds = {type(control) for control in page.controls()}
        for expected in (DataGridControl, ListViewControl, TreeControl, TabControl, CanvasControl):
            self.assertIn(expected, kinds, f"{expected.__name__} missing from the page")

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = DataBoundPage(Rect(0, 0, *rect_size), caption="Data-Bound")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))


class TestDataPageAtZoom(unittest.TestCase):
    def test_every_zoom_draws_without_raising(self):
        for zoom in ZOOMS:
            window, _page = _windowed_page(zoom)
            surface = probe.draw(window, probe.theme())
            self.assertGreater(probe.painted_pixels(surface), 0, f"nothing painted at zoom {zoom}")

    def test_each_control_paints_its_own_band(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for control in page.controls():
                surface, band = _draw_and_locate(window, control, theme)
                self.assertGreater(
                    probe.painted_pixels(surface, band), 0,
                    f"{control.control_id} painted nothing at zoom {zoom}",
                )

    def test_canvas_presents_at_the_drawn_rect_but_keeps_its_logical_size(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            canvas = page.canvas
            _surface, band = _draw_and_locate(window, canvas, theme)
            logical = canvas.logical_size
            self.assertGreater(logical[0], 1, "the canvas must keep a real logical width")
            self.assertLessEqual(
                abs(band.width - round(logical[0] * zoom)), 2,
                f"canvas drawn {band.width} wide for a {logical[0]} logical width at zoom {zoom}",
            )

    def test_canvas_frames_change_while_zoomed(self):
        zoom = 0.5
        theme = probe.theme()
        window, page = _windowed_page(zoom)
        frames = []
        for _ in range(3):
            page.update(1 / 30)
            surface, band = _draw_and_locate(window, page.canvas, theme)
            frames.append(pygame.image.tobytes(surface.subsurface(band).copy(), "RGB"))
        self.assertGreater(len(set(frames)), 1, "the canvas froze while the window was scaled")


class TestListInsideAScrollViewDraws(unittest.TestCase):
    """A hosted list renders all rows and lets the parent move the clip (BC-46 crash)."""

    def test_hosted_list_draws_at_every_ratio(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            view = ScrollViewControl("probe_scroll", Rect(0, 0, 200, 80), scroll_y=True)
            items = [ListItem(label=f"Row {index:02d}") for index in range(12)]
            hosted = ListViewControl(
                "probe_hosted_list", Rect(0, 0, 180, 288), items, show_scrollbar=False
            )
            view.add(hosted, 0, 0)
            surface = pygame.Surface((240, 120))
            try:
                hosted.draw(surface, theme.scaled(zoom))
                view.draw(surface, theme.scaled(zoom))
            except UnboundLocalError as exc:  # pragma: no cover - regression guard
                self.fail(f"hosted list draw raised at zoom {zoom}: {exc}")


class TestHostedListDoesNotPaintBeyondItsViewport(unittest.TestCase):
    """A list inside a scroll view must stay clipped to the viewport."""

    def test_no_pixels_below_the_scroll_view(self):
        pygame.init()
        theme = probe.theme()
        sentinel = (1, 2, 3)
        for zoom in ZOOMS:
            view = ScrollViewControl("probe_scroll", Rect(0, 0, 200, 80), scroll_y=True)
            items = [ListItem(label=f"Row {index:02d}") for index in range(20)]
            hosted = ListViewControl(
                "probe_hosted_list", Rect(0, 0, 180, 480), items, show_scrollbar=False
            )
            # Selected rows below the viewport are painted as highlights outside the
            # per-row text clip, so they are exactly what leaked past the viewport.
            hosted._selected_set = {6, 12, 18}
            view.add(hosted, 0, 0)
            view.set_content_size(180, 480)
            surface = pygame.Surface((260, 220))
            surface.fill(sentinel)
            view.draw(surface, theme.scaled(zoom))

            viewport = view.viewport_rect()
            inside = 0
            below = 0
            for y in range(surface.get_height()):
                for x in range(max(0, viewport.left), min(surface.get_width(), viewport.right)):
                    painted = surface.get_at((x, y))[:3] != sentinel
                    if not painted:
                        continue
                    if y >= viewport.bottom:
                        below += 1
                    else:
                        inside += 1
            self.assertGreater(inside, 0, f"the scroll view painted nothing at zoom {zoom}")
            self.assertEqual(
                below,
                0,
                f"{below} pixels painted below the viewport at zoom {zoom}",
            )


class TestTreeDisclosureScalesWithTheDraw(unittest.TestCase):
    """The tree's fold/unfold triangles and its indents follow the ratio."""

    def test_arrow_and_indent_scale_but_stay_design_in_event_space(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            tree = page.tree
            box: dict[str, int] = {}
            original = tree.draw

            def recording(surface, theme_, tree=tree, box=box, original=original):
                row = Rect(0, 0, 120, tree._draw_row_height(theme_))
                box["drawn"] = tree._arrow_rect(row, 0, theme_).width
                box["drawn_indent"] = tree._indent_for(theme_)
                box["design"] = tree._arrow_rect(row, 0).width
                box["design_indent"] = tree._indent_for(None)
                original(surface, theme_)

            tree.draw = recording
            try:
                probe.draw(window, theme)
            finally:
                tree.draw = original

            self.assertEqual(box["design"], 8, "event-space arrow size must stay design")
            self.assertEqual(box["design_indent"], tree._indent_width, "event indent must stay design")
            self.assertLessEqual(
                box["drawn"], box["design"], f"arrow not scaled at zoom {zoom}"
            )
            self.assertGreaterEqual(box["drawn"], 3, f"arrow vanished at zoom {zoom}")
            if zoom < 1.0:
                self.assertLess(box["drawn"], box["design"], f"arrow kept its design size at zoom {zoom}")
                self.assertLess(box["drawn_indent"], box["design_indent"], f"indent unscaled at zoom {zoom}")
            else:
                self.assertEqual(box["drawn"], box["design"], "at 1.0 the draw must match design")


class TestGridRowsFillTheScaledViewport(unittest.TestCase):
    """The grid draws the rows its canvas viewport can hold, not the design count."""

    def test_more_than_one_row_is_drawn_when_scaled(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            grid = page.data_grid
            view = theme.scaled(zoom)
            box: dict[str, object] = {}
            original = grid.draw

            def recording(surface, theme_, grid=grid, box=box, original=original):
                box["rect"] = Rect(grid.rect)                      # canvas rect
                box["header"] = max(1, resolve_design_size(theme_, 28))
                box["rows"] = grid._visible_rows(
                    theme_,
                    len(grid._rows),
                    grid._draw_row_height(theme_),
                    max(1, grid.rect.height - max(1, resolve_design_size(theme_, 28))),
                )
                original(surface, theme_)

            grid.draw = recording
            try:
                probe.draw(window, theme)
            finally:
                grid.draw = original

            first, last = box["rows"]
            fitted = max(1, box["rect"].height - box["header"]) // max(1, grid._draw_row_height(view)) + 1
            self.assertGreaterEqual(
                last - first,
                min(len(grid._rows), fitted) - 1,
                f"grid drew {last - first} rows where {fitted} fit at zoom {zoom}",
            )


class TestRowAreaMeetsTheScrollbar(unittest.TestCase):
    """Rows and their highlights must reach the bar exactly, at every ratio."""

    def test_row_width_ends_on_the_track(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for attr in ("list_view", "tree", "data_grid"):
                control = getattr(page, attr)
                box: dict[str, object] = {}
                original = control.draw

                def recording(surface, theme_, control=control, box=box, original=original):
                    box["rect"] = Rect(control.rect)
                    box["track"] = control._scrollbar_rect(theme_)
                    box["width"] = control._row_draw_width(theme_)   # in the draw's own space
                    original(surface, theme_)

                control.draw = recording
                try:
                    probe.draw(window, theme)
                finally:
                    control.draw = original
                drawn = box["rect"]
                track = box["track"]
                width = box["width"]
                expected = (track.left - drawn.left) if track is not None else drawn.width
                self.assertEqual(
                    width,
                    expected,
                    f"{attr}: row area is {width} px but the bar starts at {expected} at zoom {zoom}",
                )


class TestNoExtraRowBeyondTheViewport(unittest.TestCase):
    """The drawn range covers exactly the rows that intersect the viewport."""

    def test_range_is_exactly_the_intersection(self):
        from gui_do.controls.base._virtualized_scroll_list_base import visible_row_range

        for row_h in (3, 7, 9, 12, 24):
            for viewport in (10, 35, 50, 100):
                for scroll in (0, 1, row_h // 2 + 1, 17, 380):
                    first, last = visible_row_range(scroll, row_h, viewport, 200)
                    if last > first:
                        self.assertLess(first * row_h, scroll + viewport, "first row is below the viewport")
                        self.assertGreaterEqual(
                            (last - 1) * row_h + row_h, scroll, "last row is above the viewport"
                        )
                    self.assertLessEqual(last * row_h - scroll, viewport + row_h, "range reaches past the viewport")


class TestLastRowIsRevealedAtEndOfScroll(unittest.TestCase):
    """With the thumb at the end of its cage, the last row's text must be fully in view."""

    def test_last_row_bottom_is_inside_the_viewport(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            _window, page = _windowed_page(zoom)
            view = theme.scaled(zoom)
            for attr in ("data_grid", "list_view", "tree"):
                control = getattr(page, attr)
                control._scroll_offset = 10 ** 6
                control._clamp_scroll()
                rows = len(getattr(control, "_rows", getattr(control, "_items", [])))
                if not rows:
                    continue
                row_h = control._draw_row_height(view)
                viewport = max(1, round(control.rect.height * zoom))
                scrolled = control._scroll_draw_offset(view, rows, row_h, viewport)
                self.assertGreaterEqual(
                    scrolled + viewport,
                    rows * row_h,
                    f"{attr}: last row clipped at end-of-scroll, zoom {zoom}",
                )


class TestEndOfScrollInsideADraw(unittest.TestCase):
    """At the end of travel the *draw* must reveal the last row, not just the model.

    ``self.rect`` is the canvas rect inside a draw, so the model's end has to be derived
    from the drawn viewport; using a canvas viewport against a design content height made
    the pin never fire and the last row stayed out of view at small scales.
    """

    def test_last_row_is_revealed_at_end_of_travel(self):
        # 0.36 is the ratio where a 24px design row draws as 9px: the drawn content then
        # grows faster than the projected offset, which is the case that leaked.
        for zoom in (1.0, 0.5, 0.36, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for attr in ("list_view", "data_grid"):
                control = getattr(page, attr)
                control._scroll_offset = 10 ** 6
                control._clamp_scroll()
                rows = len(getattr(control, "_rows", getattr(control, "_items", [])))
                box: dict[str, int] = {}
                original = control.draw

                def recording(surface, theme_, control=control, box=box, rows=rows, original=original):
                    drawn_row_h = control._draw_row_height(theme_)
                    viewport = int(control.rect.height)
                    box["row_h"] = drawn_row_h
                    box["viewport"] = viewport
                    box["scrolled"] = control._scroll_draw_offset(
                        theme_, rows, drawn_row_h, viewport
                    )
                    original(surface, theme_)

                control.draw = recording
                try:
                    probe.draw(window, theme)
                finally:
                    control.draw = original

                content = rows * box["row_h"]
                expected = max(0, content - box["viewport"])
                self.assertEqual(
                    box["scrolled"],
                    expected,
                    f"{attr} at zoom {zoom}: scrolled to {box['scrolled']}px of an "
                    f"available {expected}px — the end of travel does not reveal the "
                    "last row inside the draw",
                )


class TestScrollbarThumbStaysInItsTrack(unittest.TestCase):
    """At either end the thumb must be flush with its track, at any ratio."""

    def test_thumb_is_flush_at_both_ends(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            _window, page = _windowed_page(zoom)
            view = theme.scaled(zoom)
            for attr in ("data_grid", "list_view", "tree"):
                control = getattr(page, attr)
                for offset, edge in ((0, "top"), (10 ** 6, "bottom")):
                    control._scroll_offset = offset
                    control._clamp_scroll()
                    track = control._scrollbar_rect(view)
                    handle = control._scrollbar_handle_rect(view)
                    if track is None or handle is None:
                        continue  # the bar is not shown at this size
                    if edge == "top":
                        self.assertEqual(track.top, handle.top, f"{attr} thumb not flush at the top, zoom {zoom}")
                    else:
                        self.assertEqual(track.bottom, handle.bottom, f"{attr} thumb not flush at the bottom, zoom {zoom}")


class TestDataScrollDoesNotOvershoot(unittest.TestCase):
    """A scrolled-to-the-end list must stop at the content it drew, not past it."""

    def test_projected_offset_stops_at_the_drawn_content(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            _window, page = _windowed_page(zoom)
            view = theme.scaled(zoom)
            for attr in ("data_grid", "list_view", "tree"):
                control = getattr(page, attr)
                control._scroll_offset = 10 ** 6
                control._clamp_scroll()
                rows = len(getattr(control, "_rows", getattr(control, "_items", [])))
                row_h = control._draw_row_height(view)
                viewport = max(1, control._viewport_height(view))
                scrolled = control._scroll_draw_offset(view, rows, row_h, viewport)
                self.assertLessEqual(
                    scrolled,
                    max(0, rows * row_h - viewport),
                    f"{attr} scrolled past its drawn content at zoom {zoom}",
                )
                self.assertEqual(
                    max(0, rows * row_h - viewport),
                    scrolled,
                    f"{attr} stopped short of its drawn end at zoom {zoom}",
                )


class TestDataRowMetrics(unittest.TestCase):
    """Rows and text must scale together, or glyphs read as a different size per zoom."""

    def test_row_height_and_text_ratio_are_stable(self):
        ratios: dict[float, dict[str, float]] = {}
        for zoom in (1.0, 0.75, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            view = probe.theme().scaled(zoom)
            probe.draw(window, probe.theme())
            bucket: dict[str, float] = {}
            for attr in ("data_grid", "list_view", "tree"):
                control = getattr(page, attr)
                row_h = control._draw_row_height(view)
                self.assertLessEqual(
                    abs(row_h - control._row_height * zoom), 2,
                    f"{attr} row height {row_h} is not {control._row_height}x{zoom}",
                )
                cache = getattr(control, "_text_surface_cache", {})
                sizes = sorted({key[0] for key in cache if key[0] is not None})
                self.assertTrue(sizes, f"{attr} rendered no text at zoom {zoom}")
                bucket[attr] = sizes[0] / row_h
            ratios[zoom] = bucket
        for attr in ("data_grid", "list_view", "tree"):
            base = ratios[1.0][attr]
            for zoom, bucket in ratios.items():
                self.assertAlmostEqual(
                    base, bucket[attr], delta=0.12,
                    msg=f"{attr} text/row ratio moved from {base:.2f} to {bucket[attr]:.2f} at zoom {zoom}",
                )


class TestDataTextScales(unittest.TestCase):
    """Row text must be rendered at the draw ratio, not reused at design size.

    The shared text cache was keyed on ``(text, colour)``, so the first design-size
    surface was reused at every zoom — the lists' text never shrank with the window.
    """

    def test_text_point_size_follows_the_zoom(self):
        sizes: dict[float, dict[str, list[int]]] = {}
        for zoom in (1.0, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            probe.draw(window, probe.theme())
            bucket: dict[str, list[int]] = {}
            for attr in ("data_grid", "list_view", "tree"):
                control = getattr(page, attr)
                cache = getattr(control, "_text_surface_cache", {})
                bucket[attr] = sorted({key[0] for key in cache if key[0] is not None})
            sizes[zoom] = bucket

        for attr in ("data_grid", "list_view", "tree"):
            self.assertTrue(sizes[0.5][attr], f"{attr} rendered no text at 0.5")
            self.assertLess(
                sizes[0.5][attr][0], sizes[1.0][attr][0],
                f"{attr} text did not shrink at 0.5: {sizes}",
            )
            self.assertLess(
                sizes[0.35][attr][0], sizes[0.5][attr][0],
                f"{attr} text did not shrink at 0.35: {sizes}",
            )


class TestDataPressBeforeFirstDraw(unittest.TestCase):
    """A press that arrives before the control ever drew must not raise.

    The painted-thumb geometry is recorded during drawing; reading it uninitialised
    crashed the application when a tab was clicked before its page was drawn.
    """

    def test_press_without_a_prior_draw_is_safe(self):
        page = _page()
        for control in (page.data_grid, page.list_view, page.tree):
            event = probe.event(EventType.MOUSE_BUTTON_DOWN, (control.rect.left + 4, control.rect.top + 4))
            handled = control.handle_event(event, probe.StubApp(), probe.theme())
            self.assertIsInstance(handled, bool, f"{control.control_id} raised on a first press")

    def test_shared_base_initialises_the_painted_state(self):
        from gui_do.controls.base._virtualized_scroll_list_base import _VirtualizedScrollListBase

        page = _page()
        for control in (page.data_grid, page.list_view, page.tree):
            self.assertIsInstance(control, _VirtualizedScrollListBase)
            self.assertIsNone(control._drawn_handle)
            self.assertEqual(1.0, control._drawn_zoom)


class TestDataInteractionsAtZoom(unittest.TestCase):
    def test_tab_strip_selects_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            tabs = page.tabs
            _draw_and_locate(window, tabs, theme)
            second = Rect(tabs._tab_rects[1])
            screen = (
                window.display_rect.left + second.centerx,
                window.display_rect.top + second.centery,
            )
            self.assertTrue(_press(window, tabs, screen, zoom, theme), f"zoom {zoom}")
            self.assertIn("tab details", page.status.text, f"zoom {zoom}")

    def test_data_grid_thumb_drags_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            grid = page.data_grid
            _draw_and_locate(window, grid, theme)
            thumb = grid._drawn_handle
            self.assertIsNotNone(thumb, f"the grid painted no thumb at zoom {zoom}")
            screen = (
                window.display_rect.left + thumb.centerx,
                window.display_rect.top + thumb.centery,
            )
            app = probe.StubApp()
            app.logical_pointer_pos = screen
            self.assertTrue(_press(window, grid, screen, zoom, theme, app=app), f"zoom {zoom}")
            before = grid._scroll_offset
            app.logical_pointer_pos = (screen[0], screen[1] + 40)
            grid.handle_event(
                probe.event(EventType.MOUSE_MOTION, (0, 0), view_zoom=zoom, view_origin=(window.rect.x, window.rect.y)),
                app,
                theme,
            )
            self.assertGreater(grid._scroll_offset, before, f"the grid did not scroll at zoom {zoom}")

    def test_list_thumb_drags_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            view = page.list_view
            _surface, _rect = _draw_and_locate(window, view, theme)
            thumb = view._drawn_handle
            self.assertIsNotNone(thumb, f"no painted thumb at zoom {zoom}")
            screen = (
                window.display_rect.left + thumb.centerx,
                window.display_rect.top + thumb.centery,
            )
            app = probe.StubApp()
            self.assertTrue(_press(window, view, screen, zoom, theme, app=app), f"zoom {zoom}")
            before = view.scroll_offset
            app.logical_pointer_pos = (screen[0], screen[1] + 30)
            view.handle_event(
                probe.event(EventType.MOUSE_MOTION, (0, 0), view_zoom=zoom, view_origin=(window.rect.x, window.rect.y)),
                app,
                theme,
            )
            self.assertGreater(view.scroll_offset, before, f"the list did not scroll at zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
