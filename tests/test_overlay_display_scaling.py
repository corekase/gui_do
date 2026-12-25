"""Overlay chrome scaling probes (PD-31).

``ShortcutHelpOverlay`` and ``FileDialogManager`` are app-level overlay panels:
their outer rects are resolved by the builders (``create_shortcut_help_overlay``
resolves width/height through ``resolve_virtual_metric``; ``_dialog_rect`` sizes
against the physical surface), but their *internal* chrome was authored in raw
design pixels — fonts, padding, bands, column widths and the divider hairline
stayed design-sized inside a resolved panel. These probes pin the chrome
resolution so the help panel and the file dialog scale with the display.
"""
from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace

import pygame
from pygame import Rect

from gui_do.controls.data.list_view_control import ListItem
from gui_do.overlays.command_palette_manager import CommandEntry, _CommandPaletteListView
from gui_do.overlays.context_menu_manager import ContextMenuItem, _ContextMenuPanel
from gui_do.overlays.file_dialog_manager import (
    FileDialogHandle,
    FileDialogOptions,
    _FileDialogPanel,
)
from gui_do.overlays.shortcut_help_overlay import ShortcutHelpOverlay
from tests import scaling_probe as probe


class TestShortcutHelpOverlayChromeScaling(unittest.TestCase):
    def test_fitted_panel_height_grows_with_display_scale(self):
        """Resolved fonts + gaps make the fitted panel taller at 2x.

        Before the fix the fonts render verbatim (explicit sizes bypass display
        scaling) and the pad/gap metrics stay raw, so the fitted height is the
        same at every scale. After the fix both resolve through ``draw_ratio``.
        """
        lines = tuple(f"F{i}: Action number {i}" for i in range(6))
        heights: dict[float, int] = {}
        for scale in (1.0, 2.0):
            theme = probe.theme() if scale == 1.0 else probe.scaled_theme(scale)
            app = SimpleNamespace(theme=theme)
            overlay = ShortcutHelpOverlay(
                probe.StubOverlay(),
                app=app,
                manual_shortcut_lines=lines,
            )
            overlay.show()
            heights[scale] = overlay._rect.height
        self.assertGreater(heights[2.0], heights[1.0])


class TestFileDialogChromeScaling(unittest.TestCase):
    def _panel(self, scale: float, rect: Rect, start_dir: str) -> _FileDialogPanel:
        theme = probe.theme() if scale == 1.0 else probe.scaled_theme(scale)
        app = SimpleNamespace(theme=theme)
        opts = FileDialogOptions(title="Open", start_dir=start_dir)
        return _FileDialogPanel("fd_probe", rect, opts, FileDialogHandle(), app)

    def test_layout_chrome_resolves_with_display_scale(self):
        start_dir = tempfile.mkdtemp()
        rect = Rect(100, 100, 800, 600)
        panels = {scale: self._panel(scale, rect, start_dir) for scale in (1.0, 2.0)}
        p1, p2 = panels[1.0], panels[2.0]
        # Bands and buttons resolve through the display scale.
        self.assertEqual(p1._breadcrumb_rect.height, 22)
        self.assertEqual(p2._breadcrumb_rect.height, 44)
        self.assertEqual(p1._ok_btn.rect.width, 90)
        self.assertEqual(p2._ok_btn.rect.width, 180)
        self.assertEqual(p1._ok_btn.rect.height, 30)
        self.assertEqual(p2._ok_btn.rect.height, 60)
        self.assertEqual(p1._filename_input.rect.height, 28)
        self.assertEqual(p2._filename_input.rect.height, 56)

    def test_breadcrumb_sits_below_the_title_bar(self):
        """The old layout started the breadcrumb at rect.y + pad — inside the
        24px title bar. The resolved layout reserves the title-bar strip."""
        start_dir = tempfile.mkdtemp()
        rect = Rect(100, 100, 800, 600)
        panels = {scale: self._panel(scale, rect, start_dir) for scale in (1.0, 2.0)}
        self.assertGreaterEqual(panels[1.0]._breadcrumb_rect.y, rect.y + 24)
        self.assertGreaterEqual(panels[2.0]._breadcrumb_rect.y, rect.y + 48)

    def test_title_bar_band_resolves_with_display_scale(self):
        start_dir = tempfile.mkdtemp()
        rect = Rect(100, 100, 800, 600)
        for scale in (1.0, 2.0):
            theme = probe.theme() if scale == 1.0 else probe.scaled_theme(scale)
            app = SimpleNamespace(theme=theme)
            opts = FileDialogOptions(title="Open", start_dir=start_dir)
            panel = _FileDialogPanel("fd_probe", rect, opts, FileDialogHandle(), app)
            surface = pygame.Surface((rect.right, rect.bottom))
            panel.draw(surface, theme)
            # Accent band along a column clear of the title text (right edge).
            accent = getattr(theme, "accent", (0, 70, 140))
            x = rect.right - 5
            band = 0
            for y in range(rect.top, rect.bottom):
                if tuple(surface.get_at((x, y))[:3]) == accent:
                    band += 1
                else:
                    break
            expected = 24 if scale == 1.0 else 48
            self.assertEqual(band, expected, f"title bar band at scale {scale}")


class TestMenuOverlayPanelChromeScaling(unittest.TestCase):
    """PD-32: the shared menu overlay base (context menus + menu-bar flyouts)
    paints raw design chrome — a 1px panel border, an 8px separator inset, a
    3px shadow offset and 3px checkbox/text insets — inside a rect whose
    geometry the callers already resolved through the display scale. These
    probes pin the chrome resolution so menus scale with the display."""

    def _draw_panel(self, scale: float, items, rect: Rect):
        theme = probe.theme() if scale == 1.0 else probe.scaled_theme(scale)
        panel = _ContextMenuPanel("ctx_probe", rect, items, lambda: None, scale=scale)
        surface = pygame.Surface((rect.right, rect.bottom))
        panel.draw(surface, theme)
        return panel, surface, theme

    def test_panel_border_band_resolves_with_display_scale(self):
        items = [
            ContextMenuItem("Cut"),
            ContextMenuItem(separator=True, label=""),
            ContextMenuItem("Paste"),
        ]
        rect = Rect(100, 100, 300, 200)
        for scale in (1.0, 2.0):
            _panel, surface, theme = self._draw_panel(scale, items, rect)
            border_col = tuple(getattr(theme, "border", (80, 80, 90))[:3])
            # Center column clear of the corners; the top edge is the border.
            x = rect.x + rect.width // 2
            band = 0
            for y in range(rect.y, rect.bottom):
                if tuple(surface.get_at((x, y))[:3]) == border_col:
                    band += 1
                else:
                    break
            expected = 1 if scale == 1.0 else 2
            self.assertEqual(band, expected, f"panel border band at scale {scale}")

    def test_separator_inset_resolves_with_display_scale(self):
        items = [
            ContextMenuItem("Cut"),
            ContextMenuItem(separator=True, label=""),
            ContextMenuItem("Paste"),
        ]
        rect = Rect(100, 100, 300, 200)
        for scale in (1.0, 2.0):
            panel, surface, theme = self._draw_panel(scale, items, rect)
            border_col = tuple(getattr(theme, "border", (80, 80, 90))[:3])
            rects = panel._item_rects()
            sep_idx = next(i for i, it in enumerate(items) if getattr(it, "separator", False))
            r = rects[sep_idx]
            sy = r.y + r.height // 2
            # The separator line is the longest contiguous border-colour run in
            # its row (the panel's left/right edges are only border_w wide).
            best_start = rect.x
            best_len = 0
            cur_len = 0
            for x in range(rect.x, rect.right):
                if tuple(surface.get_at((x, sy))[:3]) == border_col:
                    cur_len += 1
                    if cur_len > best_len:
                        best_len = cur_len
                        best_start = x - cur_len + 1
                else:
                    cur_len = 0
            inset = best_start - rect.x
            expected = 8 if scale == 1.0 else 16
            self.assertEqual(inset, expected, f"separator inset at scale {scale}")


class TestCommandPaletteScrollbarChromeScaling(unittest.TestCase):
    """PD-32: the command palette's list view overrides the base draw and
    painted its scrollbar with raw design chrome — a 12px content reservation
    and a ``border_radius=2`` handle — while the base resolves both through the
    theme. With more entries than fit, the palette shows a scrollbar; this pin
    that the handle radius resolves with the display scale."""

    def test_scrollbar_handle_radius_resolves_with_display_scale(self):
        items = [
            ListItem(
                label=f"Cmd {i}",
                value=f"e{i}",
                data=CommandEntry(entry_id=f"e{i}", title=f"Cmd {i}", action=lambda: None),
            )
            for i in range(12)
        ]
        rect = Rect(0, 0, 300, 100)
        captured: list[int] = []
        real_rect = pygame.draw.rect

        def _spy(s, c, r, *a, **k):
            border_radius = k.get("border_radius")
            if border_radius is not None:
                captured.append(border_radius)
            return real_rect(s, c, r, *a, **k)

        for scale in (1.0, 2.0):
            captured.clear()
            theme = probe.theme() if scale == 1.0 else probe.scaled_theme(scale)
            listview = _CommandPaletteListView(
                "palette_probe", rect, items=items, row_height=28, selected_index=0
            )
            surface = pygame.Surface((rect.right, rect.bottom))
            pygame.draw.rect = _spy
            try:
                listview.draw(surface, theme)
            finally:
                pygame.draw.rect = real_rect
            expected = 2 if scale == 1.0 else 4
            self.assertEqual(captured, [expected], f"scrollbar handle radius at scale {scale}")


if __name__ == "__main__":
    unittest.main()
