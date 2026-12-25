# Screen Setup & Display-Mode Resolution — Plan & Status Tracker

**Temporary tracking file.** Status updated incrementally as items complete.
**STATUS: COMPLETE (Stages 1–6 done, 2026-12-24).** Final: 5124 tests OK, ruff clean,
typecheck gate at baseline (448), contract subset + docs validators green.

## Goal

1. **Session-max resolution**: at startup the app queries the maximum display
   resolution and opens at it. A 1080p display and a 4K display both open at
   their maximum; virtual-resolution scaling keeps authored geometry identical,
   while the 4K display renders at twice the fidelity.
2. **Fullscreen/windowed screen setup**: a `screen_mode` property on the feature
   (host) configuration, default **fullscreen**. When **windowed**, a
   `windowed_size` property gives the physical window size; that physical
   geometry is what the virtual resolution is computed against.
3. **Aspect reconciliation by extension**: when the physical geometry's aspect
   differs from the virtual reference on either axis (windowed modes, 16:10,
   21:9, ...), **extend the virtual coordinates as needed to fill the physical
   geometry** — uniform scale, no letterbox bars, no distortion.

## Design decisions

- **`AspectPolicy.EXPAND`** (new): uniform scale = `min(ratio_x, ratio_y)`
  (guarantees the reference fits entirely); offset `(0, 0)`; the virtual canvas
  extent becomes `physical / scale` — the axis with surplus aspect is extended
  so the virtual canvas fills the display exactly. The reference is the
  *minimum guaranteed authoring region* anchored at the canvas origin.
  - 21:9 display (3440x1440) vs 1920x1080 reference: scale 1.333, virtual
    canvas 2580x1080 (width extended), fills the display.
  - 16:10 window (1280x800) vs 1920x1080 reference: scale 0.667, virtual
    canvas 1920x1200 (height extended).
- **EXPAND becomes the default policy** (FIT/STRETCH remain available for
  letterbox/distortion cases). Existing FIT letterbox tests pass an explicit
  `AspectPolicy.FIT`.
- **`virtual_size` property** on `VirtualResolution`: FIT/STRETCH -> reference;
  EXPAND -> extended canvas extent (>= reference on both axes).
- **Discovery** (`gui_do/app/display.py`): `discover_max_display_size()` uses
  `pygame.display.list_modes()` (max by area), falling back to
  `get_desktop_sizes()`; returns None when unavailable (headless drivers with
  no meaningful modes). Verified facts on this host: pygame 2.5.8, dummy driver
  reports `[(1024, 768)]` for both APIs; no `get_display_mode` in vanilla
  pygame.
- **Session-size rule** (`resolve_session_display_size`):
  - windowed -> `windowed_size` (fallback `display_size`);
  - fullscreen -> discovered max when it is >= `display_size` on both axes,
    else `display_size` (the declared size is the floor; headless/CI keeps
    today's geometry, real displays open at their maximum).
- **Config surface**: `ScreenMode(str, Enum)` (FULLSCREEN default / WINDOWED)
  owned by `gui_do/app/display.py` next to display creation; `screen_mode` and
  `windowed_size` fields added **last** on `HostApplicationBindingSpec` and
  `HostApplicationConfig` (no positional-argument shift), passed through
  `build_host_application_config()`.
- **Bootstrap wiring**: `bootstrap()` resolves the session physical size, calls
  `create_display(size, fullscreen=...)`, and computes
  `VirtualResolution.for_display(host.screen.get_size(), config.virtual_resolution)`
  against the *actual* physical geometry (windowed size when windowed) — the
  existing line already keys off `host.screen.get_size()`, so windowed geometry
  flows through automatically.
- **Exports**: `ScreenMode` joins `AspectPolicy`/`VirtualResolution` at Tier 2
  (core application); `docs/public_api_spec.md` updated in the same change.
- Demo `BOOTSTRAP` stays fullscreen (the default) with reference
  `(1920, 1080)`; a comment documents the windowed option.

## Plan & status

### Stage 1 — Discovery
- [x] pygame mode APIs probed on this host (list_modes / get_desktop_sizes /
      dummy-driver behavior; no get_display_mode in pygame 2.5.8).
- [x] Bootstrap display creation located (`data_driven_runtime.py:965`);
      `HostApplicationBindingSpec` field order confirmed (fields appended last).
- [x] `content_rect`/`AspectPolicy` consumers checked: internal to
      `virtual_resolution.py` + root export only; VirtualCanvas is policy-agnostic.

### Stage 2 — AspectPolicy.EXPAND + virtual canvas extent
- [x] `EXPAND = "expand"` added to `AspectPolicy`.
- [x] `__post_init__`: EXPAND -> uniform min-ratio scale, zero offset.
- [x] `virtual_size` property (extended extent under EXPAND, >= reference).
- [x] `content_rect`: full display under EXPAND.
- [x] Default policy switched FIT -> EXPAND (dataclass + `for_display`).
- [x] `tests/test_virtual_resolution.py`: explicit FIT on letterbox tests;
      new `TestExpand` (21:9 width extension, 16:10 height extension, identity
      aspect, fills display, extent >= reference). `tests/test_virtual_canvas.py`
      letterbox tests pinned to explicit FIT + new EXPAND canvas test.

### Stage 3 — Display-mode discovery (gui_do/app/display.py)
- [x] `discover_max_display_size() -> tuple[int, int] | None`.
- [x] `resolve_session_display_size(display_size, screen_mode, windowed_size)`.

### Stage 4 — Config surface + bootstrap wiring
- [x] `ScreenMode(str, Enum)` in `gui_do/app/display.py`.
- [x] `screen_mode` / `windowed_size` fields appended to
      `HostApplicationBindingSpec`, `HostApplicationConfig`, and
      `build_host_application_config()` pass-through.
- [x] `bootstrap()` uses session size + fullscreen flag; virtual resolution
      computed against the actual physical geometry.

### Stage 5 — Export + contract docs
- [x] `ScreenMode` root export (Tier 2 import, `__all__` sorted) +
      `docs/public_api_spec.md` entry.
- [x] Contract subset green.

### Stage 6 — Demo config + tests + verification
- [x] `features/config.py`: windowed-mode comment on BOOTSTRAP.
- [x] `tests/test_screen_setup.py` (15 tests): discovery selection
      (monkeypatched modes), floor fallback, windowed wiring (screen size +
      virtual extent 1920x1200 at 1280x800), session-max wiring, authored-layout
      parity windowed vs fullscreen.
- [x] Full suite **5124 tests OK**; `ruff check .` clean; typecheck gate
      **448 = baseline** (pinned venv); contract subset 23 OK;
      `scripts/verify_docs_examples.py`: all examples resolve.