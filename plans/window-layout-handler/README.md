# Window Layout Handler — Refactor Plan (master)

**Target:** `gui_do/layout/window_layout_handler.py` (1,596 lines, 74 KB, commit `66a925eb`).
**Goal:** derive a clean, complete behavioral specification from the current implementation, then
re-implement the module from that specification — same observable behavior, no accumulated cruft.
**Mode:** behavior-preserving refactor. The existing test suite is the specification of intent; any
intended behavior change is listed explicitly and approved before it lands.

---

## 1. Why this file

The module grew through ~12 consecutive "improve window layout handling" commits. The result is a
single class that mixes six concerns — scene discovery, work-area geometry, shelf packing, tween
scheduling, scene-graph z-order mutation, and a heuristic voting scheme over candidate layouts —
with duplicated predicates, dead branches, debug printing, and a hardcoded demo window id. The
solver logic itself is sound and small; most of the file is accumulation around it.

## 2. Ground rules

1. **Public surface is frozen.** `WindowLayoutHandler` is exported from `gui_do/__init__.py` and is
   named in `docs/intent/layout.md` (LAY-012 / LAY-030). Public method names, parameters, defaults
   and the window attribute contract (`_window_tiling_target_rect`, `_window_tiling_animating`) do
   not change — except the explicitly approved dead-surface removals in `07-decisions.md`.
2. **Test seam is frozen.** Several test modules call private helpers directly (`_pack_pages`,
   `_spatial_rows`, `_insertion_plan_for_drop`, `_work_area_rect`, `_scene_layout_snapshot`,
   `_layout_reference_rect`, `_full_window_rect`, `_last_solve_layers`, `_drag_preview_*`,
   `_bound_scene`). Those names, arities and positional call shapes are preserved so the existing
   ~1,300 lines of regression tests keep working unmodified. Where a test only *spies* on a call
   (monkeypatching `_insertion_plan_for_drop`), the internal call must keep passing
   `(window, point, others, rects, z_rank)` positionally.
3. **Complexity is reduced, not relocated.** Where existing logic is convoluted, replace it with the
   simplest rule that reproduces the pinned behavior — not with an equally complex abstraction.
4. **Framework never imports the demo** (`tests/test_boundary_contracts.py`); `layout/` may not
   import `controls/`, `app/`, `overlays/`, `features/` (`docs/intent/layout.md` LAY-050). The module
   talks to windows and the app through duck-typed attributes only.
5. **No version bump, no release tag, no doc regeneration** unless explicitly asked.

## 3. Stage map

| Stage | Artifact | Deliverable | Gate |
| --- | --- | --- | --- |
| 0 | — | Baseline captured | Full suite green: 4,795 tests OK |
| 1 | `01-specification.md` | Complete behavioral spec, requirement IDs `S-*` | User review (this stage) |
| 1b | `02-cruft-inventory.md` | Evidence-based removal list, cruft IDs `C-*` | User review |
| 1c | `07-decisions.md` | Decisions `D-*` + behavior changes `BC-*` | User sign-off on `D-1..D-4`, `BC-*` |
| 2 | `03-subplan-foundations.md` | Pure solver + scene/work-area/reference/motion layers | Subset green |
| 3 | `04-subplan-arrange.md` | `arrange_windows` + layout preference policy | Subset green |
| 4 | `05-subplan-drop-drag.md` | Drop commit + drag preview session | Subset green |
| 5 | `06-subplan-cleanup-verification.md` | Cruft deletion, call-site updates, differential fuzz, final verification | Full suite + lint + contract subset + intent audit |

Stage 2–4 are implemented **in place, incrementally** (each stage leaves the suite green), not as a
big-bang rewrite. The legacy file is preserved as `plans/window-layout-handler/legacy/` for the
differential harness and deleted at the end of stage 5.

## 4. Verification environment (this machine)

```bash
cd /home/corekase/Dropbox/Code/gui_do
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest discover -s tests          # 4795 tests, ~1s
```

`python` on PATH is the agent venv without pygame; pygame 2.5.8 is installed for `/usr/bin/python3`
(user site). Use that interpreter for every gate.

### Layout behavior gate (82 tests)

```bash
/usr/bin/python3 -m unittest \
  tests.test_window_layout_handler_single_window_animation \
  tests.test_drop_slot_logic \
  tests.test_top_menu_bar_drop \
  tests.test_border_padding_drop \
  tests.test_drag_top_overflow \
  tests.test_drag_top_overflow_menu_bar \
  tests.test_drag_top_real_objects \
  tests.test_forced_open_places_new_window \
  tests.test_concurrent_open_jump \
  tests.test_concurrent_open_real_objects \
  tests.test_real_integration_bugs
```

Call-site gate (stage 5): `tests.test_gui_application_wheel_pointer_sync`,
`tests.test_window_visibility_transition_and_window_list_routing`,
`tests.test_splitter_button_group_panel_control`, `tests.test_scene_setup_specs`,
`tests.test_image_button_and_window_lower_control`,
`tests.test_panel_control_drag_pointer_sync`.

Contract gate before finishing: the AGENTS.md "fast contract subset" command.

## 5. Artifact map

| File | Contents |
| --- | --- |
| `01-specification.md` | What the module does: data model, collaborators, algorithms, operations, invariants, edge cases |
| `02-cruft-inventory.md` | Every removal with evidence and replacement (`C-01` … `C-30`) |
| `03-subplan-foundations.md` | Stage 2: solver, scene snapshot, work area, reference rects, motion, z-order |
| `04-subplan-arrange.md` | Stage 3: `arrange_windows`, row preservation, layout preference |
| `05-subplan-drop-drag.md` | Stage 4: drop resolution/commit, drag preview latching |
| `06-subplan-cleanup-verification.md` | Stage 5: deletions, call-site updates, differential harness, final checks |
| `07-decisions.md` | Decisions taken, questions for the user, approved behavior changes |
| `legacy/` | Frozen copy of the current module + differential harness (deleted at end of stage 5) |

## 6. Status

- [x] Stage 0 — baseline green (4,795 tests).
- [x] Stage 1 — specification written.
- [x] Stage 1b — cruft inventory written.
- [x] Stage 1c — decisions approved (D-1…D-4 as recommended; BC-1…BC-6 accepted).
- [x] Stage 2 — foundations in place (single scene snapshot, work area, reference/motion, pure
      solver, quality predicates, z-order). Suite green; file 1,604 lines (operations not yet
      rewritten).
- [x] Stage 3 — `arrange_windows` rewritten: single solve on the plain path, row-preserving vs clean
      decided by one `_prefer_clean` call, visibility delta always folded in (BC-2). Suite green;
      file 1,578 lines.
- [x] Stage 4 — drop commit rewritten to the proven single rule (BC-3), drag session explicit
      (BC-5), global tween cancel removed (BC-4), debug block and hardcoded demo id deleted. Suite
      green; file 1,306 lines.
- [x] Stage 5 — dead API removed end-to-end (BC-6, 5 call sites + 3 test files updated), row records
      typed, defensive probes lint-clean, 1,710-scenario differential run with 0 unexpected diffs.
      **Final: 1,058 lines (+ 295-line pure solver), 4,795 tests OK, contract subset OK, ruff clean.**
- [x] Stage 6 — pure solver extracted to `gui_do/layout/shelf_packing.py` per the D-1 size trigger;
      handler keeps delegate methods for the test seam. Suite green.

Full evidence: `08-verification-report.md`.

### Verification baseline notes

`ruff check .` is **not** currently clean repo-wide (982 pre-existing findings). The lint gate for
this refactor is therefore: no new findings in `gui_do/layout/window_layout_handler.py`, targeting
zero for that file by the end of stage 5. At the end of stage 2 the file went from 16 findings
(legacy copy) to 9 (all in code that stages 3–5 rewrite or delete).

---

## Current status (end of this work session)

The refactor landed far past the original "same behaviour, less cruft" brief: the layout model was
deliberately changed, with each change measured and approved in conversation.

| subplan | outcome |
| --- | --- |
| 01–08 | specification, cruft inventory, staged rewrite, differential proof (1,710 seeded scenarios) |
| 09 | single ordering: drop resolves by splicing into the existing order; idempotent repeats |
| 10 | zoom-to-fit: one uniform scale for the visible set; geometry **and** contents scale |
| 11 | workspaces: fitted row groups, persisted membership, switching API, tiler-owned render suppression |
| 12 | render-space zoom design and the canvas→geometry transition |
| 13 | lower-widget retirement (widget, spec, factory, actions, callers, tests) |
| 14 | pipeline scale: `BuiltInFactory(scale)`, `theme.factory_for`, `ScaledThemeView`, subtree geometry |
| 15 | prewarm removal: hidden-window pass gone, caches keyed `(size, scale)`, lazy backdrop/canvas, prewarm off by default |

Gates at the end of the session: **suite 4,799 OK**, contract subset 17 OK, `docs/intent/audit.py`
ALL CHECKS PASSED, 27 files changed (+1097/−1105), nothing committed.

Outstanding, in order:

1. Delete the prewarm machinery and startup overlay (behaviour already disabled by
   `GUI_DO_PREWARM`, so this is hygiene) plus its five test modules.
2. Collapse `WindowControl.zoom` and the tiler's `render_scale`/`zoom=` into a single name.
3. Visual pass on the demo at ~0.64 scale: drops, canvas input, scrollbars.
