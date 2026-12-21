"""Repro: drag-end with the pointer at the TOP of the screen, over the menu bar.

The bounded/draggable area EXCLUDES the menu bar (top) and task bar (bottom);
the work area is that shrunk by `padding`. A window dragged to the top can have
its pointer over the menu bar -- inside the screen but OUTSIDE the bounded area.

The logical mouse position is the drop's aim coordinate (intent LAY-033): a
pointer over the chrome still aims, and the menu bar takes no part in the
classification. The edge gesture is the window's border contact against the work
area (decision D-3): a body top within the top pad opens a row at the top.
"""

import unittest

from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

SCREEN = (0, 0, 1920, 1080)
MENU_H = 30          # menu bar at the top (present or not -- model it here)
PADDING = 16
# bounded/draggable area excludes the menu bar; work area = bounded shrunk by padding
BOUNDED = Rect(0, MENU_H, SCREEN[2], SCREEN[3] - MENU_H)
WORK = Rect(PADDING, MENU_H + PADDING, SCREEN[2] - 2 * PADDING, SCREEN[3] - MENU_H - 2 * PADDING)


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
    def __init__(self, scene):
        self.surface = _Surface(SCREEN)
        self.scene = scene
        self.tweens = _ImmediateTweens()

    def bounded_area_rect(self): return Rect(BOUNDED)


def build(e_rect):
    a = _WindowNode(0, MENU_H + 100, 400, 300)
    b = _WindowNode(500, MENU_H + 100, 400, 300)
    c = _WindowNode(0, MENU_H + 700, 400, 300)
    d = _WindowNode(500, MENU_H + 700, 400, 300)
    e = _WindowNode(*e_rect)
    scene = _Scene([a, b, c, d, e])
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, e


def drop_slot(e_rect, pointer):
    h, e = build(e_rect)
    h.arrange_windows_for_drop(e, pointer, immediate=True, promoted_windows=(e,))
    r = e.rect
    return (r.top, r.left, r.right, r.bottom)


class TestTopMenuBarDrop(unittest.TestCase):
    """The menu bar is optional chrome: a pointer over it still aims.

    The pointer is the drop's aim coordinate (intent LAY-033) and the menu bar takes no
    part in the classification. The edge gesture is the window's border contact against
    the work area (decision D-3): a body top within the top pad opens a row at the top.
    """

    def test_pointer_over_menu_bar_opens_a_row_at_the_top(self):
        e_rect = (400, MENU_H, 400, 600)   # tall, top at menu bottom, center mid-screen
        over_menu = (960, 8)                # pointer over the menu bar, outside the work area
        handler, window = build(e_rect)
        handler.arrange_windows_for_drop(window, over_menu, immediate=True, promoted_windows=(window,))
        self.assertEqual(handler._row_rows[0], [window], "a pointer over the menu bar aims the top edge")

    def test_pointer_over_menu_bar_keeps_the_window_inside_the_work_area(self):
        e_rect = (400, MENU_H, 400, 600)
        over_menu = (960, 8)
        top, left, right, bottom = drop_slot(e_rect, over_menu)
        self.assertGreaterEqual(top, WORK.top, "the window must not escape above the work area")
        self.assertGreaterEqual(left, WORK.left)
        self.assertLessEqual(bottom, WORK.bottom)
        self.assertLessEqual(right, WORK.right)


class _TaskApp(_App):
    """App with a task bar reserved at the bottom (bounded area excludes it)."""
    TASK_H = 40

    def bounded_area_rect(self):
        return Rect(0, 0, SCREEN[2], SCREEN[3] - self.TASK_H)


def build_taskbar(e_rect):
    a = _WindowNode(0, 100, 400, 300)
    b = _WindowNode(500, 100, 400, 300)
    c = _WindowNode(0, 700, 400, 300)
    d = _WindowNode(500, 700, 400, 300)
    e = _WindowNode(*e_rect)
    scene = _Scene([a, b, c, d, e])
    app = _TaskApp(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, e


class TestBottomTaskBarDrop(unittest.TestCase):
    def test_pointer_over_task_bar_opens_a_row_at_the_bottom(self):
        # The task bar is optional chrome: a pointer out over it is still the coordinate --
        # below the work area's bottom pad it opens a new row at the end. A pointer just
        # *inside* the work area's bottom edge asks for the same thing: the coordinate rules.
        e_rect = (400, 400, 400, 600)
        over_task = (960, SCREEN[3] - 8)
        handler, window = build_taskbar(e_rect)
        handler.arrange_windows_for_drop(window, over_task, immediate=True, promoted_windows=(window,))
        self.assertEqual(handler._row_rows[-1], [window], "a pointer past the work area's bottom opens a row at the end")


if __name__ == "__main__":
    unittest.main()
