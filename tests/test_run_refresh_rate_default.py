"""``run()`` defaults ``target_fps`` to the monitor's refresh rate.

The demo entrypoint calls ``app.run()`` with no parameters, so the frame loop must
pace itself at the display's actual refresh rate instead of a hardcoded default.
An explicit ``target_fps`` keyword still overrides the detection, and the resolved
value is what reaches ``_run_loop`` (and the nonfatal-error report).
"""

from __future__ import annotations

import unittest
from types import MethodType
from unittest.mock import patch

import pygame

from gui_do.app.display import DEFAULT_DISPLAY_REFRESH_RATE, detect_display_refresh_rate
from gui_do.app.gui_application import GuiApplication


class TestDetectDisplayRefreshRate(unittest.TestCase):
    def setUp(self) -> None:
        pygame.init()
        self._real_current = pygame.display.get_current_refresh_rate
        self._real_desktop = pygame.display.get_desktop_refresh_rates

    def tearDown(self) -> None:
        pygame.display.get_current_refresh_rate = self._real_current
        pygame.display.get_desktop_refresh_rates = self._real_desktop

    def test_window_rate_is_preferred(self) -> None:
        pygame.display.get_current_refresh_rate = lambda: 144
        pygame.display.get_desktop_refresh_rates = lambda: [60]
        self.assertEqual(144, detect_display_refresh_rate())

    def test_unknown_window_rate_falls_back_to_desktop_rates(self) -> None:
        pygame.display.get_current_refresh_rate = lambda: 0
        pygame.display.get_desktop_refresh_rates = lambda: [0, 165]
        self.assertEqual(165, detect_display_refresh_rate())

    def test_no_open_window_falls_back_to_desktop_rates(self) -> None:
        def _raise():
            raise pygame.error("No open window")

        pygame.display.get_current_refresh_rate = _raise
        pygame.display.get_desktop_refresh_rates = lambda: [120]
        self.assertEqual(120, detect_display_refresh_rate())

    def test_nothing_determinable_uses_the_fallback(self) -> None:
        def _raise():
            raise pygame.error("no video")

        pygame.display.get_current_refresh_rate = _raise
        pygame.display.get_desktop_refresh_rates = _raise
        self.assertEqual(DEFAULT_DISPLAY_REFRESH_RATE, detect_display_refresh_rate())
        self.assertEqual(90, detect_display_refresh_rate(fallback=90))


class TestRunDefaultsToRefreshRate(unittest.TestCase):
    def setUp(self) -> None:
        pygame.init()
        self._real_current = pygame.display.get_current_refresh_rate
        self._real_desktop = pygame.display.get_desktop_refresh_rates

    def tearDown(self) -> None:
        pygame.display.get_current_refresh_rate = self._real_current
        pygame.display.get_desktop_refresh_rates = self._real_desktop

    def _stub_app(self, recorded: list[int]):
        app = GuiApplication.__new__(GuiApplication)

        def _run(self, target_fps=60, max_frames=None):
            _ = max_frames
            recorded.append(int(target_fps))
            return 0

        app._run_loop = MethodType(_run, app)
        return app

    def test_run_without_target_fps_uses_detected_refresh_rate(self) -> None:
        pygame.display.get_current_refresh_rate = lambda: 144
        pygame.display.get_desktop_refresh_rates = lambda: [60]
        recorded: list[int] = []
        app = self._stub_app(recorded)
        with patch("gui_do.app.gui_application.pygame.quit"), self.assertRaises(SystemExit) as ctx:
            app.run()
        self.assertEqual(0, ctx.exception.code)
        self.assertEqual([144], recorded)

    def test_explicit_target_fps_overrides_detection(self) -> None:
        pygame.display.get_current_refresh_rate = lambda: 144
        recorded: list[int] = []
        app = self._stub_app(recorded)
        with patch("gui_do.app.gui_application.pygame.quit"), self.assertRaises(SystemExit) as ctx:
            app.run(target_fps=90)
        self.assertEqual(0, ctx.exception.code)
        self.assertEqual([90], recorded)

    def test_run_reports_resolved_fps_in_error_details(self) -> None:
        pygame.display.get_current_refresh_rate = lambda: 0
        pygame.display.get_desktop_refresh_rates = lambda: [0]
        recorded: list[int] = []
        app = self._stub_app(recorded)

        def _boom(self, target_fps=60, max_frames=None):
            _ = max_frames
            recorded.append(int(target_fps))
            raise ValueError("boom")

        app._run_loop = MethodType(_boom, app)
        with (
            patch("gui_do.app.gui_application.pygame.quit"),
            patch("gui_do.app.gui_application.report_nonfatal_error") as report_mock,
            self.assertRaises(SystemExit) as ctx,
        ):
            app.run()
        self.assertEqual(1, ctx.exception.code)
        self.assertEqual([DEFAULT_DISPLAY_REFRESH_RATE], recorded)
        self.assertEqual(
            {"target_fps": DEFAULT_DISPLAY_REFRESH_RATE},
            report_mock.call_args.kwargs.get("details"),
        )


if __name__ == "__main__":
    unittest.main()
