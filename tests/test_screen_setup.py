"""Screen setup: session-max resolution, fullscreen/windowed modes, EXPAND aspects.

Covers the screen-setup layer added for resolution independence:

- ``discover_max_display_size`` / ``resolve_session_display_size`` (display.py);
- ``screen_mode`` / ``windowed_size`` config pass-through and bootstrap wiring;
- the physical geometry the virtual resolution is computed against in each mode.
"""
from __future__ import annotations

import dataclasses
import unittest
from unittest import mock

import pygame

from gui_do import AspectPolicy, ScreenMode, bootstrap
from gui_do.app.display import discover_max_display_size, resolve_session_display_size


class TestDiscoverMaxDisplaySize(unittest.TestCase):
    def test_largest_mode_by_area_wins(self):
        with mock.patch.object(
            pygame.display, "list_modes", return_value=[(1280, 720), (3840, 2160), (1920, 1080)]
        ):
            self.assertEqual(discover_max_display_size(), (3840, 2160))

    def test_falls_back_to_desktop_sizes(self):
        with (
            mock.patch.object(pygame.display, "list_modes", return_value=[]),
            mock.patch.object(pygame.display, "get_desktop_sizes", return_value=[(2560, 1440)]),
        ):
            self.assertEqual(discover_max_display_size(), (2560, 1440))

    def test_unavailable_modes_yield_none(self):
        with (
            mock.patch.object(pygame.display, "list_modes", return_value=[]),
            mock.patch.object(pygame.display, "get_desktop_sizes", return_value=[]),
        ):
            self.assertIsNone(discover_max_display_size())

    def test_driver_error_falls_back_then_none(self):
        with (
            mock.patch.object(pygame.display, "list_modes", side_effect=pygame.error),
            mock.patch.object(pygame.display, "get_desktop_sizes", side_effect=pygame.error),
        ):
            self.assertIsNone(discover_max_display_size())

    def test_initializes_video_system_on_demand(self):
        # Regression: bootstrap resolves the session size *before*
        # create_display() runs pygame.init(). Without on-demand display
        # init, list_modes/get_desktop_sizes raise "video system not
        # initialized", discovery silently degrades to None, and an
        # auto-detected session falls back to the fallback geometry instead
        # of its session maximum.
        with (
            mock.patch.object(pygame.display, "get_init", return_value=False),
            mock.patch.object(pygame.display, "init") as init_mock,
            mock.patch.object(pygame.display, "list_modes", return_value=[(3840, 2160)]),
        ):
            self.assertEqual(discover_max_display_size(), (3840, 2160))
        init_mock.assert_called_once()

    def test_skips_init_when_video_system_already_up(self):
        with (
            mock.patch.object(pygame.display, "get_init", return_value=True),
            mock.patch.object(pygame.display, "init") as init_mock,
            mock.patch.object(pygame.display, "list_modes", return_value=[(1280, 720)]),
        ):
            self.assertEqual(discover_max_display_size(), (1280, 720))
        init_mock.assert_not_called()


class TestResolveSessionDisplaySize(unittest.TestCase):
    def test_fullscreen_declared_size_is_exact_not_a_floor(self):
        # Regression: a declared display_size is honoured exactly in
        # FULLSCREEN. The discovered maximum must not promote it -- a 4K
        # display with display_size=(1920, 1080) opens at 1080p, not 4K.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(3840, 2160)
        ):
            self.assertEqual(
                resolve_session_display_size((1920, 1080), ScreenMode.FULLSCREEN),
                (1920, 1080),
            )

    def test_fullscreen_declared_size_is_exact_when_driver_offers_less(self):
        # A driver reporting less than the declared size must not shrink it;
        # the declared geometry is kept and the driver clamps at display
        # creation (create_display warns and uses what it provides).
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(1024, 768)
        ):
            self.assertEqual(
                resolve_session_display_size((1920, 1080), ScreenMode.FULLSCREEN),
                (1920, 1080),
            )

    def test_fullscreen_without_discovery_keeps_declared_size(self):
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=None
        ):
            self.assertEqual(
                resolve_session_display_size((1280, 720), ScreenMode.FULLSCREEN),
                (1280, 720),
            )

    def test_windowed_uses_windowed_size(self):
        self.assertEqual(
            resolve_session_display_size((1920, 1080), ScreenMode.WINDOWED, (1280, 800)),
            (1280, 800),
        )

    def test_windowed_without_size_falls_back_to_display_size(self):
        self.assertEqual(
            resolve_session_display_size((1920, 1080), ScreenMode.WINDOWED),
            (1920, 1080),
        )

    def test_mode_accepts_value_strings(self):
        self.assertEqual(
            resolve_session_display_size((1920, 1080), "windowed", (640, 480)),
            (640, 480),
        )

    def test_fullscreen_none_display_size_uses_discovered_maximum(self):
        # display_size=None auto-detects: the discovered maximum is used.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(2560, 1440)
        ):
            self.assertEqual(
                resolve_session_display_size(None, ScreenMode.FULLSCREEN),
                (2560, 1440),
            )

    def test_fullscreen_none_display_size_falls_back_when_undetectable(self):
        # display_size=None with no discoverable mode falls back to the given
        # fallback geometry.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=None
        ):
            self.assertEqual(
                resolve_session_display_size(None, ScreenMode.FULLSCREEN, fallback=(1280, 720)),
                (1280, 720),
            )

    def test_fullscreen_none_display_size_default_fallback(self):
        # With no fallback given, a sane headless geometry is used.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=None
        ):
            self.assertEqual(
                resolve_session_display_size(None, ScreenMode.FULLSCREEN),
                (1280, 720),
            )

    def test_windowed_none_display_size_uses_windowed_size(self):
        self.assertEqual(
            resolve_session_display_size(None, ScreenMode.WINDOWED, (1280, 800)),
            (1280, 800),
        )

    def test_windowed_none_display_size_and_no_size_uses_discovery(self):
        # Windowed with neither windowed_size nor display_size falls through to
        # the discovered maximum.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(1024, 768)
        ):
            self.assertEqual(
                resolve_session_display_size(None, ScreenMode.WINDOWED),
                (1024, 768),
            )


def _bootstrap_demo(**overrides):
    from features.config import BOOTSTRAP

    config = dataclasses.replace(BOOTSTRAP, **overrides)

    class Host:
        pass

    host = Host()
    bootstrap(host, config)
    return host


class TestBootstrapScreenSetup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_default_fullscreen_auto_detects_on_dummy_driver(self):
        # display_size=None auto-detects the session maximum; the dummy driver
        # reports (1024, 768), so the session opens there. The 1920x1080 virtual
        # reference is larger, so the GUI scales down to match.
        host = _bootstrap_demo()
        self.assertEqual(host.screen_rect.size, (1024, 768))
        self.assertLess(host.virtual_resolution.scale_factor, 1.0)
        self.assertIs(host.virtual_resolution.aspect_policy, AspectPolicy.EXPAND)

    def test_fullscreen_session_maximum_when_driver_offers_one(self):
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(3840, 2160)
        ):
            host = _bootstrap_demo(virtual_resolution=(1920, 1080))
        self.assertEqual(host.screen_rect.size, (3840, 2160))
        self.assertEqual(host.virtual_resolution.scale_factor, 2.0)
        self.assertEqual(host.virtual_resolution.virtual_size, (1920, 1080))

    def test_fullscreen_declared_display_size_beats_a_larger_display(self):
        # Regression (user report): display_size=(1920, 1080) with fullscreen
        # on a 4K display must open at 1080p. The declared size is exact in
        # both screen modes -- the discovered maximum applies only to
        # display_size=None (auto-detect).
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=(3840, 2160)
        ):
            host = _bootstrap_demo(
                display_size=(1920, 1080),
                virtual_resolution=(1920, 1080),
            )
        self.assertEqual(host.screen_rect.size, (1920, 1080))
        self.assertTrue(host.virtual_resolution.is_identity)

    def test_windowed_mode_uses_physical_window_geometry(self):
        host = _bootstrap_demo(
            fullscreen=False,
            windowed_size=(1280, 800),
            virtual_resolution=(1920, 1080),
        )
        self.assertEqual(host.screen_rect.size, (1280, 800))
        # The window's physical geometry is what the virtual resolution
        # resolves against: EXPAND extends the canvas vertically to fill 16:10.
        vr = host.virtual_resolution
        self.assertEqual(vr.display_size, (1280, 800))
        self.assertEqual(vr.virtual_size, (1920, 1200))
        self.assertAlmostEqual(vr.scale_factor, 1280.0 / 1920.0)
        self.assertEqual(vr.offset, (0, 0))

    def test_windowed_without_size_falls_back_to_display_size(self):
        host = _bootstrap_demo(
            fullscreen=False,
            display_size=(1920, 1080),
            virtual_resolution=(1920, 1080),
        )
        self.assertEqual(host.screen_rect.size, (1920, 1080))
        self.assertTrue(host.virtual_resolution.is_identity)

    def test_authored_layout_parity_windowed_vs_fullscreen(self):
        # The same authored virtual geometry is identical in both modes: the
        # reference region is the minimum guaranteed authoring space, and an
        # authored point round-trips to the same virtual coordinate either way.
        fullscreen = _bootstrap_demo(virtual_resolution=(1920, 1080))
        windowed = _bootstrap_demo(
            fullscreen=False,
            windowed_size=(1280, 800),
            virtual_resolution=(1920, 1080),
        )
        authored = (24, 36)  # e.g. the demo title position, in virtual pixels
        fs_phys = fullscreen.virtual_resolution.virtual_to_physical_point(authored)
        wd_phys = windowed.virtual_resolution.virtual_to_physical_point(authored)
        self.assertNotEqual(fs_phys, wd_phys)  # different physical geometry
        # Both convert back to the authored virtual coordinate.
        self.assertEqual(
            fullscreen.virtual_resolution.physical_to_virtual_point(fs_phys), authored
        )
        self.assertEqual(
            windowed.virtual_resolution.physical_to_virtual_point(wd_phys), authored
        )
        # Both virtual canvases cover the full reference width.
        self.assertEqual(fullscreen.virtual_resolution.virtual_size[0], 1920)
        self.assertEqual(windowed.virtual_resolution.virtual_size[0], 1920)

    def test_fullscreen_flag_overrides_windowed_screen_mode(self):
        # fullscreen=True is the controlling flag: it forces fullscreen even
        # when the legacy screen_mode says WINDOWED. display_size=None then
        # auto-detects the session maximum.
        host = _bootstrap_demo(
            screen_mode=ScreenMode.WINDOWED,
            windowed_size=(1280, 800),
            virtual_resolution=(1920, 1080),
        )
        self.assertEqual(host.screen_rect.size, (1024, 768))

    def test_fullscreen_flag_false_forces_windowed(self):
        # fullscreen=False forces windowed even when screen_mode is FULLSCREEN.
        host = _bootstrap_demo(
            fullscreen=False,
            windowed_size=(1280, 800),
            virtual_resolution=(1920, 1080),
        )
        self.assertEqual(host.screen_rect.size, (1280, 800))

    def test_none_display_size_falls_back_to_virtual_reference_when_undetectable(self):
        # display_size=None with no detectable display falls back to the virtual
        # reference resolution, so the session still resolves a geometry.
        with mock.patch(
            "gui_do.app.display.discover_max_display_size", return_value=None
        ):
            host = _bootstrap_demo(virtual_resolution=(1920, 1080))
        self.assertEqual(host.screen_rect.size, (1920, 1080))
        self.assertTrue(host.virtual_resolution.is_identity)


if __name__ == "__main__":
    unittest.main()
