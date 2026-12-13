# 13 — Lower-widget retirement

## Why

Windows are tiled without overlap, so z-order is not visible: nothing can be "behind" anything. The
titlebar lower control therefore no longer performs its original action; it reorders the packing and
moves the window to the front of the grid (first row / first workspace), which contradicts its label.

## Done

- `include_window_lower_button` now defaults to **False** (window chrome spec defaults and
  `feature_lifecycle._normalize_titlebar_controls`). The control is **opt-in only**.
- `tests/test_scene_chrome_contracts.py::test_lower_control_is_opt_in` pins the new default and the
  opt-in path.
- The lower-control behaviour tests build their windows with an explicit
  `titlebar_controls={"include_window_lower_button": True}`, so the widget's code path stays covered
  until it is deleted.
- Suite 4815 OK, ruff clean on the touched files.

## Follow-up (mechanical deletion)

169 references across 19 files. Order matters:

1. `window_control.py`: `_lower_control_button`, `_include_window_lower_button`, `lower_control_rect`,
   `_queue_lower_control_click`, `consume_lower_control_click_request`, `is_lower_control_pressed`
   (keep the hide half), `clear_lower_control_hover`, `_sync_lower_control_button_rect`,
   `_ensure_lower_control_button_visuals`; split `handle_lower_control_event` down to hide-only.
2. `graphics/built_in_factory.py`: drop `build_window_lower_control_visuals` and the `lower_control`
   chrome field.
3. Callers: `app/scene.py`, `controls/composite/panel_control.py`, `controls/chrome/menu_bar_control.py`,
   `overlays/command_palette_manager.py`, `features/feature_lifecycle.py`,
   `features/runtime_registration_helpers.py`, `features/data_driven_runtime.py`.
4. Actions: `GuiApplication.lower_window`, `WindowLayoutHandler.move_window_to_back`.
5. Tests: delete `tests/test_image_button_and_window_lower_control.py`; trim the lower cases in
   `test_scene_chrome_contracts.py`, `test_gui_application_wheel_pointer_sync.py`,
   `test_feature_lifecycle_classes.py`, `test_window_visibility_transition_and_window_list_routing.py`,
   `test_window_layout_nudge_and_lower.py`.

Keep `hide` — it still has a use-case. If "move to next workspace" is ever wanted, it should be a new
control with honest semantics.

## Completion (final)

- Widget: removed from `WindowControl` (instance, spec key, rect, click plumbing, hover/pressed hooks, draw branch).
- Factory: `WindowChromeVisuals.lower_control`, `draw_window_lower_control_bitmap` and
  `build_window_lower_control_visuals` deleted; `build_window_hide_control_visuals` and
  `draw_window_hide_control_bitmap` retained.
- Spec layer: `include_window_lower_button` removed from the chrome normalisers, the runtime
  registration helpers and `WindowTitlebarControlsSpec`.
- Actions: `GuiApplication.lower_window` and `WindowLayoutHandler.move_window_to_back` deleted;
  callers in `panel_control`, `menu_bar_control`, `command_palette_manager` and `feature_lifecycle`
  cleaned (hide keeps `lower_window_in_parent` for z-demotion).
- `panel_control` dispatcher renamed to `_dispatch_titlebar_control_event`; the dead lower fallback
  removed; the app's z-order helper no longer looks for a parent `_lower_window` hook.
- Seven obsolete tests deleted; three previously failing hide tests fixed (the `top_window` dispatch
  bug) and un-skipped.

Gates: suite 4796 OK, contract 23 OK, demo verified (zoom 0.639, hide present, no lower control).
