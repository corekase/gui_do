# Subplan 03 — Foundations (Stage 2)

Scope: everything under the solver — scene snapshot, work area, reference rects, motion, clamping,
z-order layering — plus the pure solver itself. After this stage the module still exposes all current
public methods and the suite is green; `arrange_windows` / `arrange_windows_for_drop` /
`arrange_windows_during_drag` are untouched except for being re-pointed at the new helpers.

Spec references: `S-01`–`S-14`, `S-32`, `S-33`, `S-50`.

---

## 2.1 Target module skeleton

Keep the file (`hierarchy` convention: file name matches the primary export). Order the module top to
bottom so a reader meets the concepts in dependency order:

```
CONSTANTS & TYPES
  WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5
  Placement / Shelf / Page type aliases
  _Row dataclass (top, items)            # replaces dict rows
  _SceneSnapshot dataclass               # windows, chrome_top, task_panel, z_rank
  _Layout dataclass                      # pages, page_layers, placements, too_wide

CONSTRUCTION
  __init__(app, scene=None)

SCENE
  _bound_scene()
  _scene_snapshot() -> _SceneSnapshot
  _ordered_windows(include_hidden, snapshot) -> list       # name kept (used by tests)
  _visible_windows()
  visible_windows_snapshot()

WORK AREA & CLAMPING
  _work_area_rect(snapshot)                                # name kept
  _clamp_target(window, x, y, snapshot)                    # name kept
  _fallback_clamp_target(...)                              # private, stub path

WINDOW MEASUREMENT & REFERENCE
  _full_window_rect(window)            [staticmethod]      # name kept
  _window_size(window) -> (w, h)
  _is_mid_animation(window)                                # new, single predicate
  _layout_reference_rect(window)       [staticmethod]      # name kept

MOTION
  _set_window_tiling_target(window, x, y)
  _animate_window_to(window, x, y, *, duration)            # name kept
  _move_window(window, x, y, duration)                     # clamp-free mover used by both paths
  _apply_placements(placements, snapshot, *, immediate, immediate_windows, skip)

SPATIAL ORDER
  _spatial_rows(windows, rects)                            # name kept
  _spatial_row_major_order(windows, rects)

SOLVER
  _fit_height / _shelf_height / _page_height
  _pack_pages(order, rects, work, forced=None)             # name kept, returns (pages, too_wide)
  _position_pages(pages, rects, work)                      # name kept, returns (placements, layers)
  _solve(order, rects, work, forced) -> _Layout            # replaces _solve_layout

QUALITY
  _rects_from_placements(placements, sizes)
  _has_same_page_overlap(pages, rects)
  _has_illegal_cross_page_overlap(pages, rects, work)
  _isolated_windows(pages)
  _is_huge(rect, work)

Z-ORDER
  _apply_layer_z_order(pages, demote, promote)             # name kept (sets _last_solve_layers)
  _reorder_container(container, desired)

PUBLIC OPERATIONS
  arrange_windows / arrange_windows_for_drop / arrange_windows_during_drag
  reset_drag_preview / center_windows / initialize_window_positions
  set_enabled / configure / is_top_z_order_for_group
```

Do **not** split into a second module yet. If, after stage 5, the file still exceeds ~800 lines,
extract `_pack_pages`/`_position_pages`/quality predicates into `gui_do/layout/shelf_packing.py`
with the handler delegating (decision `D-1`).

## 2.2 Steps (each ends with a green subset)

### Step 2.2.1 — types and scene snapshot
1. Add `_SceneSnapshot` (frozen dataclass: `windows: tuple`, `chrome_top: int`,
   `task_panel: Rect | None`, `z_rank: dict`).
2. Implement `_scene_snapshot()` as the single BFS (S-01). Move the menu-strip and task-panel probes
   into it.
3. Make `_scene_layout_snapshot()` a deprecated-looking one-line alias returning the dataclass
   (tests pass it wholesale to `_work_area_rect` / `_drop_z_rank`; nothing indexes it — verified).
4. `_ordered_windows(include_hidden, snapshot)` = `snapshot.windows` filtered by visibility.
   Delete `_ensure_registration`, `_registration_order`, `_next_order`.
   The four public registration methods become literal no-ops in this stage (their bodies are
   replaced with `return None`); stage 5 deletes them together with their call sites (`D-3`).
5. `_drop_z_rank(snapshot)` returns `snapshot.z_rank`.

Gate: full suite (the change is internal).

### Step 2.2.2 — work area
1. `_work_area_rect(snapshot=None)`: accept `None` by taking a fresh snapshot (keeps the test call
   `handler._work_area_rect(handler._scene_layout_snapshot())` working).
2. Implement S-02 exactly, including the `bounded_area_rect` callable check and the fallback trim.
3. Delete the duplicate menu/task-panel scans.

Gate: `test_window_layout_handler_single_window_animation` (region-avoidance tests).

### Step 2.2.3 — measurement, reference, mid-animation
1. `_is_mid_animation(window)` = tiling flag OR `is_visibility_transition_active()`.
2. `_layout_reference_rect` → target when mid-animation else live rect (`BC-1`). Keep `@staticmethod`
   and the one-argument signature (two tests call it unbound).
3. `_window_size` clamps to ≥ 1 at the point of use; keep `_full_window_rect` as the canonical
   rect accessor (test-visible).

Gate: full suite (I-25).

### Step 2.2.4 — motion
1. Collapse `_animate_window_to` into `_move_window(window, target_x, target_y, *, duration)`:
   - no-op when already at target (still sets the animating flag false);
   - duration ≤ 0 or no tween manager → immediate `move_by`, flag false;
   - otherwise cancel `window_tiling:{id}`, flag true, schedule the accumulating integer tween,
     clear the flag on completion; if the scheduler returns `None` or an already-complete handle,
     move immediately and clear the flag.
2. `_apply_placements` implements S-32 and is the **only** place that clamps, writes targets and
   moves. `arrange_windows` keeps its current loop for this stage (it will be re-pointed in stage 3);
   `_arrange_single_window` is re-pointed now.

Gate: `test_window_layout_handler_single_window_animation` (single-window + animation tests),
`test_drop_slot_logic` (uses an immediate tween stub).

### Step 2.2.5 — solver extraction
1. `_pack_pages(order, rects, work, forced=None)` → exact S-10 state machine, returns
   `(pages, too_wide)`. Read sizes from `rects` so the existing call shape
   `handler._pack_pages([wide], rects, work)` keeps working.
3. `_position_pages(pages, rects, work)` → S-11, returns `(placements, page_layers)`.
4. `_solve(order, rects, work, forced)` returns the `_Layout` record; `_solve_layout` becomes a
   two-line compatibility wrapper returning `(placements, too_wide, page_layers)` for stage 3, then
   is deleted in stage 5.
5. Delete the dead `if too_wide: close_shelf()` branch (`C-08`).

Gate: `test_height_overflow_creates_stacked_pages`,
`test_tall_window_appended_to_short_shelf_stays_on_screen`,
`test_too_wide_window_is_flagged_as_center_fallback`, `test_windows_wrap_to_new_row_by_width`,
`test_next_row_uses_tallest_row_height_plus_gap`.

### Step 2.2.6 — spatial rows and quality predicates
1. `_spatial_rows` returns `list[list[window]]` but internally uses `_Row` dataclasses (S-13).
   Keep the exact tolerance formula and the mean-top update.
2. Add the quality helpers (S-20). They are unused until stage 3/4 — add them with docstrings and
   unit coverage via the differential harness rather than new tests in this stage.

Gate: `test_spatial_rows_group_by_top_alignment` + full suite.

### Step 2.2.7 — z-order layering
1. Keep `_apply_layer_z_order` semantics (S-50) but express `desired` construction and container
   grouping plainly. `_last_solve_layers` must be set **before** demote/promote reordering.
2. `_reorder_container(container, desired)`: rewrite only occupied slots, in desired order.

Gate: `test_raised/lowered_window_*`, `test_pages_are_centered_and_stacked_in_z_order`,
`test_z_intent_does_not_change_geometric_packing`.

## 2.3 Acceptance criteria for stage 2

- Full suite green.
- No behavior change observable through the public API (the differential harness from stage 5 is not
  yet available; rely on the suite).
- `_scene_snapshot()` is called exactly once per public operation.
- `_pack_pages` reproduces the current page assignment and placements for every scenario the suite
  covers.

## 2.4 Risks

| Risk | Mitigation |
|---|---|
| Row-tolerance/mean-top drift changes grouping | Keep the formula literal; differential harness in stage 5 compares placements. |
| `_animate_window_to` behavior differs when the scheduler returns a completed handle | Keep the explicit fallback (I-24); the `_NoopTweens` test pins it. |
| Snapshot dataclass breaks a test that indexes keys | Verified: all three call sites pass it wholesale. Re-check with `grep -rn "_scene_layout_snapshot" tests`. |

## 2.5 Stage log — completed

**Result:** full suite green, 4,795 tests OK. File 1,596 → 1,604 lines (helpers added; the three
operations still carry their old bodies and are rewritten in stages 3–4).

### Landed

| Area | Change |
|---|---|
| Types | `_SceneSnapshot`, `_Layout`, `_Row` dataclasses; `Placement`/`Shelf`/`Page` aliases kept |
| Scene | One `_scene_snapshot()` BFS collecting windows + chrome top + task panel + z-rank; `_scene_layout_snapshot()` kept as an alias |
| Order | `_ordered_windows` now returns graph order directly; registration state and all four `*_registration` methods reduced to no-ops (deleted in stage 5 with their callers) |
| Work area | `_work_area_rect` + `_work_area_under_bounds` fallback; the three duplicate menu/task-panel scans are gone |
| Reference | `_is_mid_animation` (tiling tween ∨ visibility transition) is the single predicate; `_layout_reference_rect` = mid-animation ? target : live (BC-1) |
| Motion | `_animate_window_to` returns nothing, `_snap_window` lands exactly on target, `_apply_placements` is the only clamp/commit/move path, `_place_single_window` replaces the duplicated single-window body |
| Solver | `_pack_pages` rewritten as the spec state machine (dead too-wide branch removed), `_position_pages` returns an ordered placement dict, `_solve` returns `_Layout`, `_solve_layout` retained as a compatibility wrapper |
| Quality | `_has_same_page_overlap`, `_has_illegal_cross_page_overlap(huge_window_allowance=…)`, `_isolated_windows` (used in stages 3–4) |
| Z-order | Same semantics, container set computed once |
| Deleted | `_center_target`, `_pages_have_no_overlaps`, `_spatial_row_major_order`, `_scene_windows`, `_window_size`, `_has_tiling_target`, `_arrange_single_window`, `_is_mid_open_animation`, unused `typing` imports |

### Deviations from the subplan

- `_solve_layout` and `_apply_targets` survive as thin compatibility wrappers so stage 2 is a pure
  internal change; stage 3/4 delete them when the operations are re-pointed.
- `_drag_session_rects` is initialized but not yet wired — stage 4 owns the drag session.
- `_work_area_rect_without_bounds` was added (named `_work_area_under_bounds` in the plan) to keep
  the fallback readable.
- `ruff` findings in the file: 16 (legacy) → 9. The remainder are in code stages 3–5 rewrite:
  two `try/except/pass` probes, three blind `except Exception`, two unused `fallback` locals in the
  old operations, one `C408` in the `_DBG_COMMIT` block.

### Verification

```
/usr/bin/python3 -m unittest discover -s tests      -> Ran 4795 tests, OK
behavior subset (82 tests)                          -> OK
```

