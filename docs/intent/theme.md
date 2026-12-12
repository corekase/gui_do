# Theme — System Intent

| | |
| --- | --- |
| Package | `gui_do/theme/` |
| Tier | 4 (theme) |
| Claim prefix | `THM` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/public_api_spec.md` (root surface) |

## 1. Purpose

The theme system owns **visual identity**: design tokens (semantic colors), named themes,
the classic `ColorTheme` palette, role-based font management, and scoped per-subtree token
overrides. Its intent is to make appearance data-driven and switchable: a control asks the
active theme for a token or a font role rather than hardcoding a color or typeface, and a
theme switch invalidates cached control rendering so everything re-renders consistently.

## 2. Scope & Boundaries

**In scope:**

- Design tokens: `DesignTokens` (semantic color tokens → sRGB tuples).
- Theme registry: `ThemeManager` (named themes, active theme, token resolution).
- Classic palette: `ColorTheme` (gui_do palette + text services).
- Fonts: `FontManager` (role-based registry/cache), `FontRoleRegistry` (cross-scene roles),
  `_FontInstance` (bound resolved font view), `FontRoleDef` (immutable role definition).
- Scoped overrides: `ScopedTheme` (subtree token overrides), `ScopedThemeManager` (push/pop
  scope stack).
- Invalidation: `ThemeInvalidationBus` (coordinates theme-switch cache invalidation).

**Out of scope (owned elsewhere):**

- Control layout and drawing logic → `controls/` + `layout/` + `graphics/`.
- Which theme is active per scene/window (policy) → `app/` / consumer code.
- Font file loading from disk → consumer/`persistence`.

## 3. Core Abstractions

- **THM-001**: `DesignTokens` SHALL be a named set of semantic color tokens resolved to
  sRGB RGB tuples (`get(token, fallback)`); tokens SHALL be settable and enumerable.
- **THM-002**: `ThemeManager` SHALL manage named themes and expose the active
  `DesignTokens`; `switch(theme_name)` SHALL activate a registered theme; `token(name)`
  SHALL resolve from the active theme with a fallback.
- **THM-003**: `ColorTheme` SHALL provide the classic gui_do palette and text services
  (`render_text` with role/size/color/shadow, `register_font_role`, `font_roles`,
  `background_bitmap`).
- **THM-004**: `FontManager` SHALL be a role-based font registry and cache:
  `register_role`/`get_font`/`font_instance`/`render_text`/`render_text_with_shadow`/
  `scaled_size`/`default_size`; `revision` SHALL change when roles change.
- **THM-005**: `FontRoleRegistry` SHALL be a cross-scene font-role registry: `define(...)`
  adds/replace role definitions; `apply(app, scene_name, names)` SHALL register them with a
  scene's `FontManager`.
- **THM-006**: `_FontInstance` SHALL be a bound view over a resolved role/font size with
  measurement helpers (`line_height`, `text_size`, `get_ascent`, `text_surface_size`) and
  `render(...)`.
- **THM-007**: `ScopedTheme` SHALL be a set of design-token overrides for a UI subtree with
  a parent chain; `resolve(token)` SHALL walk the scope chain, falling through to the
  parent.
- **THM-008**: `ScopedThemeManager` SHALL be a push/pop stack of `ScopedTheme`s; `resolve`
  SHALL resolve through the scope chain then the global base; `scope(...)` SHALL be a
  context manager for push/pop.
- **THM-009**: `ThemeInvalidationBus` SHALL coordinate theme-switch cache invalidation for
  all registered controls: `register(widget, invalidate_fn)`, and on theme switch each
  widget's `invalidate_fn` SHALL be called.

## 4. Operations

- **THM-020**: `DesignTokens.get(token, fallback)` SHALL return an sRGB tuple or the
  fallback; `set(...)` SHALL override/add; `token_names()` SHALL list; `from_dict(...)`
  SHALL construct from a plain dict; `copy(new_name)` SHALL duplicate.
- **THM-021**: `ThemeManager.register_theme(name, tokens)` SHALL register/replace;
  `switch(...)` SHALL activate; `get_theme`/`has_theme` SHALL query; `theme_names()` SHALL
  list (including built-ins).
- **THM-022**: `ColorTheme.render_text(text, role='body', size, color, shadow=True)` SHALL
  render text with the given role/size/color/shadow; `register_font_role(...)` SHALL
  create/update a role.
- **THM-023**: `FontManager.register_role(role_name, size, file_path/system_name, bold,
  italic)` SHALL create/update; `get_font(role_name, size)` SHALL return a font;
  `font_instance(...)` SHALL return a bound `_FontInstance`; `scaled_size(ratio)` SHALL
  return a pixel size derived from the default role size.
- **THM-024**: `FontRoleRegistry.apply(app, scene_name, names)` SHALL register all (or a
  named subset) defined roles with *app*; `role(name)` SHALL return a role after confirming
  it is defined; `defined_names()` SHALL list in definition order.
- **THM-025**: `ScopedTheme.set/remove/resolve(...)` SHALL manage per-scope overrides;
  `resolve` SHALL fall through to the parent; `to_dict()` SHALL return a copy of this
  scope's override map (parent not included); `copy(...)` SHALL duplicate.
- **THM-026**: `ScopedThemeManager.push/pop(...)` SHALL manage the scope stack;
  `active_scope`/`depth` SHALL query; `resolve(token, fallback)` SHALL resolve through the
  chain then the global base; `scope(...)` SHALL return a push/pop context manager.
- **THM-027**: `ThemeInvalidationBus.register(widget, invalidate_fn)` SHALL register a
  widget; `trigger_invalidation()` SHALL call each registered `invalidate_fn`;
  `set_screen_rect(rect)` SHALL set the rect used for full-screen dirty marking; `dispose()`
  SHALL unsubscribe and clear.

## 5. Invariants

- **THM-040**: Token resolution SHALL fall through the scope chain (innermost scope →
  parent → global base → fallback) and SHALL NOT skip levels.
- **THM-041**: A theme switch SHALL trigger cache invalidation of all registered controls
  (via `ThemeInvalidationBus`) so controls re-render with the new tokens.
- **THM-042**: Font role definitions (`FontRoleDef`) SHALL be immutable; changing a role
  SHALL create a new definition.
- **THM-043**: A font-role registry is per-scene; `FontRoleRegistry` SHALL bridge
  cross-scene role definitions into a scene's `FontManager`.
- **THM-044**: `ScopedTheme.to_dict()` SHALL NOT include the parent's overrides (scope-local
  only).

## 6. Relationships

- **THM-050**: `theme` SHALL depend on `pygame` and lower tiers; it SHALL NOT import from
  `controls/`, `app/`, `features/`, or `overlays/`.
- **THM-051**: Consumed by `controls` (`ColorTheme`, `FontManager`, `DesignTokens` for
  rendering), `app` (`ThemeManager`, `FontRoleRegistry.apply`), and `overlays`.
- **THM-052**: `ThemeInvalidationBus` connects `theme` → `controls` via a registration
  pattern (widgets register an invalidate callback); `theme` does not import `controls`.

## 7. Development Notes

- `ColorTheme.render_text` hardcodes shadow/shadow-offset defaults; shadow policy may belong
  in a design token rather than a signature default.
- `FontRoleRegistry.font_instance` deliberately does not provide a font instance (it points
  callers to `FontManager`); confirm the error/guidance is clear, since the method exists on
  the class but is a no-op/redirect.
- `ScopedThemeManager.resolve` uses a magic gray `(128,128,128)` fallback; consider a named
  fallback token or an explicit error instead.
- `ThemeInvalidationBus.set_screen_rect` (full-screen dirty marking) overlaps the
  `DirtyRegionTracker` concept in `graphics/`; verify the two are integrated rather than
  duplicated.