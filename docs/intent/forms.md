# Forms — System Intent

| | |
| --- | --- |
| Package | `gui_do/forms/` |
| Tier | 10 (forms) |
| Claim prefix | `FRM` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §1–§3 |

## 1. Purpose

The forms system provides **validated form state**: reactive fields with sync/async validators,
cross-field validation, declarative schemas, multi-step wizards, and an editor-style document model.
Its intent is to let a form be declared once (fields, rules, dependencies) and reused across scenes
and features, with validation and dirty state handled consistently.

## 2. Scope & Boundaries

**In scope:**

- Field/model layer: `FormField`, `FormModel`, `FieldError`, `ValidationPolicy`.
- Schemas: `FormSchema`/`SchemaField` (declarative) and `FieldGraphSchema`/`SchemaFormRuntime`
  (dependency-aware runtime).
- Async validation: `AsyncFieldValidator`, `AsyncFormValidator`.
- Wizards: `WizardFlow`/`WizardStep`/`WizardHandle`.
- Documents: `DocumentModel`.

**Out of scope (owned elsewhere):**

- Form UI widgets → `controls/` (`CTL`). Undo/redo command stack → `state/` (`STA`).
- Observable primitives → `data/` (`DATA`).

## 3. Core Abstractions

- **FRM-001**: `FormField` SHALL be a single form field wrapping an `ObservableValue` with
  validators: `add_validator(rule)`, `validate()`, `commit()`, `reset()`, `errors`, `is_valid`,
  `is_dirty`.
- **FRM-002**: `FormModel` SHALL be a collection of `FormField` with cross-field validation:
  `add_field(name, initial_value)`, `field(name)`, `add_cross_validator(rule)`, `validate_all()`,
  `commit_all()`, `reset_all()`, `get_values()`, `get_errors()`.
- **FRM-003**: `FormSchema` SHALL be a declarative schema for reusable validated forms:
  `build_form()`, `validate_values(values)`, `defaults()`, `apply_to(form, values)`,
  `extract_from(form)`.
- **FRM-004**: `SchemaFormRuntime` SHALL manage field state, validation, and dependency evaluation
  for a `FieldGraphSchema`: `set_value(name, value)`, `blur(name)`, `validate_all()`,
  `is_visible(name)`, `on_change(callback)`, `values_snapshot`/`restore_values`.
- **FRM-005**: `AsyncFieldValidator` SHALL wrap a single `FormField` with sync + async validation:
  `validate_local()`, `update(dt_seconds)` (debounce), `dispose()`.
- **FRM-006**: `AsyncFormValidator` SHALL aggregate multiple `AsyncFieldValidator`: `update(dt)`,
  `is_valid`, `is_validating`, `validate_all_local()`, `dispose()`.
- **FRM-007**: `WizardFlow` SHALL coordinate a multi-step form wizard: `advance(data)` (validate and
  advance if valid), `back()`, `cancel()`, `handle() -> WizardHandle`, `progress`
  (`ObservableValue[float]`), `collected_data()`.
- **FRM-008**: `DocumentModel` SHALL be a generic document state container for editor-style apps:
  `is_dirty`, `set_content`, `mark_saved`, `save`/`load` (`DocumentSaver`/`DocumentLoader`),
  `snapshot`/`restore`, `bind_history(CommandHistory)`.
- **FRM-009**: `ValidationPolicy` SHALL control *when* field validation is triggered (e.g. on
  change, on blur, on submit).

## 4. Operations

- **FRM-020**: `FormModel.add_field(name, initial_value, validators)` SHALL create, register, and
  return a new `FormField`.
- **FRM-021**: `FormModel.validate_all()` SHALL validate every field and run cross validators,
  returning `True` when all pass.
- **FRM-022**: `FormField.validate()` SHALL run all validators against the current value and return
  `True` when valid.
- **FRM-023**: `SchemaFormRuntime.set_value(name, value)` SHALL update the value then update
  visibility and maybe validate; `blur(name)` SHALL trigger validation if `ValidationPolicy` says so.
- **FRM-024**: `WizardFlow.advance(data)` SHALL validate `data` and advance if valid; `back()` SHALL
  move to the previous step; `handle()` SHALL return a cancellable `WizardHandle`.
- **FRM-025**: `DocumentModel.save(path, saver)`/`load(path, loader)` SHALL persist/restore document
  content; `mark_saved` SHALL clear the dirty flag.
- **FRM-026**: `AsyncFieldValidator.update(dt_seconds)` SHALL advance the debounce timer and collect
  async results; `dispose()` SHALL unsubscribe from the field.

## 5. Invariants

- **FRM-040**: `FormField` SHALL wrap an `ObservableValue` (reactive); error-list changes SHALL be
  observable (`on_errors_changed`).
- **FRM-041**: `FormModel` cross-field validators SHALL receive the whole model and return a list of
  `FieldError` or `None`.
- **FRM-042**: `AsyncFieldValidator` in-flight threads SHALL be daemon threads (never block shutdown).
- **FRM-043**: `WizardFlow.progress` SHALL be an `ObservableValue[float]` in `[0.0, 1.0]` tracking
  completion.
- **FRM-044**: `DocumentModel.bind_history` SHALL subscribe to a `CommandHistory` so commands
  auto-mark the document dirty.
- **FRM-045**: `SchemaFormRuntime.restore_values` SHALL set multiple field values at once and
  bypass the on-change policy.

## 6. Relationships

- **FRM-050**: `forms` SHALL depend on `data` (`ObservableValue`, `CommandHistory`) and `theme`.
  It SHALL NOT import `app/` or `features/`.
- **FRM-051**: Consumed by `controls` (form widgets), `features` (form-based features), and `app`.
- **FRM-052**: `forms` provides validated form state that controls and features consume.

## 7. Development Notes

- There are two schema systems: `FormSchema` (declarative, reusable) and `FieldGraphSchema`/
  `SchemaFormRuntime` (dependency-aware runtime). Clarify their relationship — is one intended to
  supersede the other, or do they serve different needs?
- `DocumentModel` overlaps `persistence/` `WorkspaceState`/`SceneSnapshot`; clarify document-level
  vs workspace-level persistence.
- `AsyncFieldValidator` uses threads (daemon); confirm this is consistent with the scheduling model
  (cooperative vs threaded) and does not fight `scheduling/`.
- `ValidationPolicy` timing semantics (on-change vs on-blur vs on-submit) should be pinned down per
  field once the intent is settled.