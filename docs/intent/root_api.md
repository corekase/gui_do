# Root API & Entry Points — System Intent

| | |
| --- | --- |
| Package | `gui_do/` (root `__init__.py`) |
| Tier | n/a (the public surface itself) |
| Claim prefix | `ROOT` |
| Status | `core` |
| Contracts | `docs/public_api_spec.md` (root import contract), `docs/package_contracts.md`, `docs/architecture.md` (tier placement), `docs/architecture_boundary_spec.md` |

## 1. Purpose

The root `gui_do/__init__.py` is the **single public import surface** for the framework. Everything a
consumer needs is re-exported here, organized into tiers that reflect dependency order and
recommendation. Its intent is to let consumer code depend on `gui_do` as one stable namespace without
knowing (or reaching into) the internal module layout.

## 2. Scope & Boundaries

**In scope:**

- The root import contract (`from gui_do import <name>`).
- The explicit `__all__` export list and its tier organization.
- The recommended entry point (`bootstrap_host_application`).
- Package-level side effects at import (version, DPI awareness).

**Out of scope (owned elsewhere):**

- Subsystem behavior → the per-subsystem intent docs (`events.md`, `app.md`, ...).
- The demo/consumer application → `demo_features/` (outside the package boundary).

## 3. Core Abstractions

- **ROOT-001**: The root `gui_do/__init__.py` SHALL be the single public import surface; consumer
  code SHALL import via `from gui_do import <name>`.
- **ROOT-002**: The root SHALL define an explicit `__all__` listing every official export;
  `from gui_do import *` SHALL import only names in `__all__`.
- **ROOT-003**: Consumer code SHALL use root-level **named imports only** — no star imports, and no
  reaching into `gui_do.*` submodule internals.
- **ROOT-004**: The root SHALL re-export names from all subsystem packages so consumers need not know
  the internal module layout.
- **ROOT-005**: The root SHALL set `__version__` from `gui_do/_version.py` (the single source of
  truth for the version).
- **ROOT-006**: The root SHALL enable Windows DPI awareness at import time
  (`_enable_windows_dpi_awareness`) to avoid scaled client-area padding; it is a no-op on non-Windows.
- **ROOT-007**: The root SHALL organize `__all__` into tiers (Tier 1–32) reflecting dependency order
  and recommendation; **Tier 1 = primary entry points & data-driven APIs**.
- **ROOT-008**: `bootstrap_host_application(host, config: HostApplicationConfig)` SHALL be the
  recommended entry point for building a new application (data-driven, declarative specs).

## 4. Operations

- **ROOT-020**: `bootstrap_host_application(host, config)` SHALL bootstrap a host application from
  declarative specs (defined in `features/data_driven_runtime.py`).
- **ROOT-021**: `from gui_do import GuiApplication` SHALL provide the core application coordinator
  (Tier 2).
- **ROOT-022**: `from gui_do import Feature, DirectFeature, LogicFeature, RoutedFeature` SHALL
  provide the feature-composition base classes (Tier 1).

## 5. Invariants

- **ROOT-040**: The public API SHALL be a stable surface across releases; renaming or removing an
  `__all__` name SHALL be treated as a breaking change.
- **ROOT-041**: The root SHALL NOT import `demo_features` (boundary contract,
  `docs/architecture_boundary_spec.md`).
- **ROOT-042**: `__version__` SHALL match `gui_do/_version.py` (single source of truth; the maintainer
  edits it manually and owns release tags).

## 6. Relationships

- **ROOT-050**: The root SHALL re-export from all 20 subsystem packages; it is the aggregation point.
- **ROOT-051**: The tier ordering in `__all__` SHALL reflect the tier structure in
  `docs/architecture.md` (root → events/data/scheduling → graphics → layout → theme → focus →
  actions → controls → overlays → app/features → specialized).
- **ROOT-052**: The public API contract SHALL be enforced by `tests/test_public_api_exports.py` and
  `tests/test_public_api_docs_contracts.py` against `docs/public_api_spec.md`.

## 7. Development Notes

- **Tier gaps**: Tiers 20–24 are absent from `__all__` (present: 1–19, then 25–32). Confirm whether
  these are reserved or were removed.
- **Imported-but-unofficial names**: 575 names are imported; 548 are in `__all__`. The 27 that are
  imported but NOT in `__all__` (e.g. `AccessibilityBus`, `SoundEventBus`, `RenderTarget`,
  `LiveRenderTarget`, `OffscreenRenderTarget`, `UndoContextManager`, `Camera2D`, `Node2D`,
  `SceneGraph2D`, `ThemeInvalidationBus`, `SoundCue`, `SoundBankRegistry`, `ControlDefinition`,
  `AsyncFieldValidator`, `AsyncFormValidator`, `WindowLayoutHandler`, ...) are reachable via
  `from gui_do import X` but are not official exports. Confirm whether each should be added to
  `__all__` or is an intentional internal re-export.
- **Tier 18 "ADVANCED RUNTIME" (91 names)** is mostly helper functions (`place_control`,
  `add_group_label`, `split_slot_bounds`, `minimize_window_menu_entries`, ...). Confirm whether these
  belong on the public surface or are internal helpers that leaked into the root.
- **Tier 1 (131 names)** is the recommended data-driven surface (`FeatureSpec`, `WindowSpec`,
  `RuntimeSceneSpec`, `ActionSpec`, `bootstrap_host_application`, ...). Confirm docs/tests steer new
  apps here rather than at the lower-level `GuiApplication` wiring.
- **Import-time side effect**: the root calls `_enable_windows_dpi_awareness()` at import. Confirm
  this is acceptable (it is a process-wide Windows setting) and that it is a no-op elsewhere.
- **`__version__` / versioning**: per `AGENTS.md`, `gui_do/_version.py` is the maintainer's release
  control; do not bump versions or create tags unless explicitly asked.