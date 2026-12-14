"""Frame-cost governor for adaptive animation quality.

The governor watches the real per-frame cost reported by the run loop (update +
draw, excluding idle frame pacing) and lowers the animation render quality when
frames consistently miss the target budget. It raises quality again with a
wider hysteresis band, so a fast machine stays at full quality and a slow one
settles at the level that actually fits its budget.
"""

from __future__ import annotations

from collections import deque
from statistics import mean

from ..graphics.frame_quality import (
    QUALITY_LEVELS,
    QUALITY_SPECS,
    current_animation_quality,
    set_animation_quality,
)


class FrameQualityGovernor:
    """Measure frame cost and select an animation quality level."""

    SAMPLE_WINDOW = 90
    MIN_SAMPLES = 30
    LOWER_OVER_BUDGET_RATIO = 0.20
    HIGH_AVERAGE_FRACTION = 0.90
    RAISE_UNDER_RATIO = 0.05
    RAISE_AVERAGE_FRACTION = 0.55

    def __init__(self, *, target_fps: int = 60, mode: str = "auto") -> None:
        self.target_fps = max(1, int(target_fps))
        self.mode = "auto"
        self._level = 0
        self._samples: deque[float] = deque(maxlen=self.SAMPLE_WINDOW)
        self._cooldown = 0
        self.configure(mode=mode, target_fps=self.target_fps)

    @property
    def frame_budget_ms(self) -> float:
        return 1000.0 / float(self.target_fps)

    @property
    def quality_name(self) -> str:
        return QUALITY_LEVELS[self._level]

    @property
    def quality(self):
        return QUALITY_SPECS[self.quality_name]

    def configure(
        self, *, mode: str | None = None, target_fps: int | None = None
    ) -> None:
        if target_fps is not None:
            self.target_fps = max(1, int(target_fps))
        if mode is not None:
            normalized = str(mode).strip().lower()
            if normalized == "auto":
                self.mode = "auto"
                self._samples.clear()
                self._cooldown = 0
                self._apply_level(0)
            elif normalized in QUALITY_SPECS:
                self.mode = normalized
                self._apply_level(QUALITY_LEVELS.index(normalized))
            else:
                raise ValueError(f"unknown animation quality mode: {mode!r}")

    def _apply_level(self, index: int) -> None:
        self._level = max(0, min(int(index), len(QUALITY_LEVELS) - 1))
        set_animation_quality(QUALITY_LEVELS[self._level])

    def note_frame(self, total_ms: float) -> None:
        """Record one elapsed update+draw frame; auto mode may change quality."""
        if self.mode != "auto":
            return
        try:
            elapsed = max(0.0, float(total_ms))
        except (TypeError, ValueError):
            return
        self._samples.append(elapsed)
        if self._cooldown > 0:
            self._cooldown -= 1
            return
        if len(self._samples) < self.MIN_SAMPLES:
            return

        budget = self.frame_budget_ms
        average = mean(self._samples)
        over_ratio = sum(
            elapsed > budget * 1.05 for elapsed in self._samples
        ) / float(len(self._samples))

        if self._level < len(QUALITY_LEVELS) - 1 and (
            over_ratio >= self.LOWER_OVER_BUDGET_RATIO
            or average > budget * self.HIGH_AVERAGE_FRACTION
        ):
            self._apply_level(self._level + 1)
            self._samples.clear()
            self._cooldown = 30
            return

        if self._level > 0 and (
            over_ratio <= self.RAISE_UNDER_RATIO
            and average < budget * self.RAISE_AVERAGE_FRACTION
        ):
            self._apply_level(self._level - 1)
            self._samples.clear()
            self._cooldown = 60

    def snapshot(self) -> dict[str, object]:
        """Diagnostics for tests/tuning."""
        return {
            "mode": self.mode,
            "quality": current_animation_quality().name,
            "target_fps": self.target_fps,
            "average_ms": (mean(self._samples) if self._samples else 0.0),
            "samples": len(self._samples),
        }
