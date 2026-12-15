# Layout — System Intent

| | |
| --- | --- |
| Package | `gui_do/layout/` |
| Tier | 3 (layout) |
| Claim prefix | `LAY` |
| Status | `core` |
| Contracts | `docs/unified_layout_spec.md`, `docs/architecture.md` (tier placement) |

## 1. Purpose

The layout system owns **spatial arrangement**: the two-pass measure/arrange protocol and
the concrete layout engines (flex, grid, constraint, flow, dock, caret-cell, viewport)
that turn container geometry into child rectangles. Its intent, per
`docs/unified_layout_spec.md`, is a single composable layout contract so that any layout
can nest inside any other, with standardized padding/gap/inset/margin semantics.

It also owns the geometry services layout needs: lazy rect providers for nesting, a
layout registry for extensibility, responsive breakpoint selection, snap/alignment
guides for dragging, and window tiling for window-like scenes. Window tiling is a
focused-window model: the focused window keeps its natural size, peers are scaled
around it through shelf or main-plus-column arrangements, and the handler supplies
drag/drop insertion, automatic drain, workspaces, and animated placement.

## 2. Scope & Boundaries

**In scope:**

- Two-pass protocol: `LayoutPass`, `MeasureContext`, `ArrangeContext`, `LayoutRoot`.
- Engines: `FlexLayout`, `GridLayout`, `ConstraintLayout` (+ `ConstraintBuilder`),
  `FlowLayout`, `DockWorkspace`, `CellCaretLayout`.
- Declarative constraint solver: `LayoutConstraint`, `ConstraintSet`,
  `ConstraintLayoutEngine`, `AdaptivePolicy`.
- Composition: `LayoutRect`, `SupportsLayoutRect`, rect-source abstraction.
- Extensibility: `LayoutRegistry`.
- Responsive: `ResponsiveLayout`, `Breakpoint`.
- Snapping: `SnapGrid`, `AlignmentGuide`, `SnapTarget`, `SnapComposer`.
- Viewport: `Viewport` (scroll-and-zoom state).
- Window tiling: `WindowLayoutHandler`, `AnchorLayout`, and the pure shelf/focus
  solvers in `shelf_packing` (`pack_pages`, `solve`, `solve_focus`).
- Animation: `LayoutAnimator`; window tiling owns its placement tween schedule but
  delegates visual quality to `graphics`/`app`.

**Out of scope (owned elsewhere):**

- Control intrinsic size policy → `controls/` (`CTL`).
- Theme metrics (spacing tokens, radii) → `theme/` (`THM`).
- The frame loop that triggers layout passes → `app/` (`APP`).
- Which windows exist and their z-order → `app/` / `overlays/`.

## 3. Core Abstractions

- **LAY-001**: A two-pass layout engine SHALL implement the `LayoutPass` protocol:
  `measure(context)` returns the preferred `(width, height)` given available space, and
  `arrange(context)` positions children within the final rect.
- **LAY-002**: `LayoutRoot` SHALL drive the measure/arrange cycle for one engine, track
  dirtiness, and expose the most recent preferred size.
- **LAY-003**: `FlexLayout` SHALL be a row/column flex engine with standardized padding,
  gap, inset, and margin; `FlexItem` SHALL describe how one child participates (direction,
  align, justify enums govern distribution).
- **LAY-004**: `GridLayout` SHALL be a 2-D grid engine; `GridTrack` SHALL describe row/column
  track sizes and `GridPlacement` SHALL describe which cell(s) a node occupies.
- **LAY-005**: `ConstraintLayout` SHALL place registered nodes via `AnchorConstraint`s
  relative to a parent rect, with standardized padding/inset/margin; `ConstraintBuilder`
  SHALL be the fluent API for constructing and registering them.
- **LAY-006**: `ConstraintSet`/`LayoutConstraint`/`ConstraintLayoutEngine` SHALL provide a
  declarative constraint model with conflict detection and a greedy solver mapping widget
  IDs to rects; `AdaptivePolicy` SHALL be a named constraint set active above a minimum
  viewport size.
- **LAY-007**: `FlowLayout` SHALL be a line-wrapping flow engine (`FlowRow`).
- **LAY-008**: `DockWorkspace` SHALL be a serializable docking layout model (panes, tabs,
  splits) with lossless dict round-tripping.
- **LAY-009**: `ResponsiveLayout` SHALL be a breakpoint-based layout selector with an
  observable active breakpoint.
- **LAY-010**: `Viewport` SHALL be observable scroll-and-zoom state for scrollable/zoomable
  surfaces.
- **LAY-011**: The snap system (`SnapGrid`, `AlignmentGuide`, `SnapTarget`, `SnapComposer`)
  SHALL provide grid snapping and edge/center alignment detection for dragging.
- **LAY-012**: `WindowLayoutHandler` SHALL arrange window-like scene nodes into a
  centered tiling with no same-page overlaps, whose focused window keeps its natural size
  and whose peers are scaled, with live drag-preview reflow, drop insertion, and
  workspace/pagination fallbacks.
- **LAY-013**: `CellCaretLayout` SHALL place variable-size items in cells, advancing a
  caret and overflowing by cell.
- **LAY-014**: `LayoutRegistry` SHALL be a registry for named layout handler classes
  (extensibility point).
- **LAY-015**: `LayoutRect`/`SupportsLayoutRect` SHALL be lazy rect providers that let
  nested layouts compose without eager resolution.
- **LAY-016**: `LayoutAnimator` SHALL animate layout transitions via `TweenManager`.
- **LAY-017**: `AnchorLayout` SHALL be an anchor-only placement helper used by
  application/runtime window placement.
- **LAY-018**: A focused window-layout solve SHALL prefer the shelf/row arrangement
  whenever it fits its peers at or above `min_zoom`; the main-window-plus-stacked-column
  arrangement SHALL be used only as a fallback when rows cannot fit.
- **LAY-019**: A focused window-layout solve SHALL place the focused window at 100% of
  its natural size and SHALL reject candidates whose peers would fall below
  `min_zoom`.

## 4. Operations

- **LAY-020**: `LayoutRoot.update(container_rect)` SHALL run measure + arrange only when
  dirty or when the container rect changed; `mark_dirty()` SHALL signal that a new pass is
  required; `preferred_size()` SHALL return the size from the most recent measure pass.
- **LAY-021**: Every layout engine SHALL support standardized `padding`, `gap`, `inset`,
  and `margin` with the meanings defined in `docs/unified_layout_spec.md`.
- **LAY-022**: `FlexLayout.apply(container_rect)` SHALL compute and mutate child rects to
  fill the container; `add`/`remove`/`clear` SHALL manage `FlexItem`s.
- **LAY-023**: `GridLayout.place(node, placement)` SHALL register a node at a placement;
  `apply(container_rect)` SHALL compute child rects from the tracks.
- **LAY-024**: `ConstraintLayout.apply(parent_rect)` SHALL recompute and mutate the rect of
  every registered node; `apply_to(node, parent_rect)` SHALL return the resolved rect
  without mutating.
- **LAY-025**: `ConstraintSet.add(...)` SHALL detect and handle conflicts; `remove(...)`
  SHALL remove by `(target_id, attribute)`.
- **LAY-026**: `DockWorkspace.to_dict()`/`from_dict(...)` SHALL round-trip the docking model
  losslessly.
- **LAY-027**: `ResponsiveLayout.update(container_width)` SHALL evaluate breakpoints;
  `active_breakpoint()` SHALL be observable and report `"default"` when no breakpoint
  matches.
- **LAY-028**: `Viewport` SHALL support `scroll_to`/`scroll_by`/`scroll_to_item` (minimum
  scroll to make a rect visible, with padding), `clamp`, `set_zoom`/`adjust_zoom` (with
  optional anchor), screen↔local coordinate conversion, `visible_rect`, and `subscribe`.
- **LAY-029**: `SnapComposer.snap(rect, threshold_px)` SHALL return a snapped copy combining
  grid snapping and alignment-guide targets.
- **LAY-030**: `WindowLayoutHandler.arrange_windows(...)` SHALL produce a centered tiling
  with no same-page overlaps; `arrange_windows_during_drag(...)` SHALL provide a live
  drag-preview reflow; `reset_drag_preview()` SHALL forget the latched preview slot.
- **LAY-031**: `LayoutAnimator.apply_constraint`/`apply_targets` SHALL animate nodes to
  target rects; `cancel()` SHALL cancel all in-flight layout tweens immediately.
- **LAY-032**: Window focus resolution SHALL use the precedence explicit request →
  newly shown window → promoted (raised) window → previously focused window that is
  still visible → scene active window → topmost visible window.
- **LAY-033**: `arrange_windows_for_drop(...)` SHALL make the dragged window the focused
  window, resolve its insertion from the committed drag-session rects, restore the
  committed layout when the drop lands on the dragged window's own slot, and suppress
  automatic drain for interior drops.
- **LAY-034**: Automatic drain SHALL close oldest-focused eligible windows through the
  application's layout-drain closer until the focused layout fits; it SHALL NOT close
  the focused window, SHALL skip windows the closer refuses, and SHALL only run when
  focus zoom, zoom-to-fit, and automatic drain are enabled.
- **LAY-035**: When a focused solve cannot fit at `min_zoom`, the handler SHALL use the
  uniform zoom-to-fit solve; when that solution would fall below `min_zoom`, it SHALL split
  rows into workspaces/pages. Windows outside the current workspace SHALL remain
  user-visible but be suppressed from drawing and hit-testing.
- **LAY-036**: Window placement tweens SHALL animate position and render zoom in
  parallel, use the shorter visibility duration for open/close re-solves, and apply a
  capped per-window stagger so settle frames do not coincide.
- **LAY-037**: A main-plus-column focused solve SHALL center the combined main+column
  block horizontally and center each peer within the widest peer column, leaving one
  `gap` between the main window and the peer column.
- **LAY-038**: Visibility re-solves SHALL preserve existing row assignments for stable
  windows, while a window shown in the current or previous visibility delta SHALL remain
  free so a later set change re-tiles it instead of pinning it to a stale row.
- **LAY-039**: An edge drop that cannot fit at `min_zoom` SHALL retry its forced
  arrangement at `drop_min_zoom` (default `0.15`) before draining any window; only when
  that lower floor still cannot fit SHALL automatic drain run.

## 5. Invariants

- **LAY-040**: Layouts SHALL be arbitrarily nestable; nested layouts SHALL receive lazy rect
  providers (rect sources) so composition does not force eager resolution.
- **LAY-041**: Mutating `apply(...)` SHALL mutate child rects; pure variants (`apply_to`)
  SHALL NOT mutate.
- **LAY-042**: Focus and navigation order SHALL follow layout order (per
  `docs/unified_layout_spec.md`).
- **LAY-043**: `Viewport.clamp()` SHALL ensure the viewport never exceeds content bounds;
  scroll offset and zoom SHALL be observable.
- **LAY-044**: `DockWorkspace` serialization SHALL be lossless (`to_dict → from_dict` is an
  identity on the model).
- **LAY-045**: Layout engines SHALL be registered by name in `LayoutRegistry` to be
  discoverable/constructible from specs.
- **LAY-046**: A committed focused window layout SHALL keep the focused window at 1.0,
  keep every peer at or above `min_zoom`, and SHALL NOT contain overlapping rects on the
  same page; otherwise the handler SHALL drain eligible windows or fall back.
- **LAY-047**: A window outside the current workspace SHALL be marked
  `_workspace_hidden` and SHALL NOT draw or receive pointer input while its own
  `visible` flag still records user intent.
- **LAY-048**: Automatic drain SHALL NOT remove the focused window and SHALL NOT remove
  a window whose layout-drain close is refused by the application.
- **LAY-049**: A drag gesture SHALL resolve drop insertion against the committed
  drag-session rects, so preview reflow cannot reorder unaffected windows; their spatial
  reading order SHALL be preserved for the whole gesture.
- **LAY-054**: When a solve contains more than one window and no explicit row break,
  it SHALL target the smallest row count at or above the greedy split that is closest to
  `ceil(sqrt(window_count))`, keeping row counts within one of each other when the
  square-ish rows fit. Focused solves SHALL prefer that square-ish layout over a single
  row with larger peers; if the square-ish split is impossible at `min_zoom`, the solver
  SHALL fall back to the best available row split.
- **LAY-055**: An explicit top-centre snap SHALL bypass the own-slot no-op and SHALL
  place the target window alone in the first row whenever a focused solution exists, even
  when the target is already scaled down in that row; only the target's own row is forced,
  and the remaining windows keep their relative order.

## 6. Relationships

- **LAY-050**: `layout` SHALL depend on lower tiers and on `scheduling/` (via
  `LayoutAnimator` → `TweenManager`) and `data/` (observable viewport/breakpoint state). It
  SHALL NOT import from `controls/`, `app/`, `overlays/`, or `features/`.
- **LAY-051**: Consumed by `controls` (layout managers attached to `UiNode`), `app` (window
  placement via `WindowLayoutHandler`/`AnchorLayout`, tiling configuration, and the drain
  closer), and `features` (task-bar window lifecycle and placement metadata).
- **LAY-052**: `docs/unified_layout_spec.md` is the normative spec this document implements;
  conflicts resolve in favor of the spec until this layer is ratified.
- **LAY-053**: `WindowLayoutHandler` SHALL NOT depend on application- or feature-level
  close policy directly; automatic drain SHALL be driven through a caller-supplied
  `Application.close_window_for_layout_drain`-style callback.

## 7. Development Notes

- **Two constraint systems coexist**: anchor-based `ConstraintLayout` (operates on
  `UiNode`s) and the declarative `ConstraintSet`/`ConstraintLayoutEngine` (operates on
  widget IDs, with `AdaptivePolicy`). `docs/unified_layout_spec.md` lists "ConstraintLayout"
  as one of the seven schemes; the intent should clarify which is canonical or how the two
  relate. This is the most significant open question in the subsystem.
- `docs/unified_layout_spec.md` lists `AbsoluteLayout`, but no `absolute_layout` module was
  found in the inventory. Confirm where it is implemented or whether it is unbuilt.
- `CellCaretLayout` appears demo-showcase-driven; its generality as a framework engine
  needs review.
- `WindowLayoutHandler` is now a window-management policy layer (focus zoom, auto drain,
  workspaces, drag/drop insertion) while `shelf_packing` owns pure geometry. Whether that
  policy belongs in `layout/` or `app/` should be revisited against
  `docs/architecture.md` tier rules.
- Window motion uses the graphics animation-quality policy and the app frame governor;
  the layout constants (`WINDOW_TILING_ANIMATION_DURATION_SECONDS`,
  `WINDOW_TILING_VISIBILITY_ANIMATION_DURATION_SECONDS`, stagger caps) are shared with
  the window transition controller. Keep those durations aligned when changing either
  layer.
- The rect-source abstraction appears in many signatures but its defining module/protocol
  should be pinned once located.