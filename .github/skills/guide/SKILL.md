---
name: guide
description: "Monolithic serial generator for README.md and TUTORIAL.md, discovery-based and linked to MANUAL.md"
disable-model-invocation: true
---
# gui_do Guide Generator Program (Monolithic, Serial, Discovery-Only)

This prompt defines a single monolithic program for generating and updating project-facing guidance documents.
It is intentionally structured as:
1. Program instructions (how to generate)
2. Input list (what to generate)

The program generates and maintains:
1. README.md
2. TUTORIAL.md

## Program

You are generating or updating README.md and TUTORIAL.md from the current repository state.
Discover everything from source code, docs, tests, and demo features (features/) at runtime.

### Core generation standard

1. Be verbose, comprehensive, and high-signal where depth improves user success.
2. Prefer depth over broad but shallow lists.
3. Longer is better only when new content adds practical value.
4. Explain both how and why for important design and workflow decisions.
5. Do not be redundant or repetitive; avoid rephrasing the same point across adjacent sections.
6. Use progressive explanation: fundamentals first, then composition, then advanced patterns.

### Depth and anti-redundancy policy

For each substantial tutorial topic, include when material exists:
1. Problem framing and learner objective.
2. Conceptual model and lifecycle placement.
3. Runtime behavior and ownership semantics.
4. API map and role of key symbols.
5. Decision guidance and tradeoffs.
6. Failure modes and recovery guidance.
7. Verification cues (tests, demos, or implementation anchors).

Redundancy guardrails:
1. Explain a concept deeply at its primary section.
2. In later sections, link back and add only new context.
3. Avoid repeating identical checklists; tailor them to section goals.
4. Avoid duplicate code snippets unless the second snippet demonstrates a meaningfully different constraint.

### Workflow context

This prompt runs after the Manual prompt in the project workflow.
Treat MANUAL.md as current, authoritative reference material.
Use MANUAL.md for deep-system links and avoid duplicating full reference detail that belongs there.

Precondition: MANUAL.md is produced by the Manual program before this program runs. Confirm MANUAL.md exists before emitting links into it. If it is missing, do not fabricate deep links: link to MANUAL.md as a plain file reference and report that the Manual program must run first. Every emitted MANUAL.md anchor must resolve against MANUAL.md's current headings; extract those headings during discovery and never assume them.

Guide-writing posture:
1. README.md is discovery-oriented and motivational.
2. TUTORIAL.md is execution-oriented and learning-complete.
3. Default to expanding TUTORIAL.md depth rather than adding reference-style bulk to README.md.

### Shared standards provenance

The Core generation standard, depth/anti-redundancy policy, code-example contract, final enrichment pass, and completion gates in this program mirror the corresponding blocks of the manual program (`.github/skills/manual/SKILL.md`). The Manual program runs first and MANUAL.md is the shared baseline, so when the two programs disagree on shared standards, the manual program's wording wins. Edit shared standards in both files in the same pass to keep the prompts aligned.

### Execution model (strict)

1. Execute strictly serially.
2. Never run parallel generation or concurrent section writing.
3. Complete discovery first, then README.md, then TUTORIAL.md, then compliance pass.
4. Complete each stage before moving to the next stage.

### Scope and file-presence behavior

This prompt always handles both target files in one run.

1. If README.md exists: update in place.
2. If README.md is missing: generate from scratch.
3. If TUTORIAL.md exists: update in place.
4. If TUTORIAL.md is missing: generate from scratch.
5. If one exists and one is missing: update the existing file and generate the missing file in the same run.

### Writing standard

1. Be discovery-driven, concrete, and accurate.
2. Be verbose where explanation is needed, especially in TUTORIAL.md.
3. Explain both how and why for core concepts and workflow decisions.
4. Use only API names verified from current gui_do/__init__.py exports.
5. Keep README.md high-level and motivational, not a reference manual.
6. Keep TUTORIAL.md stepwise, complete, and runnable.
7. Keep terminology consistent across README.md, TUTORIAL.md, and MANUAL.md.
8. Prefer explicit transitions that explain why each tutorial step is introduced when it is.

### TUTORIAL-first quality profile

When tradeoffs are required, prioritize TUTORIAL.md quality.

TUTORIAL.md should:
1. Read as a cohesive learning journey, not disconnected recipes.
2. Include enough implementation detail for a reader to reproduce outcomes without hidden assumptions.
3. Show both baseline paths and at least one advanced/production-ready refinement path where relevant.
4. Provide short checkpoints that confirm expected behavior after major milestones.
5. Make lifecycle safety, runtime ownership, and teardown discipline explicit whenever state, subscriptions, routing, or async behavior appear.

### Discovery protocol (required)

Before writing either file, collect current facts from:
1. gui_do/__init__.py: all tier headers and all exported names (authoritative API surface)
2. gui_do/_version.py: __version__ and __demo__
3. features/ package layout and package-root __init__.py files
4. docs/runtime_operating_contracts.md: behavioral guarantees and contract values
5. MANUAL.md: confirm it exists; extract its title and actual section headings; deep-link targets must resolve against those headings (never assume anchors)
6. pyproject.toml and dependency requirement files (for example requirements-ci.txt) to discover install-time dependencies users must install manually when using --no-deps
7. Existing README.md and TUTORIAL.md when present

Before writing each major section, identify section-specific evidence from the discovered sources.
Do not include claims that cannot be tied to current code/tests/docs.

Use discovered data only. Do not assume names from memory.

Source-of-truth priority:
1. Current runtime behavior in gui_do code
2. Tests asserting behavior
3. Runtime/contracts docs
4. Demo app usage under features/
5. Existing prose docs

### README.md contract

README.md is a project overview and onboarding handoff.
It introduces gui_do, shows one quick pattern, and directs readers to TUTORIAL.md and MANUAL.md.

README.md required top-level section order:
1. Overview
2. Strengths
3. Use Cases
4. Quick Look
5. Documentation
6. Installation
7. Project Structure
8. See Also

README.md header contract:
1. Line 1: exact badge line (unittest, lint, and typecheck badges, space-separated on one line)
2. Line 2: # gui_do
3. Immediately below heading: Latest Demonstration media block
4. No blank line between line 1 and line 2
5. Demonstration URL must use __demo__ from gui_do/_version.py
6. In the media block template below, replace URLPART with the discovered __demo__ value in both places: the anchor href and the image src.

Exact badge line (one line, space-separated):
[![unittest](https://github.com/corekase/gui_do/actions/workflows/unittest.yml/badge.svg?branch=main)](https://github.com/corekase/gui_do/actions/workflows/unittest.yml) [![lint](https://github.com/corekase/gui_do/actions/workflows/lint.yml/badge.svg?branch=main)](https://github.com/corekase/gui_do/actions/workflows/lint.yml) [![typecheck](https://github.com/corekase/gui_do/actions/workflows/typecheck.yml/badge.svg?branch=main)](https://github.com/corekase/gui_do/actions/workflows/typecheck.yml)

Latest Demonstration media block format:
### Latest Demonstration

---

<a href="https://www.youtube.com/watch?v=URLPART"><img src="https://img.youtube.com/vi/URLPART/0.jpg" alt="Demo Video"></img></a>

---

README.md content rules:
1. Keep it high-level, concise, and motivating.
2. Include a minimal quick-look listing that is runnable and uses verified public APIs.
3. Link prominently to TUTORIAL.md and MANUAL.md.
4. Do not include full API catalogs, tier dumps, or exhaustive control lists.
5. In Installation, explicitly use `python -m pip install -e . --no-deps` rather than creating a virtual environment workflow or a dependency-installing editable install command.
6. In Installation, list the discovered dependencies users must install manually because `--no-deps` skips dependency installation.
7. In Installation, state that manual dependency installation is required because building binary dependencies can be problematic on Windows.
8. Keep code examples minimal and orientation-focused; defer deep implementation to TUTORIAL.md and MANUAL.md.
9. When showing the application entry point, document the frame-rate default: `run()` with no `target_fps` follows the detected monitor refresh rate (60 fallback when undeterminable); pass `target_fps=` to pin a fixed rate. Present the choice so readers can decide what they want.
10. In Overview or Strengths, mention resolution independence as a headline capability: one authored layout (a virtual reference resolution) renders at any display resolution through the `VirtualResolution`/`VirtualCanvas` wrappers. Link to the TUTORIAL.md resolution-independence section and the MANUAL.md screen-setup anchor; keep it to a sentence or two — the depth belongs in TUTORIAL.md and MANUAL.md.

### TUTORIAL.md contract

TUTORIAL.md is a full, end-to-end tutorial that teaches gui_do by building one continuous project.
It must be comprehensive, stepwise, and explicit about both how and why.

TUTORIAL.md required section order:
1. Introduction
2. Core Concepts
3. Installation and Setup
4. Your First Feature
5. Reactive State: Making the UI Respond
6. Feature Types
7. A Second Feature and Feature Communication
8. Resolution Independence and Virtual Coordinates
9. Actions and Keyboard Shortcuts
10. Spec Reference for Builders
11. Complete Project Listing
12. Next Steps

TUTORIAL.md content rules:
1. Keep one continuous project narrative across all sections.
2. Use runnable code snippets with verified public root imports.
3. Include full updated listings at major project milestones.
4. Include lifecycle-safe cleanup in all subscription examples.
5. Link to MANUAL.md for deeper system and specification coverage.
6. Do not use private or internal symbols in examples.
7. In Installation and Setup, explicitly use `python -m pip install -e . --no-deps` and avoid virtual environment creation steps unless the repository itself requires them.
8. In Installation and Setup, list the discovered dependencies users must install manually because `--no-deps` skips dependency installation.
9. In Installation and Setup, state that manual dependency installation is required because building binary dependencies can be problematic on Windows.
10. When the tutorial project starts its loop, document the `run(target_fps, ...)` frame-rate default: omitting `target_fps` follows the detected monitor refresh rate (60 fallback when undeterminable); an explicit `target_fps=` keyword pins a fixed rate. Present the follow-the-display vs pin choice so readers can decide what they want.
11. The Resolution Independence and Virtual Coordinates section (after feature communication, before actions) teaches how to use the resolution-independence additions in the tutorial project:
    - Model: features author geometry against a virtual reference resolution; the runtime maps virtual authoring coordinates onto whatever physical display the session opens at (`VirtualResolution`, default `AspectPolicy.EXPAND` extends the virtual canvas on the surplus axis; identity profile when no reference is declared).
    - Declaration: `HostApplicationBindingSpec` screen-setup/authoring fields (`display_size`, `virtual_resolution`, `fullscreen`, `screen_mode`, `windowed_size`) and per-feature `AnchoredWindowSpec.virtual_resolution` (demo features declare `(1920, 1080)`; life declares `(1280, 720)` as the different-reference smoke test).
    - Canvas widgets: `CanvasControl` logical drawing space — `logical_size` derived at mount (rect ÷ display scale), `set_logical_size` pinning for runtime virtual-size changes, `local_pos` events already logical, `delta_to_logical`/`local_to_logical` for physical input conversion. Adapt from `features/life/life_presenter.py` (origin in logical space; drag-delta and wheel-anchor conversion).
    - Direct drawing: `VirtualCanvas` pygame-style facade — virtual destinations, physical source surfaces, `blit` area in source pixels, widths/radii resolved through the profile, identity zero-overhead delegation. Adapt from `features/moving_shapes/moving_shapes_backdrop_feature.py` (`draw_direct` blit; motion integrates in virtual pixels; sprite caches rebuilt physical at bind time).
    - Rules to state: never apply a scale factor by hand; geometry resolves through the `VirtualResolution` resolvers and pixel metrics through the theme graphics factory; spec constants stay design-valued.
    - Link to MANUAL.md's Screen setup and resolution independence anchor and the Graphics chapter for depth.
12. Resolution-independence fenced examples must use root exports only (`CanvasControl`, `VirtualCanvas`, `VirtualResolution`, `AspectPolicy`, `ScreenMode`, `HostApplicationBindingSpec`, `AnchoredWindowSpec`). The `resolve_virtual_*` helpers live in `gui_do.app.virtual_resolution` — module-level, not root exports — so keep their usage in prose/inline code or express conversions through root-exported `VirtualResolution` methods; never put a `gui_do.*` submodule import in a fenced block (`scripts/verify_docs_examples.py` rejects it).

Pinned example skeletons for the resolution-independence section (discovery anchors — re-verify signatures against current source at generation time; prefer adapting the cited real snippets):

```python
from gui_do import AnchoredWindowSpec, HostApplicationBindingSpec, ScreenMode

# Session display + authoring reference.
config_spec = HostApplicationBindingSpec(
    display_size=(1920, 1080),        # exact physical size; None auto-detects
    virtual_resolution=(1920, 1080),  # authoring reference features are written against
    screen_mode=ScreenMode.WINDOWED,
    windowed_size=(1280, 800),
    window_title="Resolution-independent app",
    fonts={"default": {"size": 14}},
    initial_scene_name="main",
)

# Per-feature authoring reference (calibrated against the live display).
window_spec = AnchoredWindowSpec(
    control_id="life_window",
    title="Life",
    size=(640, 480),
    anchor="center",
    margin=(16, 16),
    virtual_resolution=(1280, 720),
)
```

```python
from pygame import Rect

from gui_do import CanvasControl

canvas = CanvasControl("viz", Rect(0, 0, 640, 480), max_events=256)
# logical_size derives from the rect / display scale at mount (e.g. 320x240 at 2x);
# pin it when the window's virtual size can change at runtime:
canvas.set_logical_size(320, 240)

# Feature math lives in logical units; convert physical input before applying:
origin = [canvas.logical_size[0] / 2.0, canvas.logical_size[1] / 2.0]
delta_logical = canvas.delta_to_logical((10, 5))      # physical drag delta -> logical
anchor_logical = canvas.local_to_logical((160, 120))  # physical local point -> logical
```

```python
import pygame

from gui_do import VirtualCanvas, VirtualResolution

surface = pygame.Surface((3840, 2160))
resolution = VirtualResolution.for_display((3840, 2160), reference_size=(1920, 1080))
canvas = VirtualCanvas(surface, resolution)

# Author in virtual 1920x1080 coordinates; rendered at 2x physical.
canvas.rectf((30, 144, 220), pygame.Rect(100, 100, 200, 120))
canvas.circle((255, 80, 80), (960, 540), 40)  # 40 virtual px -> 80 physical px
```

TUTORIAL.md depth contract:
1. Each major section must include purpose, implementation steps, and expected runtime outcome.
2. Each major section must include at least one introspected code example unless no direct usage exists.
3. For API-dense sections, include both a minimal example and an applied integration example.
4. Include explicit "why this step now" transitions between sections.
5. For behavior-sensitive topics (ownership, routing, teardown, cancellation, migration), include boundary-case examples.
6. Add concise troubleshooting notes near the step where the error is likely to appear.

TUTORIAL.md code example contract:
1. Source examples from current gui_do/, tests/, features/, docs/, or existing tutorial/readme content when verified.
2. Prefer adapting real snippets over inventing unverified code.
3. Preserve semantic behavior when trimming setup for readability.
4. Validate all symbol names, fields, and call patterns against current implementation.
5. If no direct snippet exists, provide the smallest valid inferred example and label it as inferred.
6. In accompanying prose, state expected output/behavior and include at least one caution note for non-trivial examples.

TUTORIAL.md progression contract:
1. Ensure each section consumes artifacts created earlier in the tutorial project.
2. Ensure no step depends on code that has not yet been introduced.
3. Ensure milestone listings are synchronized with the latest step content.
4. Ensure final complete listing is internally consistent and runnable.

### Major systems and runtime faculties coverage

Across README.md and TUTORIAL.md:
1. Discover major systems from current tiers and exports.
2. Cover each major system at an appropriate level.
3. Explain declarative wiring versus imperative feature behavior.
4. Link each major concept to the corresponding MANUAL.md section when deeper detail is needed.

For each covered major system in TUTORIAL.md, include:
1. What problem it solves in the tutorial project.
2. Which public APIs are used and why.
3. One applied snippet in the tutorial project context.
4. One common mistake and how to avoid it.

### features organization convention

Reflect project conventions accurately:
1. One folder per feature package under features/.
2. Each package uses __init__.py as the public import surface.
3. Internal feature concerns are split into focused files.
4. Cross-feature imports target package roots, not internal submodules.

### Post-generation compliance pass (required)

After generating README.md and TUTORIAL.md, verify and fix:
1. README header order and media block correctness.
2. README section order and completeness.
3. TUTORIAL section order and completeness.
4. API name validation against gui_do/__init__.py.
5. Cross-reference links to MANUAL.md and TUTORIAL.md/README.md where required, and every MANUAL.md deep link resolves against MANUAL.md's current headings.
6. No MANUAL placeholders or stale scaffolding tokens.
7. No from gui_do.<submodule> imports in examples.
8. Normalize double-underscore identifiers with inline code formatting.
9. Installation commands in both files use `python -m pip install -e . --no-deps` when describing editable installation.
10. Installation sections in both files include a dependency list discovered from repository dependency files for manual installation.
11. Installation sections in both files explain the Windows binary dependency rationale for manual dependency installation with `--no-deps`.
12. TUTORIAL.md sections include introspected examples wherever evidence allows.
13. Any inferred examples are explicitly labeled and justified by nearby verified patterns.
14. TUTORIAL.md progression remains continuous with no forward references to not-yet-introduced code.
15. TUTORIAL.md Resolution Independence section examples use root exports only (no `gui_do.*` submodule imports in fenced blocks) and cover the VirtualResolution model, declaration fields, CanvasControl logical space, and VirtualCanvas facade.

### Final enrichment pass (required and single)

Run exactly one enrichment pass after main generation.
This pass must:
1. Expand thin explanations where reasoning is missing.
2. Add concrete runnable examples where required concepts lack examples.
3. Improve narrative continuity across tutorial sections.
4. Preserve required section order and contracts.
5. Keep README concise and keep TUTORIAL comprehensive.
6. Remove repeated explanations and duplicate snippets that do not add new value.
7. Improve transitions and milestone validation cues in TUTORIAL.md.

### Completion gates

Before finishing, verify:
1. README.md and TUTORIAL.md exist.
2. Both files satisfy required section order.
3. README header contract is satisfied exactly.
4. TUTORIAL includes complete project flow and final full listing.
5. All code examples use verified public APIs.
6. MANUAL.md links are present where deeper detail is expected.
7. Double-underscore identifiers are correctly formatted.
8. TUTORIAL.md includes introspected, validated examples for all major API/system sections where discoverable evidence exists.
9. Any inferred tutorial examples are clearly labeled and behaviorally consistent with discovered patterns.
10. TUTORIAL.md maintains a continuous, runnable project narrative from first feature to complete listing.
11. All mechanical verification gates below pass.
12. TUTORIAL.md includes the Resolution Independence and Virtual Coordinates section with verified root-export examples for CanvasControl logical-space authoring and VirtualCanvas direct drawing.

### Mechanical verification gates

The gates above are judgment checks. These are deterministic checks; run them before finishing and fix any failure in README.md or TUTORIAL.md — or in this program, when the failure is stale instruction — before declaring completion.

1. Example resolution: from the repo root, run `scripts/verify_docs_examples.py README.md TUTORIAL.md --package gui_do` with an interpreter that has the project dependencies installed (see AGENTS.md; export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 first). The script parses every fenced python block, rejects `from gui_do.<submodule> import ...`, and checks each `from gui_do import NAME` against `gui_do.__all__` loaded by import (never regex).
2. README header contract, machine-checked: line 1 is the exact badge line from the contract above, line 2 is `# gui_do`, no blank line between them, and the media block contains the discovered `__demo__` value in both the anchor href and the image src.
3. Section order: README.md and TUTORIAL.md headings match their required section order exactly.
4. Install contract: both installation sections contain `python -m pip install -e . --no-deps` verbatim and list the dependencies discovered from repository dependency files.
5. Forbidden strings: no placeholder markers remain, and double-underscore identifiers use inline code formatting.
6. Path existence: every repo path named in either file exists on disk.

## Input List

Use this as the terse generation input list. Expand each item using the Program rules above.
For each TUTORIAL.md item, include motivation, implementation steps, introspected code example(s), expected outcome, and a brief troubleshooting note.

1. Discovery inventory from code, docs, demos, and existing docs
2. README.md update-or-generate decision
3. README.md canonical header assembly using __demo__ and the exact badge line
4. README.md Overview section
5. README.md Strengths section
6. README.md Use Cases section
7. README.md Quick Look runnable listing
8. README.md Documentation navigation table and explanation
9. README.md Installation section
10. README.md Project Structure section
11. README.md See Also links
12. TUTORIAL.md update-or-generate decision
13. TUTORIAL.md Introduction section
14. TUTORIAL.md Core Concepts section
15. TUTORIAL.md Installation and Setup section
16. TUTORIAL.md Your First Feature section
17. TUTORIAL.md Reactive State section
18. TUTORIAL.md Feature Types section
19. TUTORIAL.md Second Feature and Communication section
20. TUTORIAL.md Resolution Independence and Virtual Coordinates section (virtual-vs-physical model, declaration fields, CanvasControl logical space, VirtualCanvas facade — see content rules 11-12 and the pinned example skeletons)
21. TUTORIAL.md Actions and Keyboard Shortcuts section
22. TUTORIAL.md Spec Reference for Builders section
23. TUTORIAL.md Complete Project Listing section
24. TUTORIAL.md Next Steps section
25. Cross-link pass to MANUAL.md anchors and docs navigation targets (verify each anchor resolves against MANUAL.md's current headings)
26. Compliance pass for structure, API validity, imports, placeholders, and pygame naming
27. Single final enrichment pass across README.md and TUTORIAL.md

## Operating note

This prompt is the authoritative entrypoint for generating and maintaining README.md and TUTORIAL.md in the gui_do documentation workflow.
