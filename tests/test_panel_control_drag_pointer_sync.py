"""Regression test: the pointer-sync pending flag must be observed BEFORE
end_window_drag clears it, otherwise a relative-capture drag that clamped to
a screen edge never re-syncs the hardware pointer on release.

Differential setup: logical pointer == raw pointer (so the position-mismatch
fallback would NOT fire), but ``_drag_pointer_sync_pending`` is True. Only
capturing the flag before it is cleared can trigger the sync.
"""
import unittest

import pygame
from pygame import Rect

from gui_do.controls.composite.panel_control import PanelControl
from gui_do.events.gui_event import GuiEvent, EventType


class _FakeWindow:
    def __init__(self, x, y, w, h):
        self.rect = Rect(x, y, w, h)
        self.visible = True
        self.enabled = True
        self.control_id = "win"
        self.children = []
        self.parent = None

    def is_window(self):
        return True

    def is_task_panel(self):
        return False

    def on_titlebar_drag_end(self, pos, blocked=False):
        pass


class _PointerCapture:
    use_relative_motion = True

    def __init__(self):
        self.ended = []

    def is_owned_by(self, cid):
        return True

    def end(self, cid):
        self.ended.append(cid)


class _Tiling:
    def arrange_windows_for_drop(self, *a, **k):
        pass


class _FakeApp:
    def __init__(self, logical):
        self.pointer_capture = _PointerCapture()
        self.logical_pointer_pos = logical
        self.sync_calls = []
        self.window_tiling = _Tiling()

    def sync_pointer_to_logical_position(self, pos):
        self.sync_calls.append(pos)


def _make_mouse_up(pos, logical):
    panel = PanelControl("panel", Rect(0, 0, 800, 600))
    win = _FakeWindow(10, 10, 200, 150)
    panel.children.append(win)
    win.parent = panel
    app = _FakeApp(logical)
    # Start a drag that is about to end, with a pending pointer sync.
    panel._drag_window = win
    panel._drag_last_pos = pos
    panel._drag_offset = (pos[0] - win.rect.left, pos[1] - win.rect.top)
    panel._drag_pointer_sync_pending = True
    event = GuiEvent(
        kind=EventType.MOUSE_BUTTON_UP,
        type=pygame.MOUSEBUTTONUP,
        pos=pos,
        raw_pos=pos,
        button=1,
    )
    panel.on_event_capture(event, app)
    return app, panel


class TestDragPointerSyncPending(unittest.TestCase):
    def test_pending_sync_triggered_when_logical_equals_raw(self):
        # logical == raw so the mismatch fallback is False; only the pending
        # flag can cause the sync. With the fix it must fire.
        pos = (300, 200)
        app, _panel = _make_mouse_up(pos, logical=pos)
        self.assertEqual(len(app.sync_calls), 1,
                         "pending pointer sync must be observed before end_window_drag clears it")
        self.assertEqual(tuple(app.sync_calls[0]), pos)

    def test_no_sync_when_nothing_pending_and_pointers_match(self):
        # Control case: nothing pending and pointers match -> no sync.
        pos = (300, 200)
        panel = PanelControl("panel", Rect(0, 0, 800, 600))
        win = _FakeWindow(10, 10, 200, 150)
        panel.children.append(win)
        win.parent = panel
        app = _FakeApp(pos)
        panel._drag_window = win
        panel._drag_last_pos = pos
        panel._drag_offset = (pos[0] - win.rect.left, pos[1] - win.rect.top)
        panel._drag_pointer_sync_pending = False
        event = GuiEvent(
            kind=EventType.MOUSE_BUTTON_UP,
            type=pygame.MOUSEBUTTONUP,
            pos=pos,
            raw_pos=pos,
            button=1,
        )
        panel.on_event_capture(event, app)
        self.assertEqual(len(app.sync_calls), 0,
                         "should not sync when nothing pending and pointers match")


if __name__ == "__main__":
    unittest.main()
