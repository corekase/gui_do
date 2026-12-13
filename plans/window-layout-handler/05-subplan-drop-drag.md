# Subplan 05 — Drop commit and drag preview (Stage 4)

Scope: `arrange_windows_for_drop`, `_insertion_plan_for_drop`, `_resolve_drop_point`,
`arrange_windows_during_drag`, `reset_drag_preview`, and the drag-session record that replaces
`_drag_clean_targets`.

Spec references: `S-40`–`S-46`, `S-42`, `S-43`, `S-22`; invariants I-12 … I-19.

---

## 4.1 Drag session record

```python
@dataclass
class _DragSession:
    window: object                     # dragged window
    pre_drag_rects: dict[object, Rect] # committed position of every window at drag start
    plan: tuple | None = None          # (tuple(order), frozenset(forced))
    latched_rects: dict[object, Rect] | None = None   # solved targets excluding the dragged window
```

Lifetime:

- created by `arrange_windows_during_drag` on the first preview of a drag (or when the window set
  changes) — **before** applying any preview placement;
- consulted by `arrange_windows_for_drop` for slot resolution (§4.2 step 5);
- destroyed by `reset_drag_preview()` and by a successful drop commit.

This replaces `_drag_preview_window` / `_drag_preview_plan` / `_drag_preview_rects` /
`_drag_clean_targets`. **Keep the three latch attributes as read-only properties or plain
attributes on the session-backed state**, because tests assert on `handler._drag_preview_window`,
`handler._drag_preview_plan`, `handler._drag_preview_rects` directly
(`test_window_layout_handler_single_window_animation`, `test_drop_slot_logic`). Simplest compliant
choice: keep the three attributes on the handler and store only `pre_drag_rects` inside a
`_drag_session_rects` attribute. Decide once, in step 4.1, and do not change it afterwards.

## 4.2 `arrange_windows_for_drop` — final shape

```python
def arrange_windows_for_drop(self, window, drop_point, *, include_hidden=False, immediate=False,
                             force=False, demoted_windows=None, promoted_windows=None) -> None:
    snapshot = self._scene_snapshot()
    windows  = self._ordered_windows(bool(include_hidden), snapshot)
    if (not self.enabled and not force) or not windows:
        return
    if window not in set(windows):
        self.arrange_windows(include_hidden=include_hidden, immediate=immediate, force=force)
        return
    work = self._work_area_rect(snapshot)
    if work.width <= 0 or work.height <= 0:
        return
    if len(windows) == 1:
        self._place_single_window(windows[0], work, snapshot, immediate, None)
        return

    rects   = self._drop_rects(windows, window)           # dragged live, others committed
    point   = self._resolve_drop_point(window, drop_point, work)
    others  = [w for w in windows if w is not window]
    order, forced = self._insertion_plan_for_drop(
        window, point, others, rects, snapshot.z_rank)    # positional: spied by tests
    forced_layout = self._solve(order, rects, work, forced)

    layout = forced_layout
    if not self._is_acceptable(forced_layout, window, work):
        clean = self._first_acceptable_clean(windows, window, work)
        if clean is not None:
            layout = clean

    demoted  = self._select(demoted_windows, windows)
    promoted = self._select(promoted_windows, windows)
    self._apply_layer_z_order(layout.pages, demote=demoted, promote=promoted)
    self._apply_placements(layout.placements, snapshot, immediate=immediate)   # no skip set
    self.reset_drag_preview()
```

The structure that must remain visible:

1. the early-return / fallback ordering (S-40 steps 1–3);
2. one rects map: dragged = live rect, others = drag-session rect when available else
   `_layout_reference_rect` (`_drop_rects`);
3. the effective drop point via `_resolve_drop_point`;
4. `_insertion_plan_for_drop` called positionally with `(window, point, others, rects, z_rank)`
   (two tests monkey-patch it with a spy of that signature);
5. the forced layout, then the clean candidates only when the forced one is not acceptable;
6. z-order layering with no implicit promotion of the dragged window;
7. placement with **no** skip set — the commit always places the dragged window;
8. the drag session ends after a successful commit.

### `_first_acceptable_clean(windows, dragged, work)` (S-41)

```python
candidates = [list(windows)]
others = [w for w in windows if w is not dragged]
candidates += [others[:k] + [dragged] + others[k:] for k in range(len(others) + 1)]
by_area = sorted(windows, key=lambda w: self._area(w), reverse=True)
candidates += [by_area, list(reversed(by_area))]
for order in candidates:
    layout = self._solve(order, sizes, work, set())
    if self._is_acceptable(layout, dragged, work):
        return layout
return None
```

`_is_acceptable(layout, dragged, work)` = S-22:
`dragged not alone on its page` ∧ `no same-page overlap` ∧ `no illegal cross-page overlap`
(huge-alone allowance, §6.1).

Deduplicate candidate orders by identity tuple before solving (the natural order also appears in the
splice list — avoid the duplicate work, not a correctness requirement).

## 4.3 `_resolve_drop_point` (S-42)

Keep the three-branch structure and the full-surface "on screen" boundary. Rename to
`_clamp_drop_point` only if no test references the old name (verified: none does). Note the branch
order matters and must not be collapsed: inside-work → unchanged; on-screen-but-outside-work → clamp
per axis; off-screen → window centre clamped.

## 4.4 `_insertion_plan_for_drop` (S-43)

Keep the current algorithm and the returned `(order, forced)` shape. Replace the `dict[str, object]`
row bookkeeping with a `_RowBand` dataclass (`row`, `top`, `bottom`, `z`, `start_index`). Do **not**
change:

- the frontmost-row tie-break (`max(..., key=z)`), which lets a drop land between foreground windows
  in front of an enveloping backdrop;
- the "empty vertical space → new row" branch, including forcing the *following* window to break;
- the `reading_order` construction (rows flattened top-to-bottom, members left-to-right).

Keep the signature `(moving_window, drop_point, other_windows, layout_rects, z_rank=None)`.

## 4.5 `arrange_windows_during_drag` (S-44)

```python
if not self.enabled:
    return
snapshot = ...; windows = ...; work = ...
if not windows or window not in set(windows):
    self.reset_drag_preview(); return
if work empty or len(windows) == 1: return
self._ensure_drag_session(window, windows)          # captures pre_drag_rects if new set

seeded = session.latched_rects if session.latched_rects else self._session_rects(other_windows)
order, forced = self._insertion_plan_for_drop(window, pointer_point, others, rects, snapshot.z_rank)
key = (tuple(order), frozenset(forced))
if key == self._drag_preview_plan:
    return                                          # latched: do not restart any tween
layout = self._solve(order, rects, work, forced)
self._apply_placements(layout.placements, snapshot, immediate=False, skip={window})
self._drag_preview_window = window
self._drag_preview_plan = key
self._drag_preview_rects = self._rects_from_placements(layout.placements, sizes, exclude={window})
```

Key points:

- The raw pointer is used (no work-area clamp): slots are defined by existing rows.
- The first plan of a session resolves against the captured pre-drag rects; later plans resolve
  against the previous preview's latched targets (hysteresis). This is what keeps the preview from
  flip-flopping as peers animate.
- The dragged window's live rect is used only to size its shelf (it is skipped on apply).
- No `_last_solve_layers` write, no z-order change, no tween cancellation beyond what
  `_animate_window_to` does per window.

## 4.6 `reset_drag_preview` (S-45)

Clear the session **and** the three latch attributes. It must also clear the captured pre-drag rects
(`BC-5`).

## 4.7 Steps

| Step | Change | Gate |
|---|---|---|
| 4.7.1 | Introduce the drag-session record; make `_drag_preview_*` the observable mirror; `reset_drag_preview` clears everything | `test_reset_drag_preview_clears_latched_slot` |
| 4.7.2 | Rewrite `arrange_windows_during_drag` per §4.5; delete `_targets_to_rects` duplication in favour of `_rects_from_placements` | `test_drag_preview_*` (4 tests), `test_drop_slot_logic::test_drag_preview_reseeds_…` |
| 4.7.3 | Rewrite `arrange_windows_for_drop` per §4.2, add `_first_acceptable_clean` / `_is_acceptable`; delete the entire C-17 block, `C-18`, `C-20`, `C-21`, `C-22`, `C-29` | `test_drop_slot_logic` (all), `test_drag_top_overflow*`, `test_top_menu_bar_drop`, `test_border_padding_drop`, `test_real_integration_bugs::test_bug1_…` |
| 4.7.4 | Collapse `_solve_layout` into `_solve`; delete the `_solve_layout` wrapper | full suite |

## 4.8 Acceptance criteria

- `arrange_windows_for_drop` ≤ 40 statements; one preference call; no nested closures; no debug code.
- No `cancel_all()` on any path (only per-tag cancellation inside the mover).
- Every drop-candidate order contains each window exactly once — assert this in the differential
  harness (the duplicate-order pitfall).
- Full suite green, including the 6-ordering concurrent-open matrix and the animated drop path.

## 4.9 Risks

| Risk | Mitigation |
|---|---|
| Candidate-set change alters which clean layout wins | The harness reports page assignment and placements per scenario; review every diff. Expected diffs are limited to "natural vs dragged-at-0 when both are acceptable" (BC-3). |
| Hysteresis behaviour changes if the key or rects change | The latch key stays `(tuple(order), frozenset(forced))` and latched runs solve from it; the suite's `test_latched_slot_not_restarted` covers the regression. |

## 4.10 Stage log — completed

**Result:** full suite green (4,795 OK), including the 6-ordering concurrent-open matrix and the
animated drop path. File 1,578 → 1,306 lines.

### Landed

- **BC-3:** `arrange_windows_for_drop` now solves the drop order, and swaps to the first acceptable
  clean candidate only when the drop layout is defective (dragged window isolated, same-page
  overlap, or illegal cross-page overlap with the huge-window allowance). The `re_tile` block, the
  four helper closures, `edge_zone` / `drop_at_edge` / `huge_alone` / `small_alone_overlap`, and the
  hardcoded `"systems"` candidate orders are gone.
- `_drop_rects` is the one reference-rect builder (dragged live, peers pre-drag committed).
- `_is_acceptable` + `_first_acceptable_clean` implement S-22 / S-41 with deduplicated, generic
  candidate orders (registration, dragged at each position, area-sorted both ways).
- **BC-5:** an explicit drag session (`_drag_session_rects`) captured once per drag; `reset_drag_preview`
  clears it. `_drag_clean_targets` is gone.
- **BC-4:** the drop commit no longer calls `tweens.cancel_all()`; per-window tag cancellation in
  the mover is the only cancellation.
- Deleted with the block: `_window_is_alone_on_its_page`, `_targets_to_rects`, the `_DBG_COMMIT`
  debug prints, the redundant target pre-write, `_solve_layout`, `_apply_targets`.
- Drag preview keeps its latch key `(tuple(order), frozenset(forced))` and resolves against latched
  target rects, so within-zone motion still schedules no tween.

### Notes

- Drop preview/commit now share `_solved_rects` for the latch and for overlap checks, so the two
  paths can no longer drift apart.
- `ruff` findings in the file: 8 → 6, all of them the three defensive `try/except` probes
  (`_scene_snapshot` task panel, `_clamp_target` parent hook, `_animate_window_to` scheduler).
  Stage 5 narrows them.

### Verification

```
/usr/bin/python3 -m unittest discover -s tests        -> Ran 4795 tests, OK
behavior subset (82 tests)                            -> OK
ruff check gui_do/layout/window_layout_handler.py     -> 6 findings (was 16 at stage 0)
```
