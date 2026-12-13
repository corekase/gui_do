"""Regression: dropping with the pointer in the screen border padding.

The work area is the screen shrunk by `padding` (16px) on each side. A window
can be dragged into that padding (drag limits use the un-padded bounded area),
so on drag end the pointer can land in the padding -- inside the screen but
outside the padded work area.

The drop slot must be resolved from the pointer clamped into the work area (so
an edge drop snaps to that edge slot). The old code fell back to the dragged
window's CENTER whenever the pointer was outside the work area; for a wide or
tall window that center is still inside the work area, so the slot resolved
from the middle of a row instead of the edge. Genuinely off-screen pointers
(beyond the bounded area) are different: the window can't be there, so the
slot resolves from the window's position clamped into the work area.
"""
import unittest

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
    def __init__(self, scene, bounded=None):
        self.surface = _Surface(SCREEN)
        self.scene = scene
        self.tweens = _ImmediateTweens()
        self._bounded = bounded if bounded is not None else SCREEN
    def bounded_area_rect(self): return Rect(self._bounded)


def build(e_rect):
    """Fresh layout: two clear rows plus the dragged window e at e_rect."""
    a = _WindowNode(0, 100, 400, 300)
    b = _WindowNode(500, 100, 400, 300)
    c = _WindowNode(0, 700, 400, 300)
    d = _WindowNode(500, 700, 400, 300)
    e = _WindowNode(*e_rect)
    scene = _Scene([a, b, c, d, e])
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, e


def drop_slot(e_rect, pointer):
    """Drop e and return its resulting rect (top, left, right, bottom)."""
    h, e = build(e_rect)
    h.arrange_windows_for_drop(e, pointer, immediate=True, promoted_windows=(e,))
    r = e.rect
    return (r.top, r.left, r.right, r.bottom)


def clamp_to_work(point):
    return (min(max(int(point[0]), WORK.left), WORK.right),
            min(max(int(point[1]), WORK.top), WORK.bottom))


class TestBorderPaddingDrop(unittest.TestCase):
    # (window placed with that edge in the padding, pointer in the padding)
    CASES = [
        ("left",   (8, 100, 800, 400), (8, 200)),       # wide, left edge in padding
        ("right",  (1119, 100, 800, 400), (1915, 200)),  # wide, right edge in padding
        ("top",    (400, 8, 400, 600), (960, 8)),       # tall, top edge in padding
        ("bottom", (400, 472, 400, 600), (960, 1072)),  # tall, bottom edge in padding
        ("corner", (8, 8, 400, 300), (8, 8)),            # top-left corner padding
    ]

    def test_padding_drop_equals_clamped_pointer(self):
        for name, e_rect, pointer in self.CASES:
            with self.subTest(padding=name):
                clamped = clamp_to_work(pointer)
                # Sanity: pointer is genuinely outside the padded work area but
                # inside the screen (real border padding, not off-screen).
                self.assertFalse(WORK.collidepoint(pointer), f"{name}: pointer not in padding")
                self.assertTrue(Rect(SCREEN).collidepoint(pointer), f"{name}: pointer off-screen")
                padding_result = drop_slot(e_rect, pointer)
                clamped_result = drop_slot(e_rect, clamped)
                self.assertEqual(
                    padding_result, clamped_result,
                    f"{name} padding drop must resolve to the same slot as the "
                    f"pointer clamped into the work area {clamped}; "
                    f"got {padding_result} vs {clamped_result}",
                )

    def test_padding_drop_is_not_window_center(self):
        # A left-padding drop of the wide window must NOT resolve from the
        # window center (mid-row); it lands at the left edge like the clamped
        # pointer. Guards against reintroducing a window-center fallback.
        _, e_rect, pointer = self.CASES[0]
        clamped = clamp_to_work(pointer)
        self.assertNotEqual((e_rect[0] + e_rect[2] // 2, e_rect[1] + e_rect[3] // 2), clamped,
                            "test setup: window center should differ from clamped pointer")
        self.assertEqual(drop_slot(e_rect, pointer), drop_slot(e_rect, clamped))

    def test_genuinely_off_screen_uses_window_position_clamped(self):
        # Pointer far beyond the screen (not padding, not a real drop point):
        # resolve from the window's position clamped into the work area, and
        # it must stay on screen and not be treated as a padding clamp.
        _, e_rect, _ = self.CASES[0]
        h, e = build(e_rect)
        h.arrange_windows_for_drop(e, (960, 5000), immediate=True, promoted_windows=(e,))
        self.assertLessEqual(e.rect.bottom, SCREEN[3], "off-screen drop must keep window on screen")
        self.assertGreaterEqual(e.rect.top, 0)
        # Equivalent to dropping at the window position clamped into the work area.
        win_center = (e_rect[0] + e_rect[2] // 2, e_rect[1] + e_rect[3] // 2)
        expected = drop_slot(e_rect, clamp_to_work(win_center))
        self.assertEqual((e.rect.top, e.rect.left, e.rect.right, e.rect.bottom), expected)


if __name__ == "__main__":
    unittest.main()