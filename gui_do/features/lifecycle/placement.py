"""Control placement seam: placement spec, placement helpers, registry, group labels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...controls.display.label_control import LabelControl
from .models import PlacedControl

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pygame import Rect

    from ...controls.base.ui_node import ControlContainer, UiNode

@dataclass(frozen=True, slots=True)
class ControlPlacementSpec:
    """Declarative placement metadata for a single control."""

    name: str
    control: UiNode
    control_rect: Rect
    focusable: bool | None = None
    labeled: bool = True
    label_text: str = ""
    label_font_role: str = "body"
    control_font_role: str = "body"
    accessibility_role: str | None = None
    accessibility_label: str | None = None
    column_index: int = 0
    row_index: int = 0
    #: Label band metrics the slot was sized with. The placement slices the slot
    #: rect with these, so they must match the slot-height function that sized
    #: it — a scene-level slot resolved for a high-resolution display reserves a
    #: taller label band than the design default, and slicing with the default
    #: leaves the label text overflowing onto the control below.
    label_height: int = 18
    label_gap: int = 4


def place_control(
    container: ControlContainer,
    name: str,
    label_text: str,
    control: UiNode,
    control_rect: Rect,
    *,
    label_height: int = 18,
    label_gap: int = 4,
    label_font_role: str = "body",
    control_font_role: str = "body",
    focusable: bool | None = None,
    accessibility_role: str | None = None,
    accessibility_label: str | None = None,
    column_index: int = 0,
    row_index: int = 0,
    placed_controls: list | None = None,
    control_labels: list | None = None,
    focus_controls: list | None = None,
    controls: list | None = None,
) -> None:
    """
    Place a labeled control in a container, creating and positioning the label and control.
    Optionally tracks placed controls, labels, and focusable controls.
    """

    from pygame import Rect as _Rect
    label_rect = _Rect(control_rect.left, control_rect.top, control_rect.width, int(label_height))
    control_top = control_rect.top + int(label_height) + int(label_gap)
    control_height = max(1, control_rect.height - int(label_height) - int(label_gap))
    actual_control_rect = _Rect(control_rect.left, control_top, control_rect.width, control_height)
    label = None
    if label_text:
        label = LabelControl(f"label_{name}", label_rect, label_text, align="left")
        label.font_role = label_font_role
    register_placed_control(
        container,
        name,
        control,
        actual_control_rect,
        label,
        control_font_role=control_font_role,
        focusable=focusable,
        accessibility_role=accessibility_role,
        accessibility_label=accessibility_label,
        column_index=column_index,
        row_index=row_index,
        placed_controls=placed_controls,
        control_labels=control_labels,
        focus_controls=focus_controls,
        controls=controls,
    )


def place_control_specs(
    container: ControlContainer,
    specs: Sequence[ControlPlacementSpec],
    *,
    placed_controls: list | None = None,
    control_labels: list | None = None,
    focus_controls: list | None = None,
    controls: list | None = None,
) -> None:
    """Place a sequence of ``ControlPlacementSpec`` entries."""

    for spec in specs:
        if bool(getattr(spec, "labeled", True)):
            place_control(
                container,
                str(spec.name),
                str(getattr(spec, "label_text", "")),
                spec.control,
                spec.control_rect,
                label_height=int(getattr(spec, "label_height", 18)),
                label_gap=int(getattr(spec, "label_gap", 4)),
                label_font_role=str(getattr(spec, "label_font_role", "body")),
                control_font_role=str(getattr(spec, "control_font_role", "body")),
                focusable=getattr(spec, "focusable", None),
                accessibility_role=getattr(spec, "accessibility_role", None),
                accessibility_label=getattr(spec, "accessibility_label", None),
                column_index=int(getattr(spec, "column_index", 0)),
                row_index=int(getattr(spec, "row_index", 0)),
                placed_controls=placed_controls,
                control_labels=control_labels,
                focus_controls=focus_controls,
                controls=controls,
            )
            continue
        place_control_unlabeled(
            container,
            str(spec.name),
            spec.control,
            spec.control_rect,
            control_font_role=str(getattr(spec, "control_font_role", "body")),
            focusable=getattr(spec, "focusable", None),
            accessibility_role=getattr(spec, "accessibility_role", None),
            accessibility_label=getattr(spec, "accessibility_label", None),
            column_index=int(getattr(spec, "column_index", 0)),
            row_index=int(getattr(spec, "row_index", 0)),
            placed_controls=placed_controls,
            control_labels=control_labels,
            focus_controls=focus_controls,
            controls=controls,
        )

def place_control_unlabeled(
    container: ControlContainer,
    name: str,
    control: UiNode,
    control_rect: Rect,
    *,
    control_font_role: str = "body",
    focusable: bool | None = None,
    accessibility_role: str | None = None,
    accessibility_label: str | None = None,
    column_index: int = 0,
    row_index: int = 0,
    placed_controls: list | None = None,
    control_labels: list | None = None,
    focus_controls: list | None = None,
    controls: list | None = None,
) -> None:
    """
    Place an unlabeled control in a container.
    Optionally tracks placed controls and focusable controls.
    """
    from pygame import Rect as _Rect
    register_placed_control(
        container,
        name,
        control,
        _Rect(control_rect),
        None,
        control_font_role=control_font_role,
        focusable=focusable,
        accessibility_role=accessibility_role,
        accessibility_label=accessibility_label,
        column_index=column_index,
        row_index=row_index,
        placed_controls=placed_controls,
        control_labels=control_labels,
        focus_controls=focus_controls,
        controls=controls,
    )

def register_placed_control(
    container: ControlContainer,
    name: str,
    control: UiNode,
    actual_control_rect: Rect,
    label: LabelControl | None,
    *,
    control_font_role: str = "body",
    focusable: bool | None = None,
    accessibility_role: str | None,
    accessibility_label: str | None,
    column_index: int = 0,
    row_index: int = 0,
    placed_controls: list | None = None,
    control_labels: list | None = None,
    focus_controls: list | None = None,
    controls: list | None = None,
) -> None:
    """
    Register a control (and optional label) in a container, set geometry, accessibility, and focus.
    Optionally tracks placed controls, labels, and focusable controls.
    """
    if label is not None:
        container.add(label)
        if control_labels is not None:
            control_labels.append(label)
    control.set_rect(actual_control_rect)
    control.enabled = True
    if hasattr(control, "font_role"):
        try:
            setattr(control, "font_role", control_font_role)
        except Exception:
            pass
    if accessibility_role is not None and accessibility_label is not None:
        control.set_accessibility(role=accessibility_role, label=accessibility_label)
    if focusable is None:
        inferred_focusable = False
        accepts_focus = getattr(control, "accepts_focus", None)
        if callable(accepts_focus):
            try:
                inferred_focusable = bool(accepts_focus())
            except Exception:
                inferred_focusable = False
        else:
            inferred_focusable = int(getattr(control, "tab_index", -1)) >= 0
        focusable = inferred_focusable
    if focusable:
        # Controls default to tab_index=-1; promote to default focusable index
        # unless the control already opted into a specific non-negative index.
        if int(getattr(control, "tab_index", -1)) < 0:
            control.set_tab_index(0)
        if focus_controls is not None:
            focus_controls.append(control)
    else:
        control.set_tab_index(-1)
    container.add(control)
    if controls is not None:
        controls.append(control)
    if placed_controls is not None:
        placed_controls.append(PlacedControl(
            control=control,
            label=label,
            name=name,
            column_index=column_index,
            row_index=row_index,
        ))

def apply_category_visibility(
    *,
    active_key: str,
    placed_controls: list,
    control_labels: list,
    category_fn: Callable[[int], str],
) -> None:
    """Show controls whose category matches *active_key*, hide all others.

    Args:
        active_key: The category key that should be visible.
        placed_controls: Sequence of :class:`PlacedControl` records.  Each
            record's ``row_index`` is passed to *category_fn* to determine its
            category.
        control_labels: All label controls tracked by the registry.  Labels
            belonging to the active category are shown via the *placed_controls*
            loop; the remainder are explicitly hidden here.
        category_fn: Callable ``(row_index: int) -> str`` that maps a control's
            row index to its category key.
    """
    active_label_set: set = set()
    for placed in placed_controls:
        show = category_fn(int(placed.row_index)) == active_key
        placed.control.visible = show
        placed.control.enabled = show
        if placed.label is not None:
            placed.label.visible = show
            placed.label.enabled = show
            if show:
                active_label_set.add(placed.label)
    for label in control_labels:
        if label not in active_label_set:
            label.visible = False
            label.enabled = False


def make_labeled_slot_height_fn(label_height: int, label_gap: int) -> Callable[[int], int]:
    """Return a ``(control_height: int) -> int`` callable for labeled slot heights.

    Captures *label_height* and *label_gap* so callers avoid repeating those
    constants on every slot-height call::

        slot_h = make_labeled_slot_height_fn(LABEL_HEIGHT, LABEL_GAP)
        h = slot_h(34)
    """
    from ..scene.layout_geometry import labeled_slot_height

    lh = int(label_height)
    lg = int(label_gap)

    def _slot_h(h: int) -> int:
        return labeled_slot_height(int(h), label_height=lh, label_gap=lg)

    # The slot metrics travel with the function so spec builders can stamp them
    # onto the placement specs: placement slices a slot with exactly the metrics
    # that sized it, whatever display scale resolved them to.
    _slot_h.label_height = lh  # type: ignore[attr-defined]
    _slot_h.label_gap = lg  # type: ignore[attr-defined]
    return _slot_h


class ControlRegistry:
    """Accumulates control placement specs and tracking lists for a single container.

    Simplifies feature ``build()`` methods by managing the three standard
    tracking lists (``controls``, ``control_labels``, ``placed_controls``) and
    providing a single :meth:`register` call for :class:`ControlPlacementSpec`
    sequences::

        registry = ControlRegistry(host.root)
        registry.register(build_some_specs(...))
        registry.add_label(my_section_label)   # adds to container + tracks
        registry.add_control(my_tab_control)   # adds to container + tracks

        # Access tracking lists via properties:
        tracked_controls = [*registry.control_labels, *registry.controls]
    """

    def __init__(self, container: ControlContainer) -> None:
        self._container = container
        self._controls: list = []
        self._control_labels: list = []
        self._placed_controls: list = []

    @property
    def controls(self) -> list:
        """All tracked controls (placed via register or add_control)."""
        return self._controls

    @property
    def control_labels(self) -> list:
        """All tracked label controls (placed via register or add_label)."""
        return self._control_labels

    @property
    def placed_controls(self) -> list:
        """All :class:`PlacedControl` records created by :meth:`register`."""
        return self._placed_controls

    def register(self, specs: Sequence[ControlPlacementSpec]) -> None:
        """Place a sequence of :class:`ControlPlacementSpec` entries in the container."""
        place_control_specs(
            self._container,
            specs,
            placed_controls=self._placed_controls,
            control_labels=self._control_labels,
            controls=self._controls,
        )

    def add_label(self, label: LabelControl) -> None:
        """Add *label* to the container and track it in ``control_labels``."""
        self._container.add(label)
        self._control_labels.append(label)

    def add_control(self, control: UiNode) -> None:
        """Add *control* to the container and track it in ``controls``."""
        self._container.add(control)
        self._controls.append(control)


def add_group_label(
    container: ControlContainer,
    name: str,
    text: str,
    group_rect: Rect,
    *,
    label_font_role: str = "body",
    control_labels: list | None = None,
) -> None:
    """
    Add a group label to a container and optionally track it.
    """
    from pygame import Rect as _Rect
    label = LabelControl(
        f"group_label_{name}",
        _Rect(group_rect.left, group_rect.top, group_rect.width, 18),
        text,
        align="left",
    )
    label.font_role = label_font_role
    container.add(label)
    if control_labels is not None:
        control_labels.append(label)

class WindowRelativeRect:
    """A rect that resolves to absolute screen coordinates relative to a live window.

    Controls that are children of a ``WindowControl`` are positioned at
    absolute screen coordinates at build time.  When the window is later moved
    (e.g. by ``tile_windows``), any stored absolute rect becomes stale.

    ``WindowRelativeRect`` records the *offset* from the window's origin at
    registration time and recomputes the absolute rect on demand from the
    window's *current* position.  This prevents child controls from appearing
    at wrong positions after the window moves.

    Usage::

        # At build time (window position may change later):
        area = WindowRelativeRect(window, Rect(x, y, w, h))

        # Later (e.g. in _flow_apply_layout), always up-to-date:
        current_abs = area.resolve()

    The *window* argument must have a ``.rect`` attribute (``UiNode`` /
    ``WindowControl``).
    """

    def __init__(self, window: UiNode, rect: Rect) -> None:
        """
        Parameters
        ----------
        window:
            The ``WindowControl`` (or any node with a ``.rect``) that *rect* is
            a child of.
        rect:
            The absolute rect at the moment of registration.  The relative
            offset is computed from ``window.rect`` immediately.
        """
        self._window = window
        wr = window.rect
        self._rel_x: int = rect.x - wr.x
        self._rel_y: int = rect.y - wr.y
        self._w: int = rect.width
        self._h: int = rect.height

    def resolve(self) -> Rect:
        """Return a ``pygame.Rect`` in current absolute screen coordinates."""
        from pygame import Rect as _Rect
        wr = self._window.rect
        return _Rect(wr.x + self._rel_x, wr.y + self._rel_y, self._w, self._h)

    @property
    def width(self) -> int:
        return self._w

    @property
    def height(self) -> int:
        return self._h

    @property
    def rel_x(self) -> int:
        return self._rel_x

    @property
    def rel_y(self) -> int:
        return self._rel_y
