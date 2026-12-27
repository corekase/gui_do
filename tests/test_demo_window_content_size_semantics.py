import unittest

import pygame

from features.controls_demo.controls_demo_specs import CONTROLS_DEMO_WINDOW_SPEC
from features.life.life_specs import _LIFE_WINDOW_SIZE
from features.main.main_build_helpers import _add_opt_out_test_window
from features.main.main_specs import MAIN_OPT_OUT_TEST_WINDOW_VISIBLE
from features.mandelbrot.mandelbrot_specs import _WINDOW_SIZE as _MANDEL_WINDOW_SIZE


class _RootStub:
    def __init__(self):
        self.added = []

    def add(self, control):
        self.added.append(control)
        return control


class _WindowPresentationStub:
    def __init__(self):
        self.calls = []

    def register_feature_window(self, key, *, feature_attribute_name, **kwargs):
        self.calls.append((key, feature_attribute_name, kwargs))


class _HostStub:
    def __init__(self):
        self.app = type("_App", (), {"theme": None})()
        self.root = _RootStub()
        self.window_presentation = _WindowPresentationStub()


class TestDemoWindowContentSizeSemantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_controls_demo_window_keeps_the_old_systems_footprint(self):
        self.assertEqual("Controls Demo", CONTROLS_DEMO_WINDOW_SPEC.title)
        self.assertEqual((1536, 864), CONTROLS_DEMO_WINDOW_SPEC.size)
        self.assertEqual("controls_demo_window", CONTROLS_DEMO_WINDOW_SPEC.control_id)

    def test_life_window_size_is_content_body_only(self):
        # Coordinates are authored in the feature's 1280x720 reference space,
        # rescaled ~2/3 from the original 1920x1080 values (rounded to even for
        # exact resolution at the profile scales) so the window keeps its
        # original relative size on screen after the profile scales them up.
        expected_width = 6 + 400 + 6
        expected_height = 6 + 400 + 6 + 18 + 6
        self.assertEqual((expected_width, expected_height), _LIFE_WINDOW_SIZE)

    def test_mandelbrot_window_size_is_content_body_only(self):
        btn_w, btn_h, btn_gap = 120, 30, 8
        row_pad = 12
        num_btns = 5
        pad = 10
        canvas_h = 560
        status_h = 20
        canvas_w = num_btns * btn_w + (num_btns - 1) * btn_gap + 2 * row_pad
        expected = (
            pad + canvas_w + pad,
            pad + canvas_h + 8 + btn_h + 6 + status_h + pad,
        )
        self.assertEqual(expected, _MANDEL_WINDOW_SIZE)

    def test_opt_out_test_window_uses_content_size_for_text_body(self):
        host = _HostStub()

        _add_opt_out_test_window(host)

        window = host.opt_out_test_window
        content = window.content_rect()
        label = window.children[0].children[0]

        content_pad = 8
        self.assertEqual(label.rect.width + (content_pad * 2), content.width)
        self.assertEqual(label.rect.height + (content_pad * 2), content.height)
        self.assertEqual(content.left + content_pad, label.rect.left)
        self.assertEqual(content.top + content_pad, label.rect.top)
        self.assertEqual(MAIN_OPT_OUT_TEST_WINDOW_VISIBLE, window.visible)
        self.assertEqual(1, len(host.window_presentation.calls))
        _, _, kwargs = host.window_presentation.calls[0]
        self.assertFalse(kwargs["titlebar_controls"].include_window_hide_image_button)


if __name__ == "__main__":
    unittest.main()
