# Subplan 11 — workspaces (fitted collections)

## 1. Goal

When the visible set would have to be zoomed below a usable scale, split the row grid into
**workspaces**: each workspace is a fitted collection of rows solved at natural scale, and one
workspace is current at a time. Zoom remains the first tool; workspaces are the fallback when zoom
alone would make windows illegible.

Trigger: `s < min_scale` (default `0.5`). At or above it, behaviour is exactly today's zoom-to-fit —
so the demo's four windows (`s ≈ 0.64`) stay in a single workspace.

## 2. Model

- `partition_rows(rows, rects, work, gap)` splits the ordered row list greedily so each group's
  natural height fits the work area. A row taller than the work area gets its own workspace (it is
  zoomed/clamped inside it, as today).
- `Layout` gains `workspaces: list[list[Shelf]]`, `workspace_index: int`, `workspace_of:
  dict[window, int]`, `workspace_count` (property). `pages` / `page_layers` / `placements` keep their
  meaning for the **current** workspace, so every existing consumer keeps working.
- `solve(..., workspace_index=0)` positions only the current workspace's rows.

## 3. Handler

- `current_workspace` (int), `set_workspace(index)` (clamped; re-solves and animates), and
  `workspace_of(window)` for UI queries.
- A window belongs to the workspace its row landed in; membership follows the layout order, so
  lowering/moving a window can move it between workspaces, deterministically.

## 4. Decision — taken: tiler-owned render suppression (option 1)

`window.visible` is untouched. The handler marks windows outside the current workspace with
`_workspace_hidden`, and `app/scene.py` routes every draw / hit-test / event visibility check through
`_shown(node)` = `node.visible and not node._workspace_hidden`. Workspace switches therefore never
look like a user hide/show, never fire visibility transitions, and never change task-panel state.

`_sync_workspace_hidden()` runs after every arrange/drop commit and on `set_workspace`, so membership
and suppression always describe the same solve.

## 5. Verification (executed)

```
suite            4812 OK   (incl. tests/test_window_layout_workspaces.py, 4 tests)
contract subset    23 OK
intent audit      22 files / 592 claims — ALL CHECKS PASSED
ruff              clean on handler, solver and the layout tests
```

- Six 900×900 windows on 1888×1048 → `workspace_count >= 2`, every rect inside the work area, no
  overlap inside a workspace, and only the current workspace's windows are hit-testable.
- Demo's four windows → `workspace_count == 1`, `scale ≈ 0.64` (zoom path unchanged, nothing
  suppressed).
- `set_workspace(1)` / `set_workspace(0)` switch the placed and drawn group; membership is stable
  across re-solves; `visible` stays `True` throughout.

**Remaining (UI, not model):** a pager/indicator and task-bar wiring so the user can switch workspaces
with the mouse or keyboard. The model API is `set_workspace(index)` / `workspace_of(window)` /
`last_workspace_count` / `current_workspace`.

## 6. Application wiring (executed)

- `GuiApplication.set_workspace(index)`, `switch_workspace(delta)` (cycles, wraps), `workspace_count()`
  and `current_workspace()` expose the tiler to the app/demo.
- `GuiApplication.raise_window` switches to the window's workspace first when the window is suppressed,
  so the existing task bar brings the right workspace up with no new UI.

**Known gap (next step):** membership is derived from the row index, so any reorder (raise/lower/drop)
can move a window to a different workspace — raising a window from workspace 1 can land it in
workspace 2. Membership must become **explicit and stable** per window (a `workspace` slot on the
window, rebalanced only when it must be) before the pager is worth shipping.

## 7. Membership stability (executed)

Membership is now **explicit**: each window carries `_window_workspace`, and `group_workspaces` (in
`layout/shelf_packing.py`) assigns each row to the workspace of its first member that has one, with
windows that have never been placed going to the current workspace. A workspace only gives up its
**last row** when its content would need a zoom below `min_scale`; that row moves to a fresh workspace.

Consequences, all pinned in `tests/test_window_layout_workspaces.py`:

- `test_raising_a_window_stays_in_its_workspace` — reordering no longer migrates windows; the raised
  window keeps its workspace and becomes visible there (the previous failure mode, `current=2` after
  raising from workspace 1, is gone).
- `set_workspace` / `arrange` preserve membership across re-solves; only genuine overflow rebalances.
- `last_workspace_count` and `current_workspace` are clamped after every solve.

Verified: suite 4815, contract suite 23, intent audit clean, ruff clean on all touched files.




