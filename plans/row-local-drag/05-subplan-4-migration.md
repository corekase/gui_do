# Stage 4 — Migration, flip, excision

## Goal

Migrate the test families that pin the old global drag reaction, flip `local_row_drag` to True,
and excise the old path + flag in the same pass.

## Depends on

Stages 2–3.

## Procedure (per `references/row-model.md` and the spec-first-refactors skill)

1. **Measure the flip before quoting any cut size.** Set `local_row_drag = True` globally, run the
   full suite once, group failures by module. Do not promise how many tests change before this
   run; the number is the measurement.

   ```bash
   export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
   grep -n "local_row_drag" gui_do/layout/window_layout_handler.py && /usr/bin/python3 -m unittest discover -s tests
   ```

2. **Sort every failure into exactly one bucket** (no bucket may be empty by assumption):
   - **Re-derive** — pins old geometry numbers under the new model (band positions, strip widths,
     tween targets): recompute expected values from the local reaction's arithmetic; structure
     assertions stay exact, numbers get bounded (parity tolerances as in existing tests).
   - **Re-point** — pins the old call path (e.g. asserts `row_drop` routes through
     `commit_row_layout`): point at the local path, keep the behavioural claim.
   - **Retire** — pins behaviour the plan deliberately changes (BC-1/BC-2/BC-3): convert to an
     absence/counter-assertion (per the lifecycle skill: retired action → absence assertion, not
     deletion), e.g. "an unaffected window's rect is byte-equal after a drag" replaces "all windows
     rescale during drag".
   - **Real regression** — anything else: stop, fix the code, not the test.

3. **Stop signals.** If a family's failure count *rises* after a migration edit, revert that edit
   and re-read — the edit touched something it should not have. Verify no duplicate method defs:
   `grep -c "^    def <name>(" gui_do/layout/window_layout_handler.py` == 1 for every method
   touched.

4. **Flip** the default to True once the families are migrated. Re-run the full suite with the
   flag echoed in the same command (step 1's command form).

5. **Excise in the same pass**: delete the flag, the old global-reaction drag branch, and any test
   that exists solely to pin the old path. Hard-wire the entry points (`PanelControl`'s defensive
   `getattr` call sites keep working — names are unchanged). No coexistence end state.

6. **Gesture-level surface**: the four `PanelControl`-driven modules
   (`test_panel_control_drag_pointer_sync.py`, `test_panel_window_click_ux.py`,
   `test_image_button_and_window_lower_control.py`, `test_splitter_button_group_panel_control.py`)
   drive the real gesture path; any failure there is a real regression candidate, not a re-derive
   candidate — check the gesture semantics (press clears latch, release drops at pointer) before
   touching them.

## Gate

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
grep -n "local_row_drag" gui_do/layout/window_layout_handler.py && /usr/bin/python3 -m unittest discover -s tests
# after excision, the grep must return nothing:
grep -rn "local_row_drag" gui_do/ tests/
/usr/bin/python3 -m unittest discover -s tests
ruff check gui_do/layout/ tests/
```

Suite green with the flag gone; `grep -rn "local_row_drag"` returns nothing.

## Acceptance

- Full suite green, no flag in the tree, no dead branch pinning global drag reaction.
- Every migrated test's behavioural claim still holds under the local model (re-derived numbers
  bounded, structure exact).

## Implementation notes (landed 2026-12-20)

**Measurement** (step 1): flag flipped to `True`; full suite `Ran 4960 tests ... FAILED
(failures=7)`. The 7 sorted into exactly one bucket each:

- **Re-derive** (5): `TestRowDropPolicy` ×4 (gap, band-join, row-join, emptied-row) +
  `TestRowEviction.test_a_row_below_the_floor_drains_its_oldest_member`. Root cause: the fixtures
  set `_row_rows` directly without engine seeding — the stale-baseline trap. The local model
  classifies against committed geometry, so windows at the natural origin collapse every band onto
  the origin and the aim lands on the top edge. Re-derived: each fixture settles through
  `commit_row_layout` first. The eviction fixture's premise was unreachable under the local model
  (a committed row always respects the floor) and was rebuilt as a merge-driven drain: the lone
  fourth member drops into the three-member row, the destination grows past the floor, and the
  oldest member drains. The join-order fixture's aim moved right of the settled middle row's drawn
  centre so the `[middle, last]` order assertion survives.
- **Real regression → code fix** (2): the bands-pollution pair. (a) `bands_before` measured bands
  including the dragged window's live position — the aim itself; (b) the restack anchor had no
  work-area floor, so a polluted band top pulled a new row above the work area (menu-bar repro,
  `test_pointer_over_menu_bar_keeps_the_window_inside_the_work_area`, `30 not greater than or
  equal to 46`). Fixed in the control: `_committed_row_geometry(dragged=...)` excludes the
  in-flight window's position from band extents (zoom still counts; a dragged-only row holds no
  band), and the anchor is floored at `work.top`. The four gesture modules (step 6) never failed —
  press-clears-latch / release-drops-at-pointer semantics intact, nothing touched.
- **Retire** (1): `test_a_flag_off_drop_still_re_solves_with_the_engine` — its premise (flag off)
  is what the excision removes. Deleted with the flag.

**Stop signal check** (step 3): family subset went 6 → 1 → 0 failures across the migration edits.
The intermediate failure was a fixture fact, not a rise: `row_state_for` drops members absent from
the window list, so seeding `members[:3]` removed the fourth member from the structure and the
drop rejoined its own row — within-row reorder, scale invariant, no drain. Fixed by seeding all
four. Def-counts: every touched method == 1.

**Excision** (step 5, same pass): flag attribute; `_plan_geometry` engine fallback (+ dead
`commit` param and both call sites); `row_plan` engine probe branch and the flag gate on the
latch; `row_bands` engine branch; `row_drop` old global body (previewed-latch engine re-solve +
post-drain re-commit); `arrange_windows_during_drag` latch gate.
`grep -rn --include="*.py" local_row_drag gui_do/ tests/` returns nothing. Entry-point names
unchanged; `PanelControl`'s defensive `getattr` call sites untouched.

**Gates**: full suite `Ran 4959 tests ... OK` (4960 − 1 retired); `ruff check .` clean; mypy gate
451 vs baseline 468 (no new errors); intent audit ALL CHECKS PASSED (22 files, 637 claims);
demo exit 124.
