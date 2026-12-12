## Summary

What does this change and why?

## Checklist

- [ ] `python -m unittest discover -s tests` passes (headless env vars set — see `make test`)
- [ ] Contract subset passes if any `docs/*.md` file changed (`make test-contracts`)
- [ ] No hand edits to generated docs (README.md, TUTORIAL.md, MANUAL.md — regenerate via `.github/skills/guide` / `manual`)
- [ ] Framework code does not import `demo_features/` (boundary contract)
- [ ] Public API changes are named root exports per `docs/public_api_spec.md`
- [ ] New demo features follow `docs/demo_feature_layout.md`

## Contract docs touched

List any `docs/*.md` files changed, or "none".