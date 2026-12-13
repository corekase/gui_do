# Cruft Inventory — `window_layout_handler.py`

Line numbers refer to the pre-refactor file at commit `66a925eb` (1,596 lines). Each item states
what it is, the **evidence** that it is removable or redundant, and the **replacement** in the
re-implementation. Items marked *keep* are cases that look like cruft but are load-bearing.

Removal discipline: delete only what the evidence proves safe; when a deletion would change an
observable behavior, it is promoted to a `BC-*` decision in `07-decisions.md`.

---

## A. Dead state and dead API

| Id | Location | What | Evidence | Disposition |
|---|---|---|---|---|
| **C-01** | 50–51, 126–161, plus `prime_registration` (131), `promote_window_registration` (135), `demote_window_registration` (141), `remove_window_registration` (147) | `_registration_order` dict + `_next_order` + `_ensure_registration()`; four public methods that rebuild or poke it | `_ensure_registration()` is called from `_ordered_windows()` on **every** solve and overwrites the whole map with `enumerate(scene_windows())`; the subsequent `sort(key=_registration_order.__getitem__)` is therefore the identity. `promote`/`demote` ignore their argument and rebuild from graph order; `remove` mutates a dict that the next solve overwrites. Call sites: `gui_application.raise_window/lower_window/build_features`, `feature_lifecycle._set_window_visible_state`, 2 tests that merely call them. | **Delete.** Ordering is the scene-graph BFS order (`S-01`). Update the 4 production call sites and 2 test lines. (`D-3`) |
| **C-02** | 49, 1573–1585, 1589–1596; `gui_application.configure_window_tiling`; `SceneSetupSpec.tiling_center_on_failure` → `runtime_config_builders` (3 sites) → `feature_lifecycle` | `center_on_failure` setting | Assigned in `__init__`/`configure`, echoed in `read_settings`, plumbed through the feature spec — and **never read** by any code path. No behavioral effect. | **Delete end-to-end** (`D-2`). |
| **C-03** | 1589–1596 | `read_settings()` | No caller anywhere in `gui_do/`, `demo_features/`, `tests/` or the demo entrypoint. Write-only config mirror. | **Delete.** |
| **C-04** | 380–384 | `_center_target()` static | Zero references. | **Delete.** |
| **C-05** | 1402–1416 | `_pages_have_no_overlaps()` static | Zero references (superseded by the inline overlap predicates). | **Delete.** |
| **C-06** | 1546–1562 | `is_top_level_window()` + `is_top_z_order_for_group()` alias | Only `is_top_z_order_for_group` is called (`panel_control.py:895`); `is_top_level_window` has no external caller. Two names for one predicate. | **Collapse** to `is_top_z_order_for_group` (`S-52`). |
| **C-07** | 436–438 | `_has_tiling_target()` | One-line `isinstance` wrapper used twice in one method. | **Inline.** |

## B. Dead branches and unreachable code

| Id | Location | What | Evidence | Disposition |
|---|---|---|---|---|
| **C-08** | 565–567 | `if too_wide: close_shelf()` inside the "append to current shelf" branch | `needs_new_shelf` (558–560) includes `too_wide`, so reaching line 562 implies `not too_wide`. Unreachable. | **Delete.** |
| **C-09** | 742, 774 | `window_rects` built twice | The first dict (742) is overwritten at 774 without use, and its 30-line comment block belongs to the second. | **Delete the first assignment**, keep one rect/size map. |
| **C-10** | 495–586, 619–628, 805, 1127 | The `fallback` set from `_pack_pages` | Threaded through `_solve_layout` and both callers, reassigned in the clean-preference, and **never read**. | Keep the return value (a test asserts a too-wide window is flagged, `S-10`/I-21) but stop threading it through the callers. |
| **C-11** | 877–909 | `_arrange_single_window()` | Duplicates the clamp → set-target → move/animate sequence of `_apply_targets` (704–712), including the `immediate_windows` set construction. | **Fold** into the single placement applier (`S-32`), keeping a thin `_place_single_window` for the one-window branch. |

## C. Duplicated predicates and scans

| Id | Location | What | Evidence | Disposition |
|---|---|---|---|---|
| **C-12** | 84–103, 173–186, 195–209, 235 | Scene traversal repeated four times: `_scene_layout_snapshot`, `_scene_windows`, `_menu_strip_bottom`, the task-panel scan inside `_work_area_rect` | Four BFS loops over the same graph, one per derived value. | **One** `SceneSnapshot` pass (`S-01`). |
| **C-13** | 94–96 and 183–185 | Menu-strip probe duplicated verbatim | Class-name string compare + visible + enabled + `max(bottom)` twice. | One probe in `SceneSnapshot`. |
| **C-14** | 98–103 and 203–209 | Task-panel probe duplicated | Same `is_task_panel()` scan, one in the snapshot, one in the fallback work area. | One probe in `SceneSnapshot`. |
| **C-15** | 75–77 | `_is_window_like()` | Wrapper around `bool(node.is_window())`, adds nothing. | **Inline.** |
| **C-16** | 814–827 **and** 1150–1166 | `_co_page_overlap` closure defined twice, byte-for-byte identical | Same function body in two methods. | **One module-level helper** with the acceptable-overlap rule (`S-20`). |
| **C-17** | 1150–1361 | The drop decision block: `_co_page_overlap`, `_clean_integrates`, `_small_alone_cross`, `_layout_clean`, `edge_zone` (twice), `drop_y_eff` (three times), `work_area`/`work_area2`, `forced_overlap` recomputed although already inside `forced_dirty`, `re_tile`, then a "safety net" that re-decides | The block computes four overlapping "is this layout clean" predicates and two overlapping "is it dirty" predicates, then performs two successive corrections. | **Replaced by one rule** (`S-22`, §6.3). See the equivalence proof below. |
| **C-18** | 1278–1282 | `_huge = next(w for w in windows if getattr(w, "control_id", None) == "systems")` and two extra orders built around it | A demo window id hardcoded in framework layout code; the framework may not even know `control_id`. It exists to make one demo scenario pick a clean layout. | **Delete**; the generic candidate set (`S-41`) covers the case (area-descending order). |

### Equivalence proof for C-17

Let `L(X)` be the current `_layout_clean(X)`:

```
L(X) = ¬alone(dragged, X) ∧ ¬coPage(X) ∧ ¬smallAloneCross(X)
```

where `coPage(X)` flags same-page overlaps and cross-page overlaps between two non-alone windows,
and `smallAloneCross(X)` flags cross-page overlaps involving a window alone on its page that is not
huge.

The block's final selected layout is:

```
if re_tile: targets = alt
if clean_ok and not L(chosen): targets = alt          # safety net
```

with

```
forced_dirty        = alone(dragged, F) ∨ coPage(F)
small_alone_overlap = smallAloneCross(F)
clean_ok            = L(alt)
re_tile             = clean_ok ∧ (forced_dirty ∨ small_alone_overlap)
                      ∧ (huge_alone ∨ coPage(F) ∨ drop_at_edge ∨ small_alone_overlap)
```

Every disjunct of `(forced_dirty ∨ small_alone_overlap)` implies `¬L(F)`:

- `alone(dragged, F)` → the first conjunct of `L` fails;
- `coPage(F)` → the second fails;
- `smallAloneCross(F)` → the third fails.

Hence `re_tile ⇒ clean_ok ∧ ¬L(F)`, which is exactly the safety net's condition. Conversely when
`clean_ok ∧ ¬L(F)` holds but `re_tile` is false, the safety net fires. Therefore the block's outcome
is identical to:

```
if clean_ok and not L(F): use alt  else: keep F
```

i.e. **"prefer a clean candidate only when the forced plan is defective"** — `S-22`. The `re_tile`
computation, `edge_zone`, `drop_at_edge`, `huge_alone`, `forced_overlap`, `forced_dirty` and
`small_alone_overlap` all disappear.

## D. Speculative heuristics and ad-hoc channels

| Id | Location | What | Evidence | Disposition |
|---|---|---|---|---|
| **C-19** | 1104–1111, 1179–1187, 1457–1461, 1515–1519 | `_drag_clean_targets` attribute: captured on the first preview, read via `getattr` in three places, set to `None` in the middle of the drop method, **not** cleared by `reset_drag_preview` | An unofficial side channel between preview and commit. The stale-state leak is observable: cancel a drag (no commit) and the next drag's commit resolves slots from the *previous* drag's rects. | **Replace** with an explicit drag-session record (`S-44`, `S-45`). (`BC-5`) |
| **C-20** | 1367–1371 | Writing `_window_tiling_target_rect` for every target immediately before `_apply_targets`, which writes the same attribute again with the clamped value | The pre-write is always overwritten by the apply step (clamped targets are written there). Dead write. | **Delete.** |
| **C-21** | 1374–1376 | `tweens.cancel_all()` on every drop commit | Cancels **every tween in the application**, not just layout tweens. `_animate_window_to` already cancels the per-window `window_tiling:{id}` tag before starting a new tween, so the global cancel is redundant for the layout and destructive for unrelated animations. No test pins it. | **Delete.** (`BC-4`) |
| **C-22** | 1377–1392 | `_DBG_COMMIT` debug block: `__import__("os")`, `__import__("sys")`, an `f-string if False else ""` expression, and two prints | Development scaffolding gated on an environment variable, including an expression that evaluates to an empty string. | **Delete.** |
| **C-23** | 337–360 + 873–884 | The mid-animation probe is written twice (`_layout_reference_rect` checks the flag then the visibility checker; `_is_mid_open_animation` does the same) | Same predicate, two implementations, different names. | **One** `_is_mid_animation()` (`S-05`). |
| **C-24** | 357–359 | The 4-px settle tolerance in `_layout_reference_rect` | A tween lands exactly on its integer target (`apply(1.0)` computes `start + (end-start)*1.0` and rounds), so "live differs from target by ≤ 4 px" is only rounding noise. | **Simplify** to "mid-animation → target, else live" (`BC-1`). |
| **C-25** | 753–757 | Deriving `newly_shown` from the visibility delta only when `newly_visible` was omitted **and** nothing was raised | When a caller passes `newly_visible` (the common case) *and* another window also became visible since the last solve, that second window is mis-classified as a pre-existing mid-animation window and skipped — the exact defect `test_forced_open_places_new_window` covers for the omitted-argument case. | **Always union** the delta when row preservation is on (`BC-2`). |

## E. Structural noise, magic values, micro-cruft

| Id | Location | What | Disposition |
|---|---|---|---|
| **C-26** | 269–325 | `_animate_window_to` always returns `True`; `handle`/`scheduled` bookkeeping exists only to detect a scheduler that returns `None` or an already-complete handle; a bare `except` around `tween_fn` | Simplify to a single `_move_window(window, x, y, duration)` (`S-33`); keep the "scheduler did not queue ⇒ move now" fallback (I-24). |
| **C-27** | 404–426, 966–980 | Rows and row-infos as `dict[str, object]` with string keys | Two small dataclasses (`Row`, `RowBand`). |
| **C-28** | 1150–1256 | Four nested closures re-created on every drop (`_co_page_overlap`, `_solve_order`, `_clean_integrates`, `_small_alone_cross`, `_layout_clean`) | Module-level helpers with explicit parameters. |
| **C-29** | 619–628 | `_solve_layout` wrapper that only calls pack + position | Inline; the solve returns one layout record. |
| **C-30** | 566–585, 1169–1331 | Repeated near-identical "solved rects from placements" dict comprehensions using `self._full_window_rect(w).width` per window | One `rects_from_placements()` helper. |
| **C-31** | 135–145 | `if window is None: return` in the registration mutators, then the argument is ignored | Deleted with C-01. |
| **C-32** | 1–7 | `Dict/List/Optional/Tuple` imported and unused; `Iterable` imported from `collections.abc` separately | Import only what is used. |
| **C-33** | 1383, 1391 | `__import__("sys")` / `__import__("os")` inline imports | Deleted with C-22. |
| **C-34** | 22–40, 785–799, 1425–1440 and the 30-line inline comments at 1145–1176, 1296–1350 | Docstrings and comments that narrate the history of a bug fix ("the original", "before the fix", "NOTE:", "Legacy fallback…") rather than the rule | Rewrite as rules; the historical record lives in git. |

## F. Kept — looks like cruft, is load-bearing

| Item | Why it stays |
|---|---|
| `include_hidden` | The app's layering path tiles hidden windows so they open at a committed position. Public parameter; keep. |
| `preserve_existing_rows` | The only switch between "visibility event" (stable rows) and "tile now" (canonical, idempotent). Pinned by I-05/I-07. |
| `immediate_windows` | A window opening with a fade/grow must be snapped into place so the transition plays at the final spot (I-23). Passed by `feature_lifecycle`. |
| `_last_solve_layers` | Page diagnostic used by 6 test modules to assert page membership; also the only public view of layering. |
| `_pack_pages(...) -> (pages, too_wide)` | Test-visible; the too-wide set is the only report of a window that cannot fit the work width (I-21). |
| Integer floor in centering | `(work.width - row_width) // 2`; tests allow ±1 px. Keep the current floor to avoid churn. |
| `_center_window` centring on the **surface** (not the work area) and not clamping | Legacy fallback path used when tiling is disabled (`feature_lifecycle._center_single_window_without_tiling`). Changing it would move windows into the padding in that path. Keep. |
| `is_visibility_transition_active()` probe | The second animation mechanism (I-08). Must stay in the mid-animation predicate. |
| `MenuStripControl` class-name probe | The only way the module identifies top chrome without importing `controls/` (tier rule LAY-050). Keep the string, but probe once. |
| `z_rank` for drop resolution | "Frontmost row wins" (I-13); requires scene order. Keep. |

## G. Net effect

| Metric | Before | Target |
|---|---|---|
| Lines | 1,596 | ≤ 750 (one module) |
| Methods | 71 | ~45 |
| Scene traversals per solve | 1–4 | 1 |
| Overlap predicates | 5 implementations | 1 helper + 1 rule |
| Public methods with no effect | 5 | 0 |
| Debug-print blocks | 1 | 0 |
| Hardcoded demo ids | 1 | 0 |
