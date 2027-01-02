"""Tests for resolution-independence bootstrap/config wiring."""
from __future__ import annotations

import dataclasses
import unittest

import pygame

from gui_do import GuiApplication, VirtualResolution, bootstrap
from gui_do.app.virtual_resolution import AspectPolicy
from gui_do.features.runtime.spec_models import HostApplicationBindingSpec
from gui_do.features.runtime.assembly import build_host_application_config
from gui_do.features.runtime.models import HostApplicationConfig


def _binding(**overrides) -> HostApplicationBindingSpec:
    base = {
        "display_size": (1920, 1080),
        "window_title": "test",
        "fonts": {},
        "initial_scene_name": "main",
    }
    base.update(overrides)
    return HostApplicationBindingSpec(**base)


class TestBindingSpecPassThrough(unittest.TestCase):
    def test_default_is_none(self):
        config = build_host_application_config(_binding())
        self.assertIsNone(config.virtual_resolution)

    def test_explicit_reference_passes_through(self):
        config = build_host_application_config(_binding(virtual_resolution=(2560, 1440)))
        self.assertEqual(config.virtual_resolution, (2560, 1440))

    def test_config_field_defaults_to_none(self):
        config = HostApplicationConfig(
            display_size=(800, 600),
            window_title="t",
            fonts={},
            font_role_specs=(),
            cursors=(),
            scene_specs=(),
            feature_specs=(),
            window_specs=(),
            runtime_scene_specs=(),
            action_specs=(),
            static_accessibility_specs=(),
            initial_scene_name="main",
        )
        self.assertIsNone(config.virtual_resolution)


class TestGuiApplicationWiring(unittest.TestCase):
    def test_default_profile_is_identity(self):
        surface = pygame.Surface((800, 600))
        app = GuiApplication(surface)
        self.assertTrue(app.virtual_resolution.is_identity)
        runtime = app._scenes["default"]
        self.assertEqual(runtime.theme.display_scale, 1.0)
        self.assertEqual(runtime.graphics_factory.scale, 1.0)
        self.assertEqual(runtime.theme.fonts.display_scale, 1.0)

    def test_display_scale_reaches_theme_factory_and_fonts(self):
        surface = pygame.Surface((1600, 1200))
        profile = VirtualResolution.for_display((1600, 1200), (800, 600))
        app = GuiApplication(surface, virtual_resolution=profile)
        self.assertEqual(app.virtual_resolution.scale_factor, 2.0)
        runtime = app._scenes["default"]
        self.assertEqual(runtime.theme.display_scale, 2.0)
        self.assertEqual(runtime.graphics_factory.scale, 2.0)
        self.assertEqual(runtime.theme.fonts.display_scale, 2.0)
        # Unresolved fonts render at the display scale (crisp 2x glyphs).
        runtime.theme.fonts.register_role("probe", size=14)
        self.assertEqual(runtime.theme.fonts.font_instance("probe").point_size, 28)

    def test_aspect_policy_flows_through(self):
        surface = pygame.Surface((2560, 1080))
        profile = VirtualResolution.for_display((2560, 1080), (1920, 1080), AspectPolicy.FIT)
        app = GuiApplication(surface, virtual_resolution=profile)
        self.assertEqual(app.virtual_resolution.offset, (320, 0))
        self.assertEqual(app._scenes["default"].theme.display_scale, 1.0)


class TestBootstrapWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_bootstrap_maps_display_onto_reference(self):
        from features.config import BOOTSTRAP

        config = dataclasses.replace(
            BOOTSTRAP, display_size=(3840, 2160), virtual_resolution=(1920, 1080)
        )

        class Host:
            pass

        host = Host()
        bootstrap(host, config)
        self.assertEqual(host.virtual_resolution.scale_factor, 2.0)
        self.assertEqual(host.app.virtual_resolution.scale_factor, 2.0)
        self.assertEqual(host.app.theme.display_scale, 2.0)
        self.assertEqual(host.app.graphics_factory.scale, 2.0)
        # Scene geometry stays in physical space: the screen rect is the display size.
        self.assertEqual(host.screen_rect.size, (3840, 2160))

    def test_bootstrap_without_reference_is_identity(self):
        from features.config import BOOTSTRAP

        config = dataclasses.replace(BOOTSTRAP, virtual_resolution=None)

        class Host:
            pass

        host = Host()
        bootstrap(host, config)
        self.assertTrue(host.virtual_resolution.is_identity)
        self.assertEqual(host.app.theme.display_scale, 1.0)


if __name__ == "__main__":
    unittest.main()
