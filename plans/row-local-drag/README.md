# Row-local drag reactions

## Why this plan

`WindowLayoutHandler` re-solves the entire row structure on every drag-preview pointer motion
(`arrange_windows_during_drag` → `row_plan(commit=False)` → `layout_rows` over all rows), and
`row_drop` re-solves again at commit (`commit_row_layout`). Because `layout_rows` recomputes every
row's scale from the work width and applies one uniform vertical shrink, a small pointer move inside
one row can rescale and re-tween every window in the scene. The requested rework:

1. **Within-row drag** keeps the window in its own row — reorder in place, the row does not react.
2. **Row-to-row drag**: only the destination row scales for the new member. Every other row keeps
   its committed geometry.
3. **Rows are added and removed on demand during the drag**: an edge/gap aim opens a new row live
   in the preview; an emptied source row disappears live.

Baseline (recorded before any edit, tree clean at `963e4791`):

- Suite: `Ran 4940 tests ... OK` (~11 s) via `/usr/bin/python3 -m unittest discover -s tests`.
- Demo headless: `timeout 4 /usr/bin/python3 gui_do_demo.py` → exit 124 (still running = healthy).
- Intent audit: `python docs/intent/audit.py` → `ALL CHECKS PASSED` (22 files, 637 claims).

## Ground rules

- Public entry points keep names and signatures: `arrange_windows`, `arrange_windows_during_drag`,
  `arrange_windows_for_drop`, `row_drop`, `row_plan`, `row_bands`, `reset_drag_preview`,
  `commit_row_layout`, `row_layout`, `row_state_for`. `PanelControl` (lines 116, 142, 300, 313) and
  the test tree call them by name, defensively via `getattr`.
- `gui_do/layout/row_layout.py` (pure engine) is unchanged. The canonical solve for open/close/
  visibility reflow keeps `layout_rows` and its uniform vertical shrink (LAY-019 survives there).
  Drag reactions become local; the engine gains no scene knowledge.
- The aim-classification layer survives: edge / band / gap / horizontally-blocked resolution in
  `row_plan` (aim = logical mouse position, the sole drop coordinate per the 2026-12-20 directive
  D-10; anchor resolved before removal, `pad = max(gap, 28)`).
- No version bump. Generated docs (`MANUAL.md`) drift is flagged, not hand-edited — regeneration
  goes through the `manual` skill on explicit request.
- The migration flag `local_row_drag` is an instrument, never an end state: flipped on in stage 4,
  old path excised in the same stage.

## Stage map

| Stage | Artifact | Deliverable | Gate |
| --- | --- | --- | --- |
| 1 | `02-subplan-1-geometry.md` | Committed row-geometry derivation (inert, no behaviour change) | row-layout modules + full suite |
| 2 | `03-subplan-2-preview.md` | Local drag preview + live row add/remove, behind `local_row_drag = False` | new locality tests; suite green flag-off |
| 3 | `04-subplan-3-commit.md` | Local commit: drop applies previewed geometry, no global re-solve | adapter + drop-policy tests |
| 4 | `05-subplan-4-migration.md` | Measure flip globally, migrate test families, flip default, excise old path + flag | full suite green; flag value echoed in the run command |
| 5 | `06-subplan-5-docs-closeout.md` | Intent claims + docstring distil + closeout probes | audit, suite, demo exit 124, gesture probe |

Each stage ends with the suite green. Stages 1–3 land behind the flag with behaviour unchanged for
default consumers; the demo sees the new behaviour only from stage 4's flip onward.

## Migration surface (measured before quoting cut size)

- Handler-level: `tests/test_row_layout.py` (pure engine — expected green throughout),
  `tests/test_row_layout_adapter.py`, `tests/test_window_layout_nudge_and_lower.py`,
  `tests/test_window_edge_drop.py`, `tests/test_window_layout_visibility_and_drag_scale.py`,
  `tests/test_top_menu_bar_drop.py`, `tests/test_border_padding_drop.py`,
  `tests/test_window_layout_z_order_stability.py`.
- Gesture-level (drive drag through `PanelControl`): `tests/test_panel_control_drag_pointer_sync.py`,
  `tests/test_panel_window_click_ux.py`, `tests/test_image_button_and_window_lower_control.py`,
  `tests/test_splitter_button_group_panel_control.py`.
- No existing `row_engine` / `local_row` flag infrastructure in the test tree (grep: 0 hits).

## Verification commands

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest discover -s tests                      # full suite (~11 s)
/usr/bin/python3 -m unittest tests.test_row_layout tests.test_row_layout_adapter \
  tests.test_window_layout_nudge_and_lower tests.test_window_edge_drop \
  tests.test_window_layout_visibility_and_drag_scale \
  tests.test_top_menu_bar_drop tests.test_border_padding_drop \
  tests.test_window_layout_z_order_stability                       # drag/drop subset
/usr/bin/python3 docs/intent/audit.py                               # intent claims
timeout 4 /usr/bin/python3 gui_do_demo.py                           # expect exit 124
ruff check gui_do/layout/ tests/                                    # delta on touched files only
```

Stage 4's flip check must echo the flag value in the same command as the run (a suite green under
the wrong flag value proves nothing):

```bash
grep -n "local_row_drag" gui_do/layout/window_layout_handler.py && /usr/bin/python3 -m unittest discover -s tests
```

## Status

- [x] Baseline recorded (suite OK, demo 124, audit passed)
- [x] Stage 1 — committed geometry layer (4946 tests OK; +6 derivation tests; latent
      `_is_mid_animation` regression found and fixed — see below)
- [x] Stage 2 — local drag preview (4954 tests OK; +8 locality tests behind
      `local_row_drag`; source-row policy D-8 recorded; gap arithmetic pinned by test;
      an earlier "4953 OK" claim was retracted — that run happened before the code landed)
- [x] Stage 3 — local commit (4960 tests OK; +6 commit tests; latch is the single source,
      drain per-row, session cleared at commit; anchor-path latch and no-session band reads
      fixed — see subplan notes; one mypy annotation fixed, count back to 451)
- [x] Stage 4 — migration + flip + excision (4959 tests OK — 4960 minus the retired flag-off
      boundary test; grep gate clean; mypy 451/468; audit passed; demo 124; gesture modules
      never failed)
- [x] Stage 5 — docs + closeout (intent claims amended + audit passed at 642 claims; pointer
      directive landed (D-10/BC-4); docstring distil done; commit-latch fix landed (D-11,
      gesture probe PASS, suite 4959 OK); demo 124; contract subset OK; ruff delta clean;
      mypy 450 in the pinned env — baseline locked 468 → 450)

## Regressions found during implementation

- **`_is_mid_animation` was missing** (stage 1): the `db3058fa` "desktop rebase" deleted the
  static helper but left its call site in `_layout_reference_rect`, so any window with a
  `_window_tiling_target_rect` crashed the committed-reference path. The baseline suite never
  reached the branch; the new derivation tests did. Restored verbatim from `39783556`; pinned
  by `test_geometry_matches_the_committed_engine_solve` (red before the fix, green after).
- **Stale-baseline trap landed** (stage 4): the adapter fixtures set `_row_rows` directly without
  settling the engine, and the local model classifies against committed geometry — windows left at
  the natural origin collapse every band onto the origin and the drop aim lands on the top edge.
  Re-derived: fixtures settle through `commit_row_layout` first. Two fixture facts the migration
  surfaced: `row_state_for` drops members absent from the window list (seeding `members[:3]`
  removed the fourth from the structure, so the drop rejoined its own row — a within-row reorder,
  scale invariant, no drain), and a committed row always respects the floor, so "row below the
  floor" can only arise from a drop growing the destination.
- **Bands pollution** (stage 4): classification measured bands *including* the dragged window's
  live position — the aim itself — so a window dragged above the work area could pull a new row
  above it (menu-bar repro). Fixed in the control, not the fixtures:
  `_committed_row_geometry(dragged=...)` excludes the in-flight window's position from band
  extents (its zoom still counts; a row holding only it holds no band), and the restack anchor is
  floored at `work.top`.
- **Commit-path latch destroyed by the release reset** (stage 5, D-11): the gesture probe showed
  23 problems -- `reset_drag_preview` ran between drag-end and drop and cleared the latched plan,
  so the commit re-planned over preview-moved geometry (source-row rescale, band shifts, overflow).
  Fixed in the handler + press path: the latch survives the reset until the commit consumes it;
  a new gesture's press clears leftovers. Probe PASS (4 gestures, previewed == committed), suite
  4959 OK. LAY-030 amended; the "unchanged" notes in `04`/`06` aligned.
- **Body-centre aim predates the plan** (stage 5, user directive 2026-12-20, D-10/BC-4): HEAD
  classified the drop from the dragged window's body centre, and the plan spec inherited that rule
  (`01-specification.md:118`). The directive makes the logical mouse position the sole drop
  coordinate; the dead `collidepoint` fallback was excised and the D-3 nearest-row distance now
  measures from the pointer. 9 suite failures sorted: 8 pinned the removed body rule (chrome/
  padding tests re-derived), 1 was a stale fixture aim (edge-aim preview passed the natural
  centre). LAY-033 amended; LAY-056..060 added; audit passed (642 claims); suite 4959 OK.
- **Join scale drift / stack overflow** (post-stage bug fix, 2026-12-20, D-12): user report --
  windows dragged between rows grew toward full size, never scaled back down, and eventually ran
  off the bottom of the screen. D-3's cap covered only NEW rows: a join re-scaled the
  destination to its pure width fit, discarding the canonical vertical shrink, and the local
  restack never checked total stack height against `work.height`. Fixed in `_local_row_geometry`:
  a grown row is capped to the vertical budget the other rows leave (no eviction floor --
  vertical fit is absolute, mirroring LAY-019's uniform shrink). Repro probe clean (zoom stays
  0.86, stack bottom at `work.bottom`); differential proof via
  `tests/test_window_layout_vertical_budget.py` (red without the cap on destination zoom 1.0,
  green with it); suite 4962 OK; gesture probe still PASS. LAY-059 amended.
