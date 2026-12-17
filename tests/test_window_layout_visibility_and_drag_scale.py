"""Regressions for visibility re-solves and drag scale preservation.

Two reported defects:

1. Toggling a task-bar button in the order ``mandelbrot, life, systems, life, life``
   makes the solver overlap windows.
2. Dragging a render-zoomed window sometimes drops it back to natural scale.

Both are exercised through the public tiling API with demo-sized windows so the
grid has to zoom to fit (1536x889 + 620x681 + 676x669 against a 1888x1014 area).
"""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl

SIZES = {
    "systems": (1536, 889),
    "life": (620, 681),
    "mandelbrot": (676, 669),
}


def _build() -> tuple[GuiApplication, dict[str, WindowControl]]:
    app = GuiApplication(pygame.Surface((1920, 1080)))
    windows: dict[str, WindowControl] = {}
    for control_id, size in SIZES.items():
        window = WindowControl(f"{control_id}_window", size, control_id)
        app.scene.add(window)
        windows[control_id] = window
    app.set_window_layout_enabled(True)
    return app, windows


def _visible(app: GuiApplication, windows: dict[str, WindowControl]) -> list[WindowControl]:
    return [window for window in windows.values() if window.visible]


def _show(app: GuiApplication, window: WindowControl) -> None:
    window.visible = True
    app.tile_windows(
        newly_visible=(window,),
        raised_windows=(window,),
        as_visibility_event=True,
        force=True,
        immediate=True,
    )
    app.tweens.update(1.0)


def _hide(app: GuiApplication, window: WindowControl) -> None:
    window.visible = False
    app.tile_windows(as_visibility_event=True, force=True, immediate=True)
    app.tweens.update(1.0)


def _overlaps(app, windows):
    """Overlaps between windows of the SAME workspace (workspaces may overlap)."""
    tiling = app.window_tiling
    found = []
    for index, first in enumerate(windows):
        for second in windows[index + 1:]:
            if tiling.workspace_of(first) != tiling.workspace_of(second):
                continue
            if first.display_rect.colliderect(second.display_rect):
                found.append((first.control_id, second.control_id))
    return found


class TestVisibilityResolveDoesNotOverlap(unittest.TestCase):
    def test_button_order_mandelbrot_life_systems_life_life(self):
        app, windows = _build()

        _show(app, windows["mandelbrot"])
        _show(app, windows["life"])
        _show(app, windows["systems"])
        # The reported sequence: two further presses on the life button toggle it
        # hidden and then shown again.
        _hide(app, windows["life"])
        _show(app, windows["life"])

        visible = _visible(app, windows)
        self.assertEqual(3, len(visible), "all three windows must stay open")
        self.assertEqual([], _overlaps(app, visible), "the solver overlapped windows")
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())
        for window in visible:
            self.assertTrue(work.contains(window.display_rect), f"{window.control_id} left the area")

    def test_every_visibility_step_is_overlap_free(self):
        app, windows = _build()
        steps = [
            ("mandelbrot", True),
            ("life", True),
            ("systems", True),
            ("life", False),
            ("life", True),
        ]
        for control_id, show in steps:
            if show:
                _show(app, windows[control_id])
            else:
                _hide(app, windows[control_id])
            visible = _visible(app, windows)
            self.assertEqual(
                [], _overlaps(app, visible), f"overlap after {control_id} visible={show}"
            )


class TestDragPreservesRenderZoom(unittest.TestCase):
    def test_dragging_a_zoomed_window_keeps_its_zoom(self):
        app, windows = _build()
        app.window_tiling.row_engine = True
        _show(app, windows["mandelbrot"])
        _show(app, windows["life"])
        _show(app, windows["systems"])

        dragged = windows["life"]
        zoom_before = float(windows["mandelbrot"].zoom)
        self.assertLess(zoom_before, 1.0, "the set must be zoomed for this test")

        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())
        point = (int(work.left) + 40, int(work.top) + 200)
        # Drag the window to the far left (window-space pointer, as the panel
        # dispatches it after mapping).
        grab = (dragged.rect.width // 2, 10)
        dragged.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        app.window_tiling.arrange_windows_during_drag(dragged, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            dragged, point, immediate=True, promoted_windows=(dragged,)
        )
        app.tweens.update(1.0)

        # Row model: the dragged window takes the scale of the row it lands in, and every member of
        # a row shares that scale. A window falling back to natural size on its own is the defect.
        focus = app.window_tiling.focused_window
        self.assertIs(focus, dragged)
        rows = [list(row) for row in (app.window_tiling._row_rows or [])]
        self.assertTrue(any(dragged in row for row in rows), "the drop must place the window")
        for row in rows:
            zooms = [float(member.zoom) for member in row]
            self.assertTrue(
                all(abs(value - zooms[0]) < 1e-3 for value in zooms),
                f"row members must share one scale, got {zooms}",
            )
        for window in _visible(app, windows):
            self.assertLessEqual(float(window.zoom), 1.0 + 1e-6)
            self.assertEqual(
                (round(window.rect.width * window.zoom), round(window.rect.height * window.zoom)),
                (window.display_rect.width, window.display_rect.height),
                f"{window.control_id} display rect disagrees with its zoom",
            )
        self.assertNotEqual(round(float(windows["mandelbrot"].zoom), 2), 1.0)
        self.assertEqual([], _overlaps(app, _visible(app, windows)), "the drop overlapped windows")


if __name__ == "__main__":
    unittest.main()
