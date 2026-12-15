# Telemetry — System Intent

| | |
| --- | --- |
| Package | `gui_do/telemetry/` |
| Tier | 10 (specialized) |
| Claim prefix | `TEL` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §4 (performance budgets) |

## 1. Purpose

The telemetry system provides **performance instrumentation**: a default-off collector that records
timed spans and durations per system/point, supports per-system and per-point filtering, live
analysis, file logging, and report output. Its intent is to diagnose frame times and hotspots without
imposing overhead when disabled.

## 2. Scope & Boundaries

**In scope:**

- Collection: `TelemetryCollector`, `TelemetrySample`, `_TelemetrySpan`, `_NullTelemetrySpan`.
- Analysis/reporting: `TelemetryHotspot`, `TelemetryAnalysis`.

**Out of scope (owned elsewhere):**

- First-frame profiling → `app/` (`APP`, `FirstFrameProfiler`).
- Feature telemetry config → `features/` (`FEAT`, `TelemetryConfig`).

## 3. Core Abstractions

- **TEL-001**: `TelemetryCollector` SHALL be a default-off telemetry collector with optional file
  logging and report output: `enable()`/`disable()`/`enabled()`, `span(system, point, metadata)`,
  `record_duration(system, point, elapsed_ms, metadata)`.
- **TEL-002**: `TelemetryCollector` SHALL support filtering: `set_system_enabled(system, enabled)`,
  `set_point_enabled(system, point, enabled)`, `clear_filters()`, `should_record(system, point)`,
  `set_min_duration_ms(minimum)`.
- **TEL-003**: `TelemetryCollector` SHALL support reporting: `snapshot()`, `summary(top_n)`,
  `write_report(top_n, output_path)`, `set_log_directory(directory)`,
  `set_file_logging_enabled(enabled)`.
- **TEL-004**: `TelemetryCollector` SHALL support live analysis: `set_live_analysis_enabled(enabled)`,
  `live_analysis_enabled()`.
- **TEL-005**: `_NullTelemetrySpan` SHALL be a no-op span returned when telemetry is disabled,
  avoiding all allocation overhead (zero cost when disabled).

## 4. Operations

- **TEL-020**: `TelemetryCollector.span(system, point, metadata)` SHALL return a span that records
  duration; `record_duration(...)` SHALL record an explicit `elapsed_ms`.
- **TEL-021**: `TelemetryCollector.should_record(system, point)` SHALL return whether a sample should
  be recorded (respecting filters and `min_duration`).
- **TEL-022**: `TelemetryCollector.write_report(top_n, output_path)` SHALL write a report of the top
  N hotspots; `summary(top_n)` SHALL return the summary.
- **TEL-023**: `TelemetryCollector.shutdown()` SHALL flush/close resources.

## 5. Invariants

- **TEL-040**: Telemetry SHALL be default-off (opt-in) — no overhead unless enabled.
- **TEL-041**: When disabled, spans SHALL be no-ops (`_NullTelemetrySpan`) with zero allocation
  overhead (hot path must stay cheap).
- **TEL-042**: `TelemetryCollector` SHALL support per-system and per-point filtering plus a minimum
  duration threshold.
- **TEL-043**: Telemetry SHALL be shuttable (`shutdown()`) to flush/close resources.

## 6. Relationships

- **TEL-050**: `telemetry` SHALL be lightweight and SHALL NOT import `app/`, `gui_do/features/`, or
  the repository-root consumer `features/` package.
- **TEL-051**: Consumed by `app` (`configure_telemetry`), `features` (`TelemetryConfig`), and
  instrumented subsystems (`controls`, `graphics`) that emit spans.
- **TEL-052**: `telemetry` provides performance instrumentation for diagnosing frame times and
  hotspots.

## 7. Development Notes

- `TelemetryCollector` is "default-off" — confirm it is opt-in and that the null-span path is truly
  zero-cost (this is a hot path).
- `TelemetrySample`/`TelemetryHotspot`/`TelemetryAnalysis` have no docstrings — confirm their roles
  (sample = one measurement, hotspot = aggregated slow point, analysis = live analysis result).
- `set_min_duration_ms` — confirm samples below the threshold are dropped (noise reduction).
- `write_report` — confirm the report format (text? JSON?) and output path behaviour.
- Live analysis — confirm what it does (real-time hotspot detection during a run?).
- Relationship to `FirstFrameProfiler` (`app/`): telemetry is general instrumentation, first-frame
  profiling is a one-shot startup measurement; confirm they do not overlap.