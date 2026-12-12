# Introspection — System Intent

| | |
| --- | --- |
| Package | `gui_do/introspection/` |
| Tier | 10 (specialized) |
| Claim prefix | `INS` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §2 |

## 1. Purpose

The introspection system provides **runtime inspection tooling**: a property registry and inspector
model for querying/editing `UiNode` properties, and a uniform-grid spatial index for fast point and
rect queries across a scene. Its intent is to support debugging, developer tooling, and hit-testing
without scanning the whole scene graph.

## 2. Scope & Boundaries

**In scope:**

- Property inspection: `PropertyRegistry`, `PropertyDescriptor`, `PropertyInspectorModel`,
  `InspectedProperty`.
- Spatial indexing: `SceneSpatialIndex` (uniform grid).

**Out of scope (owned elsewhere):**

- Control definitions → `controls/` (`CTL`). Layout rect computation → `layout/` (`LAY`).
- Debug drawing → `graphics/` (`GFX`).

## 3. Core Abstractions

- **INS-001**: `PropertyRegistry` SHALL collect `ui_property` descriptors per class: `register(cls,
  descriptor)`, `descriptors_for(node_or_class)`, `all_classes()`, `clear()`.
- **INS-002**: `PropertyDescriptor` SHALL be metadata for one introspectable property on a `UiNode`.
- **INS-003**: `PropertyInspectorModel` SHALL be a queryable/editable property view for one inspected
  object: `target()`, `properties()`, `grouped()`, `get_value(name)`, `set_value(name, value)`.
- **INS-004**: `SceneSpatialIndex` SHALL be a uniform-grid spatial index for fast point and rect
  queries: `build(scene)`, `update_node(node)`, `remove_node(node)`, `query_point(x, y)`,
  `query_rect(rect)`, `node_count()`, `cell_size()`.

## 4. Operations

- **INS-020**: `PropertyRegistry.register(cls, descriptor)` SHALL manually register a
  `PropertyDescriptor` for `cls`; `descriptors_for(node_or_class)` SHALL return all descriptors for a
  node/class.
- **INS-021**: `PropertyInspectorModel.get_value(name)`/`set_value(name, value)` SHALL read/write a
  property on the target object.
- **INS-022**: `SceneSpatialIndex.build(scene)` SHALL rebuild the index from all nodes reachable in
  `scene`; `query_point`/`query_rect` SHALL return visible, enabled nodes.
- **INS-023**: `SceneSpatialIndex.update_node(node)` SHALL re-insert one node after its rect has
  changed; `remove_node(node)` SHALL remove a single node.

## 5. Invariants

- **INS-040**: `SceneSpatialIndex` SHALL index only visible, enabled nodes (query results are visible
  and enabled).
- **INS-041**: `PropertyInspectorModel` SHALL be queryable AND editable (`get_value`/`set_value`) — a
  live inspection view, not read-only.
- **INS-042**: `PropertyRegistry` SHALL be clearable (`clear()`) for test isolation.

## 6. Relationships

- **INS-050**: `introspection` SHALL depend on `controls` (`UiNode`, `ui_property`) and `layout`
  (rects for the spatial index). It SHALL NOT import `app/` or `features/`.
- **INS-051**: Consumed by `overlays` (inspector panels), `app` (debug tooling), and `features`
  (property inspection).
- **INS-052**: `introspection` provides property inspection and spatial queries for debugging and
  tooling.

## 7. Development Notes

- `PropertyRegistry` + `ui_property` descriptors — confirm controls declare properties via
  `ui_property` and that introspection reads them (the decorator → registry → inspector chain).
- `SceneSpatialIndex` is a uniform grid — confirm `cell_size` selection and rebuild cost; determine
  whether it is used for hit-testing in `overlays`/`controls` or only tooling.
- `PropertyInspectorModel` is "queryable/editable" — confirm it backs an inspector UI (`overlays`) or
  a debug panel.
- `InspectedProperty` has no docstring — confirm its role (a snapshot of a property value?).