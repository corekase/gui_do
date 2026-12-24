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
**row model**: the layout is an ordered list of rows, each row scaling its members
together to fit the work-area width, rows stacking and shrinking together when the
stack overflows, and a row that cannot fit draining its own least-recently-focused
member. There are no pages, workspaces or focus column. A drag gesture reflows only
the rows it touches: rows are added and removed live during the gesture, the vertical
reaction is position-only, edge gestures read the dragged window's border contact
against the work area, and the logical mouse position owns the aim.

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
- Window tiling: `WindowLayoutHandler` and the pure row engine in `row_layout`
  (`layout_rows`, `row_scale`, row structure helpers).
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
  row-model tiling with no same-row overlaps, every member of a row sharing that row's
  scale, with live drag-preview reflow and drop insertion.
- **LAY-013**: `CellCaretLayout` SHALL place variable-size items in cells, advancing a
  caret and overflowing by cell.
- **LAY-014**: `LayoutRegistry` SHALL be a registry for named layout handler classes
  (extensibility point).
- **LAY-015**: `LayoutRect`/`SupportsLayoutRect` SHALL be lazy rect providers that let
  nested layouts compose without eager resolution.
- **LAY-016**: `LayoutAnimator` SHALL animate layout transitions via `TweenManager`.
- **LAY-017**: `AnchorLayout` SHALL be an anchor-only placement helper used by
  application/runtime window placement.
- **LAY-018**: A window layout SHALL be an ordered list of rows; each row SHALL scale
  its members by one shared factor until the strip fits the work-area width, never above
  1.0, and a row SHALL share one band so its titlebars align.
- **LAY-019**: A row's height SHALL be its tallest member at that scale; rows SHALL
  stack from the work-area top separated by `gap`. When a canonical solve (open/close/
  visibility reflow) overflows the work area, every row SHALL shrink by the same factor
  rather than being dropped or redistributed; a drag gesture's vertical reaction is
  position-only -- rows below a changed band shift by the band delta without rescaling.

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
- **LAY-030**: `WindowLayoutHandler.arrange_windows(...)` SHALL produce a row-model tiling
  with no same-row overlaps; `arrange_windows_during_drag(...)` SHALL provide a **row-local**
  live drag-preview reflow -- only the affected rows react and untouched windows stay
  byte-equal; `reset_drag_preview()` SHALL forget the drag session and preview diagnostics
  while the latched preview plan survives the release reset until the drop commit consumes
  it, and a new gesture SHALL clear any leftover latch.
- **LAY-031**: `LayoutAnimator.apply_constraint`/`apply_targets` SHALL animate nodes to
  target rects; `cancel()` SHALL cancel all in-flight layout tweens immediately.
- **LAY-032**: Window focus resolution SHALL use the precedence explicit request →
  newly shown window → promoted (raised) window → previously focused window that is
  still visible → scene active window → topmost visible window.
- **LAY-033**: A drop SHALL be classified from the dragged window's border contact against
  the work area: a border within the pad of a work-area edge SHALL classify the gesture at
  that edge -- left/right splicing at the aimed row's ends, top/bottom opening a new row at
  that end once the window arrived at that edge during the drag. The logical mouse position
  SHALL own the aim: the row whose band the coordinate is over, the within-row order among
  the members' drawn centres, and the gap seam. The window's body centre SHALL NOT be the
  drop coordinate, and the optional menu bar and task panel SHALL NOT influence the
  classification.
- **LAY-034**: A row that would scale below `min_zoom` SHALL drain its own
  least-recently-focused member through the application's layout-drain closer until the
  row fits, and SHALL NOT drain any member of another row.
- **LAY-035**: The layout SHALL NOT paginate into workspaces or pages: overflow is paid
  for by scaling the rows and, below `min_zoom`, by per-row eviction. Every window the
  user has visible SHALL remain visible and hit-testable.
- **LAY-036**: Window placement tweens SHALL animate position and render zoom in
  parallel, use the shorter visibility duration for open/close re-solves, and apply a
  capped per-window stagger so settle frames do not coincide.
- **LAY-037**: Each row's strip SHALL be centred horizontally within the work area, and
  members SHALL keep the row's order.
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
- **LAY-046**: A committed layout SHALL keep every member of a row at that row's single
  scale, at or above `min_zoom`, with non-overlapping drawn boxes entirely inside the
  work area.
- **LAY-047**: A row left with no members SHALL be removed from the structure, and the
  remaining rows SHALL re-lay out without it.
- **LAY-048**: Per-row eviction SHALL NOT remove the dragged window and SHALL skip any
  window whose layout-drain close the application refuses.
- **LAY-049**: A drag gesture SHALL resolve drop insertion against the committed
  drag-session rects, so preview reflow cannot reorder unaffected windows; their spatial
  reading order SHALL be preserved for the whole gesture.
- **LAY-054**: When a solve contains more than one window and no explicit row break,
  it SHALL target the smallest row count at or above the greedy split that is closest to
  `ceil(sqrt(window_count))`, keeping row counts within one of each other when the
  square-ish rows fit. Focused solves SHALL prefer that square-ish layout over a single
  row with larger peers; if the square-ish split is impossible at `min_zoom`, the solver
  SHALL fall back to the best available row split.
- **LAY-055**: There SHALL be no snap-to-top action: no open path, focus change, double
  click or task-bar click SHALL re-place or rescale the layout. A window only changes row
  when the user drags it or when a drop targets it.
- **LAY-056**: A drag gesture SHALL add and remove rows live: an edge or gap drop SHALL
  open a row during the gesture, and a source row left without members SHALL be removed
  during the gesture.
- **LAY-057**: During a drag gesture, windows outside the affected rows SHALL keep their
  committed rect and zoom byte-for-byte, and no tween SHALL fire for them.
- **LAY-058**: A within-row reorder SHALL leave the row's scale and band invariant; only
  that row's member positions SHALL move.
- **LAY-059**: A row-to-row join SHALL rescale only the destination row, capped to the
  vertical space the other rows leave and floored at the commit zoom floor; the source row
  SHALL keep its committed scale with its band shrunk to the tallest remaining member. When
  the floored band still does not fit the work area, every non-destination row SHALL
  compress by one uniform factor so the restacked rows fit (the source row included).
- **LAY-060**: A new row opened by a drag SHALL be capped to the vertical space the other
  rows leave, floored at `min_zoom`.
- **LAY-061**: A boundary new row (one a top or bottom edge gesture opens at the beginning
  or end of the arrangement) SHALL NOT join away below the floor; the whole arrangement
  SHALL compress so the requested end row opens holding the dragged window alone and the
  restacked rows fit the work area.
- **LAY-062**: An interior new row (one a gap insert opens between existing rows) SHALL NOT
  join away below the floor; when the stack overflows the whole arrangement SHALL compress
  by one uniform factor so the row opens holding the dragged window alone and the restacked
  rows fit the work area.
- **LAY-063**: During a drag gesture the vertical edge row-opening intent SHALL be latched
  with hysteresis: once the dragged window's drawn border reaches a work-area edge's
  activation pad with the arrival gate satisfied, the intent to open a row at that edge
  SHALL persist while the border remains within a release margin beyond the pad, and SHALL
  release only when the border moves past that margin or the opposite edge is contacted.
  The vertical edge intent SHALL yield to the pointer-owned aim (LAY-033) whenever the aim's
  coordinate is inside a row band or a gap seam hit zone AND outside the contacted edge's
  activation pad: the band/gap target the pointer names wins, and no row opens at the edge.
  An aim within the contacted edge's activation pad SHALL still confirm the edge row-opening
  gesture.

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
- `WindowLayoutHandler` is a thin adapter (membership repair, eviction wiring, animated
  commit) over `row_layout`, which owns the pure geometry. Whether that adapter belongs in
  `layout/` or `app/` should be revisited against `docs/architecture.md` tier rules.
- Window motion uses the graphics animation-quality policy and the app frame governor;
  the layout constants (`WINDOW_TILING_ANIMATION_DURATION_SECONDS`,
  `WINDOW_TILING_VISIBILITY_ANIMATION_DURATION_SECONDS`, stagger caps) are shared with
  the window transition controller. Keep those durations aligned when changing either
  layer.
- The rect-source abstraction appears in many signatures but its defining module/protocol
  should be pinned once located.
- **Border-contact edge gestures, pointer-owned aim (2026-12-21 directive)**: LAY-033
  classifies edge gestures from the dragged window's border contact against the work area
  (arrival-gated for top/bottom); the logical mouse position owns the aimed row, the
  within-row order and the gap seam. The window's body centre is never consulted for the
  aim, superseding the earlier body-centre fallback. The degenerate no-pointer call
  (`arrange_windows_for_drop`/`row_drop` without a point) stands in the window's natural
  centre.
- **Dead diagnostics**: `last_zoom`, `last_overflow` and `focus_zoom_enabled` on
  `WindowLayoutHandler` are write-only (never read). The `MANUAL.md` drift was resolved by
  the `manual` skill regeneration (2026-12-24): the manual no longer promises them.
  Removing the dead attributes from the handler is a separate `cruft` pass.
- **Boundary-row compression amends LAY-060 (2026-12-21)**: the "below the floor, join the
  nearest row" fallback no longer applies to boundary new rows. A top/bottom edge drop in a
  full work area used to fold into an existing row, so the requested end row never opened,
  and the row count could never exceed the window count (contradicting LAY-056: "an edge or
  gap drop SHALL open a row"). A boundary row compresses the whole arrangement by one
  uniform factor and takes exactly the space the other rows leave, so the restack fits by
  construction (a measured 1 px rounding overshoot preceded the remainder rule). Edge
  classification (drawn borders vs the work area) and the arrival gate are unchanged; only
  the fit below the floor changed. The join fallback this note left for interior gap inserts
  (LAY-062) was removed the same day -- see "Interior gap-insert compression amends
  LAY-062" below. Pinned by `tests/test_window_edge_row_compression.py`.
- **Drag hint edge-intent hysteresis (2026-12-21)**: LAY-033's border-contact edge
  classification is stateless, so a dragged window's border oscillating across a
  work-area edge's activation pad flips the top/bottom row-opening intent every tick and
  the drop hint bounces between the edge row and the band/gap targets (the "more than one
  drop indicator" report). LAY-063 latches the vertical edge intent for the duration of
  the gesture: a release margin (`row_edge_release_margin`, px beyond the activation pad)
  holds the intent while the border lingers near the edge, and a decisive move past it --
  or contact with the opposite edge -- re-latches. Horizontal (left/right) intent and the
  band/gap aim stay aim-driven and are never latched, so within-row ordering and seam hits
  still track the pointer. The latch is session-scoped: cleared on session capture,
  `reset_drag_preview`, and the commit, so no later gesture inherits it. Because the
  commit consumes the latched preview plan, stabilising the classification stabilises the
  hint and the landing together. Pinned by `tests/test_window_drop_indicator.py`.
- **Interior gap-insert compression amends LAY-062 (2026-12-21)**: a gap insert in a full
  work area used to dissolve the row the classification opened. The join-nearest fallback
  folded the dragged window into the nearest peer row below the floor, so the drop hint
  painted the seam strip while the commit appended the window to a peer row -- an
  untruthful hint and a direct contradiction of LAY-056 ("an edge or gap drop SHALL open a
  row"). The fallback is removed for interior inserts as well: any new row that cannot fit
  at the floor compresses the whole arrangement by one uniform factor (LAY-060's cap with
  LAY-061's compression) and holds the dragged window alone, so the seam hint, the preview
  plan and the landing agree by construction. LAY-062 amended in the same change. Pinned by
  the full-work-area seam test in `tests/test_window_insert_between_rows.py`.
- **Aim ownership yields the edge latch (2026-12-23)**: LAY-063's latch held the vertical
  edge intent even when the pointer aimed at a row band, so a tall window whose drawn
  border rests on the edge pad -- a size/clamping side effect of following the pointer, not
  a deliberate edge gesture -- hid the join highlight for the row the user was pointing at
  (the "no landing drop highlight" report; touching a horizontal edge flipped the
  classification to a splice and the highlight appeared). LAY-033's pointer-owned aim now
  amends the latch: when the aim's coordinate is inside a row band or a gap seam hit zone
  AND outside the contacted edge's activation pad, the vertical edge intent yields and the
  band/gap target wins. An aim within the contacted edge's pad still confirms the edge
  gesture (the edge-row tests aim within a pad's width of the border), and the latch still
  holds the edge intent while the aim names no band or seam, so anti-flicker is intact.
  Horizontal (left/right) intent is unaffected -- it never participates in the latch.
  Pinned by `tests/test_window_drop_indicator.py` and the edge-row compression suite.
- **Drop aim reads the hardware pointer under relative-motion capture (2026-12-23)**:
  LAY-033's pointer-owned aim read the logical pointer, which under relative-motion
  titlebar capture is a virtual cursor the panel re-anchors to the clamped titlebar on
  every motion tick (the drag pointer sync). A tall window clamped at a screen edge
  therefore pinned the aim to the titlebar, so the bottom activation pad and the append
  zone below the last band were unreachable and the drag-to-bottom never fired. The
  drop aim now reads the hardware pointer position (`raw_pos`) first: the pointer truly
  owns the aim and reaches the low zones, while the warped virtual cursor still anchors
  the gesture and the release sync.
- **Flush-start windows cannot open a row at their flush edge (2026-12-23 decision)**:
  the arrival gate (LAY-033) rejects a top/bottom row-opening gesture at an edge the window
  started flush against -- a border merely *being* at the edge is not the push gesture.
  Confirmed as intended behaviour after the drag-to-bottom report: the controls demo is the
  tallest member of its row, so its drawn bottom rests flush on `work.bottom` from the
  session start; dragging it downward can never open a bottom row -- the gate rejects the
  classification before the aim is ever consulted, and the clamped border cannot travel.
  The LAY-063 pad exception does NOT bypass the arrival gate; it only arbitrates between an
  already-satisfied edge intent and a band/seam aim. Shorter row members (not flush) still
  arrive and open the row; a flush window is reordered within its row or moved via a gap
  insert instead. Pinned by `tests/test_window_border_edge_rules.py`.
- **Inset lateral landings sharpen the drop hint (2026-12-23)**: the left/right splice
  gesture lands the window at the aimed row's strip end, not at the pushed screen edge --
  a centred strip only reaches the side when it fills the work width, so after the source
  row lost a member the landing can sit hundreds of px short of the edge the user dragged
  against (the "window does not reach the right side" report: the slot ghost sat at the
  strip end while the pointer was at the border). The classification is unchanged and the
  hint was already truthful; the cue now makes the shortfall legible. When a lateral intent
  fires for a slot landing inset from the pushed work-area side, the landing outline
  thickens to 2 px and a connector spans the gap from the landing edge to the pushed side
  (with a tick at that edge), painted under the panel clip. The lateral intent is recorded
  per preview tick alongside the vertical latch and cleared with the gesture (session
  capture, `reset_drag_preview`, commit). Paint-only: layout semantics, the row model and
  the commit are untouched. Pinned by `tests/test_window_drop_indicator.py`.
- **Short bands keep a hittable join region (2026-12-23)**: the seam hit zone extends
  `row_gap_hit_pad` into the bands above and below the gap, so a band shorter than twice
  the pad was consumed entirely by its neighbouring seams: every aim inside it opened a
  new row instead of joining it, and the join indicator ("slot") could never be hit for a
  small window alone in its row (the demo's Non-Menu window -- the "cannot hit the
  indicator to join a short row" report). The seam extension into a band is now clamped by
  that band's height -- `min(row_gap_hit_pad, (band_height - row_join_minimum_hit_height)
  // 2)` -- so every band keeps a minimum hittable join region around its centre while the
  insert-between-rows gesture keeps working near short bands. Tall bands (the common case)
  are unchanged, and LAY-033's "the row whose band the coordinate is over" owns the aim
  again for short bands. Pinned by `tests/test_window_insert_between_rows.py`.
- **Overpacked join landings floor and compress (2026-12-23)**: LAY-059's vertical cap had
  no floor, so an overpacked join previewed a destination band below the commit zoom floor
  while the commit floored every zoom at `drop_min_zoom` -- the landed drawn box was taller
  than the indicator and covered the row below (the "lands larger than the indicator and
  overlaps the next row" report), and an uncancelled `window_zoom_preview` tween could
  still drive the window toward the preview scale at the landing. The destination cap is
  now floored at the commit floor (`min(min_zoom, drop_min_zoom)`) so the plan band and
  the landing agree by construction, the commit cancels the preview zoom tween, and when
  the floored band still overflows the work area the non-destination rows compress by one
  uniform factor -- the LAY-061/062 mechanism -- with band heights recomputed from the
  compressed scales so the restack lands exactly on `work.bottom`. Rows above the
  destination keep their committed tops. LAY-059 amended in the same change. Pinned by
  `tests/test_window_layout_vertical_budget.py`.