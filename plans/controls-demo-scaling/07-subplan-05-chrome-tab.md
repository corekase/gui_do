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

## Stage log

_(filled when the stage closes)_
