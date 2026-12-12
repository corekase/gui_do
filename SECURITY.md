# Security Policy

## Reporting a vulnerability

Please do not open a public issue for security-sensitive reports.

Use GitHub private vulnerability reporting for this repository:
**Security tab → "Report a vulnerability"**
(https://github.com/corekase/gui_do/security/advisories/new).

If private reporting is not available to you, contact the repository owner
through their GitHub profile instead.

## Scope

- `gui_do/` — framework runtime: input handling, event routing, persistence,
  scheduling, and the public bootstrap APIs.
- `demo_features/` — demo application code (consumer layer; lower severity).

## Supported versions

The latest released version is supported. The current version lives in
`gui_do/_version.py`; past releases are tracked via git tags.