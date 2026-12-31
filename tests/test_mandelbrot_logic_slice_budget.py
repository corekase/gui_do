import unittest

from pygame import Rect

from features.mandelbrot.mandelbrot_logic_feature import MandelbrotLogicFeature
from features.mandelbrot.mandelbrot_specs import MANDEL_TASK_ID_ITERATIVE, MANDEL_TASK_ID_RECURSIVE


class _StubScheduler:
    def __init__(self):
        self.messages = []

    def send_message(self, task_id, payload):
        self.messages.append((task_id, payload))


class MandelbrotLogicSliceBudgetTests(unittest.TestCase):
    def test_iterative_task_emits_chunked_payloads(self):
        logic = MandelbrotLogicFeature()
        logic.ITERATIVE_MIN_CHUNK = 8
        logic.ITERATIVE_MAX_CHUNK = 8
        scheduler = _StubScheduler()

        logic.run_iterative_task(
            scheduler,
            MANDEL_TASK_ID_ITERATIVE,
            {"size": (24, 1), "center": -0.7 + 0.0j, "scale": 0.01},
        )

        payloads = [payload for task_id, payload in scheduler.messages if task_id == MANDEL_TASK_ID_ITERATIVE]
        self.assertEqual(3, len(payloads))
        self.assertEqual((0, 0), payloads[0][:2])
        self.assertEqual((0, 8), payloads[1][:2])
        self.assertEqual((0, 16), payloads[2][:2])
        self.assertEqual(8, len(payloads[0][2]))

    def test_recursive_leaf_sends_scalar_for_uniform_tile(self):
        logic = MandelbrotLogicFeature()
        scheduler = _StubScheduler()

        logic.run_recursive_task(
            scheduler,
            MANDEL_TASK_ID_RECURSIVE,
            {
                "size": (8, 8),
                "center": 3.0 + 3.0j,
                "scale": 0.05,
                "rect": Rect(0, 0, 8, 8),
            },
        )

        self.assertEqual(1, len(scheduler.messages))
        payload = scheduler.messages[0][1]
        self.assertEqual((0, 0, 8, 8), payload[:4])
        self.assertIsInstance(payload[4], int)

    def test_recursive_task_confines_leaves_to_quadrant_rect(self):
        # Regression: the '1M 4Tasks' split runs four recursive tasks that each
        # pass a distinct quadrant Rect. run_recursive_task must confine its
        # leaves to that rect. When it treated the pygame.Rect param as a non-
        # tuple and fell back to the full canvas, all four tasks rendered the
        # whole area -- 4x the work of the single recursive task, slower despite
        # drawing the same image.
        logic = MandelbrotLogicFeature()
        scheduler = _StubScheduler()
        width, height = 32, 32
        half_w, half_h = width // 2, height // 2
        # bottom-right quadrant: its min corner (half_w, half_h) is not the
        # origin, so a full-canvas render is distinguishable from a quadrant one.
        quadrant = Rect(half_w, half_h, width - half_w, height - half_h)
        logic.run_recursive_task(
            scheduler,
            "Task 4",
            {
                "size": (width, height),
                "center": -0.7 + 0.0j,
                "scale": 0.05,
                "rect": Rect(quadrant),
            },
        )
        self.assertTrue(scheduler.messages, "quadrant task emitted no leaves")
        for _task_id, payload in scheduler.messages:
            x0, y0, leaf_w, leaf_h, _values = payload
            self.assertGreaterEqual(x0, half_w, "leaf escaped the quadrant's left edge")
            self.assertGreaterEqual(y0, half_h, "leaf escaped the quadrant's top edge")
            self.assertLessEqual(x0 + leaf_w, width, "leaf escaped the quadrant's right edge")
            self.assertLessEqual(y0 + leaf_h, height, "leaf escaped the quadrant's bottom edge")
        # the leaves must tile the quadrant, not merely stay inside it
        x0s = [p[0] for _t, p in scheduler.messages]
        y0s = [p[1] for _t, p in scheduler.messages]
        x1s = [p[0] + p[2] for _t, p in scheduler.messages]
        y1s = [p[1] + p[3] for _t, p in scheduler.messages]
        self.assertEqual(
            quadrant,
            Rect(min(x0s), min(y0s), max(x1s) - min(x0s), max(y1s) - min(y0s)),
        )


if __name__ == "__main__":
    unittest.main()
