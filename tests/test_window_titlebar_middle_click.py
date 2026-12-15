"""Middle-click titlebar snap gesture versus command-palette activation."""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl


def _mouse_down(point: tuple[int, int]) -> pygame.event.Event:
    return pygame.event.Event(
        pygame.MOUSEBUTTONDOWN,
        {"pos": (int(point[0]), int(point[1])), "button": 2},
    )


def _build() -> tuple[GuiApplication, WindowControl, list[object]]:
    app = GuiApplication(pygame.Surface((1920, 1080)))
    windows = []
    for control_id, size in (("life", (620, 656)), ("systems", (900, 600))):
        window = WindowControl(control_id, size, control_id)
        window.visible = True
        app.scene.add(window)
        windows.append(window)
    app.set_window_layout_enabled(True)
    app.tile_windows(force=True, immediate=True)
    app.tweens.update(1.0)
    app.raise_window(windows[1])
    app.tweens.update(1.0)
    calls: list[object] = []
    app.actions.register_action(
        "test_palette_toggle", lambda event: calls.append(event) or True
    )
    app.actions.bind_global_pointer_button(2, "test_palette_toggle")
    return app, windows[1], calls


class TestWindowTitlebarMiddleClick(unittest.TestCase):
    def test_focused_titlebar_middle_click_snaps_instead_of_opening_palette(self):
        app, focused, calls = _build()
        display = focused.display_rect
        titlebar = focused.title_bar_rect()
        zoom = display.width / max(1, focused.rect.width)
        point = (
            display.left + 10,
            display.top + max(1, int(titlebar.height * zoom / 2)),
        )

        consumed = app.process_event(_mouse_down(point))
        app.tweens.update(1.0)

        self.assertTrue(consumed)
        self.assertEqual([], calls, "the titlebar gesture must win over the palette")
        self.assertIs(app.window_tiling.focused_window, focused)
        work = app.window_tiling._work_area_rect(
            app.window_tiling._scene_layout_snapshot()
        )
        self.assertLessEqual(focused.display_rect.top, work.top + 2)

    def test_scaled_active_window_titlebar_middle_click_also_snaps(self):
        app, focused, calls = _build()
        scaled = next(
            window for window in app.scene.nodes if window is not focused
        )
        scaled.zoom = 0.6
        self.assertLess(scaled.zoom, 1.0, "the active peer is scaled down")
        scaled._active = True
        focused._active = False
        display = scaled.display_rect
        titlebar = scaled.title_bar_rect()
        zoom = display.width / max(1, scaled.rect.width)
        point = (
            display.left + 10,
            display.top + max(1, int(titlebar.height * zoom / 2)),
        )

        consumed = app.process_event(_mouse_down(point))
        app.tweens.update(1.0)

        self.assertTrue(consumed)
        self.assertEqual([], calls, "an active scaled window uses the titlebar shortcut")
        self.assertIs(app.window_tiling.focused_window, scaled)
        work = app.window_tiling._work_area_rect(
            app.window_tiling._scene_layout_snapshot()
        )
        self.assertLessEqual(scaled.display_rect.top, work.top + 2)

    def test_unfocused_window_titlebar_middle_click_also_snaps(self):
        app, focused, calls = _build()
        other = next(window for window in app.scene.nodes if window is not focused)
        self.assertFalse(bool(getattr(other, "active", False)))
        display = other.display_rect
        titlebar = other.title_bar_rect()
        zoom = display.width / max(1, other.rect.width)
        point = (
            display.left + 10,
            display.top + max(1, int(titlebar.height * zoom / 2)),
        )

        consumed = app.process_event(_mouse_down(point))
        app.tweens.update(1.0)

        self.assertTrue(consumed)
        self.assertEqual([], calls, "titlebar shortcut no longer requires focus")
        self.assertIs(app.window_tiling.focused_window, other)

    def test_scaled_window_already_at_top_center_still_promotes(self):
        app, focused, _calls = _build()
        scaled = next(window for window in app.scene.nodes if window is not focused)
        scaled.zoom = 0.6
        work = app.window_tiling._work_area_rect(
            app.window_tiling._scene_layout_snapshot()
        )
        scaled.rect.topleft = (
            int(work.centerx) - scaled.rect.width // 2,
            int(work.top),
        )
        scaled._window_tiling_target_rect = pygame.Rect(scaled.rect)

        self.assertTrue(app.snap_window_to_top_center(scaled))
        app.tweens.update(1.0)

        self.assertIs(app.window_tiling.focused_window, scaled)
        self.assertEqual(scaled.zoom, 1.0)
        first_row = [
            window
            for window in app.scene.nodes
            if window.visible and window.display_rect.top == scaled.display_rect.top
        ]
        self.assertEqual(
            [scaled],
            first_row,
            "an already-top window must still own the first row",
        )

    def test_focused_body_middle_click_still_opens_the_palette(self):
        app, focused, calls = _build()
        display = focused.display_rect
        titlebar = focused.title_bar_rect()
        zoom = display.width / max(1, focused.rect.width)
        point = (
            display.left + 10,
            display.top + int(titlebar.height * zoom) + 10,
        )

        consumed = app.process_event(_mouse_down(point))

        self.assertTrue(consumed)
        self.assertEqual(1, len(calls), "ordinary middle click keeps palette behavior")

    def test_titlebar_hide_control_does_not_trigger_snap(self):
        app, focused, calls = _build()
        focused._sync_hide_control_button_rect()
        hide = focused._hide_control_button
        display = focused.display_rect
        zoom = display.width / max(1, focused.rect.width)
        point = (
            display.left + int((hide.rect.centerx - focused.rect.left) * zoom),
            display.top + int((hide.rect.centery - focused.rect.top) * zoom),
        )

        consumed = app.process_event(_mouse_down(point))

        self.assertTrue(consumed)
        self.assertEqual(1, len(calls), "the hide control must leave palette behavior")


if __name__ == "__main__":
    unittest.main()
