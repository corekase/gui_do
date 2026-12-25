# Resolution Independence — Plan & Status Tracker

**Temporary tracking file.** Status is updated incrementally as items complete.
**STATUS: COMPLETE (Stages 0–8 done, 2026-12-24).** Final: 5101 tests OK, ruff clean,
typecheck gate at baseline (448), contract subset + docs validators green.
Baseline at plan time: **5016 tests OK** (`python -m unittest discover -s tests`, dummy drivers), ruff clean, tree clean at `73b69b37`.

## Goal

Give gui_do resolution independence: features are authored against a **reference virtual resolution**
(e.g. 1920×1080); at runtime the actual display resolution (1080p, 4K, …) produces the **same spatial
layout** with finer or coarser detail. The demo must look identical on a 1080p and a 4K display —
the 4K display simply shows twice the real detail (crisp 2× fonts/chrome, not an upscaled bitmap).

Plus: every pygame-ce primitive drawing command gets a gui_do equivalent that takes **virtual-resolution**
position/size arguments and produces scaled physical values — a common API all gui_do code uses,
with simple pygame-style names (`canvas.blit(...)`) so consumer code stays simple.

## Design (decisions logged)

**Model: virtual authoring space + one resolution authority + existing scale channel for detail.**

1. **`VirtualResolution`** (new, `gui_do/app/virtual_resolution.py`, app tier next to `view_transform.py`)
   - Holds `reference_size` (virtual), `display_size` (physical surface), computed `scale_factor`,
     `aspect_policy`, anchor offset for letterboxing.
   - `aspect_policy`: `FIT` (default — uniform scale `min(w_ratio, h_ratio)`, anchor/letterbox the
     remainder; preserves proportions) and `STRETCH` (per-axis; fills display, distorts aspect).
     Decision: FIT default — established GUI pattern (Unity Canvas Scaler "match", Flutter DPR);
     STRETCH available for fills. Uniform scale avoids distorted circles/icons.
   - Conversion API (the common transformations): `resolve(px)`,
     `virtual_to_physical_point/rect/size/delta`, `physical_to_virtual_point/rect/size/delta`.
   - **Identity when display == reference** (scale 1.0): all existing behavior bit-identical.
   - Exported from `gui_do` root (Tier 8+); `docs/public_api_spec.md` updated in the same change.

2. **`VirtualCanvas`** (new, `gui_do/graphics/virtual_canvas.py`, graphics tier)
   - Wraps `(pygame.Surface, VirtualResolution)`. pygame-mirror method names, virtual coordinates:
     `blit, fill, rect, rectf, line, lines, circle, circlef, ellipse, ellipsef, arc, polygon,
     polygonf, aaline, aalines, set_clip, get_clip, get_size, get_rect`.
   - Naming decision: class with pygame-style short method names (`canvas.blit(src, (x, y))`) rather
     than prefixed functions (`gui_do_blit`) — keeps user code simplest and familiar.
   - Identity fast path: scale 1.0 + zero offset delegates straight to the raw surface (zero overhead).
   - Contract: **destinations/geometry are virtual; source surfaces (fonts, factory bitmaps) are
     expected already physical** (factory/fonts render at display scale for crispness).
   - Exported from root (Tier 16 graphics).

3. **Scale composition in theme/factory** (extends existing channels, does not duplicate them)
   - `ColorTheme.display_scale` (default 1.0) = the VirtualResolution scale factor.
   - `FontManager.display_scale`: unresolved font sizes (`size=None`) resolve to
     `round(point_size × display_scale)`; caller-resolved sizes pass through unchanged.
   - `factory_for(ratio)` / `fonts_for(ratio)` / `scaled(ratio)` compose **display_scale × ratio**
     (window zoom rides on top of display scale). `factory_for(1.0)` still returns the app's
     assigned factory (now built at display scale).
   - `BuiltInGraphicsFactory` accepts the scale as today; builders keep resolving via `resolve_size`.
   - Invariant: **display_scale = 1.0 ⇒ every existing test/behavior unchanged.**

4. **Bootstrap wiring**
   - `HostApplicationBindingSpec.virtual_resolution: tuple[int, int] | None = None`
     (None ⇒ reference = `display_size` ⇒ identity scale ⇒ today's behavior).
   - `bootstrap()` computes `VirtualResolution` from the created display surface vs the reference,
     exposes `host.virtual_resolution`, sets theme/font/factory display scale per scene runtime.
   - `host.screen_rect` stays **physical** (scene/hit-test/event space is physical, as today);
     spec/authoring values are virtual and resolved through `VirtualResolution` at build time.
   - Window zoom machinery (`ViewTransform`, `display_rect`, tiler fit) unchanged — composes via
     the factory scale composition above.

5. **Feature conversion**
   - Feature specs stay authored in virtual pixels (demo already is: 1920×1080 canvas values like
     `_LIFE_CANVAS_SIZE = 600`, task panel `height=50`, menu bar `28`).
   - Scene builders (task panel, menu strip, anchored windows, auto-sized labels, opt-out test
     window) resolve spec values through the common API instead of assuming 1:1.
   - Direct-drawing features (moving-shapes backdrop, mandelbrot canvas, debug overlay) draw via
     `VirtualCanvas` in virtual coordinates.

6. **Acceptance** (the user's bar)
   - Headless parity probe: build the demo scene with display (1920, 1080) and (3840, 2160),
     reference (1920, 1080): virtual layout identical; physical rects exactly 2×; font point
     sizes 2×; chrome metrics 2×. Becomes a permanent test (`tests/test_resolution_independence.py`).

## Why not "scene lives in virtual space, paint scales everything"?

Considered and rejected (logged per spec-first-refactors): moving the whole scene graph to virtual
coordinates would require input mapping at every event seam, hit-test space changes, and migrating
~227 raw pygame draw/blit sites in controls — the exact coordinate-space-mixing bug class the repo's
skills warn about. This design keeps **one runtime space (physical)** and concentrates conversion at
two auditable boundaries: spec resolution at build time, and the draw facade for direct drawing.
The existing, tested scale channel (factory `resolve_size`, `_ScaledFonts`, `resolve_design_size`)
already carries "detail" (crisp 2× chrome/fonts at 4K); we extend it with a display-level base scale
instead of replacing it.

## Plan & status

### Stage 0 — Plan & baseline
- [x] Survey scaling infrastructure (ViewTransform, resolve_design_size, BuiltInGraphicsFactory,
      ColorTheme.scaled/factory_for/fonts_for, _ScaledFonts, WindowControl zoom, tiler fit).
- [x] Census: 151 `pygame.draw` sites, 76 `.blit(` sites, 13 `Surface(` sites in controls;
      27 files with direct pygame.draw usage.
- [x] Baseline suite green: 5016 tests OK.
- [x] This plan file written.

### Stage 1 — `VirtualResolution` core (app tier)
- [x] New `gui_do/app/virtual_resolution.py`: dataclass, `AspectPolicy` (FIT/STRETCH), conversions,
      `resolve`, letterbox offset, identity fast paths.
- [x] Unit tests `tests/test_virtual_resolution.py` (18 tests: identity, 2×, aspect mismatch
      FIT/STRETCH, delta/size rounding, frozen).
- [x] Root export (Tier 2 import + `__all__` A/V sections) + `docs/public_api_spec.md` Tier 2-7 entry.
- [x] Contract subset green; ruff clean.

### Stage 2 — `VirtualCanvas` facade (graphics tier)
- [x] New `gui_do/graphics/virtual_canvas.py` with full pygame.draw primitive coverage +
      Surface ops (blit/fill/set_clip), virtual coordinates, identity fast path.
      Filled variants (`rectf`/`circlef`/`ellipsef`/`polygonf`) emulate via `width=0` when the
      installed pygame build lacks native ones (this env: pygame 2.5.8).
- [x] Unit tests `tests/test_virtual_canvas.py` (16 tests: pixel-level at 2.0, identity
      passthrough pixel-equality vs raw pygame, clip projection, letterbox offset).
- [x] Root export (Tier 16) — Tier 8+ graphics prose already covers it.
- [x] Full suite green: 5050 tests (baseline 5016 + 34 new); ruff clean.

### Stage 3 — Theme/factory/font display-scale composition
- [x] `FontManager.display_scale` (default 1.0): unresolved sizes (`size=None`) resolve to
      `round(design × display_scale)`; caller-resolved sizes pass through unchanged.
- [x] `ColorTheme.display_scale` property delegating to the font manager (single storage, clamped
      ≥ 0.05).
- [x] `factory_for(ratio)` composes effective = `display_scale × ratio`; ratio 1.0 returns the
      app's assigned factory. **Bug found & fixed during testing**: the identity branch must not
      write the assigned factory into the effective-scale cache (zoom 0.5 × display 2.0 resolves
      to effective key 1.0 and would collide).
- [x] `_ScaledFonts.scaled_size` applies `design × zoom × display_scale` exactly once; factory
      asks `fonts_for(effective / display_scale)` so the manager applies D once and the facade
      applies the view ratio once (no double-scaling — the class of bug documented at
      color_theme.py lines 24-33).
- [x] Tests `tests/test_resolution_scale_composition.py` (16 tests: manager/facade/view/factory
      composition, floor ordering, pass-through, identity unchanged).
- [x] Full suite green: 5066 tests; ruff clean.

### Stage 4 — Bootstrap/config wiring
- [x] `HostApplicationBindingSpec.virtual_resolution: tuple[int, int] | None = None` (added last —
      no positional-argument shift) + `HostApplicationConfig.virtual_resolution` + pass-through in
      `build_host_application_config`.
- [x] `bootstrap()` computes `host.virtual_resolution = VirtualResolution.for_display(screen size,
      config.virtual_resolution)` right after display creation; passes it to `GuiApplication`.
- [x] `GuiApplication.__init__(..., virtual_resolution=None)` stores the profile (defaults to
      identity for the surface); `_create_scene_runtime` sets `theme.display_scale` and builds the
      assigned factory at the display scale for every scene.
- [x] Tests `tests/test_bootstrap_virtual_resolution.py` (8 tests: pass-through, identity default,
      display scale reaching theme/factory/fonts, aspect policy, full demo bootstrap at 3840×2160
      with reference 1920×1080 → scale 2.0 everywhere).
- [x] Full suite green: 5074 tests; ruff clean.

### Stage 5 — Scene builder spec resolution
- [x] gui_do builder choke points resolve spec values through the common API: anchored windows
      (`create_anchored_feature_window`), task panel (`ensure_scene_task_panel`, slot layout,
      right-anchored button), auto-sized labels, shortcut overlay, window-toggle panel rects,
      menu strip height (`MenuStripControl.preferred_height(scale)`).
- [x] Demo features converted: main (opt-out padding/font, help button passes design values),
      life presenter, showcase (feature constants + advanced/data/extended/basics helpers via
      `resolve_metric`/`resolve_offset`), controls_demo (layout function, page base, all five
      pages resolve slot metrics; source bitmaps/atlas built physical-sized).
- [x] Tests at scale 1.0 (unchanged geometry) and 2.0 (2× physical rects):
      `tests/test_spec_geometry_resolution.py` (13 tests).
- [x] Full suite green: 5087 tests; ruff clean.

### Stage 6 — Direct-drawing features via VirtualCanvas
- [x] Moving-shapes backdrop: motion integrates in virtual pixels against virtual screen
      bounds; cached sprites rebuild physical-sized at bind time (geometry/colors/start angle
      stored on `ShapeSpriteState` for deterministic rebuild); `draw_direct` blits through
      `VirtualCanvas` at virtual coordinates.
- [x] Mandelbrot presenter: canvas/button/status design-px constants resolve through the host;
      fractal pixel drawing is inherently resolution-independent (canvas follows the physical
      rect, viewport maps to canvas size → 2× detail at 4K).
- [x] DebugOverlay: design-px font size resolves via a new `font_size`/`display_scale` hook
      (node rects stay physical — they are the visualization target, not authored geometry).
- [x] Tests `tests/test_direct_draw_virtual_resolution.py` (8 tests: sprite rebuild at 2×,
      identity passthrough, scaled/identity blit pixel probes, virtual bounce bounds, virtual
      motion integration, overlay font scaling).
- [x] Full suite green: 5095 tests; ruff clean.

### Stage 7 — Acceptance probe (1080p vs 4K parity)
- [x] `tests/test_resolution_independence.py` (6 tests): demo scene built at both display sizes
      with reference (1920, 1080) → identical virtual layout (menu strip, title position, window
      content sizes all exactly 2x), 2x font point sizes (default + title roles), 2x chrome
      display scale / factory scale.
- [x] Demo config: `virtual_resolution=(1920, 1080)` documented in `features/config.py`
      (identity when the display equals the reference; all existing BOOTSTRAP consumers unaffected).

### Stage 8 — Closeout
- [x] Full suite green: **5101 tests OK**; `ruff check .` clean.
- [x] `python tools/typecheck_gate.py`: **448 errors, baseline lowered 450 → 448** (Stage 3
      resolved two legacy `ColorTheme.graphics_factory` attr-defined errors; the four new
      `virtual_resolution.py` arg-type errors were fixed via explicit tuple unpacking).
      Verified in the pinned env (mypy==2.5.0, pygame-ce==2.5.8, numpy==2.5.5, disposable venv).
- [x] Contract subset green (23 tests); `scripts/verify_docs_examples.py`: all examples resolve.
- [x] `docs/intent/audit.py`: ALL CHECKS PASSED (intent docs untouched, verified anyway).
- [ ] README/TUTORIAL/MANUAL regeneration: **pending maintainer decision** — new root exports
      (`AspectPolicy`, `VirtualResolution`, `VirtualCanvas`) may belong in the generated guides;
      the guide/manual skills are explicit-invocation only.
- [x] Plan complete.

## Needed info (kept here)

- Test command: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 /usr/bin/python3 -m unittest discover -s tests`
- Contract subset: see AGENTS.md "Fast contract subset".
- Key files: `gui_do/app/view_transform.py`, `gui_do/theme/design_metrics.py`,
  `gui_do/theme/color_theme.py`, `gui_do/theme/font_manager.py`, `gui_do/graphics/built_in_factory.py`,
  `gui_do/app/gui_application.py` (`_create_scene_runtime` ~line 455), `gui_do/features/data_driven_runtime.py`
  (`bootstrap` ~line 935, `HostApplicationBindingSpec` line 851), `gui_do/features/runtime_models.py`
  (`HostApplicationConfig.display_size` line 84), `features/config.py`, `features/main/main_specs.py`,
  `features/life/life_specs.py`.
- `factory_for(1.0)` returns the app's assigned factory (identity) — color_theme.py line 153.
- `_ScaledFonts` double-scaling history — color_theme.py lines 24-33.
- Demo authoring constants: menu bar 28, title left=24/top=36/style_size=64, task panel h=50,
  shortcut overlay 760×340, life window (620, 656) anchor top_right margin (28, 92).