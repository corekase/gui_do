"""Regression: dropping with the pointer in the screen border padding.

The work area is the screen shrunk by `padding` (16px) on each side. A window
can be dragged into that padding (drag limits use the un-padded bounded area),
so on drag end the pointer can land in the padding -- inside the screen but
outside the padded work area.

The logical mouse position is the drop's aim coordinate (intent LAY-033): a
pointer in the padding still aims -- it joins the band its y is over, ordered by
its x. Edge gestures are the dragged window's border contact against the work
area (decision D-3); the pointer alone no longer opens rows. The window's own
body centre is never consulted for the aim.
"""
import unittest
from typing import ClassVar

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
        for c in self.children:
            c.parent = self
        self.visible = True
        self.rect = Rect(0, 0, 0, 0)
    def is_window(self): return False
    def is_task_panel(self): return False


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


def shifted_body(e_rect):
    """The same window body at a different place: classification must not read it."""
    return (e_rect[0] + 300, e_rect[1] + 100, e_rect[2], e_rect[3])


class TestBorderPaddingDrop(unittest.TestCase):
    # (window placed with that edge in the padding, pointer in the padding)
    CASES: ClassVar[list[tuple[str, tuple[int, int, int, int], tuple[int, int]]]] = [
        ("left",   (8, 100, 800, 400), (8, 200)),       # wide, left edge in padding
        ("right",  (1119, 100, 800, 400), (1915, 200)),  # wide, right edge in padding
        ("top",    (400, 8, 400, 600), (960, 8)),       # tall, top edge in padding
        ("bottom", (400, 472, 400, 600), (960, 1072)),  # tall, bottom edge in padding
        ("corner", (8, 8, 400, 300), (8, 8)),            # top-left corner padding
    ]

    def test_padding_drop_resolves_from_the_pointer(self):
        """A pointer in the border padding still aims; the aim is never the body centre.

        The logical mouse position is the drop's aim coordinate (intent LAY-033): the same
        pointer gives the same structure for any window body. The edge gesture reads the
        body's border contact against the work area (decision D-3); the aim owns the row,
        the order and the gap seam.
        """
        for name, e_rect, pointer in self.CASES:
            with self.subTest(padding=name):
                self.assertFalse(WORK.collidepoint(pointer), f"{name}: pointer not in padding")
                self.assertTrue(Rect(SCREEN).collidepoint(pointer), f"{name}: pointer off-screen")
                # Same pointer, two different bodies: the structure follows the pointer.
                structures = []
                for rect in (e_rect, shifted_body(e_rect)):
                    handler, window = build(rect)
                    handler.arrange_windows_for_drop(
                        window, pointer, immediate=True, promoted_windows=(window,)
                    )
                    structures.append(
                        [member is window for row in handler._row_rows for member in row]
                    )
                self.assertEqual(
                    structures[0],
                    structures[1],
                    f"{name}: the pointer decides, the body does not",
                )

    def test_padding_drop_is_not_window_center(self):
        # A left-padding drop of the wide window must NOT resolve from the
        # window center (mid-row): the pointer's x puts it at the front of the row.
        _, e_rect, pointer = self.CASES[0]
        handler, window = build(e_rect)
        handler.arrange_windows_for_drop(window, pointer, immediate=True, promoted_windows=(window,))
        self.assertIs(handler._row_rows[0][0], window, "the pointer decides, not the window centre")

    def test_genuinely_off_screen_pointer_still_aims(self):
        # Pointer far beyond the screen: it is still the coordinate. Item 2 moved *edge*
        # classification to the window's borders, but the aim still owns band membership:
        # with no work-area border touched, a pointer below every band opens a row at the
        # end, and the committed layout keeps the window on screen.
        interior = (700, 400, 400, 300)  # touches no work-area border
        h, e = build(interior)
        h.arrange_windows_for_drop(e, (960, 5000), immediate=True, promoted_windows=(e,))
        self.assertLessEqual(e.rect.bottom, SCREEN[3], "off-screen drop must keep window on screen")
        self.assertGreaterEqual(e.rect.top, 0)
        self.assertEqual(h._row_rows[-1], [e], "a pointer below every band opens a row at the end")


if __name__ == "__main__":
    unittest.main()
