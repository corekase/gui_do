# Stage 3 — Local commit

## Goal

`row_drop` commits the previewed structure and geometry without a global re-solve. Drain (LAY-034)
and focus handling stay on their existing paths.

## Depends on

Stage 2 (local reaction + preview latch).

## Scope

1. `row_drop(window, drop_point, ...)`:
   - focus handling unchanged (focused window set; `_record_focus` gap left as-is — observation,
     out of scope);
   - if `_drag_preview_rows` is latched: commit **that** structure and geometry (S-I4 parity —
     preview and commit must not diverge; the latch is the single source);
   - otherwise: derive committed geometry (`_committed_row_geometry`; D-7 bootstrap → canonical
     `layout_rows` once for a fresh scene), run the local reaction with commit intent;
   - drain: destination/source row below `min_zoom` → evict oldest via
     `app.close_window_for_layout_drain` (existing path, per-row only);
   - write `_row_rows` back; `_apply_placements` change detection unchanged (S-I9).
2. `commit_row_layout` / `row_layout` / `arrange_windows` keep calling `layout_rows` — the canonical
   solve is untouched (D-4). `row_drop` no longer routes through `commit_row_layout`.
3. `reset_drag_preview`: unchanged at stage 3; superseded in stage 5 (D-11) -- the gesture probe
   showed the release reset destroying the latched plan before the drop, so the shipped reset
   forgets the session and diagnostics only, the latch survives until the commit consumes it,
   and the `panel_control.py` press path clears leftovers of a gesture that ended without a drop.
4. Commit must update the committed-geometry source consistently: after commit, the next drag
   session's derivation reads the new committed rects/zooms (verify no stale-session read).

## Tests

- Re-point `test_row_layout_adapter.py` drop-policy tests: structure assertions (row membership,
  evicted member identity, `row_of`) survive unchanged; geometry assertions re-derived against
  local geometry (band tops from committed bands, not a fresh solve). Seed fixtures through the
  engine before capturing "before" rects (stale-baseline trap).
- Preview/commit parity test: drive `arrange_windows_during_drag` then `arrange_windows_for_drop`;
  committed rects/zooms equal the previewed placements (S-I4).
- Drain test re-point: eviction still touches only the overflowing row (LAY-034), now driven by
  the local path.

## Gate

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest discover -s tests
ruff check gui_do/layout/ tests/
```

Flag-off suite stays green (default behaviour untouched). Flag-on: parity + drain tests green.

## Acceptance

- Drop commits exactly the previewed structure and geometry (S-I4).
- Drain evicts per-row only; no global drain path introduced.
- Suite green; no duplicate-`def` shadowing introduced (`grep -c "^    def row_drop(" ...` == 1,
  same for every method touched — the lifecycle skill's trap).

## Implementation notes (landed 2026-12-20, 4960 tests OK)

- **What landed**: `_commit_row_drop_local` (flag-gated branch of `row_drop`); `_drag_preview_plan`
  repurposed from a vestigial field as the geometry latch (rects + zooms + evicted + work), set in
  `arrange_windows_during_drag` under the flag; `_plan_geometry` gate lifted (commit intent);
  `row_plan` anchor path latches the previewed structure under the flag (closes the S-I4 gap the
  stage-2 notes recorded); `row_bands` reads committed geometry regardless of session; change
  detection extracted into `_commit_geometry` (single S-I9 source shared by engine and local commit;
  flag-off behaviour byte-identical).
- **Latch-first commit**: previewed latch → commit its structure and geometry as-is; no engine
  solve runs on the flag-on commit path. Session rects/zooms and both latches are cleared at
  commit, so the next gesture re-captures from the fresh committed geometry (scope item 4).
- **Drain**: per-row through the existing `close_window_for_layout_drain` path; the plan geometry
  already excludes evicted members, so no re-solve follows the drain (the flag-off path's
  post-drain re-commit stays flag-off only).
- **Known limitation**: a band-aimed drop *without* a preview reads the dragged window's live
  position into its old row's band (`_layout_reference_rect` reports settled live rects). Real
  gestures always carry a session, so this only affects programmatic band drops; snap actions
  (`new_row`) classify by edge and are unaffected. Pinned by `test_a_drop_without_preview_commits_locally`.
- **Test arithmetic lesson**: a single-member row's room is the full width (no gap deduction) —
  `row_scale([2000-wide]) = 1920/2000 = 0.96`, not 1904/2000. The gate caught it on first run.
- Tests: `tests/test_window_layout_row_local_commit.py` (6 tests): preview/commit parity (S-I4),
  non-preview local commit (D-7/D-8), per-row drain (LAY-034), session freshness, flag-off engine
  boundary (D-4/D-5), repeated-drop no-op (S-I9).
