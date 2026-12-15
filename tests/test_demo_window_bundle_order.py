import unittest

from features.config import BOOTSTRAP


class TestDemoWindowBundleOrder(unittest.TestCase):
    def test_main_scene_window_bundle_order_lists_controls_demo_first(self):
        self.assertEqual(
            ["controls_demo", "life", "mandel"],
            [spec.key for spec in BOOTSTRAP.window_specs],
        )

    def test_all_demo_windows_use_the_same_fade_effect(self):
        for spec in BOOTSTRAP.window_specs:
            effects = getattr(spec, "window_effects", None) or {}
            if isinstance(effects, dict):
                hide_show = bool(effects.get("hide_show_enabled", False))
                grow_shrink = bool(effects.get("grow_shrink_enabled", False))
            else:
                hide_show = bool(getattr(effects, "hide_show_enabled", False))
                grow_shrink = bool(getattr(effects, "grow_shrink_enabled", False))
            self.assertTrue(hide_show, f"{spec.key} must fade like the other windows")
            self.assertFalse(grow_shrink, f"{spec.key} must not use grow/shrink")


if __name__ == "__main__":
    unittest.main()
