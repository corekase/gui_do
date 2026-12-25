# Public API Specification

## Scope

This document defines the supported public surface of the `gui_do` package and the strict contracts expected by runtime components.

The runtime behavior is intentionally deterministic under load.

## API Model

The `gui_do` root package is the supported consumer surface.
Exports are organized in tiers in `gui_do/__init__.py` from high-level bootstrap APIs down to advanced helpers.

### Tier 1: Primary Entry Points

Recommended for new applications:

- `bootstrap`
- `HostApplicationConfig`
- Data-driven specs such as `FeatureSpec`, `WindowSpec`, `RuntimeSceneSpec`, `ActionSpec`, `TabBuilderSpec`
- Feature lifecycle abstractions: `Feature`, `DirectFeature`, `LogicFeature`, `RoutedFeature`, `FeatureManager`

### Tier 2-7: Runtime Systems

Core runtime groups exposed at the root include:

- App/scene: `GuiApplication`, `create_display`, `ScreenMode`, `SceneTransitionManager`, `VirtualResolution`, `AspectPolicy`
- Events/actions/input: `GuiEvent`, `EventType`, `EventPhase`, `EventManager`, `ActionManager`, `InputMap`
- Data/state: `ObservableValue`, `PresentationModel`, `CollectionView`, `Binding`
- Scheduling/animation: `TaskScheduler`, `Timers`, `TweenManager`, `TransitionManager`
- Theme/fonts/text: `ThemeManager`, `ColorTheme`, `FontManager`, `TextFlow`, `LocaleRegistry`
- Diagnostics:
  - `TelemetryCollector`
  - `TelemetrySample`
  - `configure_telemetry`
  - `telemetry_collector`

### Tier 8+

Additional root exports cover:

- Layout engines (constraint/flex/grid/dock/flow/snap/viewport)
- Overlay and modal managers (dialog, toast, tooltip, context menu, command palette); the command palette activation key is registered per-scene via `SceneCommandPaletteSpec`
- Forms, validation, state machines, routing, persistence
- Controls (core and extended)
- Graphics, rendering, introspection, and advanced runtime helper APIs

## Per-Scene Optional Facilities

`gui_do` provides three built-in facilities that any scene may optionally declare.  All three are per-scene, have no default items, and are enabled purely by what specs are declared.  The spec-driven approach is the expected and preferred pattern for user code.

If user specs do not declare a facility, that facility is not created at runtime and does not participate in layout, focus, input routing, or window movement constraints.

### Unified Window Visibility Management

All three facilities participate in a unified window visibility management system. When multiple facilities are present in a scene, they share synchronized state and consistently respect the `window_management_opt_in` opt-out flag on window specifications.

The three components are completely independent and optional:
- **Task Panel** (via `SceneTaskPanelSpec`): Optional window toggle button group
- **Scene Menu Strip** (via `MenuStripSpec`): Optional Windows submenu
- **Command Palette** (via `SceneCommandPaletteSpec`): Optional window entry list

When all three are present, they show the same set of windows. Setting `window_management_opt_in=False` on any window spec (WindowSpec, AnchoredWindowSpec, or FeatureWindowBundleBindingSpec) excludes that window from all three management systems. By default, windows are included (`window_management_opt_in=True`). This opt-out pattern ensures that whichever components are present in a scene will all show the same set of manageable windows.

Scenes can freely omit any combination of these facilities—the unified state automatically adapts to show only windows from the facilities that are actually present.

The runtime keeps scene-level window visibility entries synchronized across all present facilities:
- Task panel window-toggle group
- Scene menu strip Windows menu
- Command palette window entries

### Task Panel

Declare with `SceneTaskPanelSpec` passed to `ensure_scene_task_panel`. No default items — every button must be added explicitly. The optional **window toggle group** is declared with `TaskPanelWindowToggleGroupSpec(...)`, passed to `add_task_panel_window_toggle_group`, which automatically creates one toggle button per registered window with `window_management_opt_in=True`.

Window-toggle placement uses one clean API:
- `panel_rect_overrides`: per-window panel-relative rectangles for arbitrary placement (not limited to one row).
- `flow_start_slot` and `flow_slot_assignments`: slot-layout fallback for windows without explicit rectangles.

`add_scene_task_panel_items(...)` returns `SceneTaskPanelItemsResult.window_toggle_placements`, a tuple of `(window_key, control_id, panel_rect)` records for deterministic per-window geometry lookup inside the task panel.

Task panel chrome contracts:
- At most one scene-level task panel per scene.
- Task panels are scene chrome and cannot be added to windows.
- Task panels are always full-width and bottom-docked in scene space.
- Task panels are optional per scene.
- `SceneTaskPanelSpec.height` controls full panel height.
- Task panel reserved-height query returns:
  - hidden peek pixels when auto-hide is enabled;
  - full panel height when auto-hide is disabled.
- Pointer events within task-panel bounds are consumed by the task panel to prevent event fall-through.

Key types: `SceneTaskPanelSpec`, `TaskPanelButtonSpec`, `TaskPanelFocusToggleSpec`, `TaskPanelWindowToggleGroupSpec`, `RightAnchoredTaskPanelButtonSpec`.
Key helpers: `ensure_scene_task_panel`, `add_task_panel_buttons`, `add_task_panel_window_toggle_group`, `add_window_toggle_task_panel_controls`, `register_window_toggle_tooltips`.

### Scene Menu Strip

Declare with `MenuStripSpec` and passed to `add_menu_strip_from_spec()`, `add_standard_menu_strip()`, or `add_window_menu_strip()`. No default menu entries. Two optional sections: `scenes_shown=True` (Scene navigation menu) and `windows_shown=True` (Windows visibility toggles menu). The Windows section automatically filters by `window_management_opt_in` when `host.window_presentation` is available, showing only opted-in windows. When both menu strip and task panel are present with `window_presentation` available, their window lists remain synchronized through the shared `window_presentation` model. When `window_presentation` is not available, all windows in the scene are shown.

Menu strip chrome contracts:
- At most one scene-level menu strip per scene.
- At most one menu strip per window.
- Scene-level menu strips are always full-width and top-docked in scene space.
- Window-level menu strips are always full-width and top-docked within their owning window.
- Menu strips are optional per scene/window.
- Menu strip height is directly queryable from the mounted control (`rect.height` / `MenuStripControl.preferred_height()`).

Key types: `MenuStripSpec`, `MenuStripControl`, `WindowMenuOptions`, `SceneMenuOptions`.
Key helpers: `add_menu_strip_from_spec`, `add_standard_menu_strip`, `add_window_menu_strip`.

### Command Palette

Declare with `SceneCommandPaletteSpec(key=..., scene_name=...)` in `RoutedRuntimeSpec.command_palette`.  `setup_routed_runtime` registers the activation key as a **global key** — tested before focus dispatch, active-window handlers, and screen-event handlers.  This guarantees the palette is always reachable.  Each scene declares its own key; having a command palette is optional per-scene. The palette's window entries list respects `window_management_opt_in` on each window and shows only opted-in windows.

Built-in palette entry groups are configured via `PaletteBindingSpec` in `HostApplicationBindingSpec`:

- `include_scene_entries` — optional Scene auto-populate group
- `include_window_entries` — optional Window auto-populate group
- `custom_entries_provider` — user-defined callable returning `CommandEntry` values
- `group_order` — places Scene/Window groups before, after, or between custom entries

When `connect_window_presentation=True`, built-in Window entries are ordered by `task_panel_slot_index` (matching task panel toggle order), not by control id.

Key types: `SceneCommandPaletteSpec`, `PaletteBindingSpec`, `CommandEntry`.
Key helpers: `setup_scene_command_palette_key`, `setup_routed_runtime` (auto-wires when `command_palette` is set).
Key `ActionManager` methods: `bind_global_key`, `unbind_global_key`, `trigger_global_key_from_event`.

## Bounded Area API

For scene-level layout concerns that must avoid top/bottom chrome, `GuiApplication.bounded_area_rect(scene_name=None)` returns a full-width screen rect that excludes:
- scene menu strip height at the top, when present;
- task panel reserved height at the bottom, when present.

When either facility is absent, only the present chrome contributes to the excluded area.

## Import Contract

- Supported consumer imports use explicit named imports from `gui_do`.
- Star-import behavior is not part of the public contract.

## Strict Contracts

- strict contracts: no compatibility/fallback behavior in core dispatch and rendering paths.
- Scene-scoped runtime work executes only for the active scene.
- `GuiEvent` is the canonical app dispatch event object.
- Workspace restore and scheduler budget behavior are governed by runtime operating contracts.

## Enforcement

Automated tests that enforce this spec include:

- `tests/test_public_api_exports.py`
- `tests/test_public_api_docs_contracts.py`
- `tests/test_runtime_operating_contracts.py`
- `tests/test_boundary_contracts.py`

Run command:

```bash
python -m unittest tests.test_public_api_exports tests.test_public_api_docs_contracts tests.test_runtime_operating_contracts tests.test_boundary_contracts
```
