from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, cast

from pygame import Rect

from ...app.virtual_resolution import resolve_virtual_metric, resolve_virtual_offset
from ...controls.input.window_toggle_button_control import WindowToggleButtonControl

if TYPE_CHECKING:
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.task_panel_control import TaskPanelControl
    from ...overlays.tooltip_manager import TooltipManager
    from ..scene.task_panel_builder import _FlexTaskPanelSlotLayout
    from .spec_models import TaskPanelWindowToggleGroupSpec
    from ..lifecycle.presentation import FeatureWindowBinding, FeatureWindowPresentationModel


def sorted_window_bindings(bindings: Iterable[FeatureWindowBinding]) -> tuple[FeatureWindowBinding, ...]:
    """Return feature-window bindings ordered by explicit slot then declaration order."""
    ordered = list(bindings)
    with_slots = [b for b in ordered if getattr(b, "task_panel_slot_index", None) is not None]
    without_slots = [b for b in ordered if getattr(b, "task_panel_slot_index", None) is None]
    # The filter above guarantees task_panel_slot_index is set for with_slots.
    with_slots.sort(key=lambda b: (cast(int, b.task_panel_slot_index), str(getattr(b, "key", ""))))
    return (*with_slots, *without_slots)


def collect_window_toggle_controls(host: object, window_presentation: FeatureWindowPresentationModel) -> list[tuple[FeatureWindowBinding, UiNode]]:
    """Return sorted (binding, control) pairs for all available window toggles on host."""
    controls: list[tuple[FeatureWindowBinding, UiNode]] = []
    for binding in sorted_window_bindings(window_presentation.bindings()):
        toggle_attribute_name = getattr(binding, "toggle_attribute_name", None)
        if toggle_attribute_name is None:
            continue
        control = getattr(host, str(toggle_attribute_name), None)
        if control is not None:
            controls.append((binding, control))
    return controls


def apply_window_toggle_accessibility(host: object, window_presentation: FeatureWindowPresentationModel, *, role: str = "toggle") -> None:
    """Apply accessibility metadata for all window toggle controls declared by bindings."""
    for binding, control in collect_window_toggle_controls(host, window_presentation):
        control.set_accessibility(
            role=str(role),
            label=binding.accessibility_label or binding.action_label or binding.key,
        )


def add_window_toggle_task_panel_controls(
    host: object,
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    window_presentation: FeatureWindowPresentationModel,
    *,
    attr_owner: object | None = None,
    flow_start_slot: int = 0,
    flow_slot_assignments: Mapping[str, int] | None = None,
    panel_rect_overrides: Mapping[str, Rect | tuple[int, int, int, int]] | None = None,
) -> list[tuple[FeatureWindowBinding, UiNode]]:
    """Create window toggle controls on the task panel from declarative bindings."""
    target = host if attr_owner is None else attr_owner
    toggle_controls: list[tuple[FeatureWindowBinding, UiNode]] = []
    slot_map: dict[str, int] = {} if flow_slot_assignments is None else {str(k): int(v) for k, v in flow_slot_assignments.items()}
    rect_map: dict[str, Rect | tuple[int, int, int, int]] = {
        str(k): v
        for k, v in ({} if panel_rect_overrides is None else panel_rect_overrides).items()
    }
    next_auto_slot = int(flow_start_slot)
    used_slots: set[int] = set(slot_map.values())
    next_tab_index = int(flow_start_slot)

    def _resolve_panel_rect(raw_rect: Rect | tuple[int, int, int, int]) -> Rect:
        if isinstance(raw_rect, Rect):
            rel_left = int(raw_rect.left)
            rel_top = int(raw_rect.top)
            rel_width = int(raw_rect.width)
            rel_height = int(raw_rect.height)
        else:
            rel_left = int(raw_rect[0])
            rel_top = int(raw_rect[1])
            rel_width = int(raw_rect[2])
            rel_height = int(raw_rect[3])
        # Panel-relative placement is authored in virtual-resolution space.
        return Rect(
            int(task_panel.rect.left) + resolve_virtual_offset(host, rel_left),
            int(task_panel.rect.top) + resolve_virtual_offset(host, rel_top),
            resolve_virtual_metric(host, rel_width),
            resolve_virtual_metric(host, rel_height),
        )

    for binding in sorted_window_bindings(window_presentation.bindings()):
        key = str(binding.key)
        assigned_slot = slot_map.get(key)
        if assigned_slot is None and getattr(binding, "task_panel_slot_index", None) is not None:
            # The guard above guarantees the slot index is set.
            assigned_slot = cast(int, binding.task_panel_slot_index)

        if key in rect_map:
            control_rect = _resolve_panel_rect(rect_map[key])
        else:
            slot_index = assigned_slot
            if slot_index is None:
                while next_auto_slot in used_slots:
                    next_auto_slot += 1
                slot_index = int(next_auto_slot)
                next_auto_slot += 1
            used_slots.add(int(slot_index))
            next_auto_slot = max(next_auto_slot, int(slot_index) + 1)
            control_rect = app_layout.slot_rect(int(slot_index))

        tab_index = int(assigned_slot) if assigned_slot is not None else int(next_tab_index)
        next_tab_index = max(next_tab_index + 1, tab_index + 1)

        def _toggle_visibility(pushed: bool, _key: str = binding.key) -> None:
            window_presentation.set_visible(
                _key,
                bool(pushed),
                from_toggle=True,
            )

        # Mark this callback so the button can avoid duplicate set_visible
        # when it already routed through app.window_presentation directly.
        # Undeclared dynamic stamp on the closure; the button reads it via getattr.
        _toggle_visibility._window_presentation_visibility_handler = True  # type: ignore[attr-defined]

        # Zero-arg show fallback (named def mirroring _toggle_visibility): the
        # default-arg capture binds this iteration's binding.key, and a named
        # def is inferable against the typed on_show parameter where a
        # default-arg lambda is not.
        def _show_window(_key: str = binding.key) -> None:
            window_presentation.show(_key)

        toggle = task_panel.add(
            WindowToggleButtonControl(
                binding.task_panel_toggle_button_id or f"show_{binding.key}",
                control_rect,
                binding.key,  # window_id
                binding.task_panel_label or binding.key.title(),
                binding.task_panel_label or binding.key.title(),
                pushed=False,
                on_toggle=_toggle_visibility,
                on_show=_show_window,
                style=binding.task_panel_style,
            )
        )
        toggle.set_tab_index(int(tab_index))
        panel_rect = Rect(
            int(toggle.rect.left) - int(task_panel.rect.left),
            int(toggle.rect.top) - int(task_panel.rect.top),
            int(toggle.rect.width),
            int(toggle.rect.height),
        )
        # Dynamic introspection stamps: UiNode does not declare these attributes.
        toggle.task_panel_window_key = key  # type: ignore[attr-defined]
        toggle.task_panel_panel_rect = panel_rect  # type: ignore[attr-defined]
        if binding.toggle_attribute_name:
            setattr(target, binding.toggle_attribute_name, toggle)
        toggle_controls.append((binding, toggle))
    return toggle_controls


def register_window_toggle_tooltips(tooltip_manager: TooltipManager, toggle_controls: Iterable[tuple[FeatureWindowBinding, UiNode]]) -> None:
    """Register standardized window toggle tooltip labels."""
    for binding, toggle in toggle_controls:
        label = binding.task_panel_label or binding.action_label or binding.key.title()
        tooltip_manager.register(toggle, f"Toggle the {label} window")


def add_task_panel_window_toggle_group(
    host: object,
    task_panel: TaskPanelControl,
    app_layout: _FlexTaskPanelSlotLayout,
    window_presentation: FeatureWindowPresentationModel,
    spec: TaskPanelWindowToggleGroupSpec,
    *,
    attr_owner: object | None = None,
    flow_slot_assignments: Mapping[str, int] | None = None,
    panel_rect_overrides: Mapping[str, Rect | tuple[int, int, int, int]] | None = None,
) -> list[tuple[FeatureWindowBinding, UiNode]]:
    """Create window toggle controls from a declarative TaskPanelWindowToggleGroupSpec."""
    toggle_controls = add_window_toggle_task_panel_controls(
        host,
        task_panel,
        app_layout,
        window_presentation,
        attr_owner=attr_owner,
        flow_start_slot=int(spec.flow_start_slot),
        flow_slot_assignments=(
            flow_slot_assignments
            if flow_slot_assignments is not None
            else spec.flow_slot_assignments
        ),
        panel_rect_overrides=(
            panel_rect_overrides
            if panel_rect_overrides is not None
            else spec.panel_rect_overrides
        ),
    )
    return toggle_controls
