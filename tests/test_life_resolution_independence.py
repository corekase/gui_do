"""The Life canvas draws the same virtual dimensions at any display scale.

The canvas control derives its logical (virtual) drawing size from the physical
rect via the app-level display scale, so a feature that authors against the
virtual reference receives the same canvas dimensions at 1080p and 4K; the
canvas presents the virtual buffer scaled to fill the physical rect. The
cell-size model is design-valued (zoom range 2..24, step 2, slider mapping
``(value + 1) * 2``) and design units equal virtual units in the canvas'
logical space, so the feature does no per-resolution conversion. Before the
fix, the canvas handed the feature the *physical* rect dimensions, so a 4K
session split a larger surface into cells and drew half-size virtual cells
while 1080p looked correct.
"""
from __future__ import annotations

import dataclasses
import unittest

import pygame

from features.config import BOOTSTRAP
from gui_do import bootstrap


def _boot(display_size: tuple[int, int]):
    config = dataclasses.replace(
        BOOTSTRAP, display_size=display_size, virtual_resolution=(1920, 1080)
    )

    class Host:
        pass

    host = Host()
    bootstrap(host, config)
    app = host.app
    host.window_presentation.set_visible("life", True, from_toggle=True)
    for _ in range(120):
        app.update(1 / 60)
        app.draw()
    canvas = app.control_by_id("life_canvas")
    feature = app.features.get("life_simulation")
    assert feature is not None
    return app, host, feature, canvas


class LifeCanvasResolutionIndependence(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.fhd = _boot((1920, 1080))
        cls.uhd = _boot((3840, 2160))

    def _virtual_cell_sequence(self, entry) -> list[int]:
        """Reset, then drive the zoom slider; return the cell size after each step.

        The cell size is design-valued and the canvas draws in virtual units, so
        the stored value *is* the virtual cell size at any display scale.
        """
        app, _host, feature, _canvas = entry
        feature.life_reset()
        app.update(1 / 60)
        app.draw()
        sequence = [feature.life_cell_size]
        for value in (11.0, 0.0, 5.0):
            feature.zoom_slider.value = value
            app.update(1 / 60)
            app.draw()
            sequence.append(feature.life_cell_size)
        return sequence

    def test_same_virtual_cell_size_after_identical_interactions(self) -> None:
        self.assertEqual(
            self._virtual_cell_sequence(self.fhd),
            self._virtual_cell_sequence(self.uhd),
        )

    def test_virtual_cell_size_matches_the_design_model(self) -> None:
        # Design model: reset 12, slider max (11+1)*2 = 24, min (0+1)*2 = 2,
        # back to middle (5+1)*2 = 12 — in virtual pixels at any scale.
        self.assertEqual(self._virtual_cell_sequence(self.uhd), [12, 24, 2, 12])

    def test_canvas_logical_dimensions_match_across_scales(self) -> None:
        _fhd_app, fhd_host, _fhd_feature, fhd_canvas = self.fhd
        _uhd_app, uhd_host, _uhd_feature, uhd_canvas = self.uhd
        # The canvas' logical (virtual) drawing size is identical at both
        # display scales, even though the physical rects differ.
        self.assertEqual(fhd_canvas.logical_size, uhd_canvas.logical_size)
        # The physical rect really is larger at 4K (the virtual buffer is
        # presented scaled to fill it), and the two map onto the same virtual
        # reference within rounding.
        fhd_scale = fhd_host.virtual_resolution.scale_factor
        uhd_scale = uhd_host.virtual_resolution.scale_factor
        self.assertGreater(uhd_canvas.rect.width, fhd_canvas.rect.width)
        self.assertAlmostEqual(
            uhd_canvas.rect.width / uhd_scale,
            fhd_canvas.rect.width / fhd_scale,
            delta=1.0,
        )


if __name__ == "__main__":
    unittest.main()
