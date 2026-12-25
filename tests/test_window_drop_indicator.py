"""Drop indicator: the visual hint for where a drag would land.

The tiler latches a ``DropIndicator`` during the drag preview, derived from
the same plan the drop commits, so the hint can never disagree with the
landing. ``kind`` is ``"slot"`` (a join/reorder inside an existing row: the
window's own landing box, natural size scaled by the plan zoom) or ``"row"`` (a
row the gesture opens between rows: a thin work-area-width strip centred on the
new row's band -- ``row_drop_indicator_height`` thick, not the full band).
Both kinds share one look: a solid ``theme.highlight`` outline around a
translucent highlight fill.
The hint is display state for the live gesture and dies with it:
``reset_drag_preview`` clears it, and every preview tick recomputes it from the
current input.

The harness mirrors tests/test_window_border_edge_rules.py: a padded work area,
two clear peers forming a band, and the dragged window ``e``.
"""
import unittest

import pygame
from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

SCREEN = (0, 0, 1920, 1080)
PADDING = 16
WORK = Rect(PADDING, PADDING, SCREEN[2] - 2 * PADDING, SCREEN[3] - 2 * PADDING)


class _Surface:
    def __init__(self, rect): self._rect = Rect(rect)
    def get_rect(self): return Rect(self._rect)


class _Scene:
    def __init__(self, nodes): self.nodes = list(nodes)


class _WindowNode:
    def __init__(self, x, y, w, h, *, visible=True):
        self.rect = Rect(int(x), int(y), int(w), int(h))
        self.visible = bool(visible)
        self.children = []
        self.parent = None
        self.zoom = 1.0
        self._drag_blocked_edges = set()
    def is_window(self): return True
    def is_task_panel(self): return False
    def move_by(self, dx, dy): self.rect.move_ip(int(dx), int(dy))
    @property
    def display_rect(self):
        if abs(self.zoom - 1.0) < 1e-6:
            return Rect(self.rect)
        return Rect(
            int(self.rect.x), int(self.rect.y),
            max(1, round(self.rect.width * self.zoom)),
            max(1, round(self.rect.height * self.zoom)),
        )


class _ImmediateTweens:
    def tween_fn(self, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        apply_fn(1.0)
        if on_complete:
            on_complete()

        class H:
            is_complete = True
        return H()
    def cancel_all_for_tag(self, tag): return None


class _App:
    def __init__(self, scene, bounded=None):
        self.surface = _Surface(SCREEN)
        self.scene = scene
        self.tweens = _ImmediateTweens()
        self._bounded = bounded if bounded is not None else SCREEN
    def bounded_area_rect(self): return Rect(self._bounded)


def make(e_rect=(700, 400, 400, 300)):
    """Two clear peers (a, b) forming a band, plus the dragged window e at e_rect."""
    a = _WindowNode(0, 100, 400, 300)
    b = _WindowNode(500, 100, 400, 300)
    e = _WindowNode(*e_rect)
    scene = _Scene([a, b, e])
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, a, b, e


class TestDropIndicator(unittest.TestCase):
    def test_no_indicator_before_a_preview(self):
        h, _a, _b, _e = make()
        self.assertIsNone(h.drag_drop_indicator(), "no hint before any preview tick")

    def test_slot_join_lands_the_window_own_box(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))  # session + initial layout
        e.rect.topleft = (700, 400)  # interior body, aimed over the band: a join
        h.arrange_windows_during_drag(e, (900, 550))
        indicator = h.drag_drop_indicator()
        self.assertIsNotNone(indicator, "a live preview must carry a hint")
        self.assertEqual("slot", indicator.kind, "a join hints the window's own landing box")
        # Parity: the hint is exactly where the drop settles the window.
        h.arrange_windows_for_drop(e, (900, 550), immediate=True, promoted_windows=(e,))
        self.assertEqual(indicator.rect, e.display_rect, "the hint matches the landing")

    def test_top_arrival_hints_a_full_width_row_strip(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))  # session captures the interior body
        e.rect.topleft = (700, WORK.top - 9)  # arrive at the top
        h.arrange_windows_during_drag(e, (900, 50))
        indicator = h.drag_drop_indicator()
        self.assertIsNotNone(indicator, "a live preview must carry a hint")
        self.assertEqual("row", indicator.kind, "a top arrival opens a row")
        self.assertEqual(WORK.left, indicator.rect.x, "the strip spans the work area")
        self.assertEqual(WORK.width, indicator.rect.width, "the strip spans the work area")
        # Parity: the row pad is a thin strip centred on the band the window
        # settles into -- thinner than the band, not the band's full height.
        h.arrange_windows_for_drop(e, (900, 50), immediate=True, promoted_windows=(e,))
        band_top = e.rect.y
        band_height = e.display_rect.height
        thin = min(band_height, h.row_drop_indicator_height)
        self.assertEqual(thin, indicator.rect.height, "the row pad is a thin strip, not the full band")
        self.assertEqual(
            band_top + (band_height - thin) // 2,
            indicator.rect.y,
            "the thin strip is centred on the landing band",
        )

    def test_bottom_arrival_hints_a_full_width_row_strip(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))
        e.rect.topleft = (700, WORK.bottom - 299)  # arrive at the bottom
        h.arrange_windows_during_drag(e, (900, 1000))
        indicator = h.drag_drop_indicator()
        self.assertIsNotNone(indicator, "a live preview must carry a hint")
        self.assertEqual("row", indicator.kind, "a bottom arrival opens a row")
        self.assertEqual(WORK.left, indicator.rect.x, "the strip spans the work area")
        self.assertEqual(WORK.width, indicator.rect.width, "the strip spans the work area")

    def test_reset_clears_the_hint(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))
        self.assertIsNotNone(h.drag_drop_indicator(), "a live preview carries a hint")
        h.reset_drag_preview()
        self.assertIsNone(h.drag_drop_indicator(), "the hint dies with the gesture")

    def test_every_preview_tick_recomputes_the_hint(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))
        e.rect.topleft = (700, 400)
        h.arrange_windows_during_drag(e, (900, 550))  # slot join
        self.assertEqual("slot", h.drag_drop_indicator().kind)
        # Move to a top arrival: the hint must flip to a row, not stay a stale slot.
        e.rect.topleft = (700, WORK.top - 9)
        h.arrange_windows_during_drag(e, (900, 50))
        self.assertEqual("row", h.drag_drop_indicator().kind, "the hint follows the current gesture")

    def test_edge_intent_latches_against_small_oscillation(self):
        # LAY-063: the vertical edge row-opening intent is latched for the gesture, so a
        # border oscillating across the activation pad does not flip the hint on every
        # tick. The default release margin (48 px) puts the hold zone at work.top +
        # pad(28) + 48 = 92. LAY-033 amends the latch: the pointer owns the aim, so the
        # vertical edge intent yields whenever the aim's coordinate is inside a row band
        # or a gap seam hit zone -- the join/insert target the user points at wins. The
        # latch still holds the edge intent while the aim names no band or seam.
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 250))  # session captures the interior body
        # Arrive at the top edge with the aim above the band (no band, no seam): the edge
        # intent latches and opens a row.
        e.rect.topleft = (700, WORK.top - 9)  # drawn.top=7 <= work.top+pad (44): contact
        h.arrange_windows_during_drag(e, (900, 50))
        self.assertEqual("row", h.drag_drop_indicator().kind, "a top arrival opens a row")
        # Oscillate just outside the activation pad but inside the release margin, aiming
        # back over the peers' band. The aim owns the target: the join hint wins (LAY-033).
        e.rect.topleft = (700, WORK.top + 40)  # drawn.top=56: outside pad, within margin
        h.arrange_windows_during_drag(e, (900, 250))
        self.assertEqual(
            "slot",
            h.drag_drop_indicator().kind,
            "a band aim yields the latched edge intent (LAY-033)",
        )
        # Oscillate again inside the hold zone, but with the aim back above the band (no
        # band, no seam): the latched edge intent still holds -- anti-flicker intact.
        h.arrange_windows_during_drag(e, (900, 50))
        self.assertEqual(
            "row",
            h.drag_drop_indicator().kind,
            "the latched edge intent persists while the aim names no target",
        )
        # A decisive move past the release margin releases the latch: the band aim wins.
        e.rect.topleft = (700, WORK.top + 120)  # drawn.top=136: beyond the hold zone
        h.arrange_windows_during_drag(e, (900, 250))
        self.assertEqual(
            "slot",
            h.drag_drop_indicator().kind,
            "past the release margin the latch releases and the band aim wins",
        )

    def test_disabled_tiling_shows_no_hint(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))
        h.enabled = False
        h.arrange_windows_during_drag(e, (900, 550))  # early-out tick
        self.assertIsNone(h.drag_drop_indicator(), "a disabled tiler shows no hint")

    def test_right_splice_inset_landing_reports_the_gap(self):
        # Option C cue: the right intent fires but the aimed row's centred strip
        # leaves the landing box short of the work area's right edge. The hint must
        # report the inset so the panel can paint a connector across the gap -- the
        # shortfall reads as the intended landing, not a missed target. The layout is
        # unchanged; only the cue sharpens.
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 250))  # session captures the interior body
        e.rect.topleft = (WORK.right - 400 + 8, 100)  # right border >= work.right - pad
        h.arrange_windows_during_drag(e, (1800, 250))  # preview at the right edge
        indicator = h.drag_drop_indicator()
        self.assertIsNotNone(indicator, "a live preview must carry a hint")
        self.assertEqual("slot", indicator.kind, "the right splice lands inside the aimed row")
        self.assertEqual("right", indicator.inset_edge, "the landing is inset from the pushed side")
        self.assertGreater(indicator.inset_px, 0, "the landing falls short of the work area's right edge")
        # Parity: the reported inset is exactly the gap between the landing box and the edge.
        self.assertEqual(WORK.right - indicator.rect.right, indicator.inset_px)

    def test_no_lateral_intent_leaves_the_landing_cue_unset(self):
        # A plain band join (no lateral push) must not paint the inset cue: the
        # landing is not short of a pushed side, so there is nothing to connect.
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))
        e.rect.topleft = (700, 400)  # interior body, aimed over the band: a join
        h.arrange_windows_during_drag(e, (900, 550))
        indicator = h.drag_drop_indicator()
        self.assertEqual("slot", indicator.kind)
        self.assertIsNone(indicator.inset_edge, "a band join is not a lateral splice")
        self.assertEqual(0, indicator.inset_px)


class _FocusVisualizerStub:
    def focused_hint_window(self):
        return None
    def draw_hint_for_window(self, surface, theme, window):
        pass


class _IndicatorTiling:
    def __init__(self, indicator):
        self._indicator = indicator
    def drag_drop_indicator(self):
        return self._indicator


class _DrawApp:
    def __init__(self, tiling):
        self.window_tiling = tiling
        self.focus_visualizer = _FocusVisualizerStub()
        self.logical_pointer_pos = None


class _DrawWindow:
    def __init__(self, rect):
        self.rect = rect
        self.visible = True
        self.children = []
        self.parent = None
    def is_window(self):
        return True
    def is_task_panel(self):
        return False
    def draw(self, surface, theme):
        pass  # no-op: the indicator is the thing under test


class TestPanelDropIndicatorDraw(unittest.TestCase):
    """The panel paints the tiler's hint during a live drag."""

    def _panel_and_app(self, indicator):
        from gui_do.controls.composite.panel_control import PanelControl
        from gui_do.theme.color_theme import ColorTheme

        surface = pygame.Surface((400, 300))
        theme = ColorTheme()
        app = _DrawApp(_IndicatorTiling(indicator))
        panel = PanelControl("panel", Rect(0, 0, 400, 300))
        win = _DrawWindow(Rect(320, 220, 40, 40))  # away from the indicator rect
        panel.children.append(win)
        win.parent = panel
        panel._drag_window = win
        return panel, surface, theme, app

    def test_draw_window_phase_blits_the_indicator(self):
        from gui_do.layout.window_layout_handler import DropIndicator

        indicator = DropIndicator(Rect(50, 50, 200, 100), "slot")
        panel, surface, theme, app = self._panel_and_app(indicator)
        before = surface.get_at((100, 80))  # a pixel inside the target rect
        panel.draw_window_phase(surface, theme, app)  # must not raise
        after = surface.get_at((100, 80))
        self.assertNotEqual(before, after, "the indicator fill must paint the target area")
        # The solid outline paints the highlight colour on the border.
        self.assertEqual(
            tuple(theme.highlight[:3]),
            tuple(surface.get_at((50, 50))[:3]),
            "the solid outline carries the highlight colour",
        )

    def test_row_and_slot_indicators_share_one_look(self):
        from gui_do.layout.window_layout_handler import DropIndicator

        def render(kind: str):
            indicator = DropIndicator(Rect(50, 50, 200, 100), kind)
            panel, surface, theme, app = self._panel_and_app(indicator)
            panel.draw_window_phase(surface, theme, app)  # must not raise
            return surface, theme

        slot_surface, theme = render("slot")
        row_surface, _ = render("row")
        # Identical pixels on the outline corners and the translucent interior:
        # the between-rows row pad and the inside-row landing box look the same.
        for point in ((50, 50), (249, 50), (50, 149), (249, 149), (150, 100)):
            self.assertEqual(
                slot_surface.get_at(point),
                row_surface.get_at(point),
                f"the slot and row hints must look identical at {point}",
            )
        # The outline carries the highlight colour (no longer a distinct light).
        self.assertEqual(
            tuple(theme.highlight[:3]),
            tuple(row_surface.get_at((50, 50))[:3]),
            "both hints paint a solid highlight outline",
        )

    def test_no_indicator_leaves_the_target_untouched(self):
        panel, surface, theme, app = self._panel_and_app(None)
        before = surface.get_at((100, 80))
        panel.draw_window_phase(surface, theme, app)
        self.assertEqual(before, surface.get_at((100, 80)), "no hint -> no paint")

    def test_missing_theme_is_tolerated(self):
        from gui_do.layout.window_layout_handler import DropIndicator

        indicator = DropIndicator(Rect(50, 50, 200, 100), "slot")
        panel, surface, _theme, app = self._panel_and_app(indicator)
        panel.draw_window_phase(surface, None, app)  # must not raise

    def test_inset_landing_paints_a_gap_connector(self):
        # Option C cue: an inset lateral-splice landing paints a connector across
        # the gap to the pushed work-area side, so the shortfall reads as the
        # intended landing instead of a missed target.
        from gui_do.layout.window_layout_handler import DropIndicator

        indicator = DropIndicator(Rect(50, 50, 200, 100), "slot", "right", 100)
        panel, surface, theme, app = self._panel_and_app(indicator)
        before = surface.get_at((300, 100))  # mid-connector, between landing and edge
        panel.draw_window_phase(surface, theme, app)  # must not raise
        after = surface.get_at((300, 100))
        self.assertNotEqual(before, after, "the gap connector must paint across the inset")
        # The connector carries the highlight colour.
        self.assertEqual(
            tuple(theme.highlight[:3]),
            tuple(after[:3]),
            "the gap connector carries the highlight colour",
        )

    def test_flush_landing_paints_no_connector(self):
        # A landing with no inset (inset_edge None) paints the base cue only -- no
        # connector beyond the landing box.
        from gui_do.layout.window_layout_handler import DropIndicator

        indicator = DropIndicator(Rect(50, 50, 200, 100), "slot")
        panel, surface, theme, app = self._panel_and_app(indicator)
        before = surface.get_at((300, 100))  # beyond the landing box: no connector here
        panel.draw_window_phase(surface, theme, app)
        self.assertEqual(before, surface.get_at((300, 100)), "no inset -> no connector paint")


class _ThemeScaled:
    display_scale = 2.0


class _ScaledApp(_App):
    def __init__(self, scene):
        super().__init__(scene)
        self.theme = _ThemeScaled()


def make_scaled():
    """Same fixture, with an app theme carrying display scale 2 (4K session)."""
    a = _WindowNode(0, 100, 400, 300)
    b = _WindowNode(500, 100, 400, 300)
    e = _WindowNode(700, 400, 400, 300)
    scene = _Scene([a, b, e])
    app = _ScaledApp(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, e


class TestDropIndicatorAtDisplayScale(unittest.TestCase):
    """Tiler chrome metrics are design pixels; they resolve with the session's
    display scale.

    Regression (4K report): dragging a window to the top painted the insert-row
    strip at the raw 24px over a band that is twice as tall on a 4K session, so
    the hint looked half the size it did at 1080p, and the raw work-area padding
    and activation pad shifted where the strip settled and when the gesture fired.
    """

    def test_row_strip_thickness_resolves_with_display_scale(self):
        h, e = make_scaled()
        h.arrange_windows_during_drag(e, (900, 550))
        e.rect.topleft = (700, WORK.top - 9)  # arrive at the top
        h.arrange_windows_during_drag(e, (900, 50))
        indicator = h.drag_drop_indicator()
        self.assertIsNotNone(indicator)
        self.assertEqual("row", indicator.kind)
        band_height = e.display_rect.height
        thin = min(band_height, round(h.row_drop_indicator_height * 2.0))
        self.assertEqual(thin, indicator.rect.height, "the strip resolves its design thickness")


if __name__ == "__main__":
    unittest.main()
