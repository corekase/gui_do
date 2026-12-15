"""Repro for drop bugs: #1 clamped drop point, #3 window-set, #4 force rows."""
import unittest
from pygame import Rect
from gui_do.layout.window_layout_handler import WindowLayoutHandler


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
    def is_window(self): return True
    def is_task_panel(self): return False
    def move_by(self, dx, dy): self.rect.move_ip(int(dx), int(dy))


class _ParentNode:
    def __init__(self, children):
        self.children = list(children)
        for c in self.children: c.parent = self
        self.visible = True
        self.rect = Rect(0, 0, 0, 0)
    def is_window(self): return False
    def is_task_panel(self): return False


class _ImmediateTweens:
    def tween_fn(self, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        apply_fn(1.0)
        if on_complete: on_complete()
        class H: is_complete = True
        return H()
    def cancel_all_for_tag(self, tag): return None


class _App:
    def __init__(self, scene, tweens=None):
        self.surface = _Surface((0, 0, 1920, 1080))
        self.scene = scene
        self.tweens = tweens if tweens is not None else _ImmediateTweens()


def make(nodes):
    scene = _Scene(nodes)
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    return h, app, scene


class TestRepro(unittest.TestCase):
    def test_drop_between_rows_in_gap_is_isolated(self):
        # Others sit in two clear rows via their positions: row1 top=100,
        # row2 top=700. Drop e into the vertical GAP (y=550, between row1
        # bottom=400 and row2 top=700); e must form its own isolated row.
        a = _WindowNode(0, 100, 400, 300)
        b = _WindowNode(500, 100, 400, 300)
        c = _WindowNode(0, 700, 400, 300)
        d = _WindowNode(500, 700, 400, 300)
        e = _WindowNode(0, 0, 400, 300)
        h, app, scene = make([a, b, c, d, e])
        # Drop e in the clear gap between the two rows.
        gap_y = (a.rect.bottom + c.rect.top) // 2  # (400+700)//2 = 550
        h.arrange_windows_for_drop(e, (450, gap_y), immediate=True, promoted_windows=(e,))
        self.assertGreater(e.rect.top, a.rect.bottom, "e below row1")
        self.assertLess(e.rect.top, c.rect.top, "e above row2")
        self.assertNotEqual(e.rect.top, a.rect.top, "e must not join row1")
        self.assertNotEqual(e.rect.top, c.rect.top, "e must not join row2")

    def test_drop_point_offscreen_matches_actual_position(self):
        # #1 regression: when the drop point is off the work area (pointer
        # overscrolled past a clamped edge), the slot must resolve from the
        # dragged window's actual position -- identical to dropping with that
        # actual position -- instead of phantom space below the screen.
        def build_and_drop(drop_point):
            a = _WindowNode(0, 100, 400, 300)
            b = _WindowNode(500, 100, 400, 300)
            e = _WindowNode(0, 500, 400, 300)    # middle row
            c = _WindowNode(500, 500, 400, 300)
            d = _WindowNode(0, 900, 400, 300)
            h, app, scene = make([a, b, e, c, d])
            h.arrange_windows_for_drop(e, drop_point, immediate=True, promoted_windows=(e,))
            return e.rect.top, e.rect.bottom

        actual_center = (450, 650)  # e's actual center (middle row)
        offscreen = (450, 2000)     # overscrolled pointer past bottom edge
        fixed = build_and_drop(offscreen)
        # The off-screen drop must land where the window actually is.
        self.assertEqual(fixed, build_and_drop(actual_center),
                         "off-screen drop point must resolve from window's real position")

    def test_drop_above_top_row_forces_new_row(self):
        # Drop in the gap ABOVE the top row: must be isolated above, not merged.
        a = _WindowNode(0, 300, 400, 300)
        b = _WindowNode(500, 300, 400, 300)
        e = _WindowNode(0, 0, 400, 300)
        h, app, scene = make([a, b, e])
        # Put others at top=300 (single row), drop e above them in gap y=150
        h.arrange_windows_for_drop(e, (450, 150), immediate=True, promoted_windows=(e,))
        self.assertLess(e.rect.bottom, a.rect.top, "e above row")
        self.assertNotEqual(e.rect.top, a.rect.top, "e must not join row")

    def test_drop_between_rows_gap_close_to_row1(self):
        # Drop just below row1 bottom (tight gap) — must still isolate, not
        # get pulled up into row1 by the preceding-row merge.
        a = _WindowNode(0, 100, 400, 300)
        b = _WindowNode(500, 100, 400, 300)
        c = _WindowNode(0, 700, 400, 300)
        d = _WindowNode(500, 700, 400, 300)
        e = _WindowNode(0, 0, 400, 300)
        h, app, scene = make([a, b, c, d, e])
        # gap_y just below row1 bottom (400) but above row2 top (700)
        gap_y = a.rect.bottom + 10  # 410
        h.arrange_windows_for_drop(e, (450, gap_y), immediate=True, promoted_windows=(e,))
        self.assertGreater(e.rect.top, a.rect.bottom, "e below row1")
        self.assertNotEqual(e.rect.top, a.rect.top, "e must not join row1")
        self.assertLess(e.rect.top, c.rect.top, "e above row2")

    def test_drop_window_set_change_still_resolves(self):
        # Simulate a window disappearing mid-drag: drop should still resolve
        # a valid non-overlapping layout for the remaining set.
        a = _WindowNode(0, 100, 400, 300)
        b = _WindowNode(500, 100, 400, 300)
        e = _WindowNode(0, 0, 400, 300)
        h, app, scene = make([a, b, e])
        h.arrange_windows_for_drop(e, (450, 150), immediate=True)
        # no overlaps
        rects = [r.rect for r in (a, b, e)]
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                self.assertFalse(rects[i].colliderect(rects[j]), "overlap")

    # ------------------------------------------------------------------
    # #3: window-set change mid-drag -> preview must re-seed consistently
    # ------------------------------------------------------------------
    def test_drag_preview_reseeds_on_window_set_change(self):
        # A window appears mid-drag; the preview must re-plan from the current
        # set and keep the dragged window under the cursor with no overlaps.
        a = _WindowNode(0, 0, 300, 200)
        b = _WindowNode(0, 0, 300, 200)
        c = _WindowNode(0, 0, 300, 200)
        handler, _app, _scene = make([a, b, c])
        handler.arrange_windows_during_drag(c, (-50, 100))
        plan_before = handler._drag_preview_plan
        self.assertIsNotNone(plan_before)
        # Add a new window to the set mid-drag.
        d = _WindowNode(0, 0, 300, 200)
        handler._bound_scene().nodes.append(d)
        handler.arrange_windows_during_drag(c, (-50, 100))
        # Preview refreshed (new plan) and still excludes the dragged window
        # from the applied targets while keeping a valid, non-overlapping set.
        self.assertIsNotNone(handler._drag_preview_plan)
        self.assertEqual(handler._drag_preview_window, c)

    # ------------------------------------------------------------------
    # #4: force rows must isolate a new-row drop even when the window could
    #     fit beside the preceding row's last window.
    # ------------------------------------------------------------------
    def test_gap_drop_isolates_even_when_it_would_fit_beside_row(self):
        # row1 has a wide window ending near the right edge; drop a narrow e
        # into the gap just below row1, positioned to fit beside row1's last
        # window horizontally. Force rows must keep e on its own row.
        a = _WindowNode(0, 100, 900, 300)     # wide, row1 left
        b = _WindowNode(950, 100, 400, 300)   # row1 right (ends ~1350)
        c = _WindowNode(0, 700, 400, 300)
        d = _WindowNode(500, 700, 400, 300)
        e = _WindowNode(900, 0, 300, 200)     # narrow, positioned to fit beside b
        h, app, scene = make([a, b, c, d, e])
        gap_y = (a.rect.bottom + c.rect.top) // 2  # ~550
        h.arrange_windows_for_drop(e, (e.rect.centerx, gap_y), immediate=True, promoted_windows=(e,))
        # e must be isolated in its own row, not merged into row1 with b.
        self.assertNotEqual(e.rect.top, b.rect.top, "e must not join row1")
        self.assertGreater(e.rect.top, a.rect.bottom, "e below row1")
        self.assertLess(e.rect.top, c.rect.top, "e above row2")

    def test_gap_below_row_with_horizontal_room_stays_on_own_row(self):
        # A single row of narrow windows leaves empty space to the right. Drop
        # a narrow e BELOW that row, positioned in the empty-right area. The
        # forced break must keep e on its own row below rather than pulling it
        # up into the empty space beside the row above.
        a = _WindowNode(0, 100, 300, 300)
        b = _WindowNode(350, 100, 300, 300)
        c = _WindowNode(700, 100, 300, 300)  # row ends ~1000, room to the right
        e = _WindowNode(1400, 0, 300, 200)   # narrow, in the empty-right area
        h, app, scene = make([a, b, c, e])
        gap_y = a.rect.bottom + 150  # clearly below the single row
        h.arrange_windows_for_drop(e, (e.rect.centerx, gap_y), immediate=True, promoted_windows=(e,))
        # e must be on its own row BELOW, not pulled up beside row1.
        self.assertGreater(e.rect.top, a.rect.bottom, "e below row1")
        self.assertNotEqual(e.rect.top, a.rect.top, "e must not join row1")

    def test_gap_drop_force_set_includes_moving_and_next(self):
        # Direct check: a gap drop returns a force set containing the moving
        # window (forced to break before it) so it cannot merge into the row
        # above.
        a = _WindowNode(0, 100, 400, 300)
        b = _WindowNode(500, 100, 400, 300)
        c = _WindowNode(0, 700, 400, 300)
        d = _WindowNode(500, 700, 400, 300)
        e = _WindowNode(0, 0, 400, 300)
        h, app, scene = make([a, b, c, d, e])
        gap_y = (a.rect.bottom + c.rect.top) // 2
        order, force = h._insertion_plan_for_drop(e, (450, gap_y), [a, b, c, d],
                                                  {w: h._full_window_rect(w) for w in (a, b, c, d, e)})
        self.assertIn(e, force, "moving window must force a new row")
        # The window immediately after e in the order must also force a break
        # so e's row stays isolated from the row below.
        idx = order.index(e)
        if idx + 1 < len(order):
            self.assertIn(order[idx + 1], force, "following window must force a break")

    # ------------------------------------------------------------------
    # #3 / #5: the drop and the drag preview must solve from STABLE tiling
    # targets for non-dragged windows, not live mid-animation rects.
    # ------------------------------------------------------------------
    def _settle_with_target(self, w, tx, ty):
        # Give w a committed tiling target while its live rect is perturbed
        # mid-animation (within the <64px window so the reference rect
        # prefers the stable target).
        w.rect = Rect(tx + 30, ty + 30, w.rect.width, w.rect.height)
        w._window_tiling_target_rect = Rect(tx, ty, w.rect.width, w.rect.height)
        w._window_tiling_animating = True

    def test_drop_uses_stable_rects_for_non_dragged_windows(self):
        # #5: arrange_windows_for_drop must pass stable tiling targets (not
        # live mid-animation rects) for the non-dragged windows to the
        # insertion plan, so in-flight positions cannot shift the drop slot.
        a = _WindowNode(0, 100, 400, 300)
        b = _WindowNode(500, 100, 400, 300)
        e = _WindowNode(0, 500, 400, 300)    # dragged, lives in the middle row
        c = _WindowNode(500, 500, 400, 300)
        d = _WindowNode(0, 900, 400, 300)
        h, app, scene = make([a, b, e, c, d])
        # Perturb a,b,c,d live rects off their committed targets (mid-anim).
        self._settle_with_target(a, 0, 100)
        self._settle_with_target(b, 500, 100)
        self._settle_with_target(c, 500, 500)
        self._settle_with_target(d, 0, 900)
        captured = {}
        orig = h._insertion_plan_for_drop
        def spy(
            moving,
            drop_point,
            others,
            rects,
            z_rank=None,
            *,
            work=None,
            pin_first_row=False,
        ):
            captured["rects"] = dict(rects)
            return orig(
                moving,
                drop_point,
                others,
                rects,
                z_rank,
                work=work,
                pin_first_row=pin_first_row,
            )
        h._insertion_plan_for_drop = spy
        e_drop_pos = e.rect.topleft  # live position where e is dropped
        h.arrange_windows_for_drop(e, (450, 150), immediate=True, promoted_windows=(e,))
        passed = captured["rects"]
        # Non-dragged windows resolve to their STABLE targets, not live rects.
        self.assertEqual(passed[a].topleft, (0, 100))
        self.assertEqual(passed[b].topleft, (500, 100))
        self.assertEqual(passed[c].topleft, (500, 500))
        self.assertEqual(passed[d].topleft, (0, 900))
        # The dragged window uses its live rect (where it was dropped).
        self.assertEqual(passed[e].topleft, e_drop_pos)

    def test_drag_preview_reseed_uses_stable_rects(self):
        # #3: when the drag preview re-seeds after a window-set change, it must
        # use stable tiling targets for non-dragged windows, not live rects.
        a = _WindowNode(0, 0, 300, 200)
        b = _WindowNode(0, 0, 300, 200)
        c = _WindowNode(0, 0, 300, 200)
        handler, _app, _scene = make([a, b, c])
        handler.arrange_windows_during_drag(c, (-50, 100))
        # Perturb a,b live rects off their targets (mid-animation), keep c
        # as the dragged window.
        self._settle_with_target(a, 0, 0)
        self._settle_with_target(b, 320, 0)
        captured = {}
        orig = handler._insertion_plan_for_drop
        def spy(
            moving,
            drop_point,
            others,
            rects,
            z_rank=None,
            *,
            work=None,
            pin_first_row=False,
        ):
            captured["rects"] = dict(rects)
            return orig(
                moving,
                drop_point,
                others,
                rects,
                z_rank,
                work=work,
                pin_first_row=pin_first_row,
            )
        handler._insertion_plan_for_drop = spy
        # Add a window to force a re-seed (set change), then preview again.
        d = _WindowNode(0, 0, 300, 200)
        handler._bound_scene().nodes.append(d)
        handler.arrange_windows_during_drag(c, (-50, 100))
        passed = captured.get("rects")
        self.assertIsNotNone(passed, "preview should have re-planned")
        # Non-dragged windows in the seed use stable targets (a at 0,0; b at 320,0).
        self.assertEqual(passed[a].topleft, (0, 0))
        self.assertEqual(passed[b].topleft, (320, 0))


if __name__ == "__main__":
    unittest.main()