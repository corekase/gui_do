"""Resolution independence: the single authority mapping virtual to physical space.

Features author geometry against a **reference virtual resolution** (e.g.
1920x1080). At runtime the display may be any size (1080p, 4K, ...); this class
computes the one scale factor (and letterbox offset) that maps virtual authoring
coordinates onto physical display pixels, so the same layout renders at any
resolution with finer or coarser detail.

Two coordinate spaces exist:

* **virtual space** — authoring coordinates features and specs are written in;
* **physical space** — real display pixels: events, hit-testing and the final
  surface all live here.

Every virtual<->physical conversion goes through :class:`VirtualResolution`
(and, for drawing primitives, :class:`gui_do.graphics.virtual_canvas.VirtualCanvas`).
Nothing else may apply a scale factor by hand; doing so is how conversions end
up duplicated and inconsistent across layout, pointer and drawing paths.

Window render zoom is a separate, composing mechanism: a window's ``zoom``
rides on top of the display scale through the theme/factory scale channels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from pygame import Rect

Point = tuple[int, int]
Size = tuple[int, int]

_IDENTITY_EPS = 1e-6


class AspectPolicy(str, Enum):
    """How virtual and display aspect ratios are reconciled.

    ``EXPAND`` (default) fills the display: one uniform scale factor (the
    smaller of the per-axis ratios) and the virtual canvas extended on the
    axis with surplus aspect, so the virtual space covers the physical
    geometry exactly — no letterbox bars, no distortion. The reference
    resolution is the minimum guaranteed authoring region anchored at the
    canvas origin.
    ``FIT`` keeps proportions and letterboxes the remainder with a centered
    offset.
    ``STRETCH`` fills the display with per-axis scaling, distorting aspect.
    """

    FIT = "fit"
    STRETCH = "stretch"
    EXPAND = "expand"


@dataclass(frozen=True)
class VirtualResolution:
    """The one virtual->physical transform of a running display.

    ``reference_size`` is the virtual resolution features are authored
    against; ``display_size`` is the real surface size. ``scale_x``/``scale_y``
    and ``offset`` are derived in ``__post_init__`` and never set by callers.
    """

    reference_size: Size = (1920, 1080)
    display_size: Size = (1920, 1080)
    aspect_policy: AspectPolicy = AspectPolicy.EXPAND

    scale_x: float = field(init=False)
    scale_y: float = field(init=False)
    offset: Point = field(init=False)

    def __post_init__(self) -> None:
        ref = (max(1, int(self.reference_size[0])), max(1, int(self.reference_size[1])))
        disp = (max(1, int(self.display_size[0])), max(1, int(self.display_size[1])))
        object.__setattr__(self, "reference_size", ref)
        object.__setattr__(self, "display_size", disp)
        ratio_x = disp[0] / ref[0]
        ratio_y = disp[1] / ref[1]
        policy = AspectPolicy(self.aspect_policy)
        if policy is AspectPolicy.STRETCH:
            scale_x = ratio_x
            scale_y = ratio_y
            offset = (0, 0)
        elif policy is AspectPolicy.EXPAND:
            # Uniform scale so the reference always fits; the virtual canvas
            # is extended on the surplus axis (see ``virtual_size``) so it
            # fills the display exactly — no letterbox offset.
            uniform = min(ratio_x, ratio_y)
            scale_x = uniform
            scale_y = uniform
            offset = (0, 0)
        else:
            uniform = min(ratio_x, ratio_y)
            scale_x = uniform
            scale_y = uniform
            content_w = round(ref[0] * scale_x)
            content_h = round(ref[1] * scale_y)
            offset = (
                max(0, (disp[0] - content_w) // 2),
                max(0, (disp[1] - content_h) // 2),
            )
        object.__setattr__(self, "scale_x", scale_x)
        object.__setattr__(self, "scale_y", scale_y)
        object.__setattr__(self, "offset", offset)

    @classmethod
    def for_display(
        cls,
        display_size: Size,
        reference_size: Size | None = None,
        aspect_policy: AspectPolicy = AspectPolicy.EXPAND,
    ) -> VirtualResolution:
        """Profile for a real display; ``reference_size`` defaults to the display size.

        With no explicit reference the profile is the identity: authoring space
        equals physical pixels, which is today's behavior.
        """
        if reference_size is None:
            ref_x, ref_y = display_size
        else:
            ref_x, ref_y = reference_size
        disp_x, disp_y = display_size
        return cls(
            reference_size=(ref_x, ref_y),
            display_size=(disp_x, disp_y),
            aspect_policy=aspect_policy,
        )

    @property
    def scale_factor(self) -> float:
        """The overall (uniform) scaling factor of this profile.

        Under ``FIT`` this is the one scale applied on both axes; under
        ``STRETCH`` it is the smaller per-axis ratio, the conservative factor
        for axis-independent metrics (chrome thickness, font sizes).
        """
        return min(self.scale_x, self.scale_y)

    @property
    def reference_aspect(self) -> float:
        """Aspect ratio of the virtual authoring canvas."""
        ref_w, ref_h = self.reference_size
        return ref_w / ref_h

    @property
    def is_identity(self) -> bool:
        return (
            abs(self.scale_x - 1.0) < _IDENTITY_EPS
            and abs(self.scale_y - 1.0) < _IDENTITY_EPS
            and self.offset == (0, 0)
        )

    @property
    def virtual_size(self) -> Point:
        """The virtual canvas extent in virtual pixels.

        Under FIT/STRETCH this equals ``reference_size``. Under EXPAND the
        canvas is extended on the axis with surplus aspect so it fills the
        display exactly, so this is ``>= reference_size`` on both axes.
        """
        if AspectPolicy(self.aspect_policy) is AspectPolicy.EXPAND:
            return (
                max(self.reference_size[0], round(self.display_size[0] / self.scale_x)),
                max(self.reference_size[1], round(self.display_size[1] / self.scale_y)),
            )
        return self.reference_size

    @property
    def content_rect(self) -> Rect:
        """Physical rect occupied by the virtual canvas (letterbox bars excluded).

        Under EXPAND the canvas fills the display, so this is the full
        display rect.
        """
        if AspectPolicy(self.aspect_policy) is AspectPolicy.EXPAND:
            return Rect(0, 0, self.display_size[0], self.display_size[1])
        x, y = self.offset
        return Rect(x, y, round(self.reference_size[0] * self.scale_x), round(self.reference_size[1] * self.scale_y))

    def resolve(self, pixels: float) -> int:
        """Resolve one axis-independent design metric (chrome, border, font size).

        Uses the uniform :attr:`scale_factor` so thicknesses never distort,
        with a floor of 1 physical pixel.
        """
        return max(1, round(float(pixels) * self.scale_factor))

    def virtual_to_physical_point(self, point: Point) -> Point:
        if self.is_identity:
            return (int(point[0]), int(point[1]))
        ox, oy = self.offset
        return (
            round(ox + point[0] * self.scale_x),
            round(oy + point[1] * self.scale_y),
        )

    def physical_to_virtual_point(self, point: Point) -> Point:
        if self.is_identity:
            return (int(point[0]), int(point[1]))
        ox, oy = self.offset
        return (
            round((point[0] - ox) / self.scale_x),
            round((point[1] - oy) / self.scale_y),
        )

    def virtual_to_physical_delta(self, delta: Point) -> Point:
        if self.is_identity:
            return (int(delta[0]), int(delta[1]))
        return (round(delta[0] * self.scale_x), round(delta[1] * self.scale_y))

    def physical_to_virtual_delta(self, delta: Point) -> Point:
        if self.is_identity:
            return (int(delta[0]), int(delta[1]))
        return (round(delta[0] / self.scale_x), round(delta[1] / self.scale_y))

    def virtual_to_physical_size(self, size: Size) -> Size:
        if self.is_identity:
            return (int(size[0]), int(size[1]))
        return (
            max(1, round(size[0] * self.scale_x)),
            max(1, round(size[1] * self.scale_y)),
        )

    def physical_to_virtual_size(self, size: Size) -> Size:
        if self.is_identity:
            return (int(size[0]), int(size[1]))
        return (
            max(1, round(size[0] / self.scale_x)),
            max(1, round(size[1] / self.scale_y)),
        )

    def virtual_to_physical_rect(self, rect: Rect) -> Rect:
        if self.is_identity:
            return Rect(rect)
        x, y = self.virtual_to_physical_point((rect.x, rect.y))
        width, height = self.virtual_to_physical_size((rect.width, rect.height))
        return Rect(x, y, width, height)

    def physical_to_virtual_rect(self, rect: Rect) -> Rect:
        if self.is_identity:
            return Rect(rect)
        x, y = self.physical_to_virtual_point((rect.x, rect.y))
        width, height = self.physical_to_virtual_size((rect.width, rect.height))
        return Rect(x, y, width, height)


#: Identity profile: authoring space equals physical pixels. Used when no
#: virtual resolution is configured (today's behavior) so call sites can
#: resolve unconditionally without branching.
IDENTITY = VirtualResolution(reference_size=(1, 1), display_size=(1, 1))


def virtual_resolution_for(owner: object) -> VirtualResolution:
    """Return the :class:`VirtualResolution` owned by ``owner``.

    ``owner`` is usually a feature host or the app; the host-level profile
    (set during bootstrap) wins, falling back to ``owner.app`` and finally to
    :data:`IDENTITY` so callers never need an explicit None check.
    """
    profile = getattr(owner, "virtual_resolution", None)
    if isinstance(profile, VirtualResolution):
        return profile
    app = getattr(owner, "app", None)
    if app is not None:
        profile = getattr(app, "virtual_resolution", None)
        if isinstance(profile, VirtualResolution):
            return profile
    return IDENTITY


def resolve_virtual_size(owner: object, size: Size) -> Size:
    """Resolve a virtual authoring size to physical display pixels."""
    return virtual_resolution_for(owner).virtual_to_physical_size(size)


def resolve_virtual_point(owner: object, point: Point) -> Point:
    """Resolve a virtual authoring point to physical display pixels."""
    return virtual_resolution_for(owner).virtual_to_physical_point(point)


def resolve_virtual_metric(owner: object, value: float) -> int:
    """Resolve one virtual authoring metric (thickness, padding, font size).

    Uses :meth:`VirtualResolution.resolve`, which floors at 1 physical pixel;
    appropriate for sizes and thicknesses that must never collapse.
    """
    return virtual_resolution_for(owner).resolve(value)


def resolve_virtual_offset(owner: object, value: float) -> int:
    """Resolve a virtual authoring offset (position, spacing) with no pixel floor.

    Offsets such as slot padding or spacing may legitimately be zero, so this
    resolver scales without clamping. Under the identity profile it is an
    exact pass-through for integer values.
    """
    return round(float(value) * virtual_resolution_for(owner).scale_factor)
