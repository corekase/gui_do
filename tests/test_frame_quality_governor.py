"""Adaptive animation quality: governor thresholds and manual overrides."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import pygame

from gui_do import GuiApplication
from gui_do.app.frame_governor import FrameQualityGovernor
from gui_do.graphics.frame_quality import (
    QUALITY_SPECS,
    current_animation_quality,
    reset_animation_quality,
)


class TestFrameQualityGovernor(unittest.TestCase):
    def setUp(self) -> None:
        reset_animation_quality()

    def tearDown(self) -> None:
        reset_animation_quality()

    def test_defaults_to_full_quality(self):
        governor = FrameQualityGovernor(target_fps=60)
        self.assertEqual("auto", governor.mode)
        self.assertEqual("full", governor.quality_name)
        self.assertAlmostEqual(1000.0 / 60.0, governor.frame_budget_ms)

    def test_slow_frames_lower_quality_and_fast_frames_restore_it(self):
        governor = FrameQualityGovernor(target_fps=60)
        for _ in range(40):
            governor.note_frame(20.0)
        self.assertEqual("balanced", governor.quality_name)
        self.assertEqual(2, current_animation_quality().buffer_redraw_divisor)

        # Clear the cooldown with fast frames; the governor raises again once
        # its hysteresis window is satisfied.
        for _ in range(500):
            governor.note_frame(4.0)
        self.assertEqual("full", governor.quality_name)
        self.assertEqual(1, current_animation_quality().buffer_redraw_divisor)

    def test_short_grow_end_spike_lowers_quality_without_waiting_for_average(self):
        governor = FrameQualityGovernor(target_fps=60)
        for _ in range(10):
            governor.note_frame(5.0)
        self.assertEqual("full", governor.quality_name)
        # Two near-budget spikes in a short window catch a large window's
        # end-of-grow phase immediately.
        governor.note_frame(24.0)
        governor.note_frame(24.0)
        self.assertEqual("balanced", governor.quality_name)

    def test_single_severe_spike_lowers_quality(self):
        governor = FrameQualityGovernor(target_fps=60)
        for _ in range(10):
            governor.note_frame(5.0)
        governor.note_frame(40.0)
        self.assertEqual("balanced", governor.quality_name)

    def test_fast_frames_do_not_trigger_the_spike_path(self):
        governor = FrameQualityGovernor(target_fps=60)
        for _ in range(20):
            governor.note_frame(18.0)
        self.assertEqual("full", governor.quality_name)

    def test_quality_stays_lowered_through_the_raise_hold(self):
        governor = FrameQualityGovernor(target_fps=60)
        for _ in range(10):
            governor.note_frame(5.0)
        governor.note_frame(40.0)
        self.assertEqual("balanced", governor.quality_name)
        # Cheap opening frames of another grow must not bounce quality back to
        # full before its expensive target phase.
        for _ in range(60):
            governor.note_frame(4.0)
        self.assertEqual("balanced", governor.quality_name)
        for _ in range(200):
            governor.note_frame(4.0)
        self.assertEqual("full", governor.quality_name)

    def test_manual_levels_are_fixed_and_auto_restores_full(self):
        governor = FrameQualityGovernor(target_fps=60)
        governor.configure(mode="low")
        self.assertEqual("low", governor.quality_name)
        self.assertFalse(current_animation_quality().smooth_scale)
        self.assertAlmostEqual(0.7, current_animation_quality().buffer_scale)

        # Manual mode ignores frame cost.
        for _ in range(100):
            governor.note_frame(50.0)
        self.assertEqual("low", governor.quality_name)

        governor.configure(mode="auto")
        self.assertEqual("full", governor.quality_name)
        self.assertTrue(current_animation_quality().smooth_scale)

    def test_environment_can_pin_a_quality_for_comparisons(self):
        with patch.dict("os.environ", {"GUI_DO_ANIMATION_QUALITY": "low"}):
            app = GuiApplication(pygame.Surface((640, 480)))
        self.assertEqual("low", app.animation_quality)

    def test_unknown_mode_is_rejected(self):
        governor = FrameQualityGovernor(target_fps=60)
        with self.assertRaises(ValueError):
            governor.configure(mode="ultra")

    def test_app_exposes_quality_configuration(self):
        app = GuiApplication(pygame.Surface((640, 480)))
        self.assertEqual("full", app.animation_quality)
        app.configure_animation_quality("balanced")
        self.assertEqual("balanced", app.animation_quality)
        app.configure_animation_quality("auto")
        self.assertEqual("full", app.animation_quality)
        self.assertEqual(QUALITY_SPECS["full"], current_animation_quality())

        for _ in range(40):
            app.note_frame_cost(20.0)
        self.assertEqual("balanced", app.animation_quality)


if __name__ == "__main__":
    unittest.main()
