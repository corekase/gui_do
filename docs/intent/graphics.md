# Graphics — System Intent

| | |
| --- | --- |
| Package | `gui_do/graphics/` |
| Tier | 2 (graphics) |
| Claim prefix | `GFX` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §4 (budgets) |

## 1. Purpose

The graphics system owns **rendering support**: the draw pipeline context, render
targets, asset caching, dirty-region tracking, and the reusable drawing toolkit that
controls and scenes build on. It does not own *what* a control looks like (that is
`controls/` and `theme/`); it owns *how* pixels get produced, cached, clipped, and
composited.

Its intent is to give every `UiNode.draw` a single, clip-aware, phase-aware rendering
contract (`DrawContext`) and to keep expensive resources (surfaces, fonts, scratch
buffers) shared and reference-counted rather than recreated per frame.

## 2. Scope & Boundaries

**In scope:**

- Draw pipeline: `DrawPhase`, `DrawContext`.
- Render destinations: `RenderTarget` protocol, `LiveRenderTarget`,
  `OffscreenRenderTarget`.
- Asset management: `AssetRegistry` (surface/font cache, ref-counting, hot reload).
- Dirty tracking: `DirtyRegionTracker`.
- Debug: `DebugOverlay`.
- Built-in bitmaps: `BuiltInGraphicsFactory`, `InteractiveVisuals`,
  `WindowChromeVisuals`.
- Effects and compositing: `SurfaceEffects`, `SurfaceCompositor`/`Layer`.
- 2D scene graph: `Camera2D`, `Node2D`, `SceneGraph2D`.
- Tiling and sprites: `TileSet`, `TileMap`, `SpriteSheet`, `FrameAnimation`.
- Vector drawing: `VectorPath`; static shapes: `ShapeRenderer`.
- Particles: `ParticleSystem`, `Emitter`, `ParticleLayer`, `AnimatedShapeField`.
- Window visual effects: `ShearWindowController`,
  `WindowVisibilityTransitionController`, `WindowEffectScratchPad`.
- Animation quality policy: `AnimationQualitySpec`, `QUALITY_SPECS`/`QUALITY_LEVELS`,
  `current_animation_quality`/`set_animation_quality`, and the animation frame serial.

**Out of scope (owned elsewhere):**

- Control appearance policy and visual state → `controls/` + `theme/`.
- The frame loop and scene draw orchestration → `app/` (`APP`).
- Overlay stacking decisions → `overlays/` (`OVL`).

## 3. Core Abstractions

- **GFX-001**: `DrawContext` SHALL be the render context passed to `UiNode.draw` each
  frame, carrying phase, clip rect, local offset, and opacity.
- **GFX-002**: `DrawPhase` SHALL define the ordered rendering phases `BACKGROUND`,
  `FOREGROUND`, `OVERLAY`, and `DEBUG`; the draw pipeline SHALL render phases in
  `DrawPhase` order. Only phases that produce visible pixels count toward visible output.
- **GFX-003**: `RenderTarget` SHALL be the protocol for render destinations
  (`surface`, `size`, `fill`, `blit`, `flip`); `LiveRenderTarget` (the live display) and
  `OffscreenRenderTarget` (headless) SHALL implement it.
- **GFX-004**: `AssetRegistry` SHALL be a shared surface and font cache with reference
  counting and optional hot-reload.
- **GFX-005**: `DirtyRegionTracker` SHALL accumulate per-frame dirty rects and supply a
  consumable dirty list.
- **GFX-006**: `ParticleSystem` SHALL manage multiple `Emitter` instances and their live
  particles, advanced by `update(dt)`.
- **GFX-007**: `Camera2D`, `Node2D`, and `SceneGraph2D` SHALL form a 2D scene graph with
  world↔screen transforms and hierarchical draw.
- **GFX-008**: `ShapeRenderer` SHALL provide static shape-drawing helpers (rounded rect,
  pill, gradient, shadow, badge, arc, border, marks, chevron, separator).
- **GFX-009**: `SurfaceCompositor` SHALL be an ordered stack of named `Layer` objects
  composited per frame in z-order.
- **GFX-010**: `TileSet`/`TileMap` SHALL provide atlas slicing and a 2-D tile grid with
  camera-based culling.
- **GFX-011**: `VectorPath` SHALL be an immutable-by-convention 2-D vector path builder.
- **GFX-012**: `BuiltInGraphicsFactory` SHALL be the built-in bitmap factory for the
  control API, producing `InteractiveVisuals` and `WindowChromeVisuals`.
- **GFX-013**: The window-effect controllers (`ShearWindowController`,
  `WindowVisibilityTransitionController`) SHALL animate window titlebar shear and window
  hide/show or grow/shrink transitions using a shared promoted surface pool; the
  visibility controller SHALL track live window-tiling targets while a transition runs.
- **GFX-014**: `AnimationQualitySpec` SHALL define the animation-only quality policy
  (`full`, `balanced`, `low`) with smooth-scale choice, buffer-redraw divisor,
  buffer scale, and target-phase freeze; the module SHALL expose selection, reset,
  frame-serial advance, and query functions for that policy.

## 4. Operations

### Draw context

- **GFX-020**: `DrawContext` derivation SHALL be non-mutating: `clip_to`,
  `with_offset`, `with_phase`, and `with_opacity` SHALL each return a child/derived
  context and SHALL NOT mutate the parent.
- **GFX-021**: `apply_clip()` SHALL set the pygame surface clip rect to `clip_rect`;
  `clear_clip()` SHALL remove it; `local_rect()` SHALL return `clip_rect` translated into
  node-local coordinates.
- **GFX-022**: `with_opacity(...)` SHALL clamp opacity to the 0–1 range.

### Assets

- **GFX-023**: `AssetRegistry.get_surface(...)` SHALL return a cached or freshly loaded
  `pygame.Surface` (optionally resized, alpha-converted); `release_surface(...)` SHALL
  decrement the reference count and evict the entry when it reaches 0.
- **GFX-024**: `AssetRegistry.get_font(...)`/`release_font(...)` SHALL behave like the
  surface pair for fonts; `check_hot_reload()` SHALL detect file mtime changes for cached
  assets; `clear()` SHALL evict all entries regardless of reference counts.

### Dirty regions

- **GFX-025**: `DirtyRegionTracker.mark_dirty(...)` SHALL accumulate a rect for redraw;
  `consume_dirty_regions()` SHALL return the accumulated rects and reset for the next
  frame; `mark_all_dirty(...)` SHALL mark the whole screen; `dirty_union()` SHALL return
  the union without consuming.

### Effects, compositing, particles

- **GFX-026**: `SurfaceEffects` methods SHALL be static and SHALL return **copies** —
  they SHALL NOT mutate the input surface (`blur`, `greyscale`, `tint`, `brightness`,
  `vignette`, `pixelate`).
- **GFX-027**: `SurfaceCompositor.compose(...)` SHALL blit all visible layers onto the
  target in z-order; layer visibility, opacity, and z-index SHALL be settable per layer;
  `resize(...)` SHALL resize all layers (existing content is lost).
- **GFX-028**: `ParticleSystem.update(dt)` SHALL advance the simulation; `burst(...)`
  SHALL trigger an immediate emission; `remove_emitter(...)` SHALL let live particles from
  that emitter continue to completion.

### Scene graph, tiles, sprites, vector

- **GFX-029**: `Camera2D` SHALL convert world↔screen coordinates; `set_zoom(...)` SHALL
  support anchoring to a screen-space point; `pan_screen(...)` SHALL account for zoom.
- **GFX-030**: `SceneGraph2D.draw(...)` SHALL draw all root nodes and their subtrees via
  the camera; `find(name)` SHALL perform a depth-first search by name.
- **GFX-031**: `TileMap.draw(...)` SHALL render only the tiles visible within the given
  camera rect (culling); `world_to_tile`/`tile_to_world` SHALL convert coordinates.
- **GFX-032**: `SpriteSheet` SHALL slice a surface atlas into indexed sub-surfaces;
  `FrameAnimation` SHALL be a time-driven frame animation supporting play/pause/reset/
  seek/loop via `update(dt)`.
- **GFX-033**: `VectorPath.transform(...)` SHALL return a **new** path (immutability);
  `contains_point(...)` SHALL use the even-odd rule.
- **GFX-034**: `WindowVisibilityTransitionController` SHALL support `hide_show` and
  `grow_shrink` modes, SHALL advance with smoothstep progress, and SHALL use the shared
  `WindowEffectScratchPad` slots rather than allocating per-frame surfaces.
- **GFX-035**: `set_animation_quality(...)` SHALL accept only `full`, `balanced`, or
  `low`; `current_animation_quality()` SHALL return the active policy;
  `begin_animation_frame()`/`animation_frame_serial()` SHALL advance and query the
  animation frame serial.
- **GFX-036**: The animation quality levels SHALL mean: `full` redraws the reference
  canvas every frame at full resolution with smooth interpolation; `balanced` redraws
  every other frame at reduced resolution; `low` redraws every third frame at further
  reduced resolution with nearest-neighbour scaling. The final target frame MAY reuse
  the reference canvas on reduced levels.

## 5. Invariants

- **GFX-040**: Derived `DrawContext`s SHALL NOT mutate their parent; phase/clip/offset
  changes produce children.
- **GFX-041**: An asset with reference count > 0 SHALL NOT be evicted, except by explicit
  `clear()`.
- **GFX-042**: Dirty-region consumption SHALL be once per frame; consuming SHALL reset the
  accumulated state.
- **GFX-043**: Helpers documented as returning copies or new objects SHALL NOT mutate
  their inputs.
- **GFX-044**: `OffscreenRenderTarget.flip()` SHALL be a no-op (no display to update),
  while `LiveRenderTarget.flip()` SHALL present the frame.
- **GFX-045**: Animation quality SHALL affect only in-flight animation rendering; the
  settled native window draw path SHALL always render at full quality.
- **GFX-046**: Window-effect scratch surfaces SHALL remain shared across controllers and
  SHALL be released only through the scratch-pad reference count.

## 6. Relationships

- **GFX-050**: `graphics` SHALL depend on `pygame` and on lower tiers; it SHALL NOT
  import from `controls/`, `app/`, `overlays/`, or `features/`.
- **GFX-051**: Consumed by `controls` (`BuiltInGraphicsFactory`, `DrawContext` in
  `UiNode.draw`), `app` (render targets, phase-ordered draw), `overlays` (compositor),
  and `features` (particles, scene graph).
- **GFX-052**: `graphics` references `theme` color types in a few signatures
  (e.g. `ParticleLayer.draw(surface, theme: ColorTheme)`); see Development Notes on tier
  placement.

## 7. Development Notes

- `CanvasColorTableCache` and `CanvasPixelMapper` look demo-oriented (pixel-mapping for
  the Mandelbrot-style canvas); their placement in the framework graphics package should
  be reviewed.
- Potential tier inversion: `ParticleLayer.draw` takes a `ColorTheme` (theme, tier 4)
  while `graphics` is tier 2. Verify whether this is an intentional exception or a
  boundary-fix candidate.
- `WindowVisibilityTransitionController` imports `WINDOW_TILING_ANIMATION_DURATION_SECONDS`
  from `gui_do/layout/`, which is a higher tier than `graphics/`. This is a known boundary
  inversion; the timing constant should move to `graphics/` or `scheduling/` if the tier
  rule is enforced.
- `WindowEffectScratchPad` and `WindowVisibilityTransitionController` are window-chrome
  specific; they may belong in `controls/chrome` or `overlays` rather than generic
  graphics.
- `DrawPhase` members are confirmed as `BACKGROUND/FOREGROUND/OVERLAY/DEBUG` (pinned in
  GFX-002).
- Animation quality is selected by the app-level `FrameQualityGovernor` (spike detection,
  cooldowns, raise hold) while the actual policy lives here. Keep the quality names and
  policy contract synchronised; this split is intentional so the render path does not
  depend on the application tier.