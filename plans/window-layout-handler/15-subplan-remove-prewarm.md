# Subplan 15: remove graphics prewarm and eager cache construction

## Why (agreed)

Prewarm exists to pay one-time rasterisation before the first frame so the first paint does not
stall. That premise no longer holds once windows are scaled: the layout picks a fit factor, and any
visual built at the natural size is thrown away and rebuilt at the fitted size. Concretely:

- `GuiApplication.prewarm_hidden_windows` renders every window once at its natural size; after a
  zoomed solve those pixels are never used.
- Painters/caches that are populated in `__init__` (`titlebar` bitmaps, slider styles, button
  visuals, frame visuals) are keyed on the size at construction time, which is the design size, not
  the size the window will actually be drawn at.
- `BuiltInGraphicsFactory(scale=…)` now makes scale explicit, so a bitmap is only valid for the
  `(size, scale)` pair it was built for.

The live caches are still worth keeping — rebuilding chrome on every frame would be far worse — but
they must be keyed on `(size, scale)` and built lazily at first draw, not eagerly at creation and not
ahead of time in a prewarm pass.

## Tasks

1. **Drop graphics prewarming.**
   - Remove `GuiApplication.prewarm_hidden_windows` and its call from `prewarm_scene`.
   - Remove the synthetic "draw one scene frame" step (`prewarm_scene` rendering a frame to a scratch
     surface purely to warm lazy widgets).
   - Delete `tests/test_gui_application_prewarm_scene.py` (24 tests) and the prewarm hooks in
     `features/*`/`runtime_config_builders.py` that only build bitmaps.
   - Keep feature prewarm hooks that do non-graphic work only if profiling shows they matter; otherwise
     delete them with the rest.

2. **Drop eager cache construction in controls.**
   - `WindowControl.__init__`: no titlebar/frame/hide-button bitmaps at construction.
   - `ImageButtonControl`, `SliderControl`, `CanvasControl`, `CheckBoxControl`: build visuals on first
     `draw` for the current `(size, scale)`, cached by that key.
   - `BuiltInGraphicsFactory`: a single `visuals_for(size, scale)` entry point so callers cannot
     accidentally mix scales.

3. **Cache keys.** Every visual cache becomes `dict[(w, h, scale)] -> surface` with a small cap
   (e.g. 8 entries per control, LRU) so a window that is repeatedly re-fitted at two or three scales
   does not thrash, and a long session cannot grow unbounded.

4. **First-frame cost.** Measure `visual.window_chrome` and `first_frame_profiler` totals before and
   after; accept a one-frame hitch on first paint if total startup time drops. If the hitch is visible,
   prewarm *only* the fitted scale after layout instead of at natural size — not a general prewarm.

## Checklist of current call sites (measured)

| area | sites |
| --- | --- |
| `app/gui_application.py` | 112 prewarm references (incl. `prewarm_scene`, `prewarm_hidden_windows`, feature hooks) |
| `features/feature_lifecycle.py` | 15 |
| `features/data_driven_runtime.py` | 11 |
| `features/runtime_config_builders.py` | 9 |
| `features/runtime_helpers.py` | 7 |
| `gui_do/__init__.py` | 4 |
| tests | `test_gui_application_prewarm_scene.py` (24), `test_demo_feature_abstractions.py` (9), `test_demo_runtime_scene_specs.py` (7), `test_new_factory_utilities.py` (11), `test_data_driven_runtime_specs.py` (3), `test_error_handling_data_driven.py` (2) |

## Order

1. Visuals lazily-on-draw with `(size, scale)` keys (no behaviour change, removes stale caches).
2. Delete prewarm entry points and their tests.
3. Re-measure startup and first-frame cost; record both in this file.

## Progress

- Hidden-window graphics prewarm removed (`_prewarm_hidden_windows` + call); 2 assertions updated,
  1 obsolete deferred-prewarm test deleted.
- Visual caches keyed on the factory scale: chrome, frame visuals and hide-control visuals.
- Chrome cache was **never hitting**: `_chrome_size` was assigned a different tuple than the one the
  guard compared, and the key included `titlebar_height`, which the build itself re-fits — so every
  frame rebuilt the chrome. The key is now stable inputs only
  `(width, title, title_font_role, font_revision, scale)` and the guard stores that same tuple.
  Verified: second consecutive draw hits the cache; a scale change still rebuilds (scale is in the key).
