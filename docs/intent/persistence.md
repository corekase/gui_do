# Persistence — System Intent

| | |
| --- | --- |
| Package | `gui_do/persistence/` |
| Tier | 10 (persistence) |
| Claim prefix | `PRS` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §2, §5 |

## 1. Purpose

The persistence system owns **durability and restoration**: point-in-time scene snapshots, typed
settings backed by observables, schema-versioned snapshot migration, workspace save/restore across
scenes/features/settings, and animated scene transitions. Its intent is to let a user's session be
captured, stored, migrated across schema versions, and restored deterministically.

## 2. Scope & Boundaries

**In scope:**

- Snapshots: `NodeSnapshot`, `SceneSnapshot`.
- Settings: `SettingsRegistry`, `SettingDescriptor`.
- Migration: `SchemaVersion`, `VersionedSnapshot`, `MigrationStep`, `MigrationRegistry`,
  `SnapshotMigrator`, `MigrationError`.
- Workspace: `WorkspaceState`, `WorkspacePersistenceManager`.
- Transitions: `SceneTransitionManager`, `SceneTransitionStyle`.

**Out of scope (owned elsewhere):**

- Application state in memory → `state/` (`STA`). Feature state → `features/` (`FEAT`).
- File dialogs → `overlays/` (`OVL`).

## 3. Core Abstractions

- **PRS-001**: `NodeSnapshot` SHALL be serialisable state for one `UiNode`; `SceneSnapshot` SHALL be
  a point-in-time snapshot of selected nodes' rect/visibility/enabled state: `capture(scene)`,
  `from_nodes(nodes)`, `restore(scene)`, `to_dict`/`from_dict`, `save`/`load` (JSON).
- **PRS-002**: `SettingsRegistry` SHALL be a named registry of typed settings, each backed by an
  `ObservableValue`: `declare(namespace, key, default)`, `get`/`get_value`/`set_value`,
  `reset`/`reset_all`, `namespaces`/`keys`, `describe`/`all_descriptors`, `set_file_path`/`save`/`load`
  (JSON).
- **PRS-003**: `SchemaVersion` SHALL be a comparable `(major, minor)` schema version;
  `VersionedSnapshot` SHALL be a snapshot dict that carries its own schema version.
- **PRS-004**: `MigrationRegistry` SHALL be a directed graph of `MigrationStep`: `register(step)`,
  `find_path(from_version, to_version) -> ordered steps or None`.
- **PRS-005**: `SnapshotMigrator` SHALL be the top-level API for migrating `VersionedSnapshot`
  objects: `migrate(snapshot, target_version)`, `can_migrate(from, to)`.
- **PRS-006**: `WorkspaceState` SHALL be a serialisable workspace/session payload: `to_dict`/`from_dict`,
  `save`/`load`.
- **PRS-007**: `WorkspacePersistenceManager` SHALL coordinate save/restore across scene snapshots,
  features, and settings: `register_settings`/`unregister_settings`, `capture(app)`,
  `restore(state, app) -> structured summary`, `capture_dock`/`restore_dock` (`DockWorkspace`).
- **PRS-008**: `SceneTransitionManager` SHALL be an animated wrapper around
  `GuiApplication.switch_scene`: `set_default`/`set_style(SceneTransitionStyle)`, `go(scene_name)`,
  `is_animating`, `draw(...)`.

## 4. Operations

- **PRS-020**: `SceneSnapshot.capture(scene, include_ids)` SHALL capture current state from all (or
  selected) nodes; `restore(scene)` SHALL apply stored state back to matching nodes.
- **PRS-021**: `SettingsRegistry.declare(namespace, key, default)` SHALL declare a setting and return
  its `ObservableValue`; `set_value` SHALL update the value and fire subscribers.
- **PRS-022**: `SettingsRegistry.save()`/`load()` SHALL write/read all settings to/from a JSON file
  (path set via `set_file_path`).
- **PRS-023**: `MigrationRegistry.find_path(from, to)` SHALL return an ordered list of steps that
  migrate from → to, or `None` if no path exists.
- **PRS-024**: `SnapshotMigrator.migrate(snapshot, target_version)` SHALL return a new snapshot
  migrated to the target version; `can_migrate` SHALL return whether a path exists.
- **PRS-025**: `WorkspacePersistenceManager.capture(app)` SHALL capture workspace state; `restore(state, app)`
  SHALL restore workspace state and return a structured summary report.
- **PRS-026**: `SceneTransitionManager.go(scene_name)` SHALL switch to the scene with an animated
  transition; `draw(...)` SHALL draw the active transition overlay on top of the current frame.

## 5. Invariants

- **PRS-040**: `SceneSnapshot` SHALL be JSON-serialisable (`to_dict`/`from_dict` round-trip).
- **PRS-041**: `SettingsRegistry` SHALL back each setting with an `ObservableValue` (reactive settings).
- **PRS-042**: Snapshot migration SHALL be graph-based (`MigrationRegistry` finds a path);
  `MigrationError` SHALL be raised when no path exists.
- **PRS-043**: `WorkspacePersistenceManager` SHALL coordinate save/restore across scene snapshots,
  features, and settings — not just one.
- **PRS-044**: `SceneTransitionManager` SHALL be an animated wrapper around `switch_scene` (it
  decorates scene switching, it does not replace it).
- **PRS-045**: `SettingsRegistry.reset(namespace)` SHALL revert all settings in the namespace to their
  declared defaults.

## 6. Relationships

- **PRS-050**: `persistence` SHALL depend on `data` (`ObservableValue`), `controls` (`NodeSnapshot`
  for `UiNode`), `layout` (`DockWorkspace`), and reference `app` (`GuiApplication` for
  `SceneTransitionManager`). It SHALL NOT import the repository-root consumer `features/` package.
- **PRS-051**: Consumed by `app` (workspace save/restore, scene transitions), `features` (settings),
  and `controls` (node snapshots).
- **PRS-052**: `persistence` provides snapshots, settings, schema migration, workspace persistence,
  and scene transitions.

## 7. Development Notes

- `SceneSnapshot` captures rect/visibility/enabled — confirm whether it captures full control state
  or only layout/visibility state (`NodeSnapshot` may be partial).
- `SettingsRegistry` is JSON-backed; confirm whether other formats (TOML, INI) are intended or JSON
  is canonical.
- `SnapshotMigrator`/`MigrationRegistry` is a versioned-snapshot migration system; confirm it is
  wired into `SceneSnapshot`/`WorkspaceState` or is a standalone system.
- `WorkspacePersistenceManager.capture_dock`/`restore_dock` references `DockWorkspace` (`layout/`);
  confirm the `persistence` → `layout` dependency is acceptable per tier rules.
- `SceneTransitionManager` draws transitions; confirm it integrates with `Renderer`/`DrawContext`
  (`graphics/`) rather than drawing directly.