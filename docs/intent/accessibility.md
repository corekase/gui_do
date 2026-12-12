# Accessibility — System Intent

| | |
| --- | --- |
| Package | `gui_do/accessibility/` |
| Tier | 10 (specialized) |
| Claim prefix | `ACC` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §3 |

## 1. Purpose

The accessibility system provides a **WCAG-inspired semantic accessibility layer**: an accessibility
tree of semantic node descriptors that mirrors the UI, and a live-region announcement bus. Its intent
is to expose the GUI's semantics (roles, labels, values, live updates) so assistive technology — and
tests — can reason about the interface beyond raw pixels.

## 2. Scope & Boundaries

**In scope:**

- Semantic tree: `AccessibilityTree`, `AccessibilityNode`, `AccessibilityRole`, `LivePoliteness`.
- Announcements: `AccessibilityBus`, `AccessibilityAnnouncement`.

**Out of scope (owned elsewhere):**

- UI widgets → `controls/` (`CTL`). Feature accessibility hooks → `features/` (`FEAT`).
- Screen-reader integration lives outside the framework (consumers/OS).

## 3. Core Abstractions

- **ACC-001**: `AccessibilityRole` SHALL be a WCAG-inspired semantic role vocabulary for GUI nodes.
- **ACC-002**: `AccessibilityNode` SHALL be a semantic descriptor for a single interactive or
  informational UI node: `children()`, `parent()`, `ancestors()`, `get_value_text()`,
  `get_effective_label()` (own label, or the labelledby node's label).
- **ACC-003**: `AccessibilityTree` SHALL be the registry and traversal engine for
  `AccessibilityNode`: `register(node, parent)`, `unregister(node)`, `clear()`, `find_all(role, scope,
  enabled)`, `find_by_widget(widget)`, `find_first(role, label)`, `snapshot()` (serialisable for tests).
- **ACC-004**: `AccessibilityBus` SHALL collect and dispatch live-region announcements: `announce(message,
  politeness)`, `consume_announcements()` (FIFO), `subscribe(callback)` (synchronous), `pending_count()`.
- **ACC-005**: `LivePoliteness` SHALL express the urgency of a live-region announcement (e.g. polite
  vs assertive).

## 4. Operations

- **ACC-020**: `AccessibilityTree.register(node, parent)` SHALL register a node in the tree,
  optionally as a child of `parent`.
- **ACC-021**: `AccessibilityTree.find_all(role, scope, enabled)` SHALL return all nodes matching the
  filters; `find_by_widget(widget)` SHALL return the node associated with a widget.
- **ACC-022**: `AccessibilityBus.announce(message, politeness)` SHALL queue an announcement;
  `consume_announcements()` SHALL return and clear all pending announcements (FIFO).
- **ACC-023**: `AccessibilityNode.get_effective_label()` SHALL return the accessible name: its own
  label, or the labelledby node's label.

## 5. Invariants

- **ACC-040**: `AccessibilityNode` SHALL form a tree (parent/children/ancestors) mirroring the UI node
  hierarchy.
- **ACC-041**: `AccessibilityTree` SHALL provide a serialisable `snapshot()` for test assertions.
- **ACC-042**: `AccessibilityBus` announcements SHALL be FIFO and delivered synchronously on
  consumption.
- **ACC-043**: Accessibility SHALL be WCAG-inspired (semantic roles), not merely a debug overlay.

## 6. Relationships

- **ACC-050**: `accessibility` SHALL depend on `controls` (`UiNode`; `find_by_widget` links to
  widgets). It SHALL NOT import `app/` or `features/`.
- **ACC-051**: Consumed by `app` (`configure_features_accessibility`), `features`
  (`configure_accessibility` hook), and `controls` (accessibility descriptors).
- **ACC-052**: `accessibility` provides a semantic accessibility tree + live-region announcements for
  assistive-technology support.

## 7. Development Notes

- `AccessibilityTree.find_by_widget` links accessibility nodes to controls/widgets — confirm the
  integration (controls declare accessibility metadata that the tree indexes).
- `AccessibilityBus` is a queue of announcements — confirm who consumes it (screen reader? an overlay?
  tests?).
- `LivePoliteness` levels — confirm the full set (polite / assertive / off?).
- `AccessibilityRole` vocabulary — confirm it covers the required WCAG roles.
- Accessibility is "WCAG-inspired" — confirm the target level (WCAG 2.x?) and whether conformance is
  actually claimed or only the vocabulary is provided.