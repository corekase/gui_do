"""``create_display`` must degrade on a host whose video driver cannot honour the request.

CI runs with ``SDL_VIDEODRIVER=dummy`` on a bare runner, which has no renderer: the
accelerated ``FULLSCREEN | SCALED`` + vsync request fails *and* the no-vsync retry fails
with it. ``create_display`` used to raise there, so every test that bootstrapped the real
demo errored; it now drops one presentation request at a time and finally hands back an
offscreen surface.
"""

from __future__ import annotations

import unittest
import warnings

import pygame

from gui_do.app.display import create_display


class TestDisplayDegradesOnHeadlessDrivers(unittest.TestCase):
    def setUp(self) -> None:
        pygame.init()
        self._real_set_mode = pygame.display.set_mode
        self._real_get_driver = pygame.display.get_driver

    def tearDown(self) -> None:
        pygame.display.set_mode = self._real_set_mode
        pygame.display.get_driver = self._real_get_driver

    def _refuse(self, *, flags_only: bool = True, refuse_everything: bool = False) -> list[tuple[int, int]]:
        """Install a driver stub that records what was asked for and refuses it."""

        calls: list[tuple[int, int]] = []
        real = self._real_set_mode

        def refusing(size, flags=0, vsync=0, **kwargs):
            calls.append((int(flags), int(vsync)))
            if refuse_everything or flags or vsync:
                raise pygame.error("failed to create renderer")
            return real(size)

        pygame.display.set_mode = refusing
        return calls

    def test_healthy_driver_is_used_as_requested(self) -> None:
        """A driver that accepts the request gets it verbatim, with no warning.

        The stub is installed explicitly: the ambient driver (CI uses SDL's dummy) may
        legitimately refuse the accelerated request, and this case must not depend on it.
        """

        calls: list[tuple[int, int]] = []
        real = self._real_set_mode

        def permissive(size, flags=0, vsync=0, **kwargs):
            calls.append((int(flags), int(vsync)))
            return real(size)

        pygame.display.set_mode = permissive
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            surface = create_display((320, 240))
        self.assertIsNotNone(surface)
        self.assertEqual(surface.get_size(), (320, 240))
        self.assertEqual(len(calls), 1, f"the healthy driver was retried: {calls}")
        self.assertNotEqual(calls[0], (0, 0), "the requested presentation was not passed through")
        self.assertEqual(
            [w for w in caught if issubclass(w.category, RuntimeWarning)],
            [],
            "a driver that honours the request must not warn",
        )

    def test_renderer_less_driver_falls_back_instead_of_raising(self) -> None:
        calls = self._refuse()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            surface = create_display((1920, 1080))
        self.assertIsNotNone(surface, "create_display raised on a renderer-less driver")
        self.assertEqual(surface.get_size(), (1920, 1080))
        self.assertGreaterEqual(len(calls), 2, "no fallback was attempted")
        self.assertEqual(calls[-1], (0, 0), "the last attempt was not the plain flagless request")
        self.assertTrue(
            any(issubclass(w.category, RuntimeWarning) for w in caught),
            "degrading silently hides a real driver problem",
        )

    def test_real_driver_that_clamps_the_request_is_used_as_given(self) -> None:
        """A small monitor hands back its own size: that is what the user sees."""

        real = self._real_set_mode
        pygame.display.set_mode = lambda size, flags=0, vsync=0, **kw: real((1024, 768))
        pygame.display.get_driver = lambda: "x11"
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                surface = create_display((1920, 1080))
        finally:
            pygame.display.get_driver = self._real_get_driver
        self.assertEqual(
            surface.get_size(),
            (1024, 768),
            "a real device's size must be used, not replaced by an offscreen surface",
        )
        self.assertTrue(any(issubclass(w.category, RuntimeWarning) for w in caught))

    def test_headless_driver_that_clamps_gets_the_requested_size(self) -> None:
        """The dummy driver's default size would silently break every layout input."""

        real = self._real_set_mode
        pygame.display.set_mode = lambda size, flags=0, vsync=0, **kw: real((1024, 768))
        pygame.display.get_driver = lambda: "dummy"
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                surface = create_display((1920, 1080))
        finally:
            pygame.display.get_driver = self._real_get_driver
        self.assertEqual(surface.get_size(), (1920, 1080))
        self.assertTrue(any(issubclass(w.category, RuntimeWarning) for w in caught))

    def test_no_video_driver_at_all_returns_an_offscreen_surface(self) -> None:
        self._refuse(refuse_everything=True)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            surface = create_display((640, 480))
        self.assertEqual(surface.get_size(), (640, 480))
        self.assertTrue(any(issubclass(w.category, RuntimeWarning) for w in caught))


if __name__ == "__main__":
    unittest.main()
