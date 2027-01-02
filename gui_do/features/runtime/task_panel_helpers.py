from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, cast

from pygame import Rect

from ...app.virtual_resolution import resolve_virtual_metric, resolve_virtual_offset
from ...controls.input.button_control import ButtonControl

if TYPE_CHECKING:
    # scene.task_panel_builder imports this module at runtime; the slot layout
    # type is type-only here (lazy annotations) so the cycle never executes.
    from ..scene.task_panel_builder import _FlexTaskPanelSlotLayout
    from .spec_models import (
        RightAnchoredTaskPanelButtonSpec,
        TaskPanelButtonSpec,
    )
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.task_panel_control import TaskPanelControl


def add_task_panel_button(
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    *,
    control_id: str,
    slot_index: int,
    label: str,
    on_click: Callable[[], object] | None,
    style: str = "angle",
    assign_tab_index: bool = True,
) -> UiNode:
    """Create and add a standard task-panel button positioned by task-panel slot index."""
    button = task_panel.add(
        ButtonControl(
            str(control_id),
            app_layout.slot_rect(int(slot_index)),
            str(label),
            # Declarative specs carry Callable[[], object] callbacks; ButtonControl
            # consumes them as Callable[[], None] and discards the return value.
            cast(Callable[[], None] | None, on_click),
            style=str(style),
        )
    )
    if bool(assign_tab_index):
        button.set_tab_index(int(slot_index))
    return button


def add_task_panel_buttons(host: object, task_panel: TaskPanelControl, app_layout: _FlexTaskPanelSlotLayout, specs: Sequence[TaskPanelButtonSpec], *, add_task_panel_button_fn: Callable[..., UiNode]) -> None:
    """Create and assign host-owned task-panel buttons from declarative specs."""
    next_slot = 0
    used_slots: set[int] = set()
    for spec in specs:
        if spec.slot_index is None:
            while next_slot in used_slots:
                next_slot += 1
            slot_index = next_slot
            used_slots.add(slot_index)
            next_slot += 1
        else:
            slot_index = int(spec.slot_index)
            used_slots.add(slot_index)
            next_slot = max(next_slot, slot_index + 1)
        button = add_task_panel_button_fn(
            task_panel,
            app_layout,
            control_id=spec.control_id,
            slot_index=slot_index,
            label=spec.label,
            on_click=spec.on_click,
            style=spec.style,
        )
        setattr(host, spec.attr_name, button)


def add_right_anchored_task_panel_button(host: object, task_panel: TaskPanelControl, spec: RightAnchoredTaskPanelButtonSpec) -> object:
    """Create one task-panel button anchored to the panel's right edge."""
    # Button geometry is authored in virtual-resolution space.
    width = resolve_virtual_metric(host, spec.width)
    height = resolve_virtual_metric(host, spec.height)
    rect = Rect(
        int(task_panel.rect.right) - resolve_virtual_offset(host, spec.right_padding) - width,
        int(task_panel.rect.top) + resolve_virtual_offset(host, spec.top_offset),
        width,
        height,
    )
    button = task_panel.add(
        ButtonControl(
            str(spec.control_id),
            rect,
            str(spec.label),
            # Declarative specs carry Callable[[], object] callbacks; ButtonControl
            # consumes them as Callable[[], None] and discards the return value.
            cast(Callable[[], None] | None, spec.on_click),
            style=str(spec.style),
        )
    )
    if not bool(spec.include_in_task_panel_focus_cycle):
        button.set_tab_index(-1)
        # Dynamic introspection stamp: UiNode does not declare this marker;
        # TaskPanelFocusManager reads it via getattr(node, ..., False).
        button.task_panel_focus_excluded = True  # type: ignore[attr-defined]
    else:
        peers = getattr(task_panel, "children", None)
        if not isinstance(peers, list):
            peers = getattr(task_panel, "added_controls", [])
        prior_indices = [
            int(getattr(node, "tab_index", -1))
            for node in peers
            if node is not button and int(getattr(node, "tab_index", -1)) >= 0
        ]
        button.set_tab_index(0 if not prior_indices else (max(prior_indices) + 1))
    setattr(host, spec.attr_name, button)
    return button
