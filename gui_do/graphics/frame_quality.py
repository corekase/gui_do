"""Adaptive animation render quality.

Windows that are mid-tween are drawn from a cached canvas and smoothscaled to
the live display rect. On slower machines that per-frame work is the dominant
cost. This module exposes a small, process-wide quality policy that the render
path can follow during animations only:

* ``full``     -- redraw the reference canvas every frame at full resolution
                  with smooth interpolation.
* ``balanced`` -- redraw every other frame at slightly reduced resolution.
* ``low``      -- redraw every third frame at reduced resolution with nearest
                  interpolation.

The settled native draw path always runs at full quality; only in-flight
animations are downgraded. A frame counter lets the buffered path reuse its
canvas on skipped content-redraw frames while positions/scales still update.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AnimationQualitySpec:
    name: str
    smooth_scale: bool
    buffer_redraw_divisor: int
    buffer_scale: float
    freeze_target_phase: bool = False


QUALITY_SPECS: dict[str, AnimationQualitySpec] = {
    "full": AnimationQualitySpec(
        name="full",
        smooth_scale=True,
        buffer_redraw_divisor=1,
        buffer_scale=1.0,
        freeze_target_phase=False,
    ),
    "balanced": AnimationQualitySpec(
        name="balanced",
        smooth_scale=True,
        buffer_redraw_divisor=2,
        buffer_scale=0.85,
        freeze_target_phase=True,
    ),
    "low": AnimationQualitySpec(
        name="low",
        smooth_scale=False,
        buffer_redraw_divisor=3,
        buffer_scale=0.7,
        freeze_target_phase=True,
    ),
}

QUALITY_LEVELS: tuple[str, ...] = ("full", "balanced", "low")

_current: AnimationQualitySpec = QUALITY_SPECS["full"]
_frame_serial: int = 0


def current_animation_quality() -> AnimationQualitySpec:
    """Return the quality policy for in-flight window animations."""
    return _current


def set_animation_quality(name: str) -> AnimationQualitySpec:
    """Select a quality level (``full``, ``balanced`` or ``low``)."""
    spec = QUALITY_SPECS.get(str(name).strip().lower())
    if spec is None:
        raise ValueError(f"unknown animation quality: {name!r}")
    global _current
    _current = spec
    return spec


def reset_animation_quality() -> None:
    global _current
    _current = QUALITY_SPECS["full"]


def begin_animation_frame() -> int:
    """Advance the animation frame serial; returns the new serial."""
    global _frame_serial
    _frame_serial += 1
    return _frame_serial


def animation_frame_serial() -> int:
    return _frame_serial
