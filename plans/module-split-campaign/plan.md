# Module-Split Campaign — Oversized Modules (Debt Category 2)

**Goal:** fully resolve the oversized-module debt: split every module > ~1,300 lines
into focused structures, eliminating the E501 hotspots carried inside them.
Behavior-preserving throughout — the 5,340-test suite is the primary net.

**Baseline (measured 2027-01-01, HEAD a8798dd6):** suite 5,340 green · `ruff check .` clean ·
typecheck gate 0/0 · E501 repo-wide 1,373 (matches pyproject comment).

## Success criteria

1. No target module remains > ~1,500 lines; every extracted module has one coherent job.
2. E501 inside the split target modules → 0 (rewrapped in the tranche that moves the code);
   pyproject.toml debt comment updated to the measured repo-wide count at close-out.
3. Public API surface unchanged: root `gui_do.__all__` identical. Internal module paths are
   rewritten to the canonical folder structure in the same tranche (no shim modules); every
   consumer (tests, demo, root `__init__`, internal call sites) points at the canonical path.
4. Gates green after every tranche (see Gate block below); mypy normalized-diff shows zero added lines.
5. `docs/architecture.md` module list updated for new modules/folders at each phase close;
   contract subset green.

## Target modules and ordering

Order = debt concentration first, established convention first, risk (reference count) last.

| # | Module | Lines | E501 | Refs | Nature | Target |
|---|--------|------:|-----:|-----:|--------|-------:|
| P1 | `gui_do/features/data_driven_runtime.py` | 3,517 | 83 | 43 | facade: 46 spec dataclasses + ~80 wiring funcs | ≤ 1,400 |
| P2 | `gui_do/features/runtime_systems.py` | 2,035 | 57 | 2 | ~40 spec dataclasses + ~25 runtime classes | ≤ 900 |
| P3 | `gui_do/features/feature_lifecycle.py` | 2,482 | 55 | 38 | placement / window effects / presentation / Feature core | ≤ 1,100 |
| P4 | `gui_do/overlays/command_palette_manager.py` | 1,380 | 38 | 8 | 5 top-level classes — clean class seams | ≤ 700 |
| P5 | `gui_do/layout/window_layout_handler.py` | 2,495 | 8 | 21 | god class, ~80 methods | ≤ 1,100 |
| P6 | `gui_do/controls/chrome/window_control.py` | 1,354 | 23 | 30 | god class, 90 methods | ≤ 750 |
| P7 | `gui_do/controls/composite/panel_control.py` | 1,409 | 39 | 45 | god class, 64 methods | ≤ 750 |
| P8 | `gui_do/app/gui_application.py` | 1,719 | 54 | 85 | god class, 111 methods — most central, last | ≤ 950 |

E501 arithmetic: 357 long lines live inside P1–P8; rewrapping them at move time takes the
repo-wide count 1,373 → ~1,016. Remaining long lines (`built_in_factory.py` 45,
`menu_bar_control.py` 27, `scrollbar_control.py` 24, …) are adjacent optional work, out of scope.

**`gui_do/__init__.py` (1,352 lines) — EXCLUDED (PD-1).** Protected public API surface per the
repo's hierarchy contract; its size is the re-export manifest itself. Splitting relocates lines
without reducing complexity and risks the public-API contract tests. Override available on request.

## Folder reorganization (R-phases — runs before the P1 splits continue)

User directive (2027-01-01): group `gui_do/features/` modules into folders by system instead
of one flat pile. Per `docs/architecture.md:50` ("Prefer one canonical module path per symbol;
avoid facades and re-export wrappers") and the `hierarchy` skill conventions: namespace
subpackages (the repo's prevailing convention — only 5 of 23 gui_do folders carry
`__init__.py`), stutter-free module names, all consumers rewritten in the same tranche, no
shim modules. `docs/intent/` carries zero `gui_do.features` path references (audit unaffected).

```
gui_do/features/
├── runtime/                      data-driven runtime system
│   ├── assembly.py               ← data_driven_runtime.py (bootstrap/declare_host_actions/menu wiring/wrappers)
│   ├── models.py                 ← runtime_models.py
│   ├── spec_models.py            ← runtime_spec_models.py (T1.1)
│   ├── spec_builders.py          ← runtime_spec_builders.py
│   ├── config_builders.py        ← runtime_config_builders.py
│   ├── spec_factories.py         ← runtime_spec_factories.py
│   ├── facilities.py             ← runtime_facilities.py
│   ├── systems.py                ← runtime_systems.py
│   ├── helpers.py                ← runtime_helpers.py
│   ├── routed_helpers.py         ← runtime_routed_helpers.py
│   ├── registration_helpers.py   ← runtime_registration_helpers.py
│   ├── task_panel_helpers.py     ← runtime_task_panel_helpers.py
│   ├── tab_helpers.py            ← runtime_tab_helpers.py
│   ├── window_toggle_helpers.py  ← runtime_window_toggle_helpers.py
│   ├── effect_bindings.py        ← (T1.2 creates here)
│   └── scene_ui_helpers.py       ← (T1.3 creates here)
├── lifecycle/                    feature lifecycle system
│   ├── core.py                   ← feature_lifecycle.py
│   ├── models.py                 ← lifecycle_models.py
│   ├── layout_helpers.py         ← lifecycle_layout_helpers.py
│   └── font_roles.py             ← font_role_setup.py
└── scene/                        scene composition system
    ├── control_spec.py
    ├── task_panel_builder.py     ← scene_task_panel_builder.py (absolute imports → relative, portability fix)
    ├── presenter_control_builders.py
    └── layout_geometry.py
```

Dependency facts that keep the graph acyclic (verified): `lifecycle/core.py` → `scene/layout_geometry.py`
is function-local only; `scene/task_panel_builder.py` → `runtime/assembly.py` module-level;
`runtime/spec_models.py` → `lifecycle/core.py` module-level. No runtime import back-edge from
lifecycle/scene. Moved modules' parent-package imports deepen by one (`..` → `...`); sibling
imports drop the folder prefix.

- **R1** `runtime/`: git mv + renames; fix internal imports (depth, sibling, cross-folder);
  root `__init__.py` (12 lines) + `gui_application.py:43` + docstring path refs; rewrite test
  imports + ~20 monkeypatch seams (`gui_do.features.data_driven_runtime.*` → canonical paths);
  rewrite demo imports; `docs/architecture.md` entry-point lines. Gate.
- **R2** `lifecycle/`: same pattern (feature_lifecycle → lifecycle/core.py etc.). Gate.
- **R3** `scene/`: same pattern + convert scene_task_panel_builder absolute imports to relative. Gate.
- Facade re-export block/wrappers in `assembly.py` stay until P9 close-out (trim once all
  consumers are canonical and the P1 splits have settled what assembly retains).

## Tranche plan

### P1 — data_driven_runtime.py (facade convention already exists in `gui_do/features/`)
- **T1.1** Spec dataclasses (lines ~178–974, 46 frozen dataclasses, pure data) →
  new `gui_do/features/runtime_spec_models.py`. Facade re-exports all 46 names.
  Runtime deps into the new module: `WindowEffectsSpec` (feature_lifecycle, `default_factory`),
  `ScreenMode` (default value), `Rect`. TYPE_CHECKING: `SceneTransitionStyle`, `TelemetryConfig`,
  9 `runtime_systems` spec types, `UiNode`, `FeatureWindowBinding`. Re-point the 9 helper modules'
  TYPE_CHECKING spec imports to the canonical module.
- **T1.2** Runtime effect/service/scope binding funcs (bind_store_*, bind_observable/signal_effects,
  create_feature_operation_bus, setup/shutdown_routed_runtime, create_feature_runtime_scope,
  bind/resolve_feature_runtime_services, bind/shutdown_routed_feature_lifecycle,
  register_routed_feature_companions, bind/shutdown_feature_runtime, register_feature_companions,
  event-subscription bind/unbind) → new `gui_do/features/runtime_effect_bindings.py` (~600 lines).
- **T1.3** Scene UI assembly funcs (menus, command-palette bindings, task-panel composition incl.
  `_TaskPanelSlotNode`/`_FlexTaskPanelSlotLayout`, tooltips, hotkeys, global pointer actions,
  control key bindings, auto-sized label, shortcut overlay, accessibility helpers, window
  add_* helpers) → extend `scene_task_panel_builder.py` + new `runtime_scene_ui_helpers.py`.
- **T1.4** Tab/presenter tail (TabLayoutContext, presenter/tab builders, presented-window creators,
  make_* action/spec factories) → extend `runtime_tab_helpers.py` + new `runtime_presenter_helpers.py`
  if the tail exceeds one module.
- Facade retains: bootstrap, declare_host_actions, host menu wiring, thin `_build_*` wrappers,
  `configure_routed_feature_runtime` delegation.

### P2 — runtime_systems.py
- **T2.1** 31 frozen spec dataclasses + `DependencyValidationError` (lines 16–322) → new
  `runtime/systems_models.py` (319 lines, E501 0; stdlib-only leaf). `spec_models.py`
  TYPE_CHECKING import re-pointed `.systems` → `.systems_models` (20 names).
- **T2.2** Workflow/execution cluster (ExecutionContext*, WorkloadBudgetBroker, CheckpointRecovery,
  Saga*, WorkflowCoordinator, RecomputeOrchestrator, QoSPolicy, FeatureHealth, Replay, HotSwap) →
  `runtime/workflow_systems.py` (724→~745 after rewrap; state records `WorkflowRun`/`ExecutionContext`/
  `SagaRun` colocated with their runtimes).
- **T2.3** Pipeline/queue/capability cluster (EventPipelineRuntime, DurableOperationQueue,
  CapabilityContract, Projection, PolicyEngine, EffectLifetime, ContractMigration,
  ReactiveDependencyGraph) → `runtime/pipeline_systems.py` (699→~710; state records
  `PolicyDecision`/`DurableQueueRecord` colocated; pipeline-only privates `_SKIP`,
  `_resolve_cleanup_callable`, `_parse_version` live here; one cross-cluster edge: annotates
  `RuntimeReplayHarness` from workflow_systems — acyclic).
- **Shared helpers** (plan amendment): `_invoke_callable` + `_topological_order` + `_NodeSpec` span
  both clusters and the builder → new `runtime/systems_shared.py` leaf (53 lines); systems.py imports
  `_invoke_callable` from it (retained-builder use), clusters import it directly. The plan's
  "systems.py retains `_invoke_callable`" is satisfied behaviorally via the shared canonical module.
- `runtime/systems.py` (398 lines, E501 0) retains `RoutedRuntimeSystems`,
  `validate_feature_dependencies`, `build_routed_runtime_systems` + facade re-exports of all 55 moved
  public names (53-name test import surface + assembly's 52-name surface; zero monkeypatch seams on
  systems anywhere — audited).
- Consumer re-points (same pass): assembly.py 52-name `.systems` block → canonical
  `.pipeline_systems`/`.systems_models`/`.workflow_systems` + `.systems` for `build_routed_runtime_systems`;
  spec_models.py TYPE_CHECKING → `.systems_models`. Root `__init__.py` has zero direct systems refs.
- Constraint (hierarchy contract): faculty spec-to-runtime mapping paths in data_driven_runtime
  must keep resolving; root exports and doc references updated in the same pass if any symbol moves.

### P3 — feature_lifecycle.py
- **T3.1** Placement seam (ControlPlacementSpec, place_control*, register_placed_control,
  apply_category_visibility, make_labeled_slot_height_fn, ControlRegistry, add_group_label,
  WindowRelativeRect) → new `gui_do/features/lifecycle_placement.py`.
- **T3.2** Window effects/visibility seam (WindowEffectsSpec, normalize_window_effects_spec,
  set_window_visible_state, raise/lower_window_in_parent, minimize_window_menu_entries,
  toggle_window_visibility, _default_window_effects) → new `gui_do/features/lifecycle_window_effects.py`.
- **T3.3** Presentation seam (FeatureWindowBinding, FeatureWindowPresentationModel,
  ScenePresentationModel, SceneSetupSpec, apply_scene_setup_specs, _resolve_feature_window_size,
  create_anchored_feature_window, add_window_menu_strip) → new `gui_do/features/lifecycle_presentation.py`.
- Retained: FeatureMessage, Feature, DirectFeature, LogicFeature, RoutedFeature, FeatureManager,
  resolve_scene_selection_callback (module namesake core).

### P4 — command_palette_manager.py
- **T4.1** `_CommandPalettePanel` + `_CommandPaletteListView` + color helpers →
  new `gui_do/overlays/command_palette_views.py`; `CommandEntry`/`CommandPaletteHandle` →
  `command_palette_models.py` (or folded into views if tiny).
- **T4.2** If `CommandPaletteManager` remains > 700 lines: split input-binding/refresh vs
  execution seams.

### P5–P8 — god classes (method-group extraction)
Strategy (PD-2): extract cohesive method groups into mixin classes in sibling modules
(`_<ClassName><Group>Mixin`), inherited by the god class — preserves monkeypatched call sites
and unbound `Cls._helper` calls if tests use them. Pure geometry/state-free helpers become
module-level functions where possible. Seam map via `method_usage_scan.sh` per module BEFORE
cutting; staticmethod status and positional call shapes are frozen seams.
- **P5 window_layout_handler:** groups = geometry/chrome metrics · animation/motion ·
  layout planning (arrange/containers/placements) · row geometry & planning ·
  drop/drag session & indicator. Mixins in `gui_do/layout/window_layout_*.py`.
- **P6 window_control:** chrome paint · drag/resize gestures · titlebar/menu wiring.
- **P7 panel_control:** frame/titlebar chrome paint · resize/move gestures · content layout.
- **P8 gui_application:** event dispatch/routing · scene & window management · services/scope ·
  frame governance · theme/runtime entries. Mixins or collaborator extraction, decided per group.

### P9 — close-out
- Update `pyproject.toml` E501 comment to measured count; `docs/architecture.md` module list;
  contract subset + intent audit; full gates; demo boot check; coverage delta report.

## Gate block (every tranche, separate commands — never chained mypy+suite)

1. `ast.parse` the edited/new files.
2. `ruff check .` — clean (E501 on touched files → 0).
3. `/usr/bin/python3 tools/typecheck_gate.py` — both scopes 0.
4. `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 /usr/bin/python3 -m unittest discover -s tests` — 5,340 green.
5. Contract subset after any docs edit; demo boot (`timeout 8 … Bootstrap.py`, exit 124) at phase boundaries.

## Facade discipline

- Original module keeps re-exporting every moved public name (tests import via facade paths;
  root `__init__.py` imports from `.features.feature_lifecycle` / `.features.data_driven_runtime`).
- Internal framework call sites re-pointed to canonical modules in the same tranche (TYPE_CHECKING
  imports included).
- New modules: relative imports only, full annotations, naming follows existing
  `runtime_*` / `lifecycle_*` / subsystem-prefix conventions.

## Decision log

- **PD-1** `__init__.py` excluded from the campaign: protected public API surface; size is
  intrinsic to the re-export manifest; only 4 E501 lines. User may override.
- **PD-2** God-class splits use mixin extraction (shared `self` state, MRO-safe, keeps
  monkeypatched methods resolvable); collaborator extraction only where ownership clearly separates.
- **PD-3** New module names follow the package's existing split conventions; faculty primitives
  stay coherent inside `gui_do/features/` (hierarchy contract constraint).
- **PD-4** E501 rewrap happens inside the tranche that moves the code (formatting-only,
  behavior-preserving); repo-wide count updated once at close-out.
- **PD-5** Phase order: features trio → palette → god classes by ascending reference count →
  close-out. data_driven_runtime first (largest debt, established convention, 43 refs).
- **PD-6** Folder reorganization (R-phases) precedes the remaining P1 splits so new modules
  (effect_bindings, scene_ui_helpers, P2/P3 split targets) land in their final folders.
  Canonical paths only — no shim modules; consumers rewritten in the same tranche per
  architecture.md's "one canonical module path per symbol" pattern. Stutter-free names inside
  system folders (`runtime/spec_models.py`, not `runtime/runtime_spec_models.py`).
  Surface trim of assembly.py's re-export block/wrappers deferred to P9.

## Status log

| Tranche | Status | Result |
|---------|--------|--------|
| R1 runtime/ folder | done | 14 modules → `gui_do/features/runtime/` (stutter-free names); 14 runtime + 28 consumer files rewritten; residuals 0; suite 5,340 green; ruff clean; gate 0/0 |
| R2 lifecycle/ folder | done | 4 modules → `gui_do/features/lifecycle/` (core/models/layout_helpers/font_roles); 32 files rewritten; architecture.md + intent/root_api.md paths updated; residuals 0; suite 5,340 green; ruff clean; gate 0/0; contract subset 23 OK; intent audit passed |
| R3 scene/ folder | done | 4 modules → `gui_do/features/scene/` (control_spec, task_panel_builder←scene_task_panel_builder, presenter_control_builders, layout_geometry); task_panel_builder absolute imports → relative (portability fix); 19 files rewritten; residuals 0; suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; intent audit passed; E501 1,360 (−13 vs committed 1,373; +5 vs post-T1.1 = canonical-path import noise, deferred to P9 per PD-4). features/ now folder-only (runtime/lifecycle/scene) |
| T1.1 spec models | done | 55 dataclasses → `runtime_spec_models.py`; facade 3,517→2,773 lines; 9 helper modules re-pointed; suite 5,340 green; gate 0/0; E501 repo 1,373→1,355; new module 0 E501 |
| T1.2 effect bindings | done | 15 self-contained binding funcs → `runtime/effect_bindings.py` (217 lines moved; 322 after rewrap); assembly 2,773→2,566 lines; 10 public names re-exported into assembly facade, 5 private helpers internal; **orchestrators (setup/shutdown_routed_runtime, lifecycle/runtime bind-shutdown, companion registrants) stay in assembly — they wire scene-UI helpers that are T1.3's target, so extracting them now would be circular** (corrects the plan's self-contained-block assumption for lines 1325–1923); all 4 monkeypatch seams intact (no re-point); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; effect_bindings E501 0 (17 lines rewrapped per PD-4); E501 repo 1,360→1,343 |
| T1.3 scene UI assembly | done | 21 scene-UI funcs → new `runtime/scene_ui_helpers.py` (678 lines, E501 0); 8 task-panel composition funcs/classes (`add_task_panel_buttons`, `ensure_scene_task_panel`, `_TaskPanelSlotNode`, `_FlexTaskPanelSlotLayout`, `create_task_panel_slot_layout`, `_resolve_scene_navigation_callback`, `add_task_panel_scene_nav_button`, `add_scene_task_panel_items`) → extend `scene/task_panel_builder.py` (221→533 lines, E501 0; composition now local — builder no longer imports them from assembly); assembly facade 2,566→1,791 lines, re-imports all 23 moved public names (seam-compatible: `assembly.register_action_hotkeys`/`create_shortcut_help_overlay`/`bind_task_panel_focus_toggle` patches still intercept `setup_routed_runtime`); `_FlexTaskPanelSlotLayout` TYPE_CHECKING re-pointed in task_panel_helpers/window_toggle_helpers (+ stale cycle comment fixed); root `__all__` invariant (566 names, diffed vs HEAD); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; intent audit passed; E501 repo 1,343→1,323 |
| T1.4 tab/presenter tail | done | `TabLayoutContext` + `build_tab_builder_specs` → extend `runtime/tab_helpers.py` (284→473 lines, E501 0; scene_ui_helpers runtime import is acyclic — scene_ui_helpers imports neither tab_helpers nor assembly); 5 concrete `make_*` wrappers → `runtime/spec_factories.py` (95→220 lines, E501 0) as the public surface, cls-injection generics renamed module-private `_make_*` (assembly was the only consumer; zero test/feature references to the injection API); assembly facade 1,791→1,512 lines re-imports all 7 moved names (identity-verified: `assembly.X is canonical.X`); **9 tab/presenter injection wrappers stay in assembly** — seams (`assembly.create_anchored_feature_window`, `assembly.compute_tabbed_window_layout`, `assembly.setup_feature_presenter_tabs` patches in test_demo_feature_abstractions/test_new_factory_utilities) intercept only while the wrappers resolve names from assembly's namespace; deferred to P9 trim per PD-6; no `presenter_helpers.py` needed (tail fits existing modules — corrects the plan's conditional); P1 lands 1,512 vs ≤1,400 target, delta = seam-required injection wrappers + orchestrators, deferred to P9; root `__all__` invariant (566, identical vs HEAD); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,323→1,319 |
| T2.1–T2.3 runtime_systems | done | systems.py 2,035→398 lines (≤900 ✓): 31 specs+error → `runtime/systems_models.py` (319, leaf); workflow cluster (10 classes + WorkflowRun/ExecutionContext/SagaRun) → `runtime/workflow_systems.py` (~745); pipeline cluster (8 classes + PolicyDecision/DurableQueueRecord + `_SKIP`/`_resolve_cleanup_callable`/`_parse_version`) → `runtime/pipeline_systems.py` (~710); shared `_invoke_callable`/`_topological_order`/`_NodeSpec` → `runtime/systems_shared.py` (53, plan amendment — spans both clusters + builder); systems.py retains RoutedRuntimeSystems/validate/build + facade re-exports all 55 moved public names; assembly 52-name block + spec_models TYPE_CHECKING re-pointed to canonical (same pass); zero monkeypatch seams on systems (audited); all 5 split targets E501 0 (56 lines rewrapped per PD-4); root `__all__` invariant (566, identical vs HEAD); identity-verified facade (55× `systems.X is canonical.X`); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,319→1,263 |
| T3.1–T3.3 feature_lifecycle | done | core.py 2,482→1,077 lines (≤1,100 ✓): placement seam (ControlPlacementSpec/place_control*/register_placed_control/apply_category_visibility/make_labeled_slot_height_fn/ControlRegistry/add_group_label/WindowRelativeRect) → `lifecycle/placement.py` (460, leaf: LabelControl + models.PlacedControl runtime, all else annotation/function-local); window-effects seam (WindowEffectsSpec/normalize/set_window_visible_state/raise+lower_window_in_parent/minimize_window_menu_entries/toggle_window_visibility/_default_window_effects) → `lifecycle/window_effects.py` (326); presentation seam (FeatureWindowBinding/FeatureWindowPresentationModel/ScenePresentationModel/SceneSetupSpec/apply_scene_setup_specs/_resolve_feature_window_size/create_anchored_feature_window/add_window_menu_strip) → `lifecycle/presentation.py` (755). Cycle graph acyclic: placement/window_effects leaves; presentation→window_effects runtime; window_effects→presentation TYPE_CHECKING only (FeatureWindowBinding annotation, duck-typed pass-through at set_window_visible_state); core→all three facade. **Plan amendment:** resolve_scene_selection_callback moved to presentation (plan retain list had core — add_window_menu_strip calls it at old :1589; keeping it in core would force a function-local import to stay acyclic). Core retains TabPanelManager/FeatureMessage/Feature/DirectFeature/LogicFeature/RoutedFeature/FeatureManager + facade re-exports all 26 moved names (incl. private `_resolve_feature_window_size` for test_feature_virtual_resolution); identity-verified 26× `core.X is canonical.X`; 11 consumer re-points same pass (assembly ×2, spec_models ×2, scene_ui_helpers, tab_helpers, task_panel_builder, config_builders, registration_helpers, window_toggle_helpers, control_spec); tests/features/root `__init__` keep the core facade path (zero monkeypatch seams on lifecycle.core — audited); all 3 split targets E501 0 (16 lines rewrapped per PD-4); core.py retains 38 pre-existing E501 (deferred to P9, assembly precedent); root `__all__` invariant (566); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,263→1,247 |
| T4.1–T4.2 command_palette | done | manager 1,380→602 lines (≤700 ✓): color helpers (`_resolved_none_color`/`_resolved_highlight_color`) + `_CommandPalettePanel` + `_CommandPaletteListView` + `_move_selection_by_wheel` + `_PAD`/`_ROW_H`/`_MAX_VISIBLE_ROWS` → `overlays/command_palette_views.py` (425); `CommandEntry`/`CommandPaletteHandle` → `command_palette_models.py` (51). **Plan amendment:** execution seam (`_activate_entry` + per-kind `_activate_*_at`) → `command_palette_activation.py` (207) and builtin-entry seam (scene/window/custom collection, ordering, toggling, visibility-setter resolution) → `command_palette_builtins.py` (309) — the plan's T4.2 named only "input-binding/refresh vs execution", but the manager needed two mixin seams to land ≤700. Manager retains `CommandPaletteManager` + `_WindowPresentation` protocol + facade re-exports (CommandEntry/CommandPaletteHandle/_CommandPaletteListView/_CommandPalettePanel/_ROW_H/_PAD/_MAX_VISIBLE_ROWS + both mixins — tests import `_CommandPaletteListView`/`CommandEntry` via the manager path); action_registry `CommandEntry` imports re-pointed to `.command_palette_models` (TYPE_CHECKING + function-local `command_entries()`, same pass); mixin mypy contract: TYPE_CHECKING state declarations inside each mixin (manager owns the runtime attributes; zero runtime change — stubs never exist at runtime); runtime cycle guard AST-verified (builtins/models import manager only under TYPE_CHECKING); root `__all__` invariant (566, identical vs HEAD); all 5 modules E501 0 (37 lines rewrapped per PD-4); verify script 70 checks all-pass (facade identity ×9, `__module__` ×7, MRO order, cycle guard ×2, `__all__` parity, behavior smokes: entry defaults, handle delegation, registry + scene filter, statics, activation dispatch + suppression ids, builtin collection/ordering/visibility setter, views construction, show/hide lifecycle); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,247→1,210 |
| T5.x window_layout_handler | done | handler 2,495→242 lines (≤1,100 ✓): 66 methods split into 5 mixins per the plan's group list — geometry/chrome metrics → `layout/window_layout_geometry.py` (188: `_chrome_scale`/`_chrome`/`_work_area_rect*`/`_fallback_clamp_target`/`_clamp_target`/`_set_window_tiling_target`/`_full_window_rect`/`_natural_size`/`_natural_rect`/`_layout_rects`/`_is_mid_animation`/`_layout_reference_rect`); animation/motion → `window_layout_motion.py` (396: `_animate_window_to`/`_animate_window_zoom_only`/`_animate_window_scale_and_move`/`_apply_placement_now`/animation-state/deadline/`_cancel_window_motion`/`_set_window_zoom`/`_resize_dragged_at_grab`/`_animate_dragged_zoom_at_grab`); layout planning → `window_layout_planning.py` (446: `_bound_scene`/`_scene_snapshot`/`_ordered_windows`/`_visible_windows`/`visible_windows_snapshot`/`_center_window`/`center_windows`/`_reorder_container`/`_layout_containers`/`_apply_placements`/`arrange_windows`/`arrange_windows_for_drop`/`_drop_rects`); row geometry & planning → `window_layout_rows.py` (878: `row_state_for`/`_committed_row_geometry`/`_row_band_height`/`_plan_geometry`/`_local_row_geometry`/`row_layout`/`commit_row_layout`/`_commit_geometry`/`row_plan`/`row_bands`); drop/drag session & indicator → `window_layout_drag.py` (617: `_border_edge_intent`/`_edge_arrived`/`_apply_edge_intent_hysteresis`/`_seam_hit_extension`/`_aim_names_a_band_or_seam`/`_aim_within_edge_pad`/`row_drop`/`_commit_row_drop_local`/`arrange_windows_during_drag`/`_ensure_drag_session`/`reset_drag_preview`/`drag_drop_indicator`/`_thin_row_indicator_rect`/`_latch_drag_drop_indicator`); records/tunables (`_SceneSnapshot`/`_DragRow`/`_LocalRowEntry`/`DropIndicator` + 4 duration constants) → `window_layout_models.py` (89, layout-import-free leaf). Handler retains `__init__` + `initialize_window_positions`/`set_enabled`/`configure` + facade re-exports (DropIndicator, 4 constants, 5 mixins; 12 test files keep the handler import path). MRO: Drag → Rows → Planning → Motion → Geometry. **Special edit:** `_layout_reference_rect`'s internal unbound `WindowLayoutHandler._is_mid_animation` → `_WindowLayoutGeometryMixin._is_mid_animation` (staticmethod semantics frozen per PD-2; all 8 staticmethods verified callable unbound; zero-caller methods `_layout_rects`/`_drop_rects`/`_reorder_container`/`_layout_containers`/`_animate_window_zoom_only` moved, not removed — cruft skill scope). Mixin mypy contract: TYPE_CHECKING state declarations per mixin (handler owns runtime attributes; zero runtime change); runtime cycle guard AST-verified (no mixin/models runtime import of handler; handler runtime-imports all 5 mixins + models); `graphics/window_visibility_transition.py` constant import re-pointed to `.window_layout_models` (same pass); patch seams audited instance-level (`patch.object(app.window_tiling, …)` — MRO-safe); docs/intent/layout.md pins class names not module paths (no doc update; audit unaffected); root `__all__` invariant (566; WindowLayoutHandler import surface identity-verified); verify script 123 checks all-pass (facade identity, `__module__`/`__qualname__` attribution ×23 methods ×3, all-66-methods resolve, statics ×8, cycle guard ×7, behavior smokes: arrange/commit/drag-session/reference-rect/center/configure/set_enabled/initialize); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,210→1,203 (7 lines rewrapped per PD-4 — plan table said 8, measured 7) |
| T6.x window_control | done | handler 1,354→513 lines (≤750 ✓): ~90 methods split into 4 mixins — drag/resize gestures → `controls/chrome/window_control_motion.py` (169: titlebar shear-drag hooks `_mark_content_host_rect_dirty`/`_sync_content_host_rect`/`_translate_subtree` (static)/`_notify_presenter_resized`/`set_virtual_size`/`move_by`; class-level `shear_controller` annotation + class-body-order rationale comment travel with it); chrome paint → `window_control_paint.py` (563: chrome layout/standard draw pass/render-zoom canvas pipeline/`display_rect`/`painted_rect`/`painted_scale`/`_draw_at_native`/`_subtree_rects`/`_scale_rects`/`_restore_rects`); titlebar/menu wiring → `window_control_titlebar.py` (284: titlebar geometry/hide-control button/titlebar-control request plumbing/content mouse dispatch/`title_font_role` validation); visibility transitions → `window_control_visibility.py` (87: transition controller/effects resolution/release). **Plan amendments:** `resize` retained in the handler — its `super().resize()` only type-checks where the composition root lives (standalone mixin `super()` fails mypy; retention keeps super semantics byte-identical); `set_virtual_size`'s `self.resize` covered by a motion-mixin TYPE_CHECKING stub. Handler retains `__init__`/`set_presenter`/`resize`/`is_window`/`set_active`/pristine API/`active`/`close`/container API/`update`/event routing/`dispose` + `_WindowContentHost` + facade mixin imports (4 runtime imports, zero consumer re-points needed — panel_control drag hooks + tab_helpers `set_presenter` are instance-level, MRO-safe). MRO: Motion → Paint → Visibility → Titlebar → UiNode → ControlContainer. Mixin mypy contract: TYPE_CHECKING state declarations per mixin (handler owns runtime attributes; zero runtime change — T4/T5 pattern); paint `_subtree_rects` self-cast to UiNode; `display_rect` property stub in titlebar (read-only override contract); `resize`/`content_rect`/`title_bar_rect`/`_include_window_hide_image_button`/`_ensure_hide_control_button_visuals`/`_sync_hide_control_button_rect`/`_notify_presenter_resized` cross-mixin stubs where read. Runtime `Rect` imports promoted out of TYPE_CHECKING in motion + titlebar (runtime constructor uses; caught by boot NameError, fixed same pass). ruff UP037 `--fix` unquoted annotations in the 4 mixins (19 fixes; safe under `from __future__ import annotations`). Two segment-boundary comments restored by hand (`# Actual instantiation and event hookup...` end of `__init__`; `set_pos`/`set_rect` removal notes in motion). Runtime cycle guard AST-verified (handler runtime-imports all 4 mixins; no mixin runtime-imports window_control or siblings — motion's `_WindowContentHost` import TYPE_CHECKING-only); all 5 split targets E501 0 (22 lines rewrapped per PD-4); root `__all__` invariant (566, identical vs HEAD; `gui_do.WindowControl` identity); verify script 202 checks all-pass (cycle guard ×5, MRO order, attribution ×87 methods, statics ×5, properties ×5, class annotations, behavior smokes: construction/titlebar floor/resize/presenter hooks/set_virtual_size/move_by/content-host sync/titlebar geometry/font-role validation/titlebar controls/visibility effects+transition/drag hooks/draw at zoom 1.0+0.5 with rect restore/presenter attach-detach/close/update hooks/container API/dispose/event bounds+map-restore); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,203→1,181 |
| T7.x panel_control | done | handler 1,409→657 lines (≤750 ✓): 61 methods split into 3 mixins — window drag gestures → `controls/composite/panel_control_drag.py` (287: end_window_drag/_window_drag_limits/_note_blocked_drag_directions (static)/_clamp_window_drag_target/_should_suppress_drag_shear/_set_drag_logical_pointer/_cancel_window_tiling_motion/_preview_window_tiling_during_drag/_reset_window_tiling_drag_preview); window management → `panel_control_windows.py` (412: hit-testing/_top_window_at/_top_task_panel_at/titlebar-control dispatch/_window_hit_rect/_window_zoom/_is_window_full_scale (classmethod)/_is_titlebar_press/_window_layout_enabled/_set_window_visible_state (static)/_window_in_task_bar (classmethod)/_iter_window_presentations (static)/_resolve_window_visibility_setter (static)/active-window state/_on_window_visibility_changed/_on_window_enabled_changed/_raise_window — 27 methods); painting → `panel_control_painting.py` (262: draw_screen_phase/_draw_drop_indicator/_draw_inset_gap_connector/draw_window_phase). **Special edit:** `_set_window_visible_state`'s internal unbound `PanelControl._iter_window_presentations`/`PanelControl._resolve_window_visibility_setter` → `_PanelControlWindowsMixin.` (identical staticmethod semantics; class name absent from the mixin module). Module helpers `_drawn_rect_for`/`_grab_fraction` stay in the handler (only consumed by the retained `on_event_capture`). Handler retains `__init__`/constraints API/container API (`add*`/`set_rect`/`set_pos`/`resize`/`child_count`/`has_child`/`window_count`/`clear_children`/`remove`)/`update`/event routing (`on_event_capture` 377-line gesture orchestrator stays whole — PD-2 method-level seams only)/`draw` dispatcher. MRO: Drag → Windows → Painting → UiNode → ControlContainer; subclasses TaskPanelControl/OverlayPanelControl inherit via PanelControl (audited: no overrides of moved methods). Mixin mypy contract: TYPE_CHECKING state declarations per mixin (T4/T5/T6 pattern); painting stubs `_is_window_like` (TypeGuard) + `_clear_occluded_window_hovers_for_pointer`. Zero consumer re-points — all external calls instance-level (window_control `cast("PanelControl", parent)._set_active_window`/`_on_window_visibility_changed`/`_on_window_enabled_changed`, keyboard_manager `getattr(node, "end_window_drag")`, scene draw phases — MRO-safe); zero monkeypatch seams (audited — tests dispatch via public entry points). Runtime cycle guard AST-verified (handler runtime-imports all 3 mixins; no mixin runtime-imports panel_control or siblings); root `__all__` invariant (566, identical vs HEAD; PanelControl/TaskPanelControl/OverlayPanelControl identities); verify script 176 checks all-pass (cycle guard ×4, MRO order, attribution ×61 methods, statics ×9, classmethods ×2, property, behavior smokes: container API/constraints/panel-local anchoring/drag clamp+blocked edges+shear suppression/end_window_drag cleanup/active-window state/z-order raise/visibility+enabled hooks/presentation toggle+setter fallback/task-bar membership/titlebar hide dispatch/task-panel pointer consumption/draw phases+drop indicator+inset connector/event routing fallback/full drag gesture through on_event_capture/module helpers); suite 5,340 green; ruff clean; gate 0/0; demo boot exit 124; E501 repo 1,181→1,143 (38 lines rewrapped per PD-4) |
| T8.x gui_application | pending | |
| P9 close-out | pending | |