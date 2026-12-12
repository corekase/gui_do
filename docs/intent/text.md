# Text — System Intent

| | |
| --- | --- |
| Package | `gui_do/text/` |
| Tier | 10 (text) |
| Claim prefix | `TXT` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §4 |

## 1. Purpose

The text system provides **text infrastructure**: multi-locale localisation with reactive locale
switching, a word-wrapping paragraph layout engine for mixed-style spans, pluggable text-input
formatters (numeric, masked patterns), and a plain-text/regex search-and-replace engine. Its intent
is to give controls and features one place for translated strings, rich text layout, input
normalisation, and text search.

## 2. Scope & Boundaries

**In scope:**

- Localisation: `LocaleRegistry`, `StringTable`.
- Rich text: `TextFlow`, `TextSpan`.
- Input formatting: `TextFormatter` (protocol), `NumericFormatter`, `PatternFormatter`,
  `FixedPatternFormatter`.
- Search: `TextSearcher`, `TextMatch`.

**Out of scope (owned elsewhere):**

- Text input widgets → `controls/` (`CTL`). Font loading → `graphics/`/`theme/`.
- Validation rules → `forms/` (`FRM`).

## 3. Core Abstractions

- **TXT-001**: `LocaleRegistry` SHALL be a multi-locale string look-up with reactive locale
  switching: `register(StringTable)`, `set_locale(locale_id)`, `active_locale()`, `t(key)`
  (translate with fallback), `has(key)`.
- **TXT-002**: `StringTable` SHALL be a flat key→text mapping for one locale: `get(key, fallback)`,
  `has(key)`, `keys()`.
- **TXT-003**: `TextFlow` SHALL be a word-wrapping paragraph layout engine for mixed-style spans:
  `set_content(spans: TextSpan)`, `layout(theme)` (word-wrap using font metrics),
  `render(surface, x, y)`, `width`/`height`.
- **TXT-004**: `TextFormatter` SHALL be the protocol for pluggable text-input formatters:
  `format(raw) -> display`, `parse(display) -> raw`, `validate(raw)`,
  `adjust_cursor(raw, cursor, inserted)`.
- **TXT-005**: `NumericFormatter` SHALL format numeric text (integer or float) with optional
  validation bounds; `create_text_input` SHALL create a `TextInputControl` with submit-time numeric
  normalisation.
- **TXT-006**: `PatternFormatter` SHALL format text using a positional mask with `#` digit
  placeholders; `FixedPatternFormatter` SHALL require all digit slots to be filled.
- **TXT-007**: `TextSearcher` SHALL be a plain-text and regex search/replace engine: `find_all`,
  `find_next`, `find_prev`, `replace`, `replace_all`, `highlight_spans` (TextSpan-style dicts).

## 4. Operations

- **TXT-020**: `LocaleRegistry.t(key, locale, fallback)` SHALL return the translated string for
  `key` in the given (or active) locale, falling back when absent.
- **TXT-021**: `LocaleRegistry.set_locale(locale_id)` SHALL switch the active locale and notify all
  subscribers (reactive — UI re-renders on locale change).
- **TXT-022**: `TextFlow.layout(theme)` SHALL compute word-wrap layout using font metrics from
  `theme`; `render(surface, x, y)` SHALL blit the laid-out text onto `surface`.
- **TXT-023**: `TextSearcher.find_all(query)` SHALL return all non-overlapping matches;
  `find_next`/`find_prev` SHALL navigate matches from a position.
- **TXT-024**: `NumericFormatter.create_text_input`/`PatternFormatter.create_text_input` SHALL create
  a `TextInputControl` with submit-time normalisation.

## 5. Invariants

- **TXT-040**: `LocaleRegistry` locale switching SHALL be reactive (notify subscribers) so UI
  re-renders on locale change.
- **TXT-041**: `TextFormatter.format`/`parse` SHALL round-trip (`parse(format(raw)) == raw` for
  valid `raw`).
- **TXT-042**: `PatternFormatter` SHALL use `#` as the digit placeholder and insert mask literals as
  needed.
- **TXT-043**: `TextSearcher` SHALL support both plain-text and regex search (a `use_regex` flag).
- **TXT-044**: `TextFlow` SHALL re-layout on `set_content` and on width change (mark dirty).

## 6. Relationships

- **TXT-050**: `text` SHALL depend on `graphics` (font metrics, `Surface`), `theme` (`ColorTheme` for
  `TextFlow.layout`), and reference `controls` (`TextInputControl` for formatters). It SHALL NOT
  import `app/` or `features/`.
- **TXT-051**: Consumed by `controls` (text widgets use `TextFormatter`), `theme` (font metrics),
  and `overlays` (tooltips with text).
- **TXT-052**: `text` provides localisation, text layout, input formatting, and search that controls
  and features consume.

## 7. Development Notes

- `TextFormatter.create_text_input` couples text formatters to `controls` (`TextInputControl`);
  confirm the dependency direction — `text` → `controls` is acceptable, but check whether
  `controls` → `text` for base formatters creates a cycle.
- `NumericFormatter`/`PatternFormatter.create_text_input` — confirm these are the canonical way to
  create formatted inputs, or whether there is a control-level API.
- `LocaleRegistry` reactive switching — confirm it integrates with theme/control re-rendering
  (invalidation) so a locale change actually repaints translated strings.
- `TextSearcher.highlight_spans` returns TextSpan-style dicts for `TextFlow`; confirm the integration
  between search and rich-text rendering.