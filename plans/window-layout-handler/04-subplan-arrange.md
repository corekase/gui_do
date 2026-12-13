# Subplan 04 — Plain tiling (Stage 3)

Scope: `arrange_windows`, row preservation, and the layout-preference rule. Re-points the operation
at the stage-2 solver and removes the duplicated placement loop.

Spec references: `S-21`, `S-30`–`S-34`; invariants I-02, I-05, I-06, I-07, I-23, I-27.

---

## 3.1 `arrange_windows` — final shape

```python
def arrange_windows(self, newly_visible=None, raised_windows=None, demoted_windows=None, *,
                    include_hidden=False, immediate=False, immediate_windows=None,
                    force=False, preserve_existing_rows=False) -> None:
    snapshot = self._scene_snapshot()
    windows = self._ordered_windows(bool(include_hidden), snapshot)
    if (not self.enabled and not force) or not windows:
        return
    work = self._work_area_rect(snapshot)
    if work.width <= 0 or work.height <= 0:
        return
    if len(windows) == 1:
        self._place_single_window(windows[0], work, snapshot, immediate, immediate_windows)
        return

    promoted = self._select(raised_windows, windows)
    demoted = self._select(demoted_windows, windows)
    newly = self._select(newly_visible, windows)

    if preserve_existing_rows:
        newly |= {w for w in windows if w.visible} - self._last_visible_windows
    self._last_visible_windows = {w for w in windows if w.visible}

    skip = set()
    if preserve_existing_rows:
        skip = {w for w in windows if w not in newly and self._is_mid_animation(w)}

    rects = self._layout_rects(windows, skip, snapshot)   # sizes + committed positions
    if preserve_existing_rows:
        order, forced = self._row_preserving_plan(windows, newly)
    else:
        order, forced = list(windows), set()

    preferred = self._solve(order, rects, work, forced)
    clean = self._solve(list(windows), rects, work, set())
    layout = self._prefer_clean(preferred, clean, work)

    self._apply_layer_z_order(layout.pages, demote=demoted, promote=promoted | newly)
    self._apply_placements(layout.placements, snapshot, immediate=immediate,
                           immediate_windows=immediate_windows, skip=skip)
```

Helper contracts:

- `_select(candidates, windows)` — keep members that are in `windows` **and** visible, de-duplicate,
   preserve input order (`S-30` step 5). Replaces `_filter_visible` (rename for honesty).
- `_layout_rects(windows, skip, snapshot)` — `{w: reference-or-stable rect}` where a skipped window
  uses its `_window_tiling_target_rect` when present, else the live rect (`S-30` step 8). Only sizes
  matter for packing; positions matter only for the row-preserving plan.
- `_prefer_clean(preferred, clean, work)` — S-21:
  ```python
  if self._is_clean_alternative(clean, work) and len(clean.pages) <= len(preferred.pages) and (
          self._has_illegal_overlap(preferred, work)
          or (self._isolated_windows(preferred.pages) - self._isolated_windows(clean.pages))):
      return clean
  return preferred
  ```
  Use `_has_illegal_overlap` = same-page overlap OR cross-page non-alone overlap (the arrange-path
  rule; §6.1 of the spec — the huge-window allowance is not needed here because the page-count
  guard already protects the huge-window scenario; verify with I-04/I-10).
- `_place_single_window(window, work, snapshot, immediate, immediate_windows)` — build the centred
  placement, clamp, then reuse `_apply_placements` for one entry (kills C-11).

## 3.2 Implementation steps

### Step 3.2.1 — collapse the rect/size bookkeeping (`C-09`, `C-30`)
Replace the two `window_rects` constructions and the memory of `ref(w)` with one `_rects` map built by
`_rects_from_placements` / `_full_window_rect`. Confirm `arrange_windows` no longer references
`self._has_tiling_target`.

Gate: full suite.

### Step 3.2.2 — derive `newly_shown` from the delta always (`BC-2`, `C-25`)
Replace the three-condition guard with the unconditional union when `preserve_existing_rows` is on.
Keep the update of `_last_visible_windows` in the same place (after computing the delta, before the
solve).

Gate: `test_forced_open_places_new_window`, `test_concurrent_open_jump`,
`test_concurrent_open_real_objects`, `test_real_integration_bugs`.

### Step 3.2.3 — row-preserving plan
Keep the algorithm (S-31) but:
- read `established` via `_is_mid_animation`-independent `_has_tiling_target` inlined as
  `isinstance(getattr(w, "_window_tiling_target_rect", None), Rect)`;
- build rows with `_spatial_rows` on reference rects;
- return `(order, forced)` with free windows appended in original order.

Gate: `test_hiding_window_keeps_peer_on_its_row`, `test_single_established_row_still_packs_cleanly`,
`test_showing_window_restores_it_to_a_row_without_disturbing_others`.

### Step 3.2.4 — preference rule
Implement `_prefer_clean` exactly once (S-21) and delete the inline `_co_page_overlap` closure
(`C-16`). Both `arrange_windows` and (stage 4) the drop path share the quality helpers.

Gate: `test_concurrent_open_real_objects` (all 6 orderings), `test_tall_window_appended_…`,
`test_height_overflow_creates_stacked_pages`, `test_drag_top_overflow`.

### Step 3.2.5 — placement application
Delete the inline clamp/target/move loop and `_arrange_single_window`; call `_apply_placements`.
Ensure a skipped window is not clamped, not re-targeted, and not animated (I-08).

Gate: `test_concurrent_open_jump`, `test_real_integration_bugs::test_bug2_…`,
`test_window_layout_handler_single_window_animation` (all).

## 3.3 Acceptance criteria

- `arrange_windows` is ≤ 45 statements, single solve path, no local closures.
- The preferred/clean decision is one call to `_prefer_clean`.
- Full suite green.
- Idempotence (I-05) still holds for arbitrary window sets — add a randomized check in the stage-5
  differential harness (plain re-tile twice must produce identical rects).

## 3.4 Risks

| Risk | Mitigation |
|---|---|
| Unifying the cross-page overlap rule is stricter than the arrange-path rule | The page-count guard in S-21 prevents extra-page switches; verify I-04 tests. If a test flips, keep the arrange-path variant behind a parameter and document it (do not weaken the drop rule). |
| Always unioning the visibility delta marks a window "newly visible" that a caller deliberately wants skipped | The delta is computed against the previous solve, so a window already visible at the previous solve is never included. Only genuine visibility changes qualify. |
| `_select` de-dup changes `promote ∪ newly` ordering | `_apply_layer_z_order` treats sets; ordering inside the set is irrelevant. |

## 3.5 Stage log — completed

**Result:** full suite green (4,795 OK), behavior subset green (82 OK). File 1,604 → 1,578 lines.

### Landed

- `arrange_windows` rewritten end to end: one snapshot, one selection pass, one placement application.
- **BC-2 landed:** when `preserve_existing_rows` is on, the visibility delta is always folded into
  `newly_shown` (previously only when the caller passed neither `newly_visible` nor a raised window).
- `_placement_rects` is the single packing-rect builder (skipped windows report their committed
  target).
- `_solved_rects` / `_layout_has_illegal_overlap` / `_prefer_clean` replace the inline
  `_co_page_overlap` closure and the four-term `better` expression; the rule is now one documented
  predicate (S-21).
- `_select` replaces `_filter_visible` (same semantics, honest name); drop path updated.
- **One solve on the plain path:** with `preserve_existing_rows=False` the preferred order *is* the
  clean order, so the second solve is skipped (previously always solved twice and compared identical
  results).
- `_apply_targets` no longer used by `arrange_windows` (drop/drag still use it until stage 4).

### Notes

- The clean candidate is solved from the same rect map as the preferred one. This is behavior
  identical because packing reads only sizes; the old code rebuilt clean rects from committed
  targets, which could carry a stale size if a window had been resized since its target was
  committed. The new behaviour follows S-03 (sizes are always live).
- `ruff` findings in the file: 9 → 8 (the remaining unused `fallback` local is in the drop path,
  stage 4; `C408` is the debug block, stage 4; `S110`/`BLE001` are the defensive probes, stage 5).

### Verification

```
/usr/bin/python3 -m unittest discover -s tests        -> Ran 4795 tests, OK
behavior subset (82 tests)                            -> OK
ruff check gui_do/layout/window_layout_handler.py     -> 8 findings (was 16 at stage 0)
```
