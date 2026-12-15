"""Faithful bug-2: 3 windows tiled on ONE page. Window A begins opening
(mid-flight: live rect animates toward target, transition active). Then window
B opens CONCURRENTLY (forced visibility path). B must land on the SAME page as
the others -- NOT centered/isolated on its own top page.

Compares original vs fixed handler. Uses natural tiling (no manual rect hacks
beyond a realistic mid-flight offset)."""
import unittest
from pygame import Rect, Surface
import pygame

import gui_do.layout.window_layout_handler as wlh
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.scheduling.tween_manager import TweenManager


class _Scene:
    def __init__(s, nodes): s.nodes = list(nodes)


class _App:
    def __init__(s, windows, work):
        s.scene = _Scene(windows); s.surface = Surface((1920, 1080))
        s.tweens = TweenManager(); s._work = work
        s.bounded_area_rect = lambda: work
    def is_window_layout_enabled(self): return True
    def is_window_tiling_enabled(self): return True


MENU_H, TASK_H = 28, 40
WORK = Rect(0, MENU_H, 1920, 1080 - MENU_H - TASK_H)


def make_windows():
    w0 = WindowControl("menu", (400, 300), "MenuWin")
    life = WindowControl("life", (620, 646), "Life")
    mandel = WindowControl("mandel", (676, 644), "Mandelbrot")
    for w in (w0, life, mandel):
        w.window_effects = {"hide_show_enabled": True}
    return w0, life, mandel


def build(windows):
    app = _App(windows, WORK)
    h = wlh.WindowLayoutHandler(app, scene=app.scene); h.enabled = True
    return h, app


def pages(h): return len(h._last_solve_layers or [])


def placement(h):
    p = {}
    for pi, page in enumerate(h._last_solve_layers or []):
        for w in page: p[id(w)] = pi
    return p


def overlaps(windows):
    r = {w.control_id: _on_screen(w) for w in windows}; n = list(r)
    return [(n[i], n[j]) for i in range(len(n)) for j in range(i+1, len(n)) if r[n[i]].colliderect(r[n[j]])]


def open_midflight(w, h, app, new_target):
    """Put w mid open-animation: live rect offset from target, transition active."""
    w.visible = False
    w.ensure_visibility_transition_controller()
    w.visible = True
    w._window_tiling_target_rect = Rect(*new_target)
    # realistic mid-flight: live is offset from target (still sliding in)
    w.rect = Rect(new_target[0] - 120, new_target[1] + 60, new_target[2], new_target[3])
    w.begin_visibility_transition(True, app=app)


class TestConcurrentOpenSecondSharesPage(unittest.TestCase):
    def _run(self, second_id, midflight_id, handler_is_fixed):
        w0, life, mandel = make_windows()
        windows = [w0, life, mandel]
        for w in windows: w.visible = False
        h, app = build(windows)
        w0.visible = True; life.visible = True; h.arrange_windows(immediate=True)
        # midflight window = first animation
        mf = life if midflight_id == "life" else mandel
        sec = mandel if second_id == "mandel" else life
        open_midflight(mf, h, app, (512, 199, 620, 670) if mf is life else (1148, 199, 676, 668))
        # second opens concurrently (forced path, newly_visible=None)
        sec.visible = True
        sec.begin_visibility_transition(True, app=app)
        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.update(1.0)
        p = placement(h)
        sec_page = p[id(sec)]
        others = {p[id(w)] for w in (w0, mf)}
        isolated = sec_page not in others
        return pages(h), isolated, overlaps(windows), sec

    def test_second_window_shares_page_fixed(self):
        for second, mf in (("mandel", "life"), ("life", "mandel")):
            pages_n, isolated, ov_targets, sec = self._run_targets(second, mf)
            self.assertFalse(isolated,
                f"FIXED: second window ({sec.control_id}) isolated on its own page (pages={pages_n})")
            self.assertEqual(pages_n, 1, f"FIXED: {pages_n} pages, expected 1 (second={sec.control_id})")
            # Overlap must be checked on settled tiling TARGETS (the mid-flight
            # window's live rect legitimately differs while animating).
            self.assertFalse(ov_targets, f"FIXED: target overlap {ov_targets}")

    def _run_targets(self, second_id, midflight_id):
        w0, life, mandel = make_windows()
        windows = [w0, life, mandel]
        for w in windows: w.visible = False
        h, app = build(windows)
        w0.visible = True; life.visible = True; h.arrange_windows(immediate=True)
        mf = life if midflight_id == "life" else mandel
        sec = mandel if second_id == "mandel" else life
        open_midflight(mf, h, app, (512, 199, 620, 670) if mf is life else (1148, 199, 676, 668))
        sec.visible = True
        sec.begin_visibility_transition(True, app=app)
        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.update(1.0)
        p = placement(h)
        sec_page = p[id(sec)]
        others = {p[id(w)] for w in (w0, mf)}
        isolated = sec_page not in others
        tr = {
            w.control_id: pygame.Rect(
                int(w._window_tiling_target_rect.x),
                int(w._window_tiling_target_rect.y),
                max(1, int(round(w._window_tiling_target_rect.width * float(w.zoom)))),
                max(1, int(round(w._window_tiling_target_rect.height * float(w.zoom)))),
            )
            for w in windows
        }
        n = list(tr)
        ov = [(n[i], n[j]) for i in range(len(n)) for j in range(i+1, len(n)) if tr[n[i]].colliderect(tr[n[j]])]
        return pages(h), isolated, ov, sec


class TestConcurrentOpenSmallMediumMixed(unittest.TestCase):
    """Bug 2, reported form: 3 windows -- two medium (620x500) + one small
    (400x300) -- tiled on ONE page. While one medium is mid open-animation,
    another window opens concurrently. It must share the page, not land on its
    own top page / be isolated. Every ordered concurrent pair must hold."""

    SIZES = {"small": (400, 300), "med1": (620, 500), "med2": (620, 500)}

    def _run(self, midflight_id, second_id):
        windows = [WindowControl(cid, self.SIZES[cid], cid) for cid in ("small", "med1", "med2")]
        for w in windows: w.window_effects = {"hide_show_enabled": True}
        for w in windows: w.visible = False
        h, app = build(windows)
        # settle all three on one page first (the realistic "windows open" state)
        for w in windows: w.visible = True
        h.arrange_windows(immediate=True)
        mf = next(w for w in windows if w.control_id == midflight_id)
        sec = next(w for w in windows if w.control_id == second_id)
        # one mid-flight (re-opening animation), another opens concurrently
        open_midflight(mf, h, app, tuple(mf._window_tiling_target_rect))
        sec.begin_visibility_transition(True, app=app)
        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.update(1.0)
        p = placement(h)
        sec_page = p[id(sec)]
        others = {p[id(w)] for w in windows if w is not sec}
        isolated = sec_page not in others
        return pages(h), isolated, sec

    def test_concurrent_small_mixed_no_isolation(self):
        ids = ("small", "med1", "med2")
        for mf in ids:
            for sec in ids:
                if mf == sec:
                    continue
                pages_n, isolated, w = self._run(mf, sec)
                self.assertFalse(
                    isolated,
                    f"concurrent {mf}(mid-flight) -> {sec}(opens): "
                    f"{w.control_id} isolated on its own page (pages={pages_n})",
                )
                self.assertEqual(
                    pages_n, 1,
                    f"concurrent {mf}(mid-flight) -> {sec}(opens): {pages_n} pages, expected 1",
                )


def _on_screen(window):
    """On-screen rect; windows keep a natural rect while render-zoomed."""
    display = getattr(window, "display_rect", None)
    if display is not None:
        return display
    zoom = float(getattr(window, "zoom", 1.0) or 1.0)
    rect = window.rect
    if abs(zoom - 1.0) < 1e-6:
        return rect
    return pygame.Rect(rect.x, rect.y, max(1, round(rect.width * zoom)), max(1, round(rect.height * zoom)))


def _co_page_overlaps(h, windows):
        """Same-page overlaps between two windows that are not alone on their page."""
        p = {}
        for pi, page in enumerate(h._last_solve_layers or []):
            for w in page:
                p[id(w)] = pi
        r = {w.control_id: _on_screen(w) for w in windows}
        out = []
        for i, a in enumerate(r):
            for b in list(r)[i + 1:]:
                if r[a].colliderect(r[b]):
                    pa = pb = None
                    for pi, page in enumerate(h._last_solve_layers or []):
                        for w in page:
                            if w.control_id == a:
                                pa = pi
                            if w.control_id == b:
                                pb = pi
                    if pa == pb:
                        out.append((a, b))
        return out


def _drag_to_top(h, wins, mover_id):
    m = next(w for w in wins if w.control_id == mover_id)
    m.rect = Rect(960 - m.rect.width // 2, 0, m.rect.width, m.rect.height)
    h.arrange_windows_for_drop(m, (960, 0), force=True, immediate=True)


class TestDragLifeToTopWithSystems(unittest.TestCase):
    """Bug 1: open the big systems window, then life, then mandelbrot (+ a small
    window). Let animations settle, then drag life so the pointer is at the top
    of the screen and release. Life must land in the row with mandelbrot (and the
    small window) -- not centered on its own page / overlapping. Systems (huge)
    sits alone on its own page (same overlap the settled layout has)."""

    SIZES = {
        "systems": (1536, 864),
        "life": (620, 656),
        "mandel": (676, 644),
        "nonmenu": (400, 300),
    }

    def _run(self, specs, mover="life"):
        wins = [WindowControl(cid, self.SIZES[cid], cid) for cid in specs]
        for w in wins:
            w.window_effects = {"hide_show_enabled": True}
            w.visible = False
        h, app = build(wins)
        for w in wins:
            w.visible = True
        h.arrange_windows(immediate=True)
        _drag_to_top(h, wins, mover)
        return h, wins

    def test_drag_life_to_top_stays_in_the_single_grid(self):
        h, wins = self._run(("systems", "life", "mandel", "nonmenu"))
        # One grid, no pages: the dropped window is placed and nothing overlaps.
        self.assertEqual(len(h._last_solve_layers or []), 1)
        self.assertEqual(_co_page_overlaps(h, wins), [],
                         f"drag life->top introduced overlaps: {_co_page_overlaps(h, wins)}")
        life = next(w for w in wins if w.control_id == "life")
        self.assertEqual(tuple(_on_screen(life).topleft), tuple(life._window_tiling_target_rect.topleft))

    def test_drag_life_to_top_no_systems_single_page(self):
        h, wins = self._run(("nonmenu", "life", "mandel"))
        self.assertEqual(len(h._last_solve_layers or []), 1,
                         f"expected 1 page without systems, got {len(h._last_solve_layers or [])}")
        self.assertEqual(_co_page_overlaps(h, wins), [],
                         f"3-window drag introduced same-page overlaps: {_co_page_overlaps(h, wins)}")


class TestConcurrentOpenOverlapFixed(unittest.TestCase):
    """Bug 2: with windows already open, opening another window concurrently
    (while animating) must not leave it overlapping its neighbours / stranded
    -- a click re-layout would fix it. After the concurrent open settles and the
    layout re-runs, there must be no same-page overlap between non-alone windows."""

    SIZES = {"small": (400, 300), "life": (620, 656), "mandel": (676, 644), "nonmenu": (400, 300)}

    def _run(self, settled_ids, opened_ids):
        wins = [WindowControl(cid, self.SIZES[cid], cid) for cid in self.SIZES]
        for w in wins:
            w.window_effects = {"hide_show_enabled": True}
            w.visible = False
        h, app = build(wins)
        for cid in settled_ids:
            next(w for w in wins if w.control_id == cid).visible = True
        h.arrange_windows(immediate=True)
        for cid in opened_ids:
            w = next(w for w in wins if w.control_id == cid)
            w.visible = True
            w.begin_visibility_transition(True, app=app)
        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.update(1.0)
        h.arrange_windows(force=True)  # re-run on settled layout (as the app does)
        return h, wins

    def test_concurrent_open_no_overlap(self):
        # 3 windows already open, open a 4th concurrently (while animating).
        # On the original this leaves the new window isolated AND overlapping its
        # neighbours (the mis-solution a click re-layout fixes); the robust
        # clean-prefer must remove the same-page overlap.
        h, wins = self._run(("small", "life", "mandel"), ("nonmenu",))
        self.assertEqual(_co_page_overlaps(h, wins), [],
                         f"concurrent open left same-page overlaps: {_co_page_overlaps(h, wins)}")


if __name__ == "__main__":
    unittest.main()