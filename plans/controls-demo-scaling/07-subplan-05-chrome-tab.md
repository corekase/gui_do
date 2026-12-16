# Stage 5 — Chrome tab

Chrome-tier controls are the risky tab: several of them are written against a **scene root**, not a
window. Disposition per control is decided by trying the window host and recording the outcome
(Q-2 in `00-decisions.md`), not by omitting them.

| Control | First attempt | Fallback if the window host cannot drive it |
| --- | --- | --- |
| Toolbar | window child, items from the spec helper | embed-degraded: no host toolbar actions; document what is missing |
| StatusBar | window child at the bottom of the page | embed-degraded |
| NotificationPanel | window child with a small notification center | embed-degraded |
| PropertyInspectorPanel | window child bound to a probe object | embed-degraded |
| MenuStrip | `add_menu_strip_from_spec` against `host.control_showcase_root`-style root | **not embeddable** if it requires the active scene; host it in the showcase and record why |
| TaskPanel | `SceneTaskPanelBuilder` needs a scene | **not embeddable** in a window if it needs the scene root; record why |

Every "not embeddable" is written into `controls_demo_specs.py` as a comment beside the tab table
and into the stage log with the failing call, so the omission is a documented finding.

## Steps

1. `controls_demo_pages.build_chrome_page` with Toolbar, StatusBar, NotificationPanel,
   PropertyInspectorPanel first (most likely to embed).
2. Probe each: does it build, draw at `zoom ∈ {1.0, 0.5}`, and route input? Record the result in
   the disposition table above.
3. MenuStrip / TaskPanel: attempt once, capture the exact failing call, decide, record.
4. Six-channel checklist for every control that did embed.

## Acceptance

- Every chrome control's disposition is recorded with evidence (a probe result or a failing call).
- Embedded controls pass the ratio probe and the containment check.
- No new import of `features/` from `gui_do/`.

## Risks

| Risk | Mitigation |
| --- | --- |
| A chrome control constructs its own host services and silently no-ops in a window | assert observable behaviour (a toolbar click fires its action), not just that it drew |
| MenuStrip pulls in scene/window menus and re-enters the runtime | build it last in this stage; keep `scenes_shown`/`windows_shown` explicitly configured |

## Stage log (closed)

### Dispositions (evidence from the app at zoom 0.3587 unless noted)

| Control | Disposition | Evidence |
| --- | --- | --- |
| Toolbar | **embedded** | painted 5625 px at z=0.5; item click at the painted rect → `Chrome status: toolbar New` (app: same) |
| StatusBar | **embedded**, informational | painted 4500 px; `set_slot_text` from the page tick advances the clock slot |
| NotificationPanel | **embedded** | painted 20625 px; click handled; built on a bare `NotificationCenter(max_records=8)` with two records |
| PropertyInspectorPanel | **embedded, degraded** | painted 28125 px; click handled; handed a *stand-in* model (the demo has no registry-registered target), so rows come from the page, not `PropertyInspectorModel` |
| MenuStrip | **embedded, degraded** | painted 5250 px; click handled; built with both dynamic menus off (no `app`/scene access), so Scene/Window menus are absent |
| TaskPanel | **embedded** | painted 11250 px; keeps its child label inside its rect |

### Fixes this stage forced

- **Menu flyout was design-anchored and design-sized** (`BC-23`): `_open_flyout` placed a
  scene-level overlay at the menu-entry rect *in control space* and measured it with design
  constants, so inside a zoomed window it opened far below the bar and came out too large.
  It now anchors at the entry's *display* rect, measures with `scale`, builds the
  `_FlyoutPanel` with scaled row/padding/min-width metrics and hands the overlay the
  window's scaled theme. App measurement: bar `(725, 246, 269, 10)` → flyout
  `(725, 256, 61, 20)`, gap 0, scaled theme present.
- `_FlyoutPanel.measure` gained a `scale` argument (default 1.0, so scene-level menus are
  unchanged) and `_FlyoutPanel.__init__` a `scale` keyword.

### Gate output

```
python -m unittest tests.test_control_scaling_chrome          Ran 8 tests ... OK
python -m unittest tests.test_scene_menu_strip_control        (suite) ... OK
python -m unittest discover -s tests                          Ran 4968 tests ... OK   (stage 4: 4960)
python docs/intent/audit.py                                   ALL CHECKS PASSED
ruff: new modules clean; menu_bar_control 15->15 (pre-existing)
```

Real application, Chrome tab at zoom 0.3587: 6 controls hosted; toolbar click → status;
menu click opens a flyout flush under the painted bar at the window's ratio.

### Follow-ups recorded

- The inspector's real model needs a registry-registered target; the stand-in is demo-only.
- Scene/Window menu entries stay out until the strip is given an `app` (scene-level test
  already covers them via `test_scene_menu_strip_control`).

## Post-close fixes (reported from the running demo)

- **Notification-panel scrollbar worked full size only.** `captured_pointer_pos` clamped the
  pointer in *screen* space and returned it, while every caller compares it against its own
  control-space rects — so a drag only behaved at zoom 1.0. It now converts once and returns
  control space (`BC-24`), which fixes the notification panel and the five other consumers of
  the shared helper. Its press additionally hit-tests the *painted* thumb (`BC-26`), because
  the panel's bar geometry is built from design constants.
- **Inspector font sizes inconsistent between full size and scaled.** Its text cache was keyed
  on `(role, text, colour)` — no size — so the first design-size surface was reused at every
  zoom; and its rows/scrollbar were drawn with design metrics inside a canvas rect. The cache
  key now includes the rendered size, rows/paddings/scrollbar resolve per draw, and the scroll
  model is derived back to design pixels so the bar shows/hides consistently (`BC-25`).

Measured at zoom 1.0 / 0.5 / 0.35: inspector text 16 / 8 / 6 px, handle 8×38 / 4×19 / 3×13;
both scrollbars latch and drag at every ratio (offset moves 0 → 30–34 on a 25 px motion).

### Alt-tab crash (reported from the running demo)

Alt-tabbing out of the application raised
`ValueError: unknown font role: 'menu_bar.entry'` out of `run_entrypoint`.

Route: the OS focus change delivers a **key** event → `keyboard_manager.route_key_event` →
`active_window.handle_event(event, app)` **with no theme** → `UiNode.handle_routed_event`
fabricated a bare `ColorTheme()` (which carries no font roles) → the Chrome tab's
`MenuStripControl` resolved `menu_bar.entry` in `_entry_rects` → `FontManager._resolve_role`
raised, because not even `default` existed in that bare manager.

Fixes (`BC-27`): routed dispatch prefers `app.theme` when a caller passes none, and a missing
font role now falls back through `default` / `body` / `title` (then any registered role) rather
than raising — a missing role is a presentation gap, not an event failure.

Verified by replaying the alt-tab surface (`WINDOWFOCUSLOST`, `WINDOWFOCUSGAINED`,
`ACTIVEEVENT`, `TAB` down/up) against the running app with the Chrome tab active: all five
events consumed, no exception, tab still active. Pinned by
`TestThemeFallbackOnRoutedEvents` (routed key event without a theme; unregistered role
resolves to a registered one).

### Notification panel: text size and thumb travel (reported from the running demo)

Its fonts already scaled (16 / 8 / 6 px at zoom 1.0 / 0.5 / 0.35) — what did not was the
panel's **geometry**: `_ROW_H = 60`, `_HEADER_H = 32`, `_PAD = 8`, `_SCROLLBAR_W = 10` were
used against the canvas rect, so a scaled panel showed tiny text in 60-px rows, and the
thumb's travel (`lr.height - handle_h` with a `max(16, …)` floor) ended above the bar the
user could see.

`_metrics(theme)` now resolves all four for the draw ratio and the geometry helpers take an
optional theme (design when absent, which is the event space). The drag maths stays in design
units and the press still hits the painted thumb, so interaction is unchanged.

Measured (`handle_bottom - list_bottom` at maximum scroll): **0** at zoom 1.0, 0.5 and 0.35;
row height 60 / 30 / 21, scrollbar width 10 / 5 / 4. Pinned by
`TestChromeScrollbarsAtZoom::test_notification_panel_geometry_scales_with_the_window` and
`…test_notification_panel_thumb_reaches_the_end_of_the_bar`.
