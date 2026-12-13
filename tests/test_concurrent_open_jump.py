"""Repro: window A animating open, then window B opens -> layout jumps."""
import unittest
from pygame import Rect
import gui_do.layout.window_layout_handler as wlh


class _S:
    def __init__(s, r): s._rect = Rect(r)
    def get_rect(s): return Rect(s._rect)


class _Sc:
    def __init__(s, n): s.nodes = list(n)


class _W:
    def __init__(s, x, y, w, h):
        s.rect = Rect(x, y, w, h); s.visible = True; s.children = []; s.parent = None
    def is_window(s): return True
    def is_task_panel(s): return False
    def move_by(s, dx, dy): s.rect.move_ip(int(dx), int(dy))


class _P:
    def __init__(s, c):
        s.children = list(c)
        for x in c: x.parent = s
        s.visible = True; s.rect = Rect(0, 0, 0, 0)
    def is_window(s): return False
    def is_task_panel(s): return False


class _Tween:
    def __init__(s, apply, on_complete):
        s._apply = apply; s._on = on_complete; s.done = False
    def finish(s):
        s._apply(1.0); s.done = True
        if s._on: s._on()


class _Tweens:
    def __init__(s): s.scheduled = []; s.cancelled = []
    def tween_fn(s, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        t = _Tween(apply_fn, on_complete); s.scheduled.append((tag, t)); return t
    def cancel_all_for_tag(s, tag):
        s.cancelled.append(tag); s.scheduled = [(t, tw) for (t, tw) in s.scheduled if t != tag]


class _App:
    def __init__(s, sc):
        s.surface = _S((0, 0, 1920, 1080)); s.scene = sc; s.tweens = _Tweens()
        s.bounded_area_rect = lambda: Rect(0, 0, 1920, 1080)


class TestConcurrentOpenJump(unittest.TestCase):
    def test_second_open_does_not_interrupt_or_jump_mid_animating_window(self):
        a = _W(0, 100, 400, 300)
        b = _W(500, 100, 400, 300)
        c = _W(0, 700, 400, 300)
        sc = _Sc([a, b, c])
        app = _App(sc)
        h = wlh.WindowLayoutHandler(app, scene=sc)
        h.enabled = True
        h.arrange_windows(immediate=True)

        # Window `a` is mid open-animation: live rect != target, animating,
        # with an active tween scheduled toward its current target.
        a._window_tiling_target_rect = Rect(60, 100, 400, 300)
        a.rect = Rect(200, 300, 400, 300)  # live mid-open position
        a._window_tiling_animating = True
        # An active tween for `a` toward its target (simulating the animation).
        app.tweens.tween_fn(0.5, lambda p: None, tag="window_tiling:%d" % id(a))

        # Window `b` is initiated to open -> visibility-triggered relayout.
        app.tweens.scheduled.clear(); app.tweens.cancelled.clear()
        h.arrange_windows(newly_visible=(b,), preserve_existing_rows=True, immediate=False)

        # The relayout must not cancel/restart `a`'s animation or snap it.
        # A jump = `a`'s animation was cancelled/restarted, OR `a` was snapped
        # (immediate) to a new position, OR the relayout repositioned `a` to a
        # different target mid-flight causing a visible jump.
        a_cancelled = any(f"window_tiling:{id(a)}" == t for t in app.tweens.cancelled)
        # After the relayout, `a` should still be animating toward the SAME
        # stable target (not re-targeted to a new spot mid-flight = jump).
        a_target = a._window_tiling_target_rect
        # If a was re-targeted to a new position (different from its stable
        # target) while animating, that's a jump/reposition.
        self.assertFalse(
            a_cancelled,
            "relayout cancelled the mid-animating window's animation (jump)",
        )
        # The stable target should not have been changed to an abrupt new spot
        # while `a` was animating open (that would reposition/jump it).
        # The stable target is where `a` belongs; a re-target here would be a jump.
        self.assertEqual(
            tuple(a_target.topleft), (60, 100),
            f"window a was re-targeted mid-open-animation to {a_target.topleft} "
            f"(jump); its stable target should be preserved",
        )


if __name__ == "__main__":
    unittest.main()