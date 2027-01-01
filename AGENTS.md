# AGENTS.md

Orientation for coding agents working in this repository. Read this before changing anything.

## What this is

`gui_do` is an architecture-first pygame GUI framework: declarative runtime assembly, scene isolation, and composable Features. The repository combines four things — the framework package, a runnable demo application, machine-validated contract docs, and a unittest suite that pins runtime behavior.

## Repository map

| Path | Role |
| --- | --- |
| `gui_do/` | Framework runtime (pygame). Tiered subsystem packages; the root `__init__.py` is the public API surface. |
| `features/` | Demo application — consumer code, outside the package boundary. |
| `Bootstrap.py` | Runnable demo entrypoint. |
| `docs/` | Contract documents; several are machine-validated by tests. |
| `tests/` | ~210 test modules, ~4.9k tests, `unittest.TestCase` style. |
| `.github/skills/` | Agent programs for large operations (see below). |
| `.github/workflows/unittest.yml` | CI: Ubuntu + Windows, Python 3.11/3.12. |
| `.github/workflows/lint.yml` | CI: `ruff check .` (pinned ruff version, matches `make lint`). |
| `.github/workflows/typecheck.yml` | CI: mypy regression gates (pinned type-check env; blocks new errors against committed baselines). |
| `tools/` | Developer scripts: mypy regression gates + committed error-count baselines. |
| `scripts/verify_docs_examples.py` | Docs-example validator (fenced-block parse + root-export checks); referenced by the manual/guide generator completion gates. |

## Hard boundaries (test-enforced)

1. **Framework never imports the demo.** `gui_do/` must not import `features/` — enforced by `tests/test_boundary_contracts.py`.
2. **Public API is root-only named imports.** Consumer code imports from the `gui_do` root (`from gui_do import ...`); no star imports, no reaching into `gui_do.*` internals. Contract: `docs/public_api_spec.md`.
3. **Demo layout standard.** One folder per feature/scene with a clean `__init__.py` export surface, `*_feature.py` + `*_specs.py` modules, and bootstrap wiring only in `features/config.py`. Contract: `docs/demo_feature_layout.md`.
4. **Tier structure.** Subsystem packages are tiered (root → events/data/scheduling → graphics → layout → theme → focus → actions → controls → overlays → app/features → specialized). See `docs/architecture.md` before placing a new module.

## Resolution independence and graphics wrappers (mandatory)

When creating or modifying controls, presenters, features, or any graphical
element, coordinate conversion goes through the resolution-independence
authorities — never by hand:

- **Direct drawing** goes through `VirtualCanvas` (`gui_do/graphics/virtual_canvas.py`):
  pygame-style methods take **virtual** destinations and resolve widths/radii
  through the profile; source surfaces (fonts, factory bitmaps) are already
  physical, and `blit`'s `area` indexes the source in source pixels. Never call
  `pygame.draw.*` with hand-scaled coordinates. Reference consumer:
  `features/moving_shapes/moving_shapes_backdrop_feature.py`.
- **Canvas widgets** draw in `CanvasControl`'s logical (virtual) space: author in
  virtual units, read `logical_size` after mount, convert physical deltas/points
  with `delta_to_logical` / `local_to_logical`, and pin with `set_logical_size`
  when the window's virtual size can change at runtime. Reference consumer:
  `features/life/life_presenter.py`.
- **Geometry conversion**: `gui_do/app/virtual_resolution.py` —
  `virtual_resolution_for(owner)` plus the resolvers `resolve_virtual_size/point/metric/offset`
  (metric floors at 1 physical pixel; offset does not). Per-feature authoring
  references are declared on `AnchoredWindowSpec.virtual_resolution`; presenters
  resolve through the window's own profile, not the host's.
- **Pixel metrics**: the theme graphics-factory channel — `resolve_design_size(theme, pixels)`
  for drawn sizes, `draw_ratio(theme)` for hairlines/insets,
  `FontManager.display_scale` / `ColorTheme.display_scale` for fonts. Spec
  constants (`*_specs.py`) and control APIs stay **design-valued**; the
  control/builder resolves exactly once at draw/build time. Font sizes are
  design-valued too — never pre-resolve them into `font_size`.
- **Hit paths mirror the draw projection**: thread `theme` through forwarding
  loops and hit helpers; a hit rect built from raw design constants while paint
  draws resolved geometry is the same defect class.
- Window render zoom is a separate composing mechanism
  (`gui_do/app/view_transform.py`; see *Fixes belong in the control* below).
  Display scale and zoom compose through the theme/factory scale channels —
  apply each exactly once.

After any graphical change, grep `features/` for hand-scaled math (`scale_factor`,
manual `* scale`) or control-internal access — it should return nothing. Key
tests: `tests/test_virtual_resolution.py`, `test_virtual_canvas.py`,
`test_screen_setup.py`, `test_life_resolution_independence.py`,
`test_feature_virtual_resolution.py`, `test_spec_geometry_resolution.py`,
`test_control_display_scaling.py`.

## Contract-first docs

`docs/*.md` files are not passive prose — tests parse them. **If you edit a contract doc, run the contract subset (below) before committing.**

| Document | Pins down | Enforcing tests |
| --- | --- | --- |
| `public_api_spec.md` | Root import contract | `test_public_api_docs_contracts.py`, `test_public_api_exports` |
| `package_contracts.md` | Package contract content | `test_package_contracts_docs.py`, `test_package_contracts_public_api.py` |
| `runtime_operating_contracts.md` | Numbered sections 1–6 (guarantees, safety rails, determinism, budgets) | `test_runtime_operating_contracts.py`, `test_contract_docs_helpers.py` |
| `architecture_boundary_spec.md`, `event_system_spec.md`, `library_demo_separation_contract.md` | Boundary and section structure | `test_package_contracts_docs.py` |
| Contract catalog + command parity | Cross-doc consistency | `test_contract_catalog_consistency.py`, `test_contract_command_parity.py` |

The `docs/intent/` directory is a separate, newer system-level map: the **normative source of truth** for system *intent*, with stable claim IDs (schema and conventions in `docs/intent/index.md`). It is not yet enforced by the unittest suite; after editing anything under `docs/intent/`, run `python docs/intent/audit.py` (documentation and check list in `docs/intent/audit.md`).

## Verification

Requirements: Python >= 3.11, `pygame-ce>=2.0`, `numpy>=1.24`, `coverage`. The suite is `unittest`-based end to end: CI, the Makefile, and the contract docs all use unittest invocation forms; pytest is not part of the toolchain.

```bash
# One-time editable install (intentionally --no-deps; install deps manually)
python -m pip install -e . --no-deps

# Headless pygame: always set these when running tests
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1

# Full suite (~4.9k tests, runs in seconds)
python -m unittest discover -s tests

# Lint (pinned ruff ruleset; CI enforces the same command)
ruff check .

# Typecheck (mypy scoped to gui_do via pyproject; requires mypy installed)
mypy

# Typecheck regression gates (gui_do + demo counts vs committed baselines; CI enforces).
# Needs a python with mypy installed; baselines are valid for the pinned env only.
python tools/typecheck_gate.py

# Coverage
python -m coverage run --rcfile=.coveragerc -m unittest discover -s tests
python -m coverage report -m

# Fast contract subset (what CI runs first)
python -m unittest tests.test_boundary_contracts tests.test_public_api_exports \
  tests.test_mandel_event_schema_exports tests.test_public_api_docs_contracts \
  tests.test_architecture_boundary_docs_contracts tests.test_contract_command_parity \
  tests.test_package_contracts_public_api tests.test_package_contracts_docs \
  tests.test_contract_docs_helpers tests.test_core_only_bootstrap_contracts \
  tests.test_contract_catalog_consistency

# Intent-layer consistency audit (docs/intent/ is the normative source of truth)
python docs/intent/audit.py
```

If `import pygame` fails, dependencies are missing — this repo intentionally does not auto-resolve them (Windows binary dependency issues). Check `python -c "import pygame"` before assuming the environment is ready; a venv without `--system-site-packages` will not see user-site installs.

## Versioning

`gui_do/_version.py` is the single source of truth; `pyproject.toml` reads the version dynamically from it.

The value there is the maintainer's own release control: it anticipates the next release (`0.1.7` is the working version; `0.1.6` is the latest tag). The maintainer edits it manually and creates release tags themselves — bare-number tags (`0.0.2`–`0.1.6`), the old `0.0.1` series used `v`-prefixed tags (`v0.0.1`–`v0.0.1v`). **Do not bump versions or create release tags unless explicitly asked.** An untagged current version is normal, not a gap.

## Generated docs — regenerate, do not hand-edit

`README.md` + `TUTORIAL.md` are maintained by the `guide` skill; `MANUAL.md` by the `manual` skill. These are discovery-based generators that read the live codebase. If docs need to change, run the matching skill (explicit invocation — see below) or ask the user; small hand edits risk drifting from generator output. Both generator programs gate completion on `scripts/verify_docs_examples.py` (fenced-example resolution against `gui_do.__all__`); run it after editing prose inside the existing shape.

## Agent skills (`.github/skills/`)

Large operations have dedicated agent programs. All are `disable-model-invocation: true` — invoke them explicitly, and run them sequentially (each skill states its own phase rules):

| Skill | Purpose |
| --- | --- |
| `guide` | Regenerate README.md + TUTORIAL.md from repo state |
| `manual` | Regenerate MANUAL.md |
| `hierarchy` | Library reorganization/refactor pipeline (module splits, relative imports) |
| `cruft` | Evidence-first dead-code removal |
| `demodeploy` | Discover controls/systems and integrate them into the demo showcase |
| `optimize` | Performance + resource-efficiency pass |
| `oracle` | Roadmap analysis of next systems to build |
| `gui-coordinate-spaces` | Diagnose geometry that breaks under render zoom or window animation (design vs painted frame); frame checklist + symptom lookup |

## Code conventions

- Full type annotations everywhere (`-> None` on every function); the package is typed and ships a `py.typed` marker.
- Relative imports within `gui_do/` (a few pre-existing absolute-import exceptions remain).
- Tests: `unittest.TestCase`, `tests/test_*.py`, no pytest-specific features.
- Ruff is configured in pyproject.toml (`[tool.ruff]` line-length 100, target py311). `[tool.ruff.lint]` pins an explicit `select` list (E, W, F, UP, B, SIM, C4, PERF, RUF) so results are deterministic across ruff releases, plus a documented `ignore` list (F401 tier re-exports, I001/I002 comment-banded imports, E501 historical overflow, E402 path setup, SIM105 best-effort except, RUF001–003 deliberate unicode, B905 zip semantics, B009/B010 literal-name getattr/setattr for `host: object` dynamic host access, UP042 (str, Enum) mixins). `make lint` runs it and CI enforces it (`.github/workflows/lint.yml`, ruff version pinned). mypy is configured (`[tool.mypy]`, scoped to `gui_do`, default non-strict mode so intentional duck-typing is not fought); `make typecheck` runs it (requires mypy installed). CI enforces regression gates (`.github/workflows/typecheck.yml`): `tools/typecheck_gate.py` runs two scoped checks — standard mypy over `gui_do` (baseline `tools/typecheck_baseline.txt`) and `--disallow-untyped-defs` over `features/` + `Bootstrap.py` (baseline `tools/typecheck_features_baseline.txt`) — failing only when a count rises above its baseline, in a pinned type-check environment (mypy==2.5.0, pygame-ce==2.5.8, numpy==2.6.0); legacy debt is tracked, new errors are blocked. black is not configured.

### Theme typing: the `Theme` protocol

Draw/handoff signatures annotate the **`Theme` protocol**
(`gui_do/theme/color_theme.py`), not the concrete `ColorTheme`. The protocol is
the structural contract every theme-like object satisfies: the seven palette
properties, `fonts: FontFacade`, `graphics_factory`, `render_text`, and
`scaled(scale) -> Theme`. Both `ColorTheme` and `ScaledThemeView` (the
duck-typed render-zoom proxy that delegates through `__getattr__` and swaps
only the graphics factory) satisfy it structurally, so scaled-view handoffs
type-check without casts or `# type: ignore[arg-type]` escapes.

Rules:

- Annotate theme parameters/returns as `Theme` (or `Theme | None` where the
  scene theme may be absent); reserve `ColorTheme` for the concrete class
  itself (construction sites, `factory_for`/`fonts_for` plumbing).
- New theme-like objects must satisfy `Theme` structurally. Do not add
  duck-typed proxies that need `# type: ignore[arg-type]` at handoff sites,
  and do **not** widen the typecheck baselines to absorb theme-typing errors.
- `FontFacade` (same module) is the structural contract for `theme.fonts`:
  `revision`, `font_instance`, `scaled_size`, `has_role`, `register_role`,
  `get_font`, `render_text`, `render_text_with_shadow`.
- Members outside the protocol (`factory_for`, `fonts_for`, `display_scale`,
  `background_bitmap`, `text_scale`) are optional extensions: call sites that
  need them duck-type via `getattr`; they are not part of the handoff contract.

### Fixes belong in the control, not in the feature

A defect exposed by consumer code — demo or otherwise — is fixed **in `gui_do.controls`
(or whichever package owns the responsibility) in the general case**, then consumed by the
feature. Never compensate for a control's geometry, scale math or hit-testing in `features`.

- The feature may choose **what** to lay out (which rows, their content, their slots) and may
  call public APIs. It may not read a control's private state (`obj._bar_width`), hardcode an
  offset that mirrors the control's internal layout (`rect.height - 26`), or pre-convert
  coordinates the control should convert.
- If a feature needs a capability the control lacks, add the smallest public API to the control
  (`ScrollViewControl.viewport_rect()`, `set_child_content_rect()`, `ExpanderControl.body_rect()`
  / `layout_children()`) rather than reaching around it.
- Scaling and space conversion go through the authorities only:
  `gui_do/app/view_transform.py` for window-zoom coordinates, the theme's graphics
  factory (`resolve_design_size`) for pixel metrics, and the `VirtualResolution`
  resolvers for display-scale geometry (see *Resolution independence and graphics
  wrappers* above). A control resolves them; a feature never applies a zoom factor
  by hand.
- Verify the general fix at the control level first (its `tests/test_control_scaling_*` module +
  the full suite), and grep `features` for control-internal access afterwards — it should
  return nothing.

Rationale: a workaround in a feature fixes one call site and silently leaves every other
consumer broken, and the next consumer copies the workaround. This session produced several
examples of the same defect class recurring one layer down (scrollbar width → clip rect →
thumb proportion; dropdown popup → menu flyout → inspector scrollbar) — each time the durable
fix was in the control.