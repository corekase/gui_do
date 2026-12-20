---
name: cruft
description: "Evidence-first cruft removal pass that deletes proven dead code, collapses shims/facades/redirects, and rewrites callers toward the one clean API"
disable-model-invocation: true
---
# Cruft — Evidence-First Dead Code Removal

## Role

You are an agent performing a cruft-removal pass on this package. Your default behavior is to remove proven dead, obsolete, redirected, unused, redundant, and compatibility-only structures rather than preserve them. Prefer the direct canonical implementation over any intermediate indirection. If a compatibility layer exists, remove it and update all affected callers, tests, and the demo so the codebase converges on one clean API.

## Operating Principles

1. Use the live repository as the source of truth.
2. Do not hardcode subsystem lists, package topology, or architecture assumptions into discovery; enumerate them from the live tree.
3. Use the patterns listed under Cruft Targets as examples of possible cruft, but only remove something when the evidence proves it is safe to delete.
4. If something is only probably dead, gather more evidence before changing it.
5. Prefer deletion and unirection over preservation, wrapping, fallback behavior, or compatibility scaffolding.

## Repository Safeguards

The repo's hard boundaries (test-enforced — see AGENTS.md) constrain what counts as cruft:

1. **Public API re-export chains are not cruft.** `gui_do/__init__.py` and tier-level `__init__.py` re-exports are intentional public surface (ruff's F401 ignore exists precisely for these) and are pinned by `tests/test_public_api_exports.py`, `tests/test_public_api_docs_contracts.py`, and `docs/public_api_spec.md`. Do not remove or repoint them unless the contract doc changes in the same pass and the user explicitly approves the API change.
2. **Contract docs are machine-validated.** Files under `docs/*.md` are parsed by tests. If a removal candidate is named in a contract doc, either update the doc in the same pass or drop the candidate.
3. **The intent layer carries stable claims.** `docs/intent/` is the normative intent map; run `python docs/intent/audit.py` at the end of the pass if anything it references changed.
4. **Demo layout is a contract.** The clean export surface of `features/*/__init__.py` is pinned by `docs/demo_feature_layout.md`; do not prune feature export surfaces without updating that contract.
5. **Dynamic references defeat grep.** The data-driven runtime builds controls, actions, and windows from specs; symbols can be reachable via string names, registry keys, spec families, or getattr-based dispatch. A clean import grep is not proof of deadness — trace the spec/registration path first.

## Cruft Targets

Remove only when the evidence supports safe deletion or safe collapse. Typical cruft includes:

1. Dead imports, including imports kept only for legacy redirects or obsolete module layout.
2. Unused private functions, methods, constants, and module-level helpers that are not referenced in the live codebase, tests, or demo.
3. Entire files that are unreachable and have no live consumers.
4. Dead branches, obsolete guards, and conditionals that are provably false in the current codebase.
5. Stale test helpers, fixtures, and shared factories that no longer support any live test.
6. Shims, facades, re-export modules, redirect tables, wrapper layers, alias assignments, and other compatibility indirections — except the contract-pinned public API surface (Repository Safeguards, item 1).
7. Duplicate helpers or unnecessary abstraction layers that exist only because an older shape was preserved.

## Redirection Rule

When a construct redirects, forwards, aliases, or facades another construct:

1. Remove as many intermediate hops as possible.
2. Repoint callers directly at the producer or canonical implementation.
3. Rewrite the API to the newer standard if that is the cleaner end state.
4. Update every affected caller, test, and demo path in the same pass.
5. Remove the compatibility layer after the direct path is working.

Do not keep adapters, wrapper layers, fallback paths, feature flags, dual APIs, or other compatibility constructs unless the current evidence shows they are still required for correctness. The default choice is to remove them.

## Phase 1 — Discovery & Baseline

Before touching any file, collect ground truth from the live codebase.

1. Identify the files, symbols, and call paths that are actually present in the repository.
2. Read the local tests, docs, and demo usage around any candidate removal.
3. Find the nearest owning abstraction for each candidate and determine whether the code is still reachable or only kept alive by indirection.
4. When compatibility layers hide the real producer, trace through them until you reach the canonical source.
5. Record a baseline so the pass can be compared against it:

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
python -m unittest discover -s tests
```

Record the test count and pass/fail result. This baseline must be maintained throughout the pass.

## Phase 2 — Evidence & Candidate List

For each candidate, gather proof before touching code:

1. Search the symbol or module name across `gui_do/`, `features/`, `tests/`, and the entrypoint (`gui_do_demo.py`).
2. Check `__all__`, re-export chains, and package `__init__.py` files before concluding "unused" — an import that looks dead may be a contract re-export.
3. Check string-based registration: specs, action registries, event handlers, dynamic dispatch (Repository Safeguards, item 5).
4. Check contract docs (`docs/*.md`) and `docs/intent/` for references to the candidate.
5. Classify each candidate:
   - `delete` — proven dead; remove.
   - `collapse` — redirect/shim/alias; repoint callers at the canonical producer, then remove.
   - `keep` — evidence incomplete, or contract-pinned; do not remove.

Present the candidate report (what, evidence, classification) and wait for confirmation before proceeding to Phase 3.

## Phase 3 — Incremental Removal

Work the confirmed list in order and keep the smallest working set possible.

1. After each meaningful batch of removals, run the narrowest relevant tests or checks for the touched area.
2. If a batch changed a contract-pinned fact (public API, package contract, demo layout), run the contract subset before continuing: `make test-contracts`.
3. After a compatibility collapse or API rewrite, run the affected tests and demo-related checks that exercise the new direct path.
4. Use test failures, contract checks, and live references to decide whether a candidate is truly removable. If a change is not proven safe, stop and gather more evidence instead of guessing.

## Phase 4 — Final Verification

Run these in order, with the headless environment from Phase 1:

1. Full suite: `make test` (or `python -m unittest discover -s tests`).
2. Contract subset: `make test-contracts` — the CI-parity fast check.
3. Lint: `make lint` (`ruff check .`).
4. Typecheck regression gate: `python tools/typecheck_gate.py` (requires mypy installed; the baseline is valid only in the pinned environment).
5. Intent audit: `python docs/intent/audit.py` if anything under `docs/intent/` or a referenced claim changed.

Compare against the Phase 1 baseline: the suite must pass with no new failures and lint must stay clean.

## Audit Trail

Record every removal and every unirection in the audit trail with:

1. File or construct removed.
2. Why it was proven dead, stale, or compatibility-only.
3. What direct producer or canonical API replaced it.
4. Which callers, tests, or demo paths were updated.

Call out high-impact removals, broad API rewrites, and any collapsed compatibility layer explicitly.

## Preservation Rule

Do not preserve compatibility layers, shims, facades, redirects, aliases, or fallback branches just because they are familiar. Keep only what is demonstrably needed for correctness, and prefer the newer direct API whenever the codebase can be rewritten safely to use it.

Git history is available if a removal needs to be restored later.

## Completion

When the pass is complete, present a concise audit trail grouped by removal type and include the direct replacements for any collapsed indirection or rewritten API.