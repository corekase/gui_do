"""Event-pipeline, durable-queue, capability, projection, policy, effect-lifetime,
reactive-graph and contract-migration runtime systems.

Extracted from :mod:`gui_do.features.runtime.systems`, which re-exports
every name declared here so existing import paths keep resolving.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypedDict

from .facilities import FeatureOperationBus, FeatureOperationHandle, FeatureRuntimeScope
from .systems_models import (
    CapabilityProviderSpec,
    CapabilityRequirementSpec,
    ContractMigrationSpec,
    DurableOperationQueueSpec,
    EffectBindingSpec,
    EventPipelineSpec,
    MigrationStepSpec,
    MigrationTargetSpec,
    ProjectionNodeSpec,
    ProjectionSpec,
    ReactiveGraphSpec,
    ReactiveSourceSpec,
    RuntimePolicySpec,
)
from .systems_shared import _invoke_callable, _topological_order
from .workflow_systems import RuntimeReplayHarness


@dataclass
class PolicyDecision:
    """One policy evaluation decision."""

    allowed: bool
    units: int
    reason: str = ""


class ReactiveDependencyGraphRuntime:
    """Source-driven dependency graph for reactive invalidation and recompute."""

    def __init__(
        self,
        feature: object,
        spec: ReactiveGraphSpec,
        *,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._spec = spec
        self._replay = replay_harness
        self._sources = {str(source.name): source for source in spec.sources}
        self._nodes = {str(node.name): node for node in spec.nodes}
        self._order = _topological_order(self._nodes)
        self._dependents: dict[str, set[str]] = {}
        for node in spec.nodes:
            for dep in node.depends_on:
                self._dependents.setdefault(str(dep), set()).add(str(node.name))
        self._dirty: set[str] = set(self._nodes.keys())
        self._values: dict[str, object] = {}

    def bind_sources(
        self, runtime_scope: FeatureRuntimeScope, *, host: object | None = None
    ) -> None:
        for source in self._spec.sources:
            def _on_source(_payload: object = None, _source: ReactiveSourceSpec = source) -> None:
                for node_name in _source.invalidates:
                    self.mark_dirty(str(node_name))

            subscription = _invoke_callable(source.subscribe, _on_source, self._feature, host)
            cleanup = _resolve_cleanup_callable(subscription)
            if cleanup is not None:
                runtime_scope.add_cleanup(cleanup)

    def mark_dirty(self, name: str) -> None:
        key = str(name)
        if key not in self._nodes:
            return
        stack = [key]
        while stack:
            current = stack.pop()
            if current in self._dirty:
                continue
            self._dirty.add(current)
            stack.extend(self._dependents.get(current, ()))

    def pump(self, *, max_nodes: int | None = None) -> int:
        processed = 0
        cap = self._spec.max_nodes_per_update if max_nodes is None else max_nodes
        for name in self._order:
            if name not in self._dirty:
                continue
            if cap is not None and processed >= int(cap):
                break
            node = self._nodes[name]
            value = _invoke_callable(node.compute, self._feature, self)
            self._values[name] = value
            if node.target_attr_name:
                setattr(self._feature, str(node.target_attr_name), value)
            self._dirty.discard(name)
            processed += 1
            if self._replay is not None:
                self._replay.record("reactive_graph", {"node": name})
        return processed

    def value(self, name: str, default: object = None) -> object:
        return self._values.get(str(name), default)

    def dispose(self) -> None:
        self._sources.clear()
        self._nodes.clear()
        self._dependents.clear()
        self._dirty.clear()
        self._values.clear()


class ContractMigrationRuntime:
    """Applies declarative version migrations for feature-owned payloads."""

    def __init__(self, feature: object, spec: ContractMigrationSpec) -> None:
        self._feature = feature
        self._spec = spec
        self._chains: dict[tuple[str, str], MigrationStepSpec] = {
            (str(step.contract), str(step.from_version)): step for step in spec.steps
        }
        self._reports: list[dict[str, object]] = []

    def apply(self) -> tuple[dict[str, object], ...]:
        self._reports.clear()
        for target in self._spec.targets:
            report = self._migrate_target(target)
            self._reports.append(report)
        return tuple(self._reports)

    def reports(self) -> tuple[dict[str, object], ...]:
        return tuple(self._reports)

    def dispose(self) -> None:
        self._chains.clear()
        self._reports.clear()

    def _migrate_target(self, target: MigrationTargetSpec) -> dict[str, object]:
        version = str(getattr(self._feature, str(target.version_attr), "0.0"))
        payload = getattr(self._feature, str(target.payload_attr), None)
        steps_applied = 0
        while version != str(target.target_version):
            step = self._chains.get((str(target.contract), version))
            if step is None:
                message = f"missing migration step for {target.contract} {version}"
                if self._spec.strict:
                    raise ValueError(message)
                return {
                    "target": str(target.name),
                    "contract": str(target.contract),
                    "from_version": version,
                    "to_version": str(target.target_version),
                    "status": "skipped",
                    "steps": steps_applied,
                    "reason": message,
                }
            payload = _invoke_callable(step.migrate, payload, self._feature)
            version = str(step.to_version)
            steps_applied += 1
        setattr(self._feature, str(target.payload_attr), payload)
        setattr(self._feature, str(target.version_attr), version)
        return {
            "target": str(target.name),
            "contract": str(target.contract),
            "to_version": version,
            "status": "migrated",
            "steps": steps_applied,
        }


class RuntimePolicyEngine:
    """Evaluates declarative runtime policies for per-update admission decisions."""

    def __init__(self, policies: Sequence[RuntimePolicySpec]) -> None:
        self._policies = tuple(sorted(policies, key=lambda spec: int(spec.priority), reverse=True))
        self._tick = 0
        self._cooldowns: dict[str, int] = {}

    def begin_update(self) -> None:
        self._tick += 1
        expired = [name for name, end_tick in self._cooldowns.items() if end_tick <= self._tick]
        for name in expired:
            self._cooldowns.pop(name, None)

    def evaluate(
        self, target: str, *, units: int = 1, context: Mapping[str, object] | None = None
    ) -> PolicyDecision:
        base_units = max(1, int(units))
        ctx = dict(context or {})
        ctx.setdefault("target", str(target))
        for spec in self._policies:
            if str(spec.target) not in ("*", str(target)):
                continue
            if spec.name in self._cooldowns:
                continue
            predicate = spec.predicate
            if callable(predicate) and not bool(predicate(ctx)):
                continue
            action = str(spec.action).lower()
            if action == "deny":
                self._set_cooldown(spec)
                return PolicyDecision(False, 0, f"denied by policy {spec.name}")
            if action == "limit":
                limited = max(0, int(spec.max_units if spec.max_units is not None else base_units))
                self._set_cooldown(spec)
                return PolicyDecision(limited > 0, limited, f"limited by policy {spec.name}")
            if action == "allow":
                self._set_cooldown(spec)
                return PolicyDecision(True, base_units, f"allowed by policy {spec.name}")
        return PolicyDecision(True, base_units, "default_allow")

    def dispose(self) -> None:
        self._cooldowns.clear()

    def _set_cooldown(self, spec: RuntimePolicySpec) -> None:
        cooldown = max(0, int(spec.cooldown_updates))
        if cooldown > 0:
            self._cooldowns[str(spec.name)] = self._tick + cooldown


class EffectLifetimeOrchestrator:
    """Owns and organizes feature runtime effects into cancellable groups."""

    def __init__(self, feature: object, runtime_scope: FeatureRuntimeScope) -> None:
        self._feature = feature
        self._runtime_scope = runtime_scope
        self._entries: dict[str, object] = {}
        self._groups: dict[str, list[Callable[[], object]]] = {}

    def register(self, spec: EffectBindingSpec, *, host: object | None = None) -> object:
        instance = _invoke_callable(spec.factory, self._feature, host, self._runtime_scope)
        cleanup = _resolve_cleanup_callable(instance)
        if cleanup is not None:
            self.add_cleanup(cleanup, group=str(spec.group))
        self._entries[str(spec.name)] = instance
        return instance

    def add_cleanup(self, cleanup: Callable[[], object], *, group: str = "default") -> None:
        key = str(group)
        self._groups.setdefault(key, []).append(cleanup)
        self._runtime_scope.add_cleanup(cleanup)

    def resolve(self, name: str, default: object = None) -> object:
        return self._entries.get(str(name), default)

    def cancel_group(self, group: str) -> None:
        key = str(group)
        cleanups = self._groups.pop(key, [])
        for cleanup in reversed(cleanups):
            try:
                cleanup()
            except Exception:
                pass

    def dispose(self) -> None:
        for group in tuple(self._groups.keys()):
            self.cancel_group(group)
        self._entries.clear()


class _PipelineEntry(TypedDict):
    """One event pipeline's mutable runtime state (heterogeneous, keyed by stage role)."""

    spec: EventPipelineSpec
    queue: deque[object]
    debounce_pending: object
    debounce_due_tick: int
    throttle_last_tick: int
    window: list[object]


class EventPipelineRuntime:
    """Feature-local event pipelines with staged transform/filter/shape behavior."""

    def __init__(
        self,
        feature: object,
        specs: Sequence[EventPipelineSpec],
        *,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._replay = replay_harness
        self._tick = 0
        self._pipelines: dict[str, _PipelineEntry] = {}
        for spec in specs:
            self._pipelines[str(spec.name)] = {
                "spec": spec,
                "queue": deque(maxlen=max(1, int(spec.max_queue_size))),
                "debounce_pending": None,
                "debounce_due_tick": 0,
                "throttle_last_tick": -1_000_000,
                "window": [],
            }

    def publish(self, pipeline_name: str, payload: object) -> None:
        entry = self._pipelines.get(str(pipeline_name))
        if entry is None:
            raise KeyError(f"unknown pipeline: {pipeline_name}")
        entry["queue"].append(payload)

    def bind_sources(
        self, runtime_scope: FeatureRuntimeScope, *, host: object | None = None
    ) -> None:
        for entry in self._pipelines.values():
            spec = entry["spec"]
            source = getattr(spec, "source", None)
            if not callable(source):
                continue
            def callback(payload: object, _name: str = str(spec.name)) -> None:
                return self.publish(_name, payload)
            subscription = _invoke_callable(source, callback, self._feature, host)
            cleanup = _resolve_cleanup_callable(subscription)
            if cleanup is not None:
                runtime_scope.add_cleanup(cleanup)

    def on_update(self, *, max_events: int | None = None) -> int:
        self._tick += 1
        processed = 0
        for name, entry in self._pipelines.items():
            spec: EventPipelineSpec = entry["spec"]
            queue: deque = entry["queue"]
            while queue and (max_events is None or processed < int(max_events)):
                payload = queue.popleft()
                emitted = self._apply_stages(payload, spec, entry)
                if emitted is _SKIP:
                    continue
                _invoke_callable(spec.handler, emitted, self._feature)
                processed += 1
                if self._replay is not None:
                    self._replay.record("event_pipeline", {"pipeline": name})
            emitted_debounce = self._flush_debounce_if_due(spec, entry)
            if emitted_debounce is not _SKIP and (
                max_events is None or processed < int(max_events)
            ):
                _invoke_callable(spec.handler, emitted_debounce, self._feature)
                processed += 1
        return processed

    def dispose(self) -> None:
        self._pipelines.clear()

    def _apply_stages(
        self, payload: object, spec: EventPipelineSpec, entry: _PipelineEntry
    ) -> object:
        current = payload
        for stage in spec.stages:
            kind = str(stage.kind).lower()
            if kind == "filter":
                predicate = stage.predicate
                if callable(predicate) and not bool(predicate(current)):
                    return _SKIP
            elif kind == "map":
                mapper = stage.mapper
                if callable(mapper):
                    current = mapper(current)
            elif kind == "throttle":
                min_interval = max(0, int(stage.interval_updates))
                last_tick = int(entry["throttle_last_tick"])
                if min_interval > 0 and (self._tick - last_tick) < min_interval:
                    return _SKIP
                entry["throttle_last_tick"] = self._tick
            elif kind == "debounce":
                wait_updates = max(1, int(stage.interval_updates))
                entry["debounce_pending"] = current
                entry["debounce_due_tick"] = self._tick + wait_updates
                return _SKIP
            elif kind == "window":
                window_size = max(1, int(stage.window_size))
                window = entry["window"]
                window.append(current)
                if len(window) < window_size:
                    return _SKIP
                current = tuple(window)
                window.clear()
        return current

    def _flush_debounce_if_due(self, spec: EventPipelineSpec, entry: _PipelineEntry) -> object:
        pending = entry.get("debounce_pending")
        if pending is None:
            return _SKIP
        if int(entry.get("debounce_due_tick", 0)) > self._tick:
            return _SKIP
        entry["debounce_pending"] = None
        entry["debounce_due_tick"] = 0
        return pending


@dataclass
class DurableQueueRecord:
    """Mutable durable queue entry."""

    record_id: str
    queue_operation: str
    payload: object
    idempotency_key: str | None = None
    status: str = "pending"
    attempts: int = 0
    result: object = None
    error: str | None = None
    active_handle: FeatureOperationHandle | None = None


class DurableOperationQueueRuntime:
    """Feature-local durable queue backed by operation bus handlers."""

    def __init__(
        self,
        spec: DurableOperationQueueSpec,
        *,
        operation_bus: FeatureOperationBus | None = None,
        storage: object | None = None,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._spec = spec
        self._operation_bus = operation_bus
        self._storage = storage
        self._replay = replay_harness
        self._counter = 0
        self._inflight_pending = 0
        self._records: list[DurableQueueRecord] = []
        self._bindings = {str(binding.queue_operation): binding for binding in spec.bindings}
        self._restore_records()

    def enqueue(self, queue_operation: str, payload: object) -> DurableQueueRecord:
        binding = self._bindings.get(str(queue_operation))
        if binding is None:
            raise KeyError(f"unknown durable queue operation: {queue_operation}")
        selector = binding.idempotency_key_selector
        idem = selector(payload) if callable(selector) else None
        if idem:
            existing = self._find_record_by_idempotency(idem)
            if existing is not None:
                return existing
        self._counter += 1
        record = DurableQueueRecord(
            record_id=f"dq_{self._counter}",
            queue_operation=str(queue_operation),
            payload=payload,
            idempotency_key=idem,
        )
        self._records.append(record)
        self._trim_to_budget()
        self._save_records()
        return record

    def pump(self, *, max_items: int | None = None) -> int:
        processed = 0
        if self._operation_bus is None:
            return processed
        inflight_limit = max(1, int(self._spec.max_inflight))
        for record in self._records:
            if max_items is not None and processed >= int(max_items):
                break
            if record.status in ("completed", "failed", "cancelled"):
                continue
            if record.active_handle is not None:
                if record.active_handle.is_pending:
                    continue
                self._commit_handle(record)
                processed += 1
                continue
            if self._inflight_pending >= inflight_limit:
                break
            binding = self._bindings.get(record.queue_operation)
            if binding is None:
                record.status = "failed"
                record.error = f"missing binding: {record.queue_operation}"
                processed += 1
                continue
            handle = self._operation_bus.call(binding.operation_name, record.payload)
            record.active_handle = handle
            record.status = "running"
            record.attempts += 1
            if not handle.is_pending:
                self._commit_handle(record)
            else:
                self._inflight_pending += 1
                processed += 1
        if processed > 0:
            self._save_records()
        return processed

    def records(self) -> tuple[DurableQueueRecord, ...]:
        return tuple(self._records)

    def dispose(self) -> None:
        for record in self._records:
            if record.active_handle is not None and record.active_handle.is_pending:
                try:
                    record.active_handle.cancel()
                except Exception:
                    pass
                record.status = "cancelled"
                if self._inflight_pending > 0:
                    self._inflight_pending -= 1
        self._save_records()

    def _commit_handle(self, record: DurableQueueRecord) -> None:
        handle = record.active_handle
        if handle is None:
            return
        was_pending = handle.is_pending
        if handle.is_complete:
            record.status = "completed"
            record.result = handle.result
            record.error = None
        elif handle.is_failed or handle.is_timed_out:
            record.status = "failed"
            record.error = str(handle.error)
        elif handle.is_cancelled:
            record.status = "cancelled"
            record.error = None
        record.active_handle = None
        if was_pending and self._inflight_pending > 0:
            self._inflight_pending -= 1
        if self._replay is not None:
            self._replay.record(
                "durable_queue", {"record_id": record.record_id, "status": record.status}
            )

    def _find_record_by_idempotency(self, idempotency_key: str) -> DurableQueueRecord | None:
        for record in reversed(self._records):
            if record.idempotency_key == idempotency_key and record.status != "failed":
                return record
        return None

    def _trim_to_budget(self) -> None:
        limit = max(1, int(self._spec.max_records))
        if len(self._records) <= limit:
            return
        overflow = len(self._records) - limit
        removable = [
            record
            for record in self._records
            if record.status in ("completed", "cancelled", "failed")
        ]
        for record in removable[:overflow]:
            self._records.remove(record)

    def _restore_records(self) -> None:
        if self._storage is None or not hasattr(self._storage, "load_records"):
            return
        loaded = self._storage.load_records(self._spec.queue_name)
        if not loaded:
            return
        self._records.clear()
        for raw in loaded:
            self._counter += 1
            self._records.append(
                DurableQueueRecord(
                    record_id=str(raw.get("record_id") or f"dq_{self._counter}"),
                    queue_operation=str(raw.get("queue_operation", "")),
                    payload=raw.get("payload"),
                    idempotency_key=raw.get("idempotency_key"),
                    status=str(raw.get("status", "pending")),
                    attempts=int(raw.get("attempts", 0)),
                    result=raw.get("result"),
                    error=raw.get("error"),
                )
            )

    def _save_records(self) -> None:
        if self._storage is None or not hasattr(self._storage, "save_records"):
            return
        payload = [
            {
                "record_id": record.record_id,
                "queue_operation": record.queue_operation,
                "payload": record.payload,
                "idempotency_key": record.idempotency_key,
                "status": record.status,
                "attempts": record.attempts,
                "result": record.result,
                "error": record.error,
            }
            for record in self._records
        ]
        self._storage.save_records(self._spec.queue_name, payload)


class CapabilityContractRuntime:
    """Registers capability providers and validates consumer requirements."""

    def __init__(
        self, feature: object, *, runtime_scope: FeatureRuntimeScope | None = None
    ) -> None:
        self._feature = feature
        self._runtime_scope = runtime_scope
        self._providers: dict[str, tuple[str, object]] = {}

    def register_providers(
        self, providers: Sequence[CapabilityProviderSpec], *, host: object | None = None
    ) -> None:
        for provider in providers:
            value = None
            if provider.service_key is not None and self._runtime_scope is not None:
                value = self._runtime_scope.get_optional_service(provider.service_key)
            if value is None and callable(provider.value_factory):
                value = _invoke_callable(
                    provider.value_factory, self._feature, host, self._runtime_scope
                )
            self._providers[str(provider.capability)] = (str(provider.version), value)

    def validate_requirements(
        self, requirements: Sequence[CapabilityRequirementSpec], *, target: object | None = None
    ) -> None:
        for requirement in requirements:
            capability = str(requirement.capability)
            provided = self._providers.get(capability)
            if provided is None:
                if requirement.optional:
                    if requirement.attr_name and target is not None:
                        setattr(target, str(requirement.attr_name), None)
                    continue
                raise ValueError(f"missing required capability: {capability}")
            version, value = provided
            if _parse_version(version) < _parse_version(str(requirement.min_version)):
                if requirement.optional:
                    if requirement.attr_name and target is not None:
                        setattr(target, str(requirement.attr_name), None)
                    continue
                raise ValueError(
                    f"capability '{capability}' version {version} "
                    f"below required {requirement.min_version}"
                )
            if requirement.attr_name and target is not None:
                setattr(target, str(requirement.attr_name), value)

    def snapshot(self) -> dict[str, tuple[str, object]]:
        return dict(self._providers)

    def dispose(self) -> None:
        self._providers.clear()


class ProjectionRuntime:
    """Incremental projection graph runtime with dependency-aware invalidation."""

    def __init__(
        self,
        feature: object,
        spec: ProjectionSpec,
        *,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._spec = spec
        self._replay = replay_harness
        self._nodes: dict[str, ProjectionNodeSpec] = {str(node.name): node for node in spec.nodes}
        self._dependents: dict[str, set[str]] = {}
        for node in spec.nodes:
            for dependency in node.depends_on:
                self._dependents.setdefault(str(dependency), set()).add(str(node.name))
        self._order = _topological_order(self._nodes)
        self._dirty: set[str] = set(self._nodes.keys())
        self._values: dict[str, object] = {}

    def mark_dirty(self, name: str) -> None:
        key = str(name)
        if key not in self._nodes:
            return
        stack = [key]
        while stack:
            current = stack.pop()
            if current in self._dirty:
                continue
            self._dirty.add(current)
            stack.extend(self._dependents.get(current, ()))

    def mark_all_dirty(self) -> None:
        self._dirty.update(self._nodes.keys())

    def value(self, name: str, default: object = None) -> object:
        return self._values.get(str(name), default)

    def pump(self, *, max_nodes: int | None = None) -> int:
        processed = 0
        node_cap = self._spec.max_nodes_per_update if max_nodes is None else max_nodes
        for name in self._order:
            if name not in self._dirty:
                continue
            if node_cap is not None and processed >= int(node_cap):
                break
            node = self._nodes[name]
            result = _invoke_callable(node.compute, self._feature, self)
            self._values[name] = result
            if node.target_attr_name:
                setattr(self._feature, str(node.target_attr_name), result)
            self._dirty.discard(name)
            processed += 1
            if self._replay is not None:
                self._replay.record("projection", {"node": name})
        return processed

    def dispose(self) -> None:
        self._nodes.clear()
        self._dependents.clear()
        self._dirty.clear()
        self._values.clear()


_SKIP = object()


def _resolve_cleanup_callable(instance: object) -> Callable[[], object] | None:
    if instance is None:
        return None
    if callable(instance):
        return instance
    disconnect = getattr(instance, "disconnect", None)
    if callable(disconnect):
        return disconnect
    cancel = getattr(instance, "cancel", None)
    if callable(cancel):
        return cancel
    dispose = getattr(instance, "dispose", None)
    if callable(dispose):
        return dispose
    return None


def _parse_version(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for entry in str(value).split("."):
        token = entry.strip()
        if token.isdigit():
            parts.append(int(token))
            continue
        digits = ""
        for ch in token:
            if ch.isdigit():
                digits += ch
            else:
                break
        if digits:
            parts.append(int(digits))
        else:
            parts.append(0)
    return tuple(parts) if parts else (0,)
