# gui_do System Intent Map

## 1. Role of This Document Layer

This directory (`docs/intent/`) is the **normative source of truth** for what the
`gui_do` systems are *supposed to do*.

- These documents define **intent**: what each system SHALL do, its operations, its
  invariants, and its boundaries. They describe the target design, not a snapshot of
  the current code.
- `gui_do/` is **in development and not production-ready**. Where the code deviates
  from a claim in these documents, **the document wins**. Tests exist to verify that
  code and tests alike conform to the claims here; a test that contradicts a claim is
  wrong, and a test that passes but does not exercise a claim proves nothing.
- The nine existing contract documents in `docs/` remain in force as **external
  contracts** (public API surface, package boundaries, runtime operating guarantees).
  This layer is complementary: it maps each *system* in depth and cross-references
  those contracts. See section 6.
- Consumers of this documentation (agents and humans) should treat any `SHALL`/`MUST`
  statement below as a requirement to be upheld, and any section marked
  *Development Notes* as informational only.

## 2. Claim Grammar

Every normative statement carries a stable claim ID:

```
- **PREFIX-NNN**: <one atomic normative statement>
```

Normative keywords (strict interpretation):

| Keyword | Meaning |
| --- | --- |
| `SHALL` / `MUST` | Requirement. A conforming implementation exhibits this behavior. Testable. |
| `SHALL NOT` / `MUST NOT` | Prohibition. A conforming implementation never exhibits this behavior. Testable. |
| `SHOULD` | Recommendation. Deviation is allowed only with justification recorded in Development Notes. |

Rules for claims:

- **Atomic**: one testable statement per claim ID. Never bundle two requirements into one claim.
- **Stable**: claim IDs are never reused, renumbered, or reassigned. Retired claims are
  marked `RETIRED` with a pointer to the replacement claim.
- **Referenced**: tests, code review notes, and issue references SHOULD cite claim IDs
  (e.g. `EVT-004`) rather than paraphrasing the requirement.
- Claims live in sections 3–6 of each document; section 7 (Development Notes) contains
  no claims.

## 3. Claim ID Scheme

Each subsystem document owns a unique prefix. A claim ID is `<PREFIX>-<NNN>` with
NNN zero-padded and sequential within the document.

| Prefix | System | Document |
| --- | --- | --- |
| `MAP` | This map and the intent-layer conventions | `index.md` |
| `ROOT` | Root package API & entry points | `root_api.md` |
| `EVT` | events | `events.md` |
| `DATA` | data | `data.md` |
| `SCH` | scheduling | `scheduling.md` |
| `GFX` | graphics | `graphics.md` |
| `LAY` | layout | `layout.md` |
| `THM` | theme | `theme.md` |
| `FOC` | focus | `focus.md` |
| `ACT` | actions | `actions.md` |
| `CTL` | controls | `controls.md` |
| `OVL` | overlays | `overlays.md` |
| `APP` | app | `app.md` |
| `FEAT` | features | `features.md` |
| `PRS` | persistence | `persistence.md` |
| `ACC` | accessibility | `accessibility.md` |
| `TEL` | telemetry | `telemetry.md` |
| `TXT` | text | `text.md` |
| `INS` | introspection | `introspection.md` |
| `STA` | state | `state.md` |
| `AUD` | audio | `audio.md` |
| `FRM` | forms | `forms.md` |

## 4. Per-Document Schema

Every subsystem document MUST follow this structure:

```
# <System> — System Intent

<metadata table: package, tier, claim prefix, status, contract cross-references>

## 1. Purpose        — what the system exists for (normative intent)
## 2. Scope & Boundaries — what belongs to this system and what does not
## 3. Core Abstractions  — key types and their intended roles   [claims]
## 4. Operations         — the system's normative operations    [claims]
## 5. Invariants         — properties that must always hold     [claims]
## 6. Relationships      — dependencies, dependents, integration points [claims]
## 7. Development Notes  — informational gaps vs current code (non-normative)
```

Status vocabulary for the metadata table:

| Status | Meaning |
| --- | --- |
| `core` | Foundational system; intent is settled and broadly depended upon. |
| `developing` | Intent is documented; the system is still taking shape. |
| `experimental` | Early stage; intent is directional and may be reworked. |

## 5. Subsystem Index

Dependency tiers follow `docs/architecture.md` (tier 0 root → tier 11 demo). Note that
the public API export tiers in `gui_do/__init__.py` are a *different* grouping (consumer
convenience); do not confuse the two.

| Tier | System | Package | Prefix | Purpose (one line) |
| --- | --- | --- | --- | --- |
| 0 | Root API | `gui_do/` | `ROOT` | The single supported consumer surface: tiered re-exports, bootstrap entry points. |
| 1 | Events | `gui_do/events/` | `EVT` | Canonical event model, normalization from pygame, buses, input processing. |
| 1 | Data | `gui_do/data/` | `DATA` | Reactive values, observable collections, bindings, caches, selection. |
| 1 | Scheduling | `gui_do/scheduling/` | `SCH` | Timers, task scheduling, tweens, transitions, cooperative execution. |
| 2 | Graphics | `gui_do/graphics/` | `GFX` | Rendering support: draw contexts, assets, surfaces, effects, 2D scene graph. |
| 3 | Layout | `gui_do/layout/` | `LAY` | Two-pass layout engines: flex, grid, constraint, flow, dock, viewport. |
| 4 | Theme | `gui_do/theme/` | `THM` | Fonts, colors, design tokens, scoped theming, invalidation. |
| 5 | Focus | `gui_do/focus/` | `FOC` | Focus state, focus rings, scopes, keyboard navigation. |
| 6 | Actions | `gui_do/actions/` | `ACT` | Action registry, middleware, input maps, key chords. |
| 7 | Controls | `gui_do/controls/` | `CTL` | Reusable UI controls: input, display, data, composite, chrome, canvas. |
| 8 | Overlays | `gui_do/overlays/` | `OVL` | Transient UI: dialogs, toasts, menus, palette, drag-drop, popups. |
| 9 | App | `gui_do/app/` | `APP` | Runtime host: application coordinator, scenes, display, services. |
| 9 | Features | `gui_do/features/` | `FEAT` | Declarative runtime assembly: feature lifecycle, spec-driven composition. |
| 10 | Persistence | `gui_do/persistence/` | `PRS` | Settings, workspace state, scene snapshots, migration. |
| 10 | Accessibility | `gui_do/accessibility/` | `ACC` | Accessibility tree, roles, live announcements. |
| 10 | Telemetry | `gui_do/telemetry/` | `TEL` | Performance spans, samples, analysis. |
| 10 | Text | `gui_do/text/` | `TXT` | Text flow, formatting, search, localization. |
| 10 | Introspection | `gui_do/introspection/` | `INS` | Property registry/inspection, spatial index. |
| 10 | State | `gui_do/state/` | `STA` | State machines, routing, command history, app state store. |
| 10 | Audio | `gui_do/audio/` | `AUD` | Sound cues, banks, event-driven sound bus. |
| 10 | Forms | `gui_do/forms/` | `FRM` | Form models, schemas, validation, wizards, document model. |

## 6. Relationship to Existing Contract Documents

The existing docs stay authoritative for their scope; the intent layer cross-references
them instead of restating them.

| Existing doc | Pins down | Relationship to this layer |
| --- | --- | --- |
| `docs/public_api_spec.md` | Root import contract, per-scene facilities | `ROOT` and `FEAT` claims extend it; conflicts resolve in favor of `docs/public_api_spec.md` until this layer is ratified as superseding. |
| `docs/package_contracts.md` | Package contract content | Structural reference for this layer. |
| `docs/architecture.md` | Tier structure, subsystem purposes | Tier numbers in section 5 come from here. |
| `docs/architecture_boundary_spec.md` | Framework/demo boundary | `ROOT-001` and `MAP` claims restate the boundary normatively. |
| `docs/event_system_spec.md` | Normalized event model | `EVT` claims extend the event model with intent-level guarantees. |
| `docs/runtime_operating_contracts.md` | Numbered runtime guarantees/budgets | `APP`, `FEAT`, `SCH` claims reference its sections 1–6. |
| `docs/library_demo_separation_contract.md` | Framework vs demo roles | Scope boundary for the whole framework. |
| `docs/demo_feature_layout.md` | Demo folder standard | Consumer-side layout; not covered by this layer (demo is outside the package boundary). |
| `docs/unified_layout_spec.md` | Layout handler responsibilities | `LAY` claims implement and extend this spec normatively. |

## 7. How Agents Should Use This Layer

1. **Before changing a system**: read that system's intent document and its
   `Relationships` section; do not infer intent from the code alone.
2. **When code and claims conflict**: the claim wins. Either fix the code, or — if the
   claim is genuinely obsolete — amend the claim in the same change and record the
   reason in Development Notes.
3. **When writing tests**: derive test cases from claim IDs; a test SHOULD name the
   claims it verifies (in a docstring or comment).
4. **When adding a system**: create its intent document following the section 4 schema,
   add its prefix to section 3, and add it to the section 5 index before or alongside
   the code.
5. **Machine parsing**: claim lines match `^\- \*\*[A-Z0-9]+-[0-9]{3,}\*\*:` within a
   document; claim IDs are unique per document and globally unique via prefix.