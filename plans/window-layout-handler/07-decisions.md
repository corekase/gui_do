# Decisions and behavior changes

Two classes of item:

- **D-n** — a choice about *how* to refactor (module shape, API removals, test edits). Needs a yes/no
  if marked ⚠.
- **BC-n** — a deliberate, observable behavior change that falls out of simplification. Marked ⚠;
  each is verified by the full suite and the differential harness before it is kept.

Everything not listed here was decided under "clear best practice" and is recorded for the audit
trail.

---

## Open questions (please answer these four)

| # | Question | Recommendation |
|---|---|---|
| **D-1** ⚠ | Keep **one** file (`window_layout_handler.py`, all sections) or extract the pure solver into `gui_do/layout/shelf_packing.py` (pack/position/quality helpers, no widget knowledge)? | **One file first.** Target ≤ 750 lines. Extract only if the finished module still exceeds ~800 lines; the split can be a separate, trivial follow-up. |
| **D-2** ⚠ | Remove the dead `center_on_failure` knob end-to-end (handler + `GuiApplication.configure_window_tiling` + `FeatureSpec.tiling_center_on_failure` fields + `test_scene_setup_specs`)? | **Yes.** It is set, copied and documented but never read; leaving it is a lie in the public config surface. Small mechanical diff (5 files). |
| **D-3** ⚠ | Delete the registration-ordering API (`prime_registration`, `promote_window_registration`, `demote_window_registration`, `remove_window_registration`, `_ensure_registration`) and update the 4 call sites + 2 test lines? | **Yes.** Ordering is BFS scene order; all four methods are no-ops, and keeping them costs a state field, a map rebuild per solve, and confusion about what "registration" means. |
| **D-4** ⚠ | Keep the test-facing internals with their current names and call shapes (`_pack_pages`, `_spatial_rows`, `_insertion_plan_for_drop`, `_work_area_rect`, `_scene_layout_snapshot`, `_layout_reference_rect`, `_full_window_rect`, `_last_solve_layers`, `_drag_preview_window/_plan/_rects`, `_bound_scene`)? | **Yes.** Tests pin real behaviour through them; renaming them buys nothing and would force churn in ~200 test lines. |

If you prefer a different answer to any of the four, say which one and I'll adjust the plan before
Stage 2.

## Decisions taken (no input needed)

| # | Decision | Rationale |
|---|---|---|
| D-5 | Keep the module file name `window_layout_handler.py`; keep `WindowLayoutHandler` exported from the root. | `hierarchy` skill: file name matches the primary export; public API is contract-frozen. |
| D-6 | Keep `_last_solve_layers` and its exact semantics (page layers as solved, before demote/promote reordering; not updated by drag preview). | 6 test modules assert page membership through it; it is the only view of layering. |
| D-7 | Keep integer-floor centering (`// 2`), the 50 %-of-work-area "huge" threshold, and the row-grouping tolerance formula unchanged. | These are behavioural tuning constants; changing them is a separate product decision, not cleanup. |
| D-8 | Keep `include_hidden`, `preserve_existing_rows`, `immediate_windows`, `force` as public parameters with unchanged semantics. | Each is load-bearing (I-05, I-07, I-22, I-23). |
| D-9 | Keep `MenuStripControl` class-name probing and `is_task_panel()` duck-typing (no imports from `controls/`). | Tier rule LAY-050; the module must not import chrome controls. |
| D-10 | Do not bump `_version.py`, do not tag, do not regenerate `README`/`TUTORIAL`/`MANUAL` (those are skill-generated). | AGENTS.md. |
| D-11 | Put the working documents under `plans/window-layout-handler/` (outside `docs/`, which is contract-validated). | `docs/*.md` files are parsed by tests; planning artifacts are not contracts. |
| D-12 | Delete the `_DBG_COMMIT` debug block and the hardcoded `"systems"` window id outright (no flag, no compatibility). | Debug scaffolding and a demo id in framework code; no caller depends on either. |
| D-13 | Implement the refactor incrementally in place, not as a parallel module, keeping the suite green at every stage. | Small blast radius; the suite is the regression net. |

## Behavior changes (need a nod, then they are verified)

| # | Change | Why it is safe | Where it shows |
|---|---|---|---|
| **BC-1** ⚠ | `_layout_reference_rect`: drop the 4 px "settled" tolerance. New rule: mid-animation → committed target; otherwise → live rect. | A tween lands exactly on its integer target, so "target vs live within 4 px" is rounding noise. A dragged-away window still reports its live rect. | Spatial grouping only, by ≤ 4 px. |
| **BC-2** ⚠ | Always derive `newly_shown` from the visibility delta during a visibility relayout, **union** with the caller's `newly_visible` (today the delta is only used when the caller omits `newly_visible`). | Fixes the sibling case of bug 2: caller passes one newly-visible window while another also opened → the second was classed as "pre-existing mid-animation" and skipped, never placed. | More windows get placed during concurrent opens; no window loses its stable target (the skip set is unchanged for windows that were already visible). |
| **BC-3** ⚠ | Drop-commit candidate selection becomes "keep the forced layout unless it is defective, else use the first acceptable clean candidate (natural order, dragged-at-each-position, area-sorted)". The `re_tile`/safety-net heuristic block and the `"systems"` special case are deleted. | The equivalence proof in `02-cruft-inventory.md` (C-17) shows today's two-stage heuristic already reduces to exactly this rule. The generic candidate set covers the case the hardcoded id was added for. | Possible slot-order differences when both the forced and a clean layout are acceptable; page counts and overlap properties unchanged. Reviewed case by case in the harness. |
| **BC-4** ⚠ | A drop commit no longer calls `tweens.cancel_all()`. Only the per-window `window_tiling:{id}` tween is cancelled, by the mover itself. | The global cancel reflexively kills unrelated animations; the layout's own tweens are already tag-cancelled. | Unrelated animations in the app survive a window drop (currently they are killed). This is the only change with a plausible visible effect in the demo. |
| **BC-5** ⚠ | `reset_drag_preview()` also forgets the captured pre-drag rects; the drop commit consumes the drag session. | Today the captured rects survive a cancelled drag, so the next drag's commit resolves its slot from the previous drag's positions. | A cancelled drag no longer influences the following drop. |
| **BC-6** ⚠ | Removed dead surface: `center_on_failure`, `read_settings`, `prime/promote/demote/remove_registration`, `is_top_level_window`, `_center_target`, `_pages_have_no_overlaps`. Call sites and two test lines updated. | No callers; no-ops. | None at runtime. |
| **BC-7** ⚠ | The "scheduler did not queue the tween" fallback now moves the window from its **current** rect to the target (landing exactly on it) instead of moving by `target - start` computed from a pre-schedule rect. | The old fallback double-moved a window when a scheduler applied the tween immediately *and* reported a completed handle (test doubles do this): `apply(1.0)` already reached the target, then the fallback added the full delta again. A real `TweenManager` returns a live handle, so production was unaffected. The spec's requirement is "the fallback lands on target" (S-33). | Test doubles only (`_ImmediateTweens` with `immediate=False`, e.g. drag-preview tests). Production unchanged. |

If any `BC-*` is not acceptable, name it and I will preserve the current behavior instead (it costs
one small helper in the new module, and the cruft stays contained).

## Accepted risks

| Risk | Owner decision |
|---|---|
| The differential harness may surface slot-order differences under BC-3. | Review each; accept those that keep page membership/counts and overlap properties, reject anything else by pinning the order preference. |
| `arrange_windows`'s cross-page overlap rule is unified with the drop path's stricter rule (§6.1). | Page-count guard in the preference rule prevents extra-page switches; if a pinned test flips, the arrange path keeps its variant and the divergence is documented. |
| The demo's visual behaviour may change subtly where no test covers it. | Accepted; the demo is run manually after stage 5 (`make demo`), and any visual regression is fixed against the spec rather than by restoring cruft. |

## Status after close-out

All open questions were answered as recommended (`D-1`…`D-4`), and every `BC-*` was implemented and
verified:

| Id | Landed in | Evidence |
|---|---|---|
| BC-1 | stage 2 | suite; harness show/hide scripts exact |
| BC-2 | stage 3 | `test_forced_open_places_new_window`, `test_concurrent_open_real_objects` |
| BC-3 | stage 4 | 20/600 expected diffs, all drop/preview, all invariant-valid (`08-verification-report.md`) |
| BC-4 | stage 4 | no `cancel_all` on any path |
| BC-5 | stage 4 | drag session cleared by `reset_drag_preview` |
| BC-6 | stage 5 | 5 production call sites + 3 test files updated; nothing references the removed names |
| BC-7 | stage 2 | fallback lands on target; suite + harness |

One documented deviation from the plan's targets: the handler finished above the ≤750-line target.
Per the `D-1` trigger the pure solver was then extracted into `gui_do/layout/shelf_packing.py`
(stage 6): handler **1,058** lines + solver **295** lines. Rationale and metrics are recorded in
`06-subplan-cleanup-verification.md` §5.6 and `08-verification-report.md` §6.
