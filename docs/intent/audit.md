# Intent Layer Audit

`audit.py` is the consistency checker for this directory (`docs/intent/`). The intent layer is
the **normative source of truth** for what the gui_do systems are supposed to do (see
`index.md` section 1); this script keeps the layer internally consistent so claims, tiers, and
index tables cannot drift apart.

This is documentation-layer tooling, **not** a framework contract test: it verifies the docs
agree with each other and with `docs/architecture.md` — not that the code satisfies them.
Code-level verification remains the unittest suite's job (`python -m unittest discover -s tests`).

## Running

```bash
python docs/intent/audit.py        # works from any cwd
python docs/intent/audit.py -v     # also print per-doc claim counts
```

Standard library only — no pygame, no virtualenv required. Exit code 0 = pass, 1 = problems
(printed). Run it after any edit to `docs/intent/` and before committing doc changes.

## What it checks

1. **File set** — `docs/intent/` contains exactly `index.md`, `root_api.md`, `audit.md`, and
   one doc per gui_do subsystem listed in `docs/architecture.md` (subsystem tiers 1–10).
   Unexpected or missing files are reported.
2. **Section schema** — every subsystem/root doc uses the canonical seven-section structure
   defined in `index.md` section 4 (Purpose → Development Notes).
3. **Claim grammar** — every claim is a bullet of the form ``- **PREFIX-NNN**:``:
   - ids are unique within a doc,
   - each doc uses exactly one prefix,
   - the prefix matches the doc's row in the `index.md` section 3 table.
4. **Tiers** — each doc's `| Tier |` metadata matches the package's tier in
   `docs/architecture.md`, **parsed live** (architecture.md is the source of truth; the script
   hardcodes no tiers). `root_api.md` is exempt (its tier is `n/a`).
5. **Index tables** — the `index.md` section 3 prefix table has a row for every doc and no
   orphan rows; the section 5 tier table agrees with `architecture.md` and the section 3
   prefixes for every subsystem.

## Fixing failures

Each reported problem names the file and the check. Typical fixes:

- **Missing section** — add the canonical heading from `index.md` section 4; keep existing
  content, rename headings rather than restructuring.
- **Duplicate or mixed claim ids** — renumber the duplicates into an unused block; never reuse
  a retired id (`index.md` section 3).
- **Prefix or tier mismatch** — the doc or an index table is stale; fix the doc side to match
  `index.md` / `architecture.md`, unless the index is genuinely wrong.
- **Missing or unexpected file** — a new subsystem doc must be registered in both `index.md`
  tables; a doc for a removed subsystem should be deleted.

## Adding a subsystem doc

1. Write the doc following the `index.md` section 4 schema, with a unique claim prefix.
2. Register it in the `index.md` section 3 prefix table and section 5 tier table.
3. Ensure the package appears in the `docs/architecture.md` tier list — the audit derives the
   expected doc set from there (gui_do subsystem tiers 1–10; tier 11 is the demo app, outside
   the package).
4. Run `python docs/intent/audit.py` — it should pass with the new doc included.

## Design notes

- `docs/architecture.md` is parsed live for the tier map, so tier moves there propagate to the
  audit automatically. If a new tier is ever added *inside* `gui_do`, extend `SUBSYSTEM_TIERS`
  in `audit.py`.
- The script is deliberately **not** part of the unittest suite (yet). Wiring it in as a
  `tests/test_intent_docs_audit.py` wrapper is a small change if CI enforcement is wanted.
- `audit.md` and `audit.py` are the only non-intent files in this directory; the audit
  whitelists them via `NON_INTENT`.