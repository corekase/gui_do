"""Generalized scene task panel composition helpers.

This module provides a compact API for feature code: callers provide small
specs and the builder handles panel creation, slot layout wiring, and item
insertion through the canonical runtime helpers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from pygame import Rect

from ...app.virtual_resolution import resolve_virtual_metric, resolve_virtual_offset
from ...layout.flex_layout import FlexLayout
from ..runtime.helpers import apply_accessibility_sequence as _apply_accessibility_sequence
from ..runtime.spec_models import (
    SceneTaskPanelItemsResult,
    SceneTaskPanelSpec,
    TaskPanelSceneNavButtonSpec,
    TaskPanelSlotLayoutSpec,
    TaskPanelWindowToggleGroupSpec,
    TaskPanelWindowTogglePlacement,
)
from ..runtime.task_panel_helpers import (
    add_task_panel_button as _add_task_panel_button,
    add_task_panel_buttons as _add_task_panel_buttons,
)
from ..runtime.window_toggle_helpers import (
    add_task_panel_window_toggle_group as _add_task_panel_window_toggle_group,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.task_panel_control import TaskPanelControl
    from ..lifecycle.presentation import FeatureWindowBinding, FeatureWindowPresentationModel
    from ..runtime.spec_models import TaskPanelButtonSpec



def add_task_panel_buttons(
    host: object,
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    specs: Sequence[TaskPanelButtonSpec],
) -> None:
    """Create and assign host-owned task-panel buttons from declarative specs."""
    _add_task_panel_buttons(
        host,
        task_panel,
        app_layout,
        specs,
        add_task_panel_button_fn=_add_task_panel_button,
    )


def ensure_scene_task_panel(host: object, spec: SceneTaskPanelSpec) -> TaskPanelControl:
    """Create/return a scene task panel from a declarative spec."""
    scene_presentation = getattr(host, "scene_presentation")
    return scene_presentation.ensure_scene_task_panel(
        str(spec.scene_name),
        control_id=str(spec.control_id),
        height=resolve_virtual_metric(host, spec.height),
        hidden_peek_pixels=resolve_virtual_metric(host, spec.hidden_peek_pixels),
        animation_step_px=resolve_virtual_metric(host, spec.animation_step_px),
        dock_bottom=bool(spec.dock_bottom),
        auto_hide=bool(spec.auto_hide),
    )


class _TaskPanelSlotNode:
    def __init__(self, width: int, height: int) -> None:
        self.rect = Rect(0, 0, int(width), int(height))


class _FlexTaskPanelSlotLayout:
    """Flex-backed adapter exposing slot rectangles for task-panel content."""

    def __init__(
        self,
        task_panel: TaskPanelControl,
        spec: TaskPanelSlotLayoutSpec,
        host: object | None = None,
    ) -> None:
        self._task_panel = task_panel
        # Slot geometry is authored in virtual-resolution space; resolve it
        # when a host (and therefore a virtual resolution) is available.
        # Offsets use the floor-free resolver so legitimate zeros pass through.
        self._left = resolve_virtual_offset(host, spec.left)
        self._top = resolve_virtual_offset(host, spec.top_offset)
        self._item_width = (
            resolve_virtual_metric(host, spec.item_width)
            if host is not None
            else int(spec.item_width)
        )
        self._item_height = (
            resolve_virtual_metric(host, spec.item_height)
            if host is not None
            else int(spec.item_height)
        )
        self._spacing = resolve_virtual_offset(host, spec.spacing)
        self._horizontal = bool(spec.horizontal)
        self._slots: list[_TaskPanelSlotNode] = []

    def _ensure_slot(self, index: int) -> None:
        while len(self._slots) <= int(index):
            self._slots.append(_TaskPanelSlotNode(self._item_width, self._item_height))

        layout = FlexLayout(
            direction="row" if self._horizontal else "column",
            gap=self._spacing,
            padding=0,
        )
        for slot in self._slots:
            layout.add(
                slot,
                grow=0,
                basis=self._item_width if self._horizontal else self._item_height,
            )

        if self._horizontal:
            container = Rect(
                self._left,
                int(self._task_panel.rect.top) + self._top,
                max(1, int(self._task_panel.rect.width) - (self._left * 2)),
                self._item_height,
            )
        else:
            container = Rect(
                self._left,
                int(self._task_panel.rect.top) + self._top,
                self._item_width,
                max(1, int(self._task_panel.rect.height) - (self._top * 2)),
            )
        layout.apply(container)

    def slot_rect(self, index: int) -> Rect:
        self._ensure_slot(int(index))
        return Rect(self._slots[int(index)].rect)


def create_task_panel_slot_layout(
    task_panel: TaskPanelControl, spec: TaskPanelSlotLayoutSpec, host: object | None = None
) -> _FlexTaskPanelSlotLayout:
    """Create a flex-backed slot adapter for scene task-panel items."""
    return _FlexTaskPanelSlotLayout(task_panel, spec, host=host)


def _resolve_scene_navigation_callback(
    host: object, spec: TaskPanelSceneNavButtonSpec
) -> Callable[[], object]:
    """Resolve scene-navigation callback with host-first overrides."""
    attr_name = spec.go_to_attr or f"go_to_{spec.target_scene}"
    cb = getattr(host, str(attr_name), None)
    if callable(cb):
        return cb

    scene_transitions = getattr(host, "scene_transitions", None)
    if scene_transitions is not None and hasattr(scene_transitions, "go"):
        return lambda: scene_transitions.go(str(spec.target_scene))

    app = getattr(host, "app", None)
    if app is not None and hasattr(app, "switch_scene"):
        return lambda: app.switch_scene(str(spec.target_scene))

    return lambda: None


def add_task_panel_scene_nav_button(
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    host: object,
    spec: TaskPanelSceneNavButtonSpec,
) -> UiNode:
    """Add a scene-navigation button to a task panel from declarative spec."""
    resolved_slot_index = 0 if spec.slot_index is None else int(spec.slot_index)
    button = _add_task_panel_button(
        task_panel,
        app_layout,
        control_id=str(spec.control_id),
        slot_index=resolved_slot_index,
        label=str(spec.label),
        on_click=_resolve_scene_navigation_callback(host, spec),
        style=str(spec.style),
        assign_tab_index=False,
    )
    button.set_accessibility(role=str(spec.accessibility_role), label=str(spec.accessibility_label))
    button.set_tab_index(int(spec.tab_index))
    if spec.attr_name:
        setattr(host, str(spec.attr_name), button)
    return button


def add_scene_task_panel_items(
    host: object,
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    *,
    button_specs: Sequence[TaskPanelButtonSpec] = (),
    scene_nav_button_specs: Sequence[TaskPanelSceneNavButtonSpec] = (),
    window_toggle_group_spec: TaskPanelWindowToggleGroupSpec | None = None,
    window_presentation: FeatureWindowPresentationModel | None = None,
    window_toggle_attr_owner: object | None = None,
    tab_sequence_start: int | None = None,
) -> SceneTaskPanelItemsResult:
    """Compose scene task-panel content from declarative button/toggle specs."""
    resolved_button_slots: dict[str, int] = {}
    resolved_scene_nav_slots: dict[str, int] = {}

    next_auto_slot = 0
    used_slots: set[int] = set()

    def _claim_slot(specified: int | None, *, minimum: int = 0) -> int:
        nonlocal next_auto_slot
        if specified is not None:
            slot = int(specified)
            used_slots.add(slot)
            next_auto_slot = max(next_auto_slot, slot + 1)
            return slot
        next_auto_slot = max(next_auto_slot, int(minimum))
        while next_auto_slot in used_slots:
            next_auto_slot += 1
        slot = next_auto_slot
        used_slots.add(slot)
        next_auto_slot += 1
        return slot

    for spec in button_specs:
        slot = _claim_slot(spec.slot_index)
        resolved_button_slots[str(spec.attr_name)] = slot
        button = _add_task_panel_button(
            task_panel,
            app_layout,
            control_id=spec.control_id,
            slot_index=slot,
            label=spec.label,
            on_click=spec.on_click,
            style=spec.style,
        )
        setattr(host, spec.attr_name, button)

    effective_window_toggle_group_spec = window_toggle_group_spec
    if window_toggle_group_spec is not None and window_presentation is not None:
        effective_window_toggle_group_spec = TaskPanelWindowToggleGroupSpec(
            flow_start_slot=max(int(next_auto_slot), int(window_toggle_group_spec.flow_start_slot)),
            flow_slot_assignments=dict(window_toggle_group_spec.flow_slot_assignments),
            panel_rect_overrides=dict(window_toggle_group_spec.panel_rect_overrides),
        )

    next_auto_slot = (max(used_slots) + 1) if used_slots else 0
    scene_nav_buttons: list[UiNode] = []
    # Distinct loop variable: scene-nav specs are TaskPanelSceneNavButtonSpec,
    # not the TaskPanelButtonSpec bound by the loop above.
    for nav_spec in scene_nav_button_specs:
        slot = _claim_slot(nav_spec.slot_index, minimum=next_auto_slot)
        resolved_scene_nav_slots[str(nav_spec.control_id)] = slot
        button = add_task_panel_scene_nav_button(
            task_panel,
            app_layout,
            host,
            TaskPanelSceneNavButtonSpec(
                attr_name=nav_spec.attr_name,
                control_id=nav_spec.control_id,
                slot_index=slot,
                label=nav_spec.label,
                target_scene=nav_spec.target_scene,
                go_to_attr=nav_spec.go_to_attr,
                style=nav_spec.style,
                accessibility_role=nav_spec.accessibility_role,
                accessibility_label=nav_spec.accessibility_label,
                tab_index=nav_spec.tab_index,
            ),
        )
        scene_nav_buttons.append(button)

    window_toggle_controls: list[tuple[FeatureWindowBinding, UiNode]] = []
    if effective_window_toggle_group_spec is not None and window_presentation is not None:
        window_toggle_controls = _add_task_panel_window_toggle_group(
            host,
            task_panel,
            app_layout,
            window_presentation,
            effective_window_toggle_group_spec,
            attr_owner=window_toggle_attr_owner,
        )

    window_toggle_placements = tuple(
        TaskPanelWindowTogglePlacement(
            window_key=str(binding.key),
            control_id=str(getattr(control, "control_id", "")),
            panel_rect=Rect(
                int(control.rect.left) - int(task_panel.rect.left),
                int(control.rect.top) - int(task_panel.rect.top),
                int(control.rect.width),
                int(control.rect.height),
            ),
        )
        for binding, control in window_toggle_controls
    )

    if tab_sequence_start is not None:
        ordered_items: list[tuple[int, UiNode, str, str]] = []
        for spec in button_specs:
            control = getattr(host, str(spec.attr_name), None)
            if control is None:
                continue
            ordered_items.append(
                (
                    int(resolved_button_slots[str(spec.attr_name)]),
                    control,
                    "button",
                    str(spec.label),
                )
            )
        for btn, nav_spec in zip(scene_nav_buttons, scene_nav_button_specs):
            ordered_items.append(
                (
                    int(resolved_scene_nav_slots[str(nav_spec.control_id)]),
                    btn,
                    str(nav_spec.accessibility_role),
                    str(nav_spec.accessibility_label),
                )
            )
        for binding, control in window_toggle_controls:
            slot_index = int(getattr(control, "tab_index", 0))
            label = binding.accessibility_label or binding.action_label or binding.key
            ordered_items.append((int(slot_index), control, "toggle", str(label)))
        ordered_items.sort(key=lambda x: x[0])
        items = [(control, role, label) for _slot, control, role, label in ordered_items]
        _apply_accessibility_sequence(items, int(tab_sequence_start))

    return SceneTaskPanelItemsResult(
        scene_nav_buttons=tuple(scene_nav_buttons),
        window_toggle_controls=tuple(window_toggle_controls),
        window_toggle_placements=window_toggle_placements,
    )


@dataclass(frozen=True)
class SceneTaskPanelBuildSpec:
    scene_name: str
    control_id: str
    height: int
    hidden_peek_pixels: int
    animation_step_px: int
    dock_bottom: bool = True
    auto_hide: bool = True


@dataclass(frozen=True)
class TaskPanelSlotBuildSpec:
    left: int
    top_offset: int
    item_width: int
    item_height: int
    spacing: int
    horizontal: bool = True


@dataclass(frozen=True)
class SceneNavTaskButtonSpec:
    control_id: str
    slot_index: int | None
    label: str
    target_scene: str
    go_to_attr: str | None
    style: str = "angle"
    accessibility_role: str = "button"
    accessibility_label: str = ""
    tab_index: int | None = -1


class SceneTaskPanelBuilder:
    def __init__(self, host: object) -> None:
        self._host = host
        self._panel_spec: SceneTaskPanelBuildSpec | None = None
        self._slot_spec: TaskPanelSlotBuildSpec | None = None
        self._nav_specs: list[SceneNavTaskButtonSpec] = []
        self._button_specs: list[TaskPanelButtonSpec] = []
        self._window_toggle_group_spec: TaskPanelWindowToggleGroupSpec | None = None
        self._window_presentation: FeatureWindowPresentationModel | None = None
        self._window_toggle_attr_owner: object | None = None
        self._tab_sequence_start: int | None = None

    def panel(self, spec: SceneTaskPanelBuildSpec) -> SceneTaskPanelBuilder:
        self._panel_spec = spec
        return self

    def slots(self, spec: TaskPanelSlotBuildSpec) -> SceneTaskPanelBuilder:
        self._slot_spec = spec
        return self

    def panel_runtime(self, spec: SceneTaskPanelSpec) -> SceneTaskPanelBuilder:
        self._panel_spec = SceneTaskPanelBuildSpec(
            scene_name=str(spec.scene_name),
            control_id=str(spec.control_id),
            height=int(spec.height),
            hidden_peek_pixels=int(spec.hidden_peek_pixels),
            animation_step_px=int(spec.animation_step_px),
            dock_bottom=bool(spec.dock_bottom),
            auto_hide=bool(spec.auto_hide),
        )
        return self

    def slots_runtime(self, spec: TaskPanelSlotLayoutSpec) -> SceneTaskPanelBuilder:
        self._slot_spec = TaskPanelSlotBuildSpec(
            left=int(spec.left),
            top_offset=int(spec.top_offset),
            item_width=int(spec.item_width),
            item_height=int(spec.item_height),
            spacing=int(spec.spacing),
            horizontal=bool(spec.horizontal),
        )
        return self

    def add_scene_nav(self, spec: SceneNavTaskButtonSpec) -> SceneTaskPanelBuilder:
        self._nav_specs.append(spec)
        return self

    def add_scene_nav_runtime(self, spec: TaskPanelSceneNavButtonSpec) -> SceneTaskPanelBuilder:
        slot_index = None if spec.slot_index is None else int(spec.slot_index)
        tab_index = None if spec.tab_index is None else int(spec.tab_index)
        go_to_attr = None if spec.go_to_attr is None else str(spec.go_to_attr)
        self._nav_specs.append(
            SceneNavTaskButtonSpec(
                control_id=str(spec.control_id),
                slot_index=slot_index,
                label=str(spec.label),
                target_scene=str(spec.target_scene),
                go_to_attr=go_to_attr,
                style=str(spec.style),
                accessibility_role=str(spec.accessibility_role),
                accessibility_label=str(spec.accessibility_label),
                tab_index=tab_index,
            )
        )
        return self

    def add_buttons(self, specs: Iterable[TaskPanelButtonSpec]) -> SceneTaskPanelBuilder:
        self._button_specs.extend(tuple(specs))
        return self

    def with_window_toggles(
        self,
        *,
        group_spec: TaskPanelWindowToggleGroupSpec | None,
        window_presentation: FeatureWindowPresentationModel | None,
        attr_owner: object | None,
        tab_sequence_start: int | None = None,
    ) -> SceneTaskPanelBuilder:
        self._window_toggle_group_spec = group_spec
        self._window_presentation = window_presentation
        self._window_toggle_attr_owner = attr_owner
        self._tab_sequence_start = tab_sequence_start
        return self

    def build(self) -> tuple[TaskPanelControl, _FlexTaskPanelSlotLayout, SceneTaskPanelItemsResult]:
        if self._panel_spec is None:
            raise ValueError("SceneTaskPanelBuilder requires panel() before build().")
        if self._slot_spec is None:
            raise ValueError("SceneTaskPanelBuilder requires slots() before build().")

        panel = ensure_scene_task_panel(
            self._host,
            SceneTaskPanelSpec(
                scene_name=self._panel_spec.scene_name,
                control_id=self._panel_spec.control_id,
                height=self._panel_spec.height,
                hidden_peek_pixels=self._panel_spec.hidden_peek_pixels,
                animation_step_px=self._panel_spec.animation_step_px,
                dock_bottom=self._panel_spec.dock_bottom,
                auto_hide=self._panel_spec.auto_hide,
            ),
        )

        layout = create_task_panel_slot_layout(
            panel,
            TaskPanelSlotLayoutSpec(
                left=self._slot_spec.left,
                top_offset=self._slot_spec.top_offset,
                item_width=self._slot_spec.item_width,
                item_height=self._slot_spec.item_height,
                spacing=self._slot_spec.spacing,
                horizontal=self._slot_spec.horizontal,
            ),
            host=self._host,
        )

        nav_specs = tuple(
            TaskPanelSceneNavButtonSpec(
                control_id=spec.control_id,
                slot_index=spec.slot_index,
                label=spec.label,
                target_scene=spec.target_scene,
                go_to_attr=spec.go_to_attr,
                style=spec.style,
                accessibility_role=spec.accessibility_role,
                accessibility_label=spec.accessibility_label,
                # The builder-local spec allows tab_index=None; the runtime spec
                # contract is int. The cast keeps today's pass-through behavior.
                tab_index=cast(int, spec.tab_index),
            )
            for spec in self._nav_specs
        )

        items = add_scene_task_panel_items(
            self._host,
            panel,
            layout,
            button_specs=tuple(self._button_specs),
            scene_nav_button_specs=nav_specs,
            window_toggle_group_spec=self._window_toggle_group_spec,
            window_presentation=self._window_presentation,
            window_toggle_attr_owner=self._window_toggle_attr_owner,
            tab_sequence_start=self._tab_sequence_start,
        )
        return panel, layout, items


__all__ = [
    "SceneNavTaskButtonSpec",
    "SceneTaskPanelBuildSpec",
    "SceneTaskPanelBuilder",
    "TaskPanelSlotBuildSpec",
    "add_scene_task_panel_items",
    "add_task_panel_buttons",
    "add_task_panel_scene_nav_button",
    "create_task_panel_slot_layout",
    "ensure_scene_task_panel",
]
