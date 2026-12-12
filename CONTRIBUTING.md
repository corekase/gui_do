# Contributing to gui_do

Thanks for your interest. This repo is contract-first: the framework's public
surface and runtime guarantees are documented in `docs/` and validated by
tests. Read [AGENTS.md](AGENTS.md) first for the full orientation — it covers
the same ground contributors need.

## Development setup

Requires Python 3.11+.

```bash
python -m pip install -e . --no-deps
python -m pip install pygame numpy coverage
```

The editable install is intentionally `--no-deps`: dependency resolution is
manual because binary builds (pygame) are problematic on some platforms.
`make install` and `make deps` do the same two steps.

## Running tests

The test suite is `unittest`-based (~4.7k tests). pygame needs a headless
driver when no display is available:

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
python -m unittest discover -s tests
```

Or via make (Linux/macOS): `make test`, `make test-contracts`, `make coverage`.

## Rules that will get your PR blocked

1. **Boundary:** `gui_do/` must not import `demo_features/`; consumer code
   imports named exports from the `gui_do` root only (no star imports, no
   internal module imports).
2. **Contract docs:** `docs/*.md` files are parsed by tests. If you change
   one, run `make test-contracts` — CI runs the same subset first.
3. **Generated docs:** README.md, TUTORIAL.md, and MANUAL.md are maintained by
   agent skills (`.github/skills/guide`, `.github/skills/manual`). Don't
   hand-edit them; request regeneration instead.
4. **Demo layout:** new demo features follow `docs/demo_feature_layout.md`
   (one folder per feature, `*_feature.py` + `*_specs.py` modules, bootstrap
   wiring only in `demo_features/demo_config.py`).

## Version bumps

`gui_do/_version.py` is the single source of truth for the version;
`pyproject.toml` reads it dynamically.

## Reporting bugs / requesting features

Use the GitHub issue templates. For security issues, see [SECURITY.md](SECURITY.md).