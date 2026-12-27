---
name: manual
description: Monolithic serial generator for MANUAL.md (program + section input list)
disable-model-invocation: true
---
# gui_do Manual Generator Program (Monolithic, Serial, Discovery-Only)

This prompt defines a single monolithic program for generating the manual.
It is intentionally structured as:
1. Program instructions (how to generate)
2. Input list (what sections to generate)

The program must generate MANUAL.md in strict serial order, section by section.

## Program

You are generating or updating MANUAL.md from the current repository state.
Do not use stale assumptions. Discover everything from code, tests, docs, and the demo app (features/) at runtime.

### Core generation standard

1. Be verbose, comprehensive, and high-signal.
2. Prefer depth over breadth-only listing: explain behavior, intent, tradeoffs, and practical usage.
3. Longer is better only when added text contributes new information.
4. Do not be redundant or repetitive; do not restate the same guidance in slightly different wording.
5. Explain both how and why for every major concept.
6. Prefer progressive explanations over repetitive bullet dumps.
7. Keep each section self-contained enough to be useful on its own, while still linking to related sections instead of re-explaining them in full.

### Depth and anti-redundancy policy

For each substantial topic, include all of the following when material exists:
1. Problem framing: what the capability solves.
2. Conceptual model: how it fits into gui_do architecture and lifecycle.
3. Operational behavior: what happens at runtime, including ordering and ownership.
4. API surface map: primary public types/functions and how they relate.
5. Decision guidance: when to choose pattern A vs pattern B.
6. Failure modes: common mistakes, edge cases, and anti-patterns.
7. Verification guidance: what tests/docs/demos confirm the described behavior.

Redundancy guardrails:
1. Introduce a concept once in depth at its primary location.
2. In later chapters, reference the primary location and add only new context specific to that chapter.
3. Avoid repeating identical checklists; use chapter-specific variants.
4. Avoid repeating the same API list unless new grouping or interpretation is added.
5. Avoid repeating near-identical examples; vary scenario, constraints, and objective.

### Code example standard

1. Add code examples at every reasonable opportunity.
2. Every example must be introspected and verified against the current gui_do codebase at generation time.
3. Examples must use current public API names and valid field names.
4. Examples must explain how and why the shown pattern works.
5. Each non-trivial example should include expected behavior and at least one caution note.
6. Prefer examples that reflect real usage patterns in tests and features/ rather than synthetic placeholders.
7. If a section is concept-heavy, still include at least one concise, relevant code example unless impossible.

Example coverage requirements:
1. For each system chapter, include examples for the primary API path and at least one advanced path when available.
2. For each required topical coverage item, include at least one code example unless no runnable or assertable usage exists in discovered sources.
3. When a topic exposes multiple commonly paired APIs, include a combined example showing realistic composition.
4. When an API is behavior-sensitive (ownership, lifecycle, routing, teardown, cancellation, migration), include an example that demonstrates the behavior boundary explicitly.

Example sourcing and extraction policy:
1. Source examples from current code in gui_do/, tests/, docs/, and features/ via discovery.
2. Prefer adapting real, current usage snippets over inventing new unverified patterns.
3. If adapting snippets, preserve semantic behavior while trimming unrelated setup for readability.
4. Do not include pseudo-code presented as executable code.
5. If no direct usage exists for a public API, provide the smallest valid example inferred from adjacent verified patterns and explicitly mark it as inferred.

Example validation contract:
1. Confirm all referenced symbols exist in current exports or owning modules at generation time.
2. Confirm all constructor fields, options, and method names match current implementation.
3. Confirm example flow is consistent with current lifecycle and routing contracts.
4. Where possible, anchor each example to at least one validating source location (test, demo, or implementation site) in accompanying prose.
5. Reject and regenerate any example that conflicts with discovered runtime behavior.

### Execution model (strict)

1. Generate serially only.
2. Never perform parallel generation.
3. Complete one section before starting the next.
4. If partial update mode is requested, still process selected sections serially in listed order.

Rationale: parallel section generation can hang and can produce inconsistent cross-links.

### Discovery model

Before writing each section, perform a targeted discovery pass across:
1. gui_do package exports and owning modules
2. Relevant tests that assert behavior
3. Relevant docs under docs/
4. Relevant demo usage under features/ (demo app packages, gui_do_demo.py entrypoint, features/config.py bootstrap wiring)
5. docs/intent/ normative intent claims (schema in docs/intent/index.md, audit in docs/intent/audit.py) for intent-level framing; reference and link this hand-authored layer, never rewrite or regenerate it
6. gui_do/_version.py: __version__ and __demo__ (version and demo facts are discovered data; never assume them)

Before drafting each section, identify the exact evidence set that supports that section and prioritize the most behavior-defining sources first.
Do not include claims that cannot be tied to discovered code/tests/contracts.

Source-of-truth priority:
1. Current runtime behavior in gui_do code
2. Tests
3. Contract and architecture docs
4. Normative intent claims in docs/intent/ (intent framing only; the audit does not verify code, so runtime behavior still outranks them)
5. Demo specs/examples
6. Existing prose docs

### Public API completeness contract

The generated manual must be driven by the current exported API surface, not by a static assumption set.

1. Inventory the current root-package public API from `gui_do/__init__.py` and its `__all__` definition.
2. Use `docs/public_api_spec.md` to verify the intended public-surface grouping and tier model.
3. Build a generation-time tier-to-chapter mapping from the current root exports.
4. Ensure every currently exported public system family is documented in at least one main chapter and indexed in the appendix.
5. Ensure every currently exported public type, helper family, runtime spec family, manager family, and subsystem cluster appears at least once in the manual by name or in a verified API table.
6. Do not silently omit newer tiers or small exported subsystems just because they do not have a dedicated top-level chapter title.
7. If an exported public API does not fit naturally into an existing chapter, document it in the closest chapter and explicitly index it in Appendix D.
8. Clearly distinguish public APIs from advanced-runtime helpers and from infrastructure/internal exports that are not recommended for normal application code.
9. When a symbol is public but specialized, provide a brief usage-boundary note (who should use it and when).

### Document navigation contract

The generated output must include a full Table of Contents near the top.
1. Every major section must be listed with a working anchor link.
2. Every section heading must include a link back to Table of Contents directly below the heading:
   [Back to Table of Contents](#table-of-contents)
3. All cross-references must resolve.
4. Cross-references should be purposeful: use them to avoid repetition and to help readers traverse conceptual dependencies.

### Document structure contract

Generate sections in this fixed order:
1. Title and Purpose
2. Table of Contents
3. How to Use This Manual
4. Feature Organization Conventions
5. Conceptual Foundations (Theory)
6. Quickstart Path (Practice)
7. Architecture and Runtime Model
8. Core Workflow: Build, Bind, Route, Update, Draw
9. Main Systems Reference
10. Integration Patterns and Composition Recipes
11. End-to-End Reference Application
12. Testing, Diagnostics, and Reliability
13. Performance and Scaling Guidance
14. Migration, Versioning, and Deprecation Notes
15. FAQ and Troubleshooting
16. Appendix

Meta-instruction rendering rule:
1. Treat all prompt control headings (for example: "Required topical coverage", "Final enrichment pass", "Completion gates", "Mechanical verification gates", and "Operating note") as generation instructions only.
2. Do not emit these control headings verbatim in MANUAL.md.
3. Integrate their outcomes into the normal manual chapters and appendices instead of adding meta-process sections.

Main Systems Reference fixed chapter order:
1. Application Bootstrap and Host Configuration
2. Feature Lifecycle and Feature Types
3. Events, Actions, Input Mapping, and Routing
4. State and Observables
5. Controls and Control Composition
6. Layout Systems
7. Focus and Accessibility
8. Overlays, Dialogs, Notifications, and Command Surfaces
9. Scene, Window, and Task-Panel Presentation Models
10. Scheduling, Timing, Animation, and Transitions
11. Persistence and Workspace/Session State
12. Theme, Styling, and Visual Systems
13. Text, Input, Forms, and Validation Systems
14. Data and Dataflow Helpers
15. Graphics and Audio Integration Points
16. Telemetry, Introspection, and Operational Hooks

Each system chapter must include:
1. What it is and why it exists
2. Mental model and lifecycle placement
3. Primary public APIs and key types
4. Typical usage flow
5. Minimal verified example
6. At least one advanced pattern
7. Design tradeoffs and decision criteria
8. Common mistakes and anti-patterns
9. Diagnostics and verification touchpoints (tests, traces, assertions, or introspection hooks)
10. Performance and scaling considerations when relevant
11. Cross-links to related chapters
12. Back-to-TOC link

Chapter depth targets:
1. Do not stop at API listing; explain orchestration and lifecycle interactions.
2. Clarify how chapter-local concepts connect to routed runtime, ownership, and teardown disciplines.
3. Include both an onboarding-friendly baseline path and an advanced path.
4. Use concise tables when they improve scanability, but accompany tables with interpretation text.
5. Ensure examples are distributed through the chapter rather than clustered only at the end.

### Required topical coverage

Instruction-only block: this section defines mandatory coverage requirements.
Do not create a standalone MANUAL.md heading named "Required topical coverage" or "Required Topical Coverage Matrix".
Integrate these topics into the relevant system chapters and appendices, with cross-links and evidence notes inline.

Pinned-name rule: where items below name concrete symbols, fields, or signatures (for example items 13-17 and 40-44), those names are discovery anchors, not ground truth. Verify every named symbol and signature against current code at generation time; document the current form when it differs, and document the replacement when a pinned name no longer exists instead of copying stale text.

The generated manual must include and correctly cross-link:
1. Data-driven runtime model and lifecycle model
2. Automatic subscription ownership and cleanup as lifecycle safety
3. Runtime-scope ownership and teardown discipline
4. Declarative service/effect/operation specs and failure policies
5. Higher-level routed runtime faculties discovered at generation time
6. Unified menu-strip model only (no split narrative)
7. Command palette two-bind model and behavior details
8. Unified window-visibility model across menu strip, command palette, task panel
9. Scene/window opt-in and opt-out behavior using current discovered fields
10. Contract-test, lint/typecheck gate, and maintenance checklist guidance, including the repo quality gates (ruff via make lint, mypy via make typecheck, regression gate via make typecheck-gate with tools/typecheck_baseline.txt, and the unittest/lint/typecheck CI workflows)
11. File path resolution behavior from process working directory
12. Demo feature package organization convention (features/)
13. Task-panel window-toggle placement API:
   `TaskPanelWindowToggleGroupSpec(flow_start_slot, flow_slot_assignments, panel_rect_overrides)`
   with explicit guidance for non-linear placement and slot-flow fallback
14. Task-panel window-toggle identity/geometry reporting API:
   `SceneTaskPanelItemsResult.window_toggle_placements` and `TaskPanelWindowTogglePlacement`
   with panel-relative rect semantics (ignoring auto-hide offsets)
15. Automatic window layout API and compatibility aliases:
   `set_window_layout_enabled()`, `is_window_layout_enabled()`, `toggle_window_layout_enabled()`
   and the compatibility `*_window_tiling_enabled()` aliases, with scene-scoped behavior
16. Unified window z-order API and forced relayout behavior:
   `raise_window()`, `tile_windows(..., force=True)` and how they interact
   with automatic layout enablement; demotion is handler-internal (`demoted_windows`),
   with no public `lower_window()` entry point
16a. Row-layout window model (`docs/row_layout.md`, `docs/intent/layout.md` LAY-012,
   LAY-017–020, LAY-030, LAY-033–035, LAY-056–063): row packing and per-row shared
   scale with no pages/workspaces, canonical-solve uniform shrink with the `min_zoom`
   drain through `GuiApplication.close_window_for_layout_drain()` and the
   `drop_min_zoom` retry, row-local drag reactions (position-only vertical,
   byte-equal untouched windows), border-contact edge-gesture classification with
   pointer-owned aim and the arrival gate, commit parity (the latched preview is the
   single source at release), the drop hint (`drag_drop_indicator`/`DropIndicator`,
   `row_drop_indicator_height`, `row_edge_release_margin` hysteresis), and
   `configure_window_tiling()` knobs
17. Window layout handler operating contract:
   when layout handling is disabled, automatic relayout and automatic window interference stop;
   when enabled, raise events relayout all windows through the handler (demotion is
   handler-internal via `demoted_windows`); explicit one-time relayout requests still run
   through the handler via the forced path
18. Public API tier coverage derived from current `gui_do.__all__`, including all currently exported tiers and system families
19. Per-scene optional facilities and bounded-area APIs, including unified window visibility management, task panel, scene menu strip, command palette, and `GuiApplication.bounded_area_rect()`
20. Text and localization APIs, including formatter, text-flow, text-search, string-table, and locale-registry systems
21. Advanced data and collection APIs, including virtual item sources, async data loading, sort/filter proxies, object pooling, caches, and diff calculators
22. Graphics and rendering APIs, including render targets, draw phases, scene graph, particle systems, tile maps, asset registries, compositors, and debugging overlays
23. Introspection and inspection APIs, including scene spatial index, property registry, property inspector models, and inspection workflows
24. Advanced runtime and bootstrapping helpers, including feature/runtime helper families, presenter/tab helpers, host-action declaration helpers, runtime wiring helpers, and routed-runtime setup/shutdown helpers
25. Audio APIs, including sound cues, sound-bank registries, and sound-event bus patterns
26. Accessibility APIs, including accessibility tree, roles, live announcements, politeness, and accessibility bus patterns
27. Theme invalidation APIs, including automatic visual cache invalidation on theme switch
28. Undo-context routing APIs, including named undo/redo stack routing and selection guidance
29. Async form-validation APIs, including debounced cross-field validation flows
30. Scoped service-graph APIs, including typed service keys, scopes, and scope stacks
31. Cancelable dataflow-pipeline APIs, including cancellation tokens, stages, pipeline handles, and stale-generation behavior
32. Transactional app-state store APIs, including selectors, transactions, and snapshot semantics
33. Adaptive constraint layout v2 APIs, including adaptive policies and priority-based constraints
34. Virtualization core APIs, including measure policy, recycle pool, virtualized windows, and virtualization engine responsibilities
35. Interaction state machine APIs, including phases, contexts, guarded transitions, and input-phase coordination
36. Schema-driven form runtime APIs, including field graph schemas, validation policies, and schema runtime behaviors
37. Portable snapshot and migration APIs, including schema versions, versioned snapshots, migration registries, migration steps, and snapshot migrator workflows
38. Infrastructure and internal caution guidance for exports that are public but not recommended as normal application entry points, such as low-level runtime engine helpers
39. Application run entry point and frame-rate default:
    `GuiApplication.run(target_fps, ...)` — omitting `target_fps` follows the detected monitor
    refresh rate (60 fallback when undeterminable); an explicit `target_fps=` keyword pins a
    fixed rate. Document the follow-the-display vs pin-a-fixed-rate decision in the
    Application Bootstrap and Host Configuration chapter.
40. Resolution independence core model (`gui_do/app/virtual_resolution.py`):
    `VirtualResolution` (frozen dataclass — `reference_size`, `display_size`,
    `aspect_policy`; derived `scale_x`/`scale_y`/`offset`), `AspectPolicy`
    (FIT/STRETCH/EXPAND; EXPAND default extends the virtual canvas on the surplus
    axis, the reference is the minimum guaranteed authoring region anchored at
    the origin), `VirtualResolution.for_display()`, the `IDENTITY` profile, the
    conversion family (`resolve` — uniform scale, floor 1 physical pixel;
    `virtual_to_physical_point/rect/size/delta`; `physical_to_virtual_*`;
    `virtual_size`; `content_rect`; `is_identity`), and the resolver helpers
    `virtual_resolution_for(owner)` + `resolve_virtual_size/point/metric/offset`
    (host→app→identity fallback; metric floors at 1 physical pixel, offset does
    not). Document the two-authorities rule — geometry through
    `VirtualResolution`, pixel metrics through the theme graphics factory — and
    the never-scale-by-hand contract for features/presenters. Note: the resolver
    helpers are module-level (consumed by runtime builders and feature
    presenters, not root exports), so fenced doc examples use the root-exported
    `VirtualResolution` methods. Primary chapter: Application Bootstrap and Host
    Configuration (Screen setup and resolution independence); cross-link from
    the Controls, Layout, Graphics, and Theme chapters.
41. Graphics wrapper `VirtualCanvas` (`gui_do/graphics/virtual_canvas.py`):
    the pygame-style facade for resolution-independent direct drawing — every
    pygame drawing command has a same-named equivalent (`rect`, `rectf`, `line`,
    `lines`, `circle`, `circlef`, `ellipse`, `ellipsef`, `arc`, `polygon`,
    `polygonf`, `aaline`, `aalines`, `aacircle`, `flood_fill`, `blit`, `fill`,
    `set_clip`/`get_clip`) taking **virtual** destinations with widths/radii
    resolved through the profile; source surfaces (fonts, factory bitmaps) are
    expected already physical; `blit`'s `area` indexes the source in source
    pixels; the identity profile delegates straight to pygame at zero overhead;
    introspection (`surface`, `resolution`, `is_identity`, `scale_factor`,
    `virtual_size`, `resolve`, `to_physical_point/rect`). Document the selection
    boundary: `VirtualCanvas` for direct-draw features vs `CanvasControl`
    (item 42) for embedded canvas widgets vs control chrome (theme factory).
    Chapter: Graphics and Audio Integration Points. Evidence:
    `features/moving_shapes/moving_shapes_backdrop_feature.py`,
    `tests/test_virtual_canvas.py`.
42. `CanvasControl` virtual drawing space
    (`gui_do/controls/canvas/canvas_control.py`): `logical_size` is derived from
    the physical rect by the app-level display scale, stamped at mount
    (`UiNode.set_display_scale` before `on_mount`), so features authoring against
    the virtual reference receive the same drawing dimensions at any display
    resolution; `set_logical_size(w, h)` pins an explicit logical size (opts out
    of derivation — pin at build time when the window's virtual size can change
    at runtime, so feature user code keyed to the initial logical space stays in
    sync); events carry `local_pos` already mapped into logical space, and
    physical deltas/points convert via `delta_to_logical` / `local_to_logical`;
    presentation (`_scaled_canvas`) scales the fixed logical buffer to the
    current rect; at display scale 1.0 logical == rect and the unscaled path is
    byte-identical. Chapter: Controls and Control Composition. Evidence:
    `features/life/life_presenter.py`, `tests/test_life_resolution_independence.py`.
43. Display-scale channel and pixel-metric authorities: `FontManager.display_scale`
    is the single storage (set by bootstrap from the virtual resolution profile);
    `ColorTheme.display_scale` delegates to it; `factory_for` composes effective
    scale = display_scale × window zoom ratio; unresolved font sizes resolve to
    `round(design * display_scale)`. Helper authorities for pixel metrics:
    `resolve_design_size(theme, pixels)` (`gui_do/theme/design_metrics.py`) and
    `draw_ratio(theme)` (`gui_do/controls/base/_hit_space.py`) — module-level,
    document by name in prose/tables (not root exports; fenced examples cannot
    import them). Rules to document: spec constants (`*_specs.py`) and control
    APIs stay design-valued and resolve exactly once at draw/build; font sizes
    are design-valued too (controls resolve via `resolve_design_size` at draw —
    never pre-resolve into `font_size`); hairlines/padding insets resolve through
    `draw_ratio(theme)`; every hit path mirrors the same projection as its paint
    path (thread `theme` through forwarding loops and hit helpers). Chapter:
    Theme, Styling, and Visual Systems; cross-link from Controls and Layout.
44. Screen-setup and per-feature authoring-reference declarations: the three
    primary `HostApplicationBindingSpec` knobs — `display_size` (exact in both
    modes; `None` auto-detects the session maximum), `virtual_resolution`
    (authoring reference; `None` = identity), `fullscreen` (True/False force;
    `None` defers to `screen_mode`) — plus `screen_mode` (`ScreenMode.FULLSCREEN`
    default / `WINDOWED`) and `windowed_size`; and
    `AnchoredWindowSpec.virtual_resolution` giving each feature window its own
    authoring reference, calibrated at bootstrap against the live display
    geometry (`attach_feature_virtual_resolution`), propagated through the
    content subtree (`UiNode.virtual_resolution`), and consumed by presenters
    resolving layout metrics through the window's own profile. Demo
    declarations: features declare `(1920, 1080)`; life declares `(1280, 720)`
    as the different-reference smoke test. Chapters: Application Bootstrap and
    Host Configuration (Screen setup and resolution independence) and Scene,
    Window, and Task-Panel Presentation Models (per-feature reference).
    Evidence: `tests/test_screen_setup.py`,
    `tests/test_feature_virtual_resolution.py`,
    `tests/test_spec_geometry_resolution.py`.

For each required topical item above, provide:
1. Scope definition and motivation.
2. Runtime or lifecycle placement.
3. Public API references and role mapping.
4. At least one practical usage or integration example when feasible.
5. Pitfalls or constraints that prevent misuse.
6. Cross-links to related topical items and relevant chapter anchors.
7. Evidence note indicating whether the example is directly sourced or inferred from verified patterns.

### Appendix contract

Appendix must include at least:
1. Appendix A: Glossary
2. Appendix B: Lifecycle and Event Routing Sequence
3. Appendix C: System Dependency Map
4. Appendix D: API Quick Index by Topic
5. Appendix D.1: Tier-to-System Reference Matrix
6. Appendix D.2: Public API Selection Heuristics
7. Appendix E: Architecture Templates
8. Appendix F: Specifications and Option Reference

Appendix F is mandatory and must cover all discovered spec families and subspecs with tables that include:
1. Spec name
2. Field or option name
3. Purpose
4. Default or notable behavior
5. Cross-reference chapter
6. Validation notes or contract-test pointers when available

Appendix D is mandatory as a true API coverage index and must include:
1. Every currently exported root-package public symbol grouped by current tier/system
2. A chapter or appendix target for every exported symbol family
3. Tier-to-chapter mapping for all current tiers discovered from `gui_do/__init__.py`
4. Explicit entries for advanced-runtime helpers, optional facilities, and public-but-not-primary APIs
5. Short selection guidance for high-confusion symbol families (when to use one API family over another),
   including the resolution-independence family: `VirtualCanvas` (direct-draw facade) vs `CanvasControl`
   (embedded canvas widget with a derived logical space) vs raw `pygame.draw`, and the `VirtualResolution`
   geometry channel vs the theme graphics-factory pixel-metric channel

### Special normalization and cleanup

1. Normalize markdown display for double-underscore names by using inline code formatting.
2. Remove obsolete, stale, or superseded content.
3. Ensure no placeholder markers remain.
4. Normalize terminology across chapters so the same concept is named consistently.

### Final enrichment pass (mandatory and single)

Instruction-only block: execute this pass internally.
Do not add a MANUAL.md section titled "Final Enrichment Pass" (or equivalent process-report heading).
Apply the improvements directly in-place so the final document reads as a finished manual, not as generation logs.

After all sections are generated, run exactly one final enrichment pass across the full document.
This pass must:
1. Find opportunities to inline additional insights and best practices.
2. Improve explanations where depth is insufficient.
3. Add missing code examples where appropriate.
4. Improve markdown structure and cross-link clarity.
5. Remove newly introduced repetition, duplicated bullets, and circular explanations.
6. Preserve section order and avoid unnecessary rewrites.

### Completion gates

Before finishing, verify:
1. MANUAL.md exists.
2. Full TOC exists and links resolve.
3. Every section has a back-to-TOC link.
4. No placeholder comments remain.
5. Code examples are verified against current APIs.
6. Spec-heavy sections link to Appendix F.
7. Appendix F covers discovered specs and subspecs.
8. Obsolete content removed.
9. Every currently exported root-package public API family discovered from `gui_do.__all__` is documented somewhere in the manual.
10. Appendix D includes a complete current API quick index and tier-to-chapter mapping.
11. Public systems introduced in tiers beyond the core chapter names are not omitted.
12. Every major chapter includes both conceptual explanation and verified operational guidance.
13. No section primarily repeats content already established elsewhere without adding new context.
14. Every chapter and topical item includes code examples wherever discovered evidence allows.
15. All examples are introspected against current implementation and use current symbol names and fields.
16. Any inferred examples are explicitly labeled as inferred and justified by nearby verified patterns.
17. All mechanical verification gates below pass.
18. The resolution-independence coverage (required topical items 40-44) is present and cross-linked: the VirtualResolution model and resolvers in Application Bootstrap and Host Configuration, VirtualCanvas in Graphics and Audio Integration Points, CanvasControl logical space in Controls and Control Composition, the display-scale channel in Theme, Styling, and Visual Systems, and the per-feature authoring reference in Scene, Window, and Task-Panel Presentation Models.

### Mechanical verification gates

The gates above are judgment checks. These are deterministic checks; run them before finishing and fix any failure in MANUAL.md — or in this program, when the failure is stale instruction — before declaring completion.

1. Example resolution: from the repo root, run `scripts/verify_docs_examples.py MANUAL.md --package gui_do` with an interpreter that has the project dependencies installed (see AGENTS.md; export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 first). The script parses every fenced python block, rejects `from gui_do.<submodule> import ...`, and checks each `from gui_do import NAME` against `gui_do.__all__` loaded by import (never regex).
2. Anchor resolution: every TOC entry and back-to-TOC link resolves against a heading actually present in MANUAL.md.
3. Path existence: every repo path named in the manual (evidence notes, docs table rows, project-structure listings) exists on disk.
4. Version facts: every `__version__` / `__demo__` value quoted in the manual matches gui_do/_version.py exactly.
5. Forbidden strings: no placeholder markers remain.

## Input List (Section-by-Section Targets)

Use this as the terse generation input list. Expand each item using the Program rules above.
For each item, produce detail that includes: motivation, operational behavior, concrete APIs, usage pattern, and verification notes.
For each item, include introspected code examples whenever possible, and include at least one example for every API-dense subsection.

1. Title and purpose framing for gui_do manual audience and intent
2. Full navigable TOC with internal links
3. How to use manual: reading paths, tri-lens framing, contract alignment
4. Feature organization conventions from real features/ package patterns
5. Conceptual foundations:
   data-driven architecture, observables, feature lifecycles, runtime ownership,
   routed runtime composition, higher-level runtime faculties discovered at runtime
6. Quickstart path:
   milestone path, common failure modes, first-success patterns
7. Architecture and runtime model:
   boundary model, tier model, runtime guarantees, event pipeline
8. Core workflow:
   build, bind_runtime, route, update, draw; message coordination; routed lifecycle helpers
9. Systems: Application Bootstrap and Host Configuration through State and Observables
9a. In Application Bootstrap and Host Configuration, keep the Screen setup and resolution independence subsection current: screen-mode knobs (display_size exactness, auto-detect, ScreenMode, windowed_size, fullscreen precedence), the VirtualResolution/AspectPolicy model, the two-authorities rule, and the per-feature authoring reference (required topical items 40, 44)
10. Systems: Controls and Control Composition through Overlays, Dialogs, Notifications, and Command Surfaces (include command palette two-bind model in Overlays, Dialogs, Notifications, and Command Surfaces)
10a. In Controls and Control Composition, document CanvasControl's logical (virtual) drawing space: logical_size derivation at mount, set_logical_size pinning, local_pos/local_to_logical/delta_to_logical event mapping, scaled presentation, byte-identical identity behavior (required topical item 42)
11. Systems: Scene, Window, and Task-Panel Presentation Models through Theme, Styling, and Visual Systems (include unified window-visibility guidance and automatic-layout API guidance in Scene, Window, and Task-Panel Presentation Models)
11a. In Scene, Window, and Task-Panel Presentation Models, explicitly document task-panel window-toggle placement and geometry reporting APIs with verified demo usage examples
11b. In Layout Systems and Scene, Window, and Task-Panel Presentation Models, explicitly document automatic layout enable/disable semantics, handler-controlled raise relayout behavior (demotion is handler-internal), compatibility tiling aliases, the caller-driven one-time relayout path using `tile_windows(..., force=True)` (no keyboard shortcut is registered for layout), and the row-layout window model of required topical item 16a (row packing, border-contact drop classification, row-local drag preview, drop hint)
11c. In Theme, Styling, and Visual Systems, document the display-scale channel and pixel-metric authorities: FontManager.display_scale (single storage), ColorTheme.display_scale delegation, factory_for composition (display × zoom), resolve_design_size/draw_ratio helpers, design-valued spec constants and font sizes, hairline resolution, and hit-paths-mirror-draw (required topical item 43)
12. Systems: Text, Input, Forms, and Validation Systems through Telemetry, Introspection, and Operational Hooks
12a. Within the existing system chapters, explicitly cover the remaining exported public tiers that may not be obvious from chapter names: text/localization, advanced data/collections, graphics/rendering, introspection/inspection, advanced runtime/bootstrap helpers, audio, accessibility, theme invalidation, undo-context routing, async form validation, scoped service graph, cancelable dataflow pipeline, transactional app state store, adaptive constraint layout v2, virtualization core, interaction state machines, schema-driven form runtime, and snapshot/migration APIs
12b. In Graphics and Audio Integration Points, document VirtualCanvas as the resolution-independent direct-draw facade with a verified virtual-coordinate example and the selection boundary against CanvasControl and control chrome (required topical item 41)
13. Integration patterns and composition recipes
14. End-to-end reference application listing with validation checklist
15. Testing, diagnostics, reliability, maintainer diff checklist, including current lint/typecheck gates and CI workflows
16. Performance and scaling guidance
17. Migration, versioning, deprecation notes
18. FAQ and troubleshooting
19. Appendices A-E
20. Appendix F specifications and option reference for all discovered spec families and subspecs
21. Apply one internal final enrichment pass across the complete document (instruction only; do not emit a section for it)

## Operating note

This prompt is the authoritative entrypoint for manual generation behavior.
