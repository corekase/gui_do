# Audio — System Intent

| | |
| --- | --- |
| Package | `gui_do/audio/` |
| Tier | 10 (specialized) |
| Claim prefix | `AUD` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §4 |

## 1. Purpose

The audio system provides **semantic sound cues**: a registry of named sound cues and a runtime
dispatcher (`SoundEventBus`) that maps semantic event names to audio cues, with master volume,
per-event mute, and graceful degradation when no audio mixer is available. Its intent is to let
features and controls emit *semantic* sound events (not raw file paths) and have the framework resolve
and play them.

## 2. Scope & Boundaries

**In scope:**

- Cues/banks: `SoundCue`, `SoundBankRegistry`.
- Dispatch: `SoundEventBus`.

**Out of scope (owned elsewhere):**

- Audio backend → `pygame.mixer`. Sound-triggering logic → `features/`/`controls/` (consumers).

## 3. Core Abstractions

- **AUD-001**: `SoundCue` SHALL describe a single sound cue entry.
- **AUD-002**: `SoundBankRegistry` SHALL be a named collection of `SoundCue`: `register(event_name,
  cue)`, `unregister(event_name)`, `merge(other)`, `get(event_name)`, `event_names()`.
- **AUD-003**: `SoundEventBus` SHALL be a runtime dispatcher that maps semantic event names to audio
  cues: `load_bank(bank)`, `register(event_name, cue)`, `emit(event_name, volume, pan)`, `stop_all()`.
- **AUD-004**: `SoundEventBus` SHALL support volume control: `set_master_volume(volume)` in
  `[0.0, 1.0]`, `master_volume()`, `mute(event_name)`/`unmute(event_name)`/`is_muted(event_name)`.
- **AUD-005**: `SoundEventBus.is_available()` SHALL return `True` only when the audio mixer is
  operational.

## 4. Operations

- **AUD-020**: `SoundEventBus.emit(event_name, volume, pan)` SHALL play the cue registered for
  `event_name`.
- **AUD-021**: `SoundEventBus.load_bank(bank)` SHALL merge the bank into the active registry;
  `register(event_name, cue)` SHALL register a single cue and invalidate any cached sound for it.
- **AUD-022**: `SoundBankRegistry.merge(other)` SHALL merge `other` into this registry; `other`'s
  entries override existing ones.
- **AUD-023**: `SoundEventBus.mute(event_name)` SHALL silence `event_name` without removing its
  registration.

## 5. Invariants

- **AUD-040**: `SoundEventBus` SHALL map semantic event names (not raw file paths) to cues — consumers
  emit semantic names.
- **AUD-041**: `SoundEventBus` master volume SHALL be a multiplier in `[0.0, 1.0]`.
- **AUD-042**: `SoundEventBus` SHALL degrade gracefully when no audio mixer is available
  (`is_available()` returns false; `emit` is safe/no-op).
- **AUD-043**: `mute` SHALL silence without unregistering (registration persists across mute).

## 6. Relationships

- **AUD-050**: `audio` SHALL depend on `pygame.mixer` (audio backend). It SHALL NOT import `app/`,
  `gui_do/features/`, or the repository-root consumer `features/` package.
- **AUD-051**: Consumed by `app` (audio setup), `features` (emit sound cues), and `controls` (UI
  sounds).
- **AUD-052**: `audio` provides semantic sound cues that features and controls emit.

## 7. Development Notes

- `SoundEventBus` depends on `pygame.mixer` — confirm behaviour when the mixer is unavailable
  (headless / `SDL_AUDIODRIVER=dummy`). The test suite runs headless; audio must degrade gracefully
  so tests never fail on missing audio.
- `SoundCue` has no method detail in the inventory — confirm its fields (file path? volume? pan?).
- `merge` precedence (`other` overrides) — confirm the intended override semantics for banks.
- Audio is a small subsystem — confirm whether it is a core system or optional/nice-to-have, and
  whether it is wired into the demo at all.