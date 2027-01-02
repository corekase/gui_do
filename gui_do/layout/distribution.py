"""Exact integer distribution for layout engines.

Layout engines split a container's space among N participants — grid ``fr``
tracks, flex grow/shrink shares, justify gaps, column and row splits.
Per-participant truncation (``int(share)`` or ``total // n``) silently drops
the remainder: three ``1fr`` tracks over 100 px become 33/33/33 = 99, one
pixel never reaches a track, and nested splits accumulate the loss.

:func:`distribute` is the single authority for these splits.  It computes
exact float proportions and snaps them with the largest-remainder method, so
the parts sum to *total* exactly and no participant deviates from its fair
share by more than one pixel.  Ties break by index order, reproducing the
historical :func:`~gui_do.features.scene.layout_geometry.partition_rects` convention
(the earliest slots take the extra pixel) and keeping even-split geometry
byte-identical.
"""
from __future__ import annotations

from collections.abc import Sequence

__all__ = ["distribute"]


def distribute(total: int, weights: Sequence[float]) -> list[int]:
    """Split *total* pixels into integer parts proportional to *weights*.

    Largest-remainder method: each part floors its exact proportion and the
    leftover pixels go to the largest fractional parts, ties broken by index
    order.  The result sums to ``total`` exactly for ``total >= 0``.

    A zero weight receives nothing; if every weight is zero the split is all
    zeros.  A negative *total* is treated as zero.
    """
    n = len(weights)
    if n == 0:
        return []
    total = max(0, int(total))
    parts = [0] * n
    positive = [i for i in range(n) if float(weights[i]) > 0.0]
    if not positive or total == 0:
        return parts
    weight_sum = sum(float(weights[i]) for i in positive)
    exact = [float(weights[i]) * total / weight_sum for i in positive]
    fracs: dict[int, float] = {}
    for i, value in zip(positive, exact):
        parts[i] = int(value)
        fracs[i] = value - parts[i]
    remainder = total - sum(parts)
    if remainder > 0:
        # Largest fractional part first; index order breaks ties so equal
        # weights give the earliest slots the extra pixel.
        order = sorted(positive, key=lambda i: (-fracs[i], i))
        for i in order[:remainder]:
            parts[i] += 1
    return parts
