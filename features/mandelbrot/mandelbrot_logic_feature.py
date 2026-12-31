"""Logic companion for the Mandelbrot demo feature."""

from __future__ import annotations

from time import perf_counter
from typing import cast

from pygame import Rect
from gui_do import LogicFeature


class MandelbrotLogicFeature(LogicFeature):
    """Domain logic provider for Mandelbrot pixel and algorithm calculations."""

    RECURSIVE_LEAF_SPAN = 8
    ITERATIVE_TARGET_SLICE_MS = 1.5
    ITERATIVE_MIN_CHUNK = 24
    ITERATIVE_MAX_CHUNK = 192

    def __init__(self, name: str = "mandelbrot_logic_primary", *, scene_name: str = "main") -> None:
        super().__init__(name, scene_name=scene_name)
        self.mandel_cols = (
            (66, 30, 15), (25, 7, 26), (9, 1, 47), (4, 4, 73),
            (0, 7, 100), (12, 44, 138), (24, 82, 177), (57, 125, 209),
            (134, 181, 229), (211, 236, 248), (241, 233, 191), (248, 201, 95),
            (255, 170, 0), (204, 128, 0), (153, 87, 0), (106, 52, 3),
        )
        self.max_iter = 48

    def bind_runtime(self, _host: object) -> None:
        feature_manager = getattr(self, "_feature_manager", None)
        if feature_manager is not None:
            feature_manager.register_runnable(self.name, "iterative_task", self.run_iterative_task)
            feature_manager.register_runnable(self.name, "recursive_task", self.run_recursive_task)

    def mandel_col(self, k: int) -> tuple[int, int, int]:
        if k >= self.max_iter - 1:
            return (0, 0, 0)
        return self.mandel_cols[k % len(self.mandel_cols)]

    @staticmethod
    def mandel_viewport(width: int, height: int) -> tuple[complex, float]:
        center = -0.7 + 0.0j
        extent = 2.5 + 2.5j
        scale = max((extent / width).real, (extent / height).imag)
        return center, scale

    def mandel_pixel(self, px: int, py: int, width: int, height: int, center: complex, scale: float) -> int:
        c = center + (px - width // 2 + (py - height // 2) * 1j) * scale
        z = 0j
        for k in range(self.max_iter):
            z = z * z + c
            if (z * z.conjugate()).real > 4.0:
                return k
        return self.max_iter - 1

    def run_iterative_task(self, scheduler: object, task_id: str, params: dict[str, object]) -> None:
        size = params["size"]
        assert isinstance(size, tuple) and len(size) == 2
        width, height = int(size[0]), int(size[1])
        center = cast(complex, params["center"])
        scale = cast(float, params["scale"])
        chunk_width = max(self.ITERATIVE_MIN_CHUNK, min(self.ITERATIVE_MAX_CHUNK, max(1, width // 8)))
        target_ms = max(0.25, float(self.ITERATIVE_TARGET_SLICE_MS))
        for y in range(height):
            x = 0
            while x < width:
                x_end = min(width, x + chunk_width)
                slice_start = perf_counter()
                row = [self.mandel_pixel(xx, y, width, height, center, scale) for xx in range(x, x_end)]
                getattr(scheduler, "send_message")(task_id, (y, x, row))
                slice_elapsed_ms = (perf_counter() - slice_start) * 1000.0
                if slice_elapsed_ms > target_ms and chunk_width > self.ITERATIVE_MIN_CHUNK:
                    chunk_width = max(self.ITERATIVE_MIN_CHUNK, int(chunk_width * 0.75))
                elif slice_elapsed_ms < (target_ms * 0.5) and chunk_width < self.ITERATIVE_MAX_CHUNK:
                    chunk_width = min(self.ITERATIVE_MAX_CHUNK, int(chunk_width * 1.25))
                x = x_end

    def _recursive_fill(self, scheduler: object, task_id: str, x: int, y: int, w: int, h: int, width: int, height: int, center: complex, scale: float) -> None:
        if w <= 0 or h <= 0:
            return
        if w <= self.RECURSIVE_LEAF_SPAN or h <= self.RECURSIVE_LEAF_SPAN:
            values = []
            first_value = None
            uniform = True
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    value = self.mandel_pixel(xx, yy, width, height, center, scale)
                    values.append(value)
                    if first_value is None:
                        first_value = value
                    elif value != first_value:
                        uniform = False
            if uniform and first_value is not None:
                getattr(scheduler, "send_message")(task_id, (x, y, w, h, int(first_value)))
            else:
                getattr(scheduler, "send_message")(task_id, (x, y, w, h, values))
            return
        hw = w // 2
        hh = h // 2
        self._recursive_fill(scheduler, task_id, x, y, hw, hh, width, height, center, scale)
        self._recursive_fill(scheduler, task_id, x + hw, y, w - hw, hh, width, height, center, scale)
        self._recursive_fill(scheduler, task_id, x, y + hh, hw, h - hh, width, height, center, scale)
        self._recursive_fill(scheduler, task_id, x + hw, y + hh, w - hw, h - hh, width, height, center, scale)

    def run_recursive_task(self, scheduler: object, task_id: str, params: dict[str, object]) -> None:
        size = params["size"]
        assert isinstance(size, tuple) and len(size) == 2
        width, height = int(size[0]), int(size[1])
        center = cast(complex, params["center"])
        scale = cast(float, params["scale"])
        rect_param = params.get("rect")
        # Launchers pass a pygame.Rect (not a tuple); accept both so a quadrant
        # rect is honoured instead of silently falling back to the full canvas.
        rect = Rect(rect_param) if isinstance(rect_param, (Rect, tuple)) else Rect(0, 0, width, height)
        self._recursive_fill(scheduler, task_id, rect.x, rect.y, rect.width, rect.height, width, height, center, scale)


__all__ = ["MandelbrotLogicFeature"]
