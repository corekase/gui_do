# Stage 5 — Docs, distil, closeout

## Goal

Bring the contract docs and module docstring in line with the row-local model, and prove the
finished behaviour end to end.

## Depends on

Stage 4 (flip + excision complete).

## Scope

### Intent claims (`docs/intent/layout.md`)

Amend and add claims; every edit followed by `python docs/intent/audit.py` (must stay
`ALL CHECKS PASSED`):

- **LAY-018/019** — keep the row/scale/stack rules for the canonical solve; scope the uniform
  vertical shrink explicitly to open/close/visibility reflow (it no longer applies during drag).
- **LAY-030** — amend: `arrange_windows_during_drag` provides a **row-local** preview reflow
  (affected rows only; untouched windows byte-equal); `reset_drag_preview` amended in stage 5
  (D-11): it forgets the session and diagnostics, the latched plan survives the release reset
  until the drop consumes it, a new gesture clears leftovers.
- **LAY-033** — resolve the body-vs-aim classification discrepancy: aim = pointer with body-centre
  fallback outside the work area (per `references/row-model.md`); body-based classification is the
  stale claim.
- **New claims**: row add/remove is live during drag (band appears/disappears; rows below shift
  position-only); within-row reorder leaves scale/band invariant; destination row alone rescales on
  join; new-row height capped to available space with `min_zoom` floor (or the Q1 alternative).
- Check `docs/unified_layout_spec.md` for tiling prose that contradicts the new model; if found,
  amend in the same pass (contract-doc tests may parse it — run the contract subset).

### Docstring distil (before excising the plan set)

`gui_do/layout/window_layout_handler.py` module docstring still describes the retired
uniform-zoom/workspace model. Distil the durable rules into it: row model, local drag reaction,
live rows, drain policy, geometry authorities (`rect` natural / `zoom` render / `display_rect`
on-screen). Comments that only explain the plan get distilled or deleted, not carried.

### Generated docs

`MANUAL.md` (lines ~578–594) describes zoom-to-fit/overflow behaviour. **Flag the drift; do not
hand-edit.** Regeneration goes through the `manual` skill on explicit user request (AGENTS.md).

### Closeout probes

1. Full suite + contract subset + intent audit (commands in README).
2. Headless demo: `timeout 4 /usr/bin/python3 gui_do_demo.py` → expect exit 124.
3. **Gesture probe** (scripted, headless): drive real drag sequences through `PanelControl` —
   within-row reorder, row-to-row join, edge row creation, source-row removal — asserting:
   - unaffected windows' `display_rect` and zoom byte-equal before/after each gesture (S-I1);
   - destination row shares one scale after join (S-I3);
   - committed structure equals the previewed structure at release (S-I4);
   - no overlap, everything inside the work area (S-I5).
4. `ruff check` delta on touched files only; mypy regression gate if mypy is installed
   (`python tools/typecheck_gate.py`) — baseline valid for the pinned env only.

## Gate

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest discover -s tests
/usr/bin/python3 docs/intent/audit.py
timeout 4 /usr/bin/python3 gui_do_demo.py   # expect exit 124
```

## Acceptance

- Intent audit passes with the amended claims; no stale claim contradicts the shipped behaviour.
- Gesture probe green; demo runs; suite green.
- Plan set (`plans/row-local-drag/`) distilled: durable rules live in the module docstring and
  intent doc; the directory is removed or frozen per the artifact-set convention.
