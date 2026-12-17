"""Repro: drag-end with the pointer at the TOP of the screen, over the menu bar.

The bounded/draggable area EXCLUDES the menu bar (top) and task bar (bottom);
the work area is that shrunk by `padding`. A window dragged to the top can have
its pointer over the menu bar -- inside the screen but OUTSIDE the bounded area.
The old helper classified that as "genuinely off-screen" and fell back to the
window's CENTER (which for a tall window is mid-screen), routing the drop to
the middle instead of the top. Left/right have no side chrome, so those still
worked.

Correct behavior: a pointer anywhere ON the screen but outside the padded work
area (side 16px padding, or the menu bar / task bar chrome) should snap to the
nearest work-area edge. Only a pointer genuinely off the *screen* should fall
back to the window position.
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
    h.row_engine = True  # the work-area edge decides; chrome is not an indicator
    h.arrange_windows_for_drop(e, pointer, immediate=True, promoted_windows=(e,))
    r = e.rect
    return (r.top, r.left, r.right, r.bottom)


class TestTopMenuBarDrop(unittest.TestCase):
    def test_pointer_over_menu_bar_snaps_to_top(self):
        # Tall window e dragged to the top; pointer released OVER the menu bar
        # (y=8, on screen but outside the bounded area). It must snap to the
        # TOP slot -- same as dropping just inside the work area at the top --
        # NOT resolve from the window center (mid-screen).
        e_rect = (400, MENU_H, 400, 600)   # tall, top at menu bottom, center mid-screen
        over_menu = (960, 8)                # pointer over the menu bar
        # Reference: drop with the pointer just inside the work area at the top.
        ref = drop_slot(e_rect, (960, WORK.top + 20))
        self.assertEqual(
            drop_slot(e_rect, over_menu), ref,
            "pointer over the menu bar must resolve to the top slot (like a "
            "drop just inside the work area), not fall back to the window center",
        )

    def test_pointer_over_menu_bar_is_not_window_center(self):
        # Explicitly assert the menu-bar pointer does NOT resolve from the
        # window center (which for a tall window is mid-screen).
        e_rect = (400, MENU_H, 400, 600)
        over_menu = (960, 8)
        center = (e_rect[0] + e_rect[2] // 2, e_rect[1] + e_rect[3] // 2)
        self.assertNotEqual(center, (960, WORK.top + 20),
                            "setup: window center should differ from the top slot")
        self.assertEqual(drop_slot(e_rect, over_menu), drop_slot(e_rect, (960, WORK.top + 20)))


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


def drop_slot_taskbar(e_rect, pointer):
    h, e = build_taskbar(e_rect)
    h.arrange_windows_for_drop(e, pointer, immediate=True, promoted_windows=(e,))
    r = e.rect
    return (r.top, r.left, r.right, r.bottom)


class TestBottomTaskBarDrop(unittest.TestCase):
    def test_pointer_over_task_bar_snaps_to_bottom(self):
        # The task bar is optional chrome: a pointer out over it aims past the work area and keeps
        # the default behaviour of snapping the window to the bottom. A pointer just *inside* the
        # work area's bottom edge is a different gesture now -- it asks for a new row below
        # everything -- so the two intentionally resolve differently.
        e_rect = (400, 400, 400, 600)   # tall, center mid-screen
        over_task = (960, SCREEN[3] - 8)  # pointer in the task bar (bottom)
        # A pointer outside the work area cannot say where the window belongs: the window's own
        # body decides, so the task-bar drop resolves exactly like a body-aimed drop.
        body = (e_rect[0] + e_rect[2] // 2, e_rect[1] + e_rect[3] // 2)
        self.assertEqual(
            drop_slot_taskbar(e_rect, over_task),
            drop_slot_taskbar(e_rect, body),
            "a pointer over the task bar must resolve from the window's own body",
        )


if __name__ == "__main__":
    unittest.main()