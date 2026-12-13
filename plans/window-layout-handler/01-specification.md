# Window Layout Handler — Behavioral Specification

Derived from `gui_do/layout/window_layout_handler.py` at commit `66a925eb` by exhaustive read of the
implementation and of every test that exercises it. This document is the **sole input** for the
re-implementation: it describes *what* the module must do, not how the current code happens to do
it. Requirement ids `S-nn` are referenced by the subplans and the cruft inventory.

Where the current implementation contains behavior that no caller or test can observe, that
behavior is **not** specified here; it is listed in `02-cruft-inventory.md` for deletion.

---

## 0. Glossary

| Term | Meaning |
|---|---|
| **window** | A scene node for which `node.is_window()` is truthy. Treated as an opaque object; the module only reads attributes listed in §3. |
| **work area** | The usable rectangle for tiles: the environment rectangle inset by `padding` on all sides (§4.2). |
| **shelf** | One row of a page: an ordered list of windows sharing a top edge (aligned title bars). |
| **page** | One work-area-sized bin: an ordered list of shelves, laid out top to bottom. |
| **placement** | `(window, x, y)` — the target top-left corner in screen coordinates. |
| **target** | The position a window is converging to, mirrored on the node as `window._window_tiling_animating` / `_window_tiling_target_rect`.
| **reference / committed position** | The position used for *reasoning* about a window when it may be mid-animation (see §4.3). |
| **visible** | `node.visible` is truthy. |
| **transition** | A window animation run by `gui_do.graphics.window_visibility_transition` (open/close fades/zooms). |

## 1. Purpose and scope

`WindowLayoutHandler` arranges window-like scene nodes into a **non-overlapping, centered,
level-oriented shelf packing**, and animates the windows to those positions.

- Windows keep their own size. They are packed left-to-right into shelves; a shelf that would exceed
  the work width wraps to a new shelf; a page whose height would be exceeded opens a new **page**.
  Pages share the same centered work-area region, which is how overflow is presented ("layers on
  top of each other"). The page grouping is a *packing* artifact: it does not override the scene's
  existing stacking (see §9).
- Each shelf is centered horizontally; each page is centered vertically.
- The same solver drives three interactions: **plain re-tiling**, **drag-preview reflow** (peers
  move out of the way while a window is dragged), and **drop commit** (the dragged window is
  spliced into the layout at the drop slot).
- Z-order changes (raise / lower / newly visible) re-layer windows but never change the geometric
  packing.

Out of scope: which windows exist, their z-order rules, window chrome, hit-testing, and the tween
implementation. This module consumes those through narrow interfaces (§2).

## 2. Collaborators (duck-typed interfaces)

All are read defensively; none may raise into the layout code.

| Collaborator | Members used | Fallback when absent |
|---|---|---|
| `app` | `.scene`, `.surface.get_rect()`, `.bounded_area_rect()` (optional, may take no args), `.tweens` (optional) | `scene` may be passed to `__init__` instead; `surface` required for fallback clamp only. |
| `scene` | `.nodes` (sequence of top-level nodes) | required |
| any scene node | `.children` (sequence), `.visible`, `.rect`, `.parent` (optional), `.is_window()`, `.is_task_panel()` (optional) | missing `children` ⇒ `()` |
| window node | `.rect` (`pygame.Rect`), `.visible`, `.move_by(dx, dy)`, `.parent` (optional), `.is_visibility_transition_active()` (optional), `._window_tiling_target_rect`, `._window_tiling_animating` | — |
| window parent | `._clamp_window_drag_target(window, x, y, app) -> (x, y)` (optional) | fallback clamp (§4.4) |
| `app.tweens` | `.tween_fn(duration, apply_fn, *, easing, on_complete, tag) -> handle`, `.cancel_all_for_tag(tag)` (optional) | move immediately |
| chrome node | class name `MenuStripControl` ⇒ top chrome; `is_task_panel()` returning `True` ⇒ bottom/lateral panel | — |

**Frozen node attribute contract.** The module writes exactly two private attributes on windows:

- `window._window_tiling_target_rect: pygame.Rect` — the committed target (position + the window's
  own size).
- `window._window_tiling_animating: bool` — true while a layout tween is running.

`gui_do/graphics/window_visibility_transition.py`, `gui_do/controls/composite/panel_control.py` and
the test suite read/write these attributes; they must keep their names and meanings.

## 3. State

Instance configuration (public attributes; part of the settings surface):

| Attribute | Default | Meaning |
|---|---|---|
| `enabled` | `False` | Layout only runs when enabled or when a call passes `force=True`. |
| `gap` | `16` | Spacing between shelves and between windows in a shelf, px. |
| `padding` | `16` | Inset of the work area from the environment rectangle, px (per side). |
| `avoid_task_panel` | `True` | When computing the work area without an environment rectangle, trim the bottom at a visible task panel. |

Internal state (not public API, but pinned by diagnostics/tests where noted):

| Attribute | Meaning |
|---|---|
| `_last_solve_layers: list[list[window]] \| None` | Pages of the most recent *committed* solve, each flattened row-major. Set by every `arrange_windows` / `arrange_windows_for_drop` that reaches the apply stage; **not** set by drag preview. Read by tests and available for diagnostics. |
| `_last_visible_windows: set[window]` | Visible set at the previous solve; used to derive the newly-visible delta (§7.1 step 6). |
| `_drag_preview_window` / `_drag_preview_plan` / `_drag_preview_rects` | Latched drag-preview slot (§8.5). |
| drag session pre-drag rects | Committed positions captured when a drag preview session starts; used by the drop commit so preview-tainted targets cannot move the resolved slot (§8.5, §8.1 step 5). |

## 4. Derived views

### 4.1 Scene snapshot (S-01)

One breadth-first traversal of the scene graph, from `scene.nodes`, extending each node's `children`:

- `windows` — every node with truthy `is_window()`, in visit order (parents before children, siblings
  in list order). Hidden windows are included.
- `chrome_top` — the maximum `rect.bottom` over nodes whose **class name is `MenuStripControl`**,
  with `visible` and `enabled` both truthy; `0` if none.
- `task_panel` — a copy of the `rect` of the **first** node (in visit order) that has a callable
  `is_task_panel()` returning `True` and is visible; `None` if none.
- `z_rank` — `{window: index}` over `windows`; higher index = drawn later = in front.

This single pass replaces the three separate traversals in the current code.

### 4.2 Work area (S-02)

```
if callable(app.bounded_area_rect):
    work = Rect(app.bounded_area_rect())
else:
    work = Rect(app.surface.get_rect())
    if chrome_top > work.top: work.top = chrome_top
    if avoid_task_panel and task_panel is not None and task_panel.top < work.bottom:
        work.height = max(0, task_panel.top - work.top)
work = work inflated by (-2*padding, -2*padding)
```

If `work.width <= 0 or work.height <= 0` the caller aborts the layout (no window moves).

`bounded_area_rect()` is the environment's draggable/usable rectangle (it already excludes menu and
task bars in the real application). The fallback branch exists for stubs/tests only.

### 4.3 Window size and reference position (S-03)

- **size** — `(window.rect.width, window.rect.height)`, each clamped to `>= 1` at the point of use.
  *Only sizes feed the solver; a window's position never affects packing.*
- **reference rect** (`_layout_reference_rect(window)`, a static method):
  - if `_window_tiling_target_rect` is not a `Rect` → the live rect;
  - if the window is **mid-animation** (§4.5) → the stable target rect;
  - otherwise → the live rect.

  Rationale: during an animation the live rect is in-flight and must not be used to derive rows or
  drop slots; once settled, the live rect *is* the committed position (the tween lands exactly on
  the integer target). A window that a user dragged away from its old target therefore reports where
  it actually is.

### 4.4 Clamping (S-04)

`_clamp_target(window, x, y)`:

1. If `window.parent` exposes a callable `_clamp_window_drag_target`, call
   `parent._clamp_window_drag_target(window, x, y, app)` and return the result. (The real parent —
   `PanelControl` — clamps into `app.bounded_area_rect()`.)
2. Otherwise (stub/test path): clamp into `app.surface.get_rect()` keeping the window's size, with
   `top >= chrome_top`. If the window is larger than the screen, pin it to the top/left limit.

Clamping never resizes the window.

### 4.5 Mid-animation predicate (S-05)

A window is **mid-animation** when either signal is true:

- `window._window_tiling_animating` (a layout tween is converging), or
- `window.is_visibility_transition_active()` returns truthy (an open/close transition is running).

Both mechanisms must be consulted: they are independent (a visibility fade does not set the tiling
flag), and each implies the live rect is in flight while the target rect is stable.

## 5. Solver: level-oriented shelf packing

The pure solver lives in `gui_do/layout/shelf_packing.py`; the handler delegates to it and owns
everything with widget/app knowledge (scene traversal, clamping, animation, z-order, drag session).
The solver has no widget or application knowledge: callers pass an ordered window list, a rect per
window (only its **size** is read) and the work-area rect. (S-10 … S-14)

Pure functions of `(ordered windows, sizes, work area, gap, forced row breaks)`. No window is
mutated.

### 5.1 Packing into pages of shelves (S-10, `_pack_pages`)

```
fit_height(w)    = max(1, min(size(w).height, work.height))
shelf_height(s)  = max(fit_height(w) for w in s)             # 0 for empty
page_height(pg)  = sum(shelf_height(s) for s in pg) + gap*(len(pg)-1)   # 0 for empty

pages = []; page = []; shelf = []; shelf_width = 0; too_wide = set()
for w in order:
    width  = max(1, size(w).width)
    height = fit_height(w)
    if width > work.width: too_wide.add(w)

    break_before = w in forced_breaks
    wrap         = shelf non-empty and shelf_width + gap + width > work.width
    grows_page   = shelf non-empty
                   and not (break_before or width > work.width or wrap)
                   and page_height(page + [shelf + [w]]) > work.height

    if shelf non-empty and not (break_before or width > work.width or wrap or grows_page):
        shelf.append(w); shelf_width += gap + width
        continue

    # about to open a new shelf
    committed = page + ([shelf] if shelf else [])
    if committed non-empty and page_height(committed) + gap + height > work.height:
        close_page()                       # append current page (with current shelf) to pages
    close_shelf()                          # append current shelf to current page (if any)
    shelf = [w]; shelf_width = width
    if width > work.width:
        close_shelf()                      # a too-wide window sits alone on its own shelf
close_page()
return pages, too_wide
```

Semantics:

- A shelf takes the height of its **tallest** window; all members share the shelf's top y.
- A window **wraps** when it would exceed the work width.
- A window **opens a new page** when the shelf it would start cannot be added to the current page
  without exceeding the work height. A page always accepts at least one shelf.
- A window taller than the work area still gets its own page and is then clamped (§4.4); it is not
  resized.
- A window **wider than the work area** is isolated on its own shelf and reported in `too_wide`. It
  is positioned at the work-area left edge and then clamped.
- `forced_breaks` is a set of windows that must begin a new shelf (used to preserve rows, §7.2, and
  to materialise a new row on a gap drop, §8.4).
- On `include_hidden=True`, hidden windows take part normally; otherwise they are not in `order`.

### 5.2 Positioning (S-11, `_position_pages`)

```
for page in pages:
    y = work.y + max(0, (work.height - page_height(page)) // 2)      # page centered vertically
    for shelf in page:
        row_width = sum(max(1, size(w).width) for w in shelf) + gap*(len(shelf)-1)
        x = work.x + max(0, (work.width - row_width) // 2)           # shelf centered horizontally
        for w in shelf:
            placements[w] = (x, y)
            x += max(1, size(w).width) + gap
        y += shelf_height(shelf) + gap
```

Every page is centered in the same work-area box, so pages overlap geometrically; that is intended
(layers). Returned alongside placements is `page_layers`: for each page, the flattened list of its
windows in row-major order.

### 5.3 Solving (S-12)

`solve(order, sizes, work, forced_breaks)` = `pack` then `position`. Returned layout =
`(pages, page_layers, placements, too_wide)`.

### 5.4 Spatial rows and reading order (S-13, `_spatial_rows`)

Groups windows into rows by vertical alignment; used to derive packing order from the current
arrangement (row preservation, drop insertion).

```
tolerance = max(8, min(median_height // 3, max(12, 2*gap)))
rows = []
for w in windows sorted by (top, left):
    candidates = rows with abs(row.top - w.top) <= tolerance
    if candidates:
        join the nearest such row; row.top = round(mean(top of members))
    else:
        rows.append(Row(top=w.top, items=[w]))
rows sorted by top; each row's items sorted by centerx (left to right)
return [row.items for row in rows]                 # top-to-bottom, left-to-right ("reading order")
```

The tolerance is deliberately tolerant of drag jitter but is floored at 8 px and capped by
`max(12, 2*gap)` so a single tiny outlier window cannot collapse the tolerance and fragment rows.

### 5.5 Layout rects

Given `(pages, placements)`, a window's solved rect is
`Rect(x, y, live_width, live_height)`.

## 6. Layout quality and selection policy (S-20 … S-23)

The module sometimes has more than one admissible packing for the same window set (a row-preserving
order vs a clean re-tile; a drop-insertion order vs a natural order). One policy decides.

### 6.1 Defects (S-20)

For a layout `(pages, rects, work)`:

- **same-page overlap** — any two windows in the same page whose solved rects collide.
- **cross-page overlap** — two windows in different pages whose solved rects collide. Such an
  overlap is *acceptable only* when one of the two is **alone on its page** and is **huge**, i.e.
  its area exceeds 50 % of `work.width * work.height`. (A huge backdrop window that cannot share a
  page legitimately overlaps the page behind/above it; a small stranded window overlapping another
  page is a defect.)
- **illegal overlap** — same-page overlap, or cross-page overlap that is not the acceptable case
  above.
- **isolation** — a window alone on its page. Isolation is legitimate when it is unavoidable (a huge
  window, or a drop that deliberately targets an empty row) and a defect when the window could have
  been grouped.

### 6.2 Preference rule for re-tiling (S-21)

`arrange_windows` computes a **preferred** layout `P` (row-preserving order for visibility events,
registration order otherwise) and a **clean** layout `C` (registration order, no forced breaks).

Keep `P` unless all of:

1. `C` has no illegal overlap, **and**
2. `len(C.pages) <= len(P.pages)`, **and**
3. `P` has an illegal overlap, **or** `P` isolates at least one window that `C` does not.

Otherwise use `C`. (This is exactly the current decision rule, expressed once instead of across four
overlapping predicates; see `C-16`, `C-28`.)

### 6.3 Preference rule for drops (S-22)

A drop commit computes a **forced** layout `F` (the drop-insertion order with the insertion plan's
forced row breaks) and a set of **clean** candidates `C₀, C₁, …` (see §8.2).

`C` is **acceptable** when:

1. the dragged window is **not** alone on its page in `C`, **and**
2. `C` has no same-page overlap, **and**
3. `C` has no illegal cross-page overlap (§6.1).

Decision: **use the first acceptable clean candidate if `F` is not acceptable; otherwise keep `F`.**

This is provably equivalent to the current code's `re_tile` block plus its "safety net" (proof in
`02-cruft-inventory.md`, `C-17`) and removes the hardcoded demo-window special case (`C-18`).

Consequence, and part of the contract: a drop into an empty row of the work area (a *gap drop*)
legitimately leaves the dragged window alone on its row, and `F` is acceptable in that case, so `F`
is kept — the clean candidate must **not** be preferred merely because it would join the window to
an existing row. Only a drop whose forced plan is *defective* (overlap, or the dragged window
stranded on its own page while other windows share a page) yields to the clean candidate.

## 7. Operations — plain tiling

### 7.1 `arrange_windows` (S-30)

Signature (frozen):

```python
def arrange_windows(self, newly_visible=None, raised_windows=None, demoted_windows=None, *,
                    include_hidden=False, immediate=False, immediate_windows=None,
                    force=False, preserve_existing_rows=False) -> None
```

Algorithm:

1. `snap = scene_snapshot()`; `windows = snap.windows`, filtered to `visible` unless
   `include_hidden`.
2. Abort (no side effects) if `not (enabled or force)` or `windows` is empty.
3. `work = work_area(snap)`; abort if empty.
4. If exactly one window: place it centered in `work` (clamped), honoring `immediate` /
   `immediate_windows`, and return. (`_last_solve_layers` is left unchanged.)
5. `promoted = select(raised_windows)`, `demoted = select(demoted_windows)`,
   `newly = select(newly_visible)`, where `select` keeps only candidates that are members of
   `windows`, are visible, and de-duplicates while preserving input order.
6. If `preserve_existing_rows`: `newly |= visible_now - _last_visible_windows`. Always update
   `_last_visible_windows = visible_now` (the visible subset of `windows`).
7. If `preserve_existing_rows`: `skip = {w in windows : w not in newly and mid_animation(w)}`.
   Otherwise `skip = {}`.
8. `sizes = {w: size(w)}` for all windows; `ref(w)` = reference rect (§4.3), except that a skipped
   window uses its stable target rect when it has one (so peers are packed around the committed
   position of an animating window).
9. Determine the preferred order and forced breaks:
   - `preserve_existing_rows` → row-preserving plan (§7.2);
   - otherwise → `(windows, no forced breaks)` — the canonical, position-independent order.
10. Solve the preferred layout, then solve the clean layout (registration order, no forced breaks)
    and apply the preference rule (§6.2).
11. Apply z-order layering: `demote=demoted, promote=promoted | newly` (§9).
12. Apply placements (§7.3) with `skip`, `immediate`, `immediate_windows`.

Ordering note: **registration order is the scene-graph breadth-first order.** There is no separate
registration state; the order is re-derived on every solve. (The current file maintains a
`_registration_order` dict that is rebuilt on every solve and whose public mutators are no-ops;
see `C-01`.)

### 7.2 Row preservation (S-31)

Used only for visibility-triggered relayouts (`preserve_existing_rows=True`), so that hiding or
showing one window does not collapse the other windows' rows.

```
established = [w in windows if w has a tiling target and w not in newly_shown]
if len(established) < 2: return (windows as-is, no forced breaks)
rows = spatial_rows(established, using reference rects)
if len(rows) < 2:      return (windows as-is, no forced breaks)
forced = {first window of each row after the first}
order  = flatten(rows) + [w in windows if w not in established]     # free windows last
return order, forced
```

Newly shown windows and windows that have never been tiled are "free": they are appended in their
original order with no forced break, so they flow into an existing row when they fit or start a new
one otherwise.

Row preservation is **not** applied to an explicit tile-now: deriving forced breaks from the windows'
current targets is not a fixed point, so repeated presses would oscillate. The clean re-tile is
position-independent and therefore idempotent (S-34).

### 7.3 Applying placements (S-32)

For each `(window, x, y)` in placement order, skipping `skip`:

```
cx, cy = clamp_target(window, x, y)
window._window_tiling_target_rect = Rect(cx, cy, rect.width, rect.height)
if (cx, cy) != (window.rect.x, window.rect.y):
    if immediate or window in immediate_windows:
        window._window_tiling_animating = False
        window.move_by(cx - rect.x, cy - rect.y)
    else:
        animate_window_to(window, cx, cy)          # §7.4
```

A window already at its target still gets its target attribute refreshed (no move, no tween).

### 7.4 Animation (S-33, `_animate_window_to`)

- Duration `WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5` (module constant, imported by
  `graphics/window_visibility_transition.py`). A call with `immediate=True` uses duration 0 and
  movement without a tween.
- Cancel any existing tween with tag `f"window_tiling:{id(window)}"` (via
  `tweens.cancel_all_for_tag` when available), then set `_window_tiling_animating = True`.
- Schedule `tweens.tween_fn(duration, apply, easing="ease_in_out", on_complete=finish, tag=tag)`
  where `apply(t)` moves the window by the integer-rounded delta from the previous applied position
  (accumulating so partial frames never lose pixels), and `finish()` clears
  `_window_tiling_animating`.
- If there is no tween manager, or it returns `None`/an already-complete handle, move the window
  immediately and clear the flag. An animation failure must never leave the window off-target or
  flagged as animating.
- A new animation always starts from the window's **current** live rect.

### 7.5 Idempotence (S-34)

Repeating a plain re-tile (`preserve_existing_rows=False`) with unchanged window sizes and work area
must reproduce the identical placements. Nothing in the plain path may depend on current window
positions.

## 8. Operations — drop commit and drag preview

### 8.1 `arrange_windows_for_drop` (S-40)

Signature (frozen):

```python
def arrange_windows_for_drop(self, window, drop_point, *, include_hidden=False,
                             immediate=False, force=False,
                             demoted_windows=None, promoted_windows=None) -> None
```

1. `snap`, `windows`, gate as in §7.1 steps 1–3.
2. If `window` is not in `windows` → delegate to `arrange_windows(include_hidden=…,
   immediate=…, force=…)` and return.
3. If exactly one window → center it (§7.1 step 4) and return.
4. Resolve the drop point into the work area: `effective = resolve_drop_point(window, drop_point,
   work)` (§8.3).
5. Build the reference rects used for slot resolution: the dragged window uses its **live** rect
   (it is where the user dropped it); every other window uses its **pre-drag committed** rect from
   the active drag session if one exists, else its reference rect (§4.3). Preview-tainted targets
   must never move the resolved slot.
6. `order, forced = insertion_plan(window, effective, others, ref_rects, z_rank)` (§8.4).
7. Solve the forced layout `F`. Solve the clean candidates (§8.2). Apply the drop preference rule
   (§6.3) — keep `F` unless it is not acceptable and a clean candidate is.
8. Apply z-order layering with `demote = select(demoted_windows)`,
   `promote = select(promoted_windows)`. (Unlike §7.1, no window is promoted implicitly.) The chosen
   layout's pages become `_last_solve_layers`.
9. Apply placements (§7.3) with `immediate`; no windows are skipped. **The dragged window is always
   included** — the preview skips it, the commit must place it.
10. End the drag session (the pre-drag rects are consumed).

### 8.2 Clean candidates for a drop (S-41)

The clean candidates are orders over the same window set, each solved with **no forced breaks**:

1. registration order (the natural re-tile);
2. the dragged window spliced in at each position `0..n-1` of the other windows (removed first,
   never duplicated);
3. windows sorted by area descending, and by area ascending.

Take the first candidate that is acceptable (§6.3). Candidate order is deterministic, so the result
is reproducible. This generic candidate set replaces the current code's "dragged at every position"
loop plus a hardcoded `control_id == "systems"` special case.

### 8.3 Drop point resolution (S-42, `_resolve_drop_point`)

Map a raw pointer position to a point inside the padded work area:

1. Inside `work` (inclusive edges) → unchanged.
2. On screen (`app.surface.get_rect()`) but outside `work` — side padding, menu bar, task bar →
   snap to the nearest `work` edge, per axis.
3. Off screen entirely → the dragged window's live centre, clamped into `work`.

The "on screen" test deliberately uses the **full surface**, not the bounded area: the bounded area
excludes menu/task-bar chrome, but a pointer over that chrome is still a real on-screen drop that
must snap to the corresponding work-area edge. Only a genuinely off-screen pointer falls back to the
window's own position.

### 8.4 Insertion plan (S-43, `_insertion_plan_for_drop`)

Returns `(order, forced_breaks)` — the packing order with the dragged window spliced in, and the set
of windows that must start a new shelf.

```
rows = spatial_rows(other_windows, ref_rects)            # §5.4
if not rows: return ([moving], {})
reading_order = flatten(rows)

per row: top = min(top of members), bottom = max(bottom of members),
         z = max(z_rank of members), start_index = index of row's first window in reading order

containing = rows whose vertical band [top, bottom] contains drop_y
if containing:
    target = the containing row with the highest z_rank    # frontmost row wins
    index  = start index of target + number of its members whose centerx < drop_x
    return (reading_order[:index] + [moving] + reading_order[index:], set())   # joins a row
# else: the drop is in empty vertical space -> new row
insert_row_pos = number of rows whose vertical centre is above drop_y
index = 0 if insert_row_pos == 0
        len(reading_order) if insert_row_pos >= len(rows)
        else start_index of row at insert_row_pos
forced = {moving} | ({reading_order[index]} if index < len(reading_order) else set())
return (reading_order[:index] + [moving] + reading_order[index:], forced)
```

"Frontmost row wins" lets a window be dropped between two foreground windows even when a large
backdrop window's vertical band envelops them.

Forced breaks on a gap drop keep the dragged window's new row isolated from the rows above and
below, even when it would geometrically fit beside them.

### 8.5 `arrange_windows_during_drag` (S-44)

Live preview: peers reflow toward the layout they would take if the dragged window were dropped at
the pointer; the dragged window is left under the cursor.

1. Return immediately if `not enabled` (no `force` override exists here).
2. `snap`, `windows` (visibility per `include_hidden`); if `windows` is empty or the dragged window
   is not among them → reset the drag session and return.
3. `work`; return if empty, or if exactly one window.
4. On the **first** call of a drag (`_drag_preview_window` is not the current window, or the other
   window set changed) start a session: remember the dragged window and capture every window's
   current committed position (`_window_tiling_target_rect` when present, else reference rect)
   **before** any preview animation taints them. Reset the latch.
5. Resolve the candidate insertion plan against the latched target rects from the previous preview
   (or the session's captured rects on the first call). Call `insertion_plan(window, pointer_point,
   others, rects, z_rank)` **positionally** in that argument order — tests spy on the call.
6. Compute `key = (tuple(order), frozenset(forced))`. If it equals the latched plan, **return
   without touching any tween**: within one slot zone the preview must be steady (no per-frame
   tween restarts, no stutter).
7. Otherwise solve `(order, sizes, work, forced)` and apply the placements with `immediate=False`
   and `skip={dragged window}`.
8. Latch: store the dragged window, the plan key, and the solved target rects of the **non-dragged**
   windows. Subsequent movements are hit-tested against these, so the slot never flip-flops as the
   windows animate.

The raw pointer position is used for slot resolution (not clamped to the work area): drop zones are
defined by the existing rows, so off-work pointer positions still resolve to the nearest slot in
reading order.

### 8.6 `reset_drag_preview` (S-45)

Forget the entire drag session: latched window, plan key, latched rects, **and** the captured
pre-drag rects. Called on drag start and drag end.
(Current code leaves the captured rects behind; see `C-20`.)

### 8.7 Preview vs commit (S-46)

- The preview never moves the dragged window and never writes `_last_solve_layers`.
- The commit always places the dragged window and always writes `_last_solve_layers`.
- The commit never feeds the dragged window's live/drop position into the packer; the packer only
  consumes sizes, and the dragged window's reference rect is used solely for slot resolution.

## 9. Z-order layering (S-50)

The **scene-graph order is the source of truth for stacking.** A relayout moves windows
geometrically and may change their page grouping, but it must not restack them: the page grouping is
a packing artifact, and both the drop-insertion order and the row-preserving order are derived from
positions, not from the user's visual stacking.

`_apply_layer_z_order(page_layers, demote, promote)`:

1. Set `_last_solve_layers = [list(page) for page in page_layers]` — the layers describe the solve,
   not the final z-order.
2. If neither `demote` nor `promote` is given, stop: the existing scene order is preserved verbatim.
3. Otherwise, for each distinct container touched (a window's `parent.children` when that list
   actually contains the window, else `scene.nodes`), take the container's **current** order of the
   layout's member windows and apply the explicit intent:
   - demoted members move to the front of that order (drawn first ⇒ behind);
   - promoted members move to the end (drawn last ⇒ in front);
   - applied demote-then-promote, so a window in both ends up promoted.
4. Rewrite **only the slots currently occupied by those member windows**, filling them with the
   reordered members. All other nodes keep their slots.

Consequences, both contractual:

- A drop (or any plain/row-preserving relayout) never changes the relative stacking of windows the
  caller did not raise or lower. Dragging a front window a few pixels cannot bring windows that
  were covered by a raised window back in front of it.
- For a fresh scene, registration order equals the packing order, so the initial stacking still
  matches the page grouping (later pages draw in front) without any page-driven rewrite.

Layering never changes geometry (S-51): raising/lowering a window re-orders the scene graph only.

## 10. Remaining public operations

| Operation | Requirement |
|---|---|
| `__init__(app, scene=None)` | Store app/scene; `enabled=False`; defaults of §3; empty drag session. |
| `visible_windows_snapshot()` | Tuple of visible windows in registration (BFS) order. Used by the app to default `newly_visible` / the raised window. |
| `set_enabled(enabled, relayout=True)` | Set the flag; when it becomes enabled and `relayout`, run `arrange_windows()`. |
| `configure(*, gap=None, padding=None, avoid_task_panel=None, relayout=True)` | Assign each provided value (gap/padding clamped to `>= 0`); when enabled and `relayout`, run `arrange_windows()`. |
| `center_windows(windows)` | For each window: set its target to the position that centres it in the **surface** rect and move it there immediately (`move_by`), no clamp, no tween. Legacy fallback used when tiling is disabled. |
| `initialize_window_positions()` | If enabled: `arrange_windows(immediate=True)`. Called once during feature build to seed window positions. |
| `is_top_z_order_for_group(window)` (S-52) | `True` iff `window` is visible in the registration order and no **later** window in that order overlaps its live rect. Used by the panel to decide whether a drag starts on the top window of its group. |
| `_center_window(window, work_area=None)` | Internal helper for `center_windows`; work area defaults to the surface rect. |

Module constant: `WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5`.

## 11. Invariants (pinned by the suite)

| Id | Invariant | Pinned by |
|---|---|---|
| I-01 | Windows on one page never overlap each other. | `test_height_overflow_creates_stacked_pages`, `test_row_is_centered_…`, `test_arrange_windows_for_drop_produces_no_overlap`, `test_concurrent_open_*` |
| I-02 | A single window is centred in the work area. | `test_single_window_centers_in_work_area` |
| I-03 | A shelf is horizontally centred; all its members share a top edge; a page is vertically centred. | `test_row_is_centered_…`, `test_pages_are_centered_and_stacked_in_z_order`, `test_next_row_uses_tallest_row_height_plus_gap` |
| I-04 | Wrapping is by width (new shelf) and by height (new page); a page never over-packs its height. | `test_windows_wrap_to_new_row_by_width`, `test_height_overflow_creates_stacked_pages`, `test_tall_window_appended_to_short_shelf_stays_on_screen` |
| I-05 | A plain re-tile is idempotent. | `test_tile_now_clean_pack_is_idempotent` |
| I-06 | Z-intent re-layers, never re-packs. | `test_z_intent_does_not_change_geometric_packing`, `test_raised/lowered_window_…` |
| I-07 | Visibility relayouts preserve established rows; the hidden window's peers keep their row. | `test_hiding_window_keeps_peer_on_its_row`, `test_single_established_row_still_packs_cleanly`, `test_showing_window_restores_it_to_a_row_…` |
| I-08 | A window mid open-animation is never re-targeted or cancelled by a concurrent relayout; it keeps its stable target and finishes. | `test_concurrent_open_jump`, `test_real_integration_bugs::test_bug2_…`, `test_forced_open_places_new_window` |
| I-09 | A window that opens via a forced visibility relayout is always included in the solve and placed, even when `newly_visible` is omitted and it is itself mid-animation. | `test_forced_open_places_new_window`, `test_real_integration_bugs::test_bug2_…` |
| I-10 | A concurrent second open shares the page of the settled windows — it is not isolated on its own page. | `test_concurrent_open_real_objects` (6 orderings), `test_concurrent_open_*` |
| I-11 | Every solved page fits the work height. | `test_tall_window_appended_to_short_shelf_stays_on_screen` |
| I-12 | A drop joins the row it lands on (left/centre/right of a row) and starts a new isolated row in empty vertical space (above, below, between). | `test_drop_far_left/…`, `test_drop_below_all_rows_*`, `test_drop_between_rows_*`, `test_gap_drop_isolates_…` |
| I-13 | Drop slot resolution uses the frontmost row when rows overlap vertically. | `test_drop_between_foreground_windows_ignores_enveloping_backdrop` |
| I-14 | A pointer in padding / menu bar / task bar snaps to the corresponding work edge; only an off-screen pointer falls back to the window position. | `test_top_menu_bar_drop` (2), `test_border_padding_drop` (3) |
| I-15 | A drag to a screen edge must not strand the dragged window on its own page when the group fits on one page with no overlap. | `test_drag_top_overflow` (4), `test_drag_top_overflow_menu_bar` (6), `test_drag_top_real_objects`, `test_real_integration_bugs::test_bug1_…` |
| I-16 | A gap drop between rows stays isolated even though a clean re-tile would join it. | `test_drop_between_rows_in_gap_is_isolated`, `test_gap_drop_isolates_even_when_it_would_fit_beside_row`, `test_gap_below_row_with_horizontal_room_stays_on_own_row` |
| I-17 | Drag preview leaves the dragged window under the cursor and reflows the peers without overlapping them. | `test_drag_preview_skips_dragged_window_and_reflows_others` |
| I-18 | The preview latches its slot: pointer motion within the zone schedules no new tweens; crossing to a new slot re-plans. | `test_drag_preview_latches_slot_…`, `test_drag_preview_updates_when_pointer_crosses_…` |
| I-19 | Drop commit includes the dragged window; the preview never does. | `test_real_integration_bugs`, `test_arrange_windows_for_drop_*` |
| I-20 | Windows stay below a visible+enabled `MenuStripControl` and above a visible task panel (fallback work-area path). | `test_windows_stay_below_menu_strip`, `test_windows_stay_above_task_panel` |
| I-21 | A too-wide window is reported as a centre-fallback (own shelf). | `test_too_wide_window_is_flagged_as_center_fallback` |
| I-22 | A disabled handler does nothing; `force=True` overrides. | `test_disabled_handler_*` |
| I-23 | `immediate_windows` snap while peers animate (a window appearing with a transition must not slide). | `test_immediate_window_snaps_while_peers_animate`, `test_single_window_immediate_windows_snaps_…` |
| I-24 | A scheduler that does not queue anything degrades to an immediate move with no animating flag set. | `test_relayout_falls_back_to_immediate_when_scheduler_does_not_queue` |
| I-25 | Reference rect prefers the stable target while mid-animation. | `test_layout_reference_rect_prefers_stable_target` |
| I-26 | Spatial rows group by top alignment within tolerance. | `test_spatial_rows_group_by_top_alignment` |
| I-27 | The visible windows snapshot keeps registration order. | `test_visible_windows_snapshot_keeps_registration_order` |
| I-28 | A relayout preserves the scene's existing stacking; only explicit raise/lower (and newly-visible promotion) changes it, so a drop cannot bring covered windows in front of the window covering them. | `test_window_layout_z_order_stability` (3 tests) |

## 12. Edge cases and failure modes

| Situation | Required behavior |
|---|---|
| Empty scene / no windows | No-op. |
| Work area width or height ≤ 0 | No-op (no window moves, no state change). |
| Exactly one window | Centred in the work area (clamped), animated or immediate per flags. |
| Window wider than the work area | Own shelf, left-aligned in the work area, then clamped onto the screen. |
| Window taller than the work area | Own page, top-aligned at the work box, then clamped. |
| Window not in the layout set (drop commit) | Falls back to a plain `arrange_windows`. |
| Drag preview with a single window | No preview (nothing to reflow). |
| Drag preview with a window set that changed mid-drag | Re-seed the session from the captured rects and re-plan. |
| Child windows (non-top-level) | Packed like any other window; z-order reordering is applied inside their own container when that container holds them, else in `scene.nodes`. |
| Zero-size window rect | Size clamped to ≥ 1 for packing; never divides by zero. |
| `app.tweens` missing / returns `None` / completion handle already complete | Immediate move. |
| `app.surface` missing during fallback clamp | Return the requested target unclamped. |

## 13. Non-goals

- Resizing windows. The module never changes a window's width/height.
- Choosing which windows exist or how z-order *requests* arise.
- Text/layout of window contents, focus, activation (owned by `app` / `controls`).
- Persisting the layout (owned by `persistence/`).

## 14. Removed behavior (approved in `07-decisions.md`)

The current implementation also contains behavior that no caller or test can observe. It is
**intentionally not specified** and is deleted: a registration-order registry with no-op mutators, a
`center_on_failure` setting that is never read, an unused `read_settings` mirror of `configure`,
unused predicates (`_center_target`, `_pages_have_no_overlaps`), a debug-print block gated on an
environment variable, and a hardcoded demo window id in the drop candidate generator. See
`02-cruft-inventory.md`.
