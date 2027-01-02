"""Workflow, execution-context, budget, checkpoint, saga, replay, health and
hot-swap runtime systems.

Extracted from :mod:`gui_do.features.runtime.systems`, which re-exports
every name declared here so existing import paths keep resolving.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import (
    Any,
    ClassVar,
    TYPE_CHECKING,
    cast,
)
from uuid import uuid4

from .facilities import FeatureOperationBus, FeatureOperationHandle
from .systems_models import (
    CheckpointSpec,
    ExecutionContextSpec,
    HealthProbeSpec,
    QoSPolicySpec,
    RecomputeNodeSpec,
    ReplacePolicySpec,
    ReplaySpec,
    SagaSpec,
    SagaStepSpec,
    WorkflowSpec,
    WorkloadBudgetSpec,
)
from .systems_shared import _invoke_callable, _topological_order

if TYPE_CHECKING:
    from ..lifecycle.core import FeatureManager


@dataclass
class WorkflowRun:
    """Mutable in-flight workflow state."""

    run_id: str
    workflow_name: str
    payload: object = None
    status: str = "pending"
    step_index: int = 0
    waiting_handle: FeatureOperationHandle | None = None
    error: BaseException | None = None


@dataclass
class ExecutionContext:
    """One propagated execution context for runtime work."""

    context_id: str
    parent_context_id: str | None = None
    priority: int = 0
    deadline_tick: int | None = None
    cancelled: bool = False
    metadata: dict[str, object] = field(default_factory=dict)


class ExecutionContextRuntime:
    """Creates and tracks context propagation for routed runtime systems."""

    def __init__(self, spec: ExecutionContextSpec | None = None) -> None:
        self._spec = spec if spec is not None else ExecutionContextSpec()
        self._tick = 0
        self._contexts: dict[str, ExecutionContext] = {}
        self._current_context_id: str | None = None
        self._counter = 0
        self._counter += 1
        self._root = ExecutionContext(
            context_id=f"ctx_{self._counter}_{uuid4().hex[:8]}",
            parent_context_id=None,
            priority=int(self._spec.default_priority),
            deadline_tick=None,
            metadata={"kind": "root"},
        )
        self._contexts[self._root.context_id] = self._root
        self._current_context_id = self._root.context_id

    @property
    def current(self) -> ExecutionContext:
        ctx = self._contexts.get(str(self._current_context_id or ""))
        if ctx is None:
            return self._root
        return ctx

    def begin_update(self) -> None:
        self._tick += 1
        root_id = self._root.context_id
        root = self._contexts.get(root_id)
        if root is not None:
            root.cancelled = False
        self._current_context_id = root_id

    def create_context(
        self,
        *,
        parent: ExecutionContext | None = None,
        priority: int | None = None,
        deadline_updates: int | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> ExecutionContext:
        self._counter += 1
        current_id = str(self._current_context_id or "")
        parent_ctx = parent if parent is not None else self._contexts.get(current_id, self._root)
        pid = parent_ctx.context_id if parent_ctx is not None else None
        if priority is None and parent_ctx is not None:
            chosen = parent_ctx.priority
        else:
            chosen = priority or self._spec.default_priority
        effective_priority = int(chosen)
        updates = (
            self._spec.default_deadline_updates if deadline_updates is None else deadline_updates
        )
        deadline_tick = None if updates is None else self._tick + max(0, int(updates))
        context = ExecutionContext(
            context_id=f"ctx_{self._counter}_{uuid4().hex[:8]}",
            parent_context_id=pid,
            priority=effective_priority,
            deadline_tick=deadline_tick,
            metadata=dict(metadata or {}),
        )
        if parent_ctx is not None and parent_ctx.cancelled and self._spec.propagate_cancellation:
            context.cancelled = True
        self._contexts[context.context_id] = context
        self._current_context_id = context.context_id
        return context

    def set_current(self, context: ExecutionContext | None) -> None:
        if context is None:
            self._current_context_id = self._root.context_id
            return
        self._current_context_id = context.context_id

    def cancel(self, context: ExecutionContext) -> None:
        context.cancelled = True

    def is_expired(self, context: ExecutionContext | None = None) -> bool:
        candidate = context if context is not None else self.current
        if candidate.deadline_tick is None:
            return False
        return self._tick >= int(candidate.deadline_tick)

    def snapshot(self) -> dict[str, object]:
        return {
            "tick": self._tick,
            "current_context_id": self.current.context_id,
            "known_contexts": tuple(self._contexts.keys()),
        }

    def dispose(self) -> None:
        self._contexts.clear()
        self._current_context_id = None


class WorkloadBudgetBrokerRuntime:
    """Cross-system update budget broker for fairness and backpressure."""

    def __init__(self, spec: WorkloadBudgetSpec) -> None:
        self._spec = spec
        self._caps: dict[str, int] = {}
        self._reserves: dict[str, int] = {}
        for cls in spec.classes:
            name = str(cls.name)
            self._caps[name] = max(0, int(cls.max_units_per_update))
            self._reserves[name] = max(0, int(cls.reserve_units))
        self._used: dict[str, int] = dict.fromkeys(self._caps, 0)

    def begin_update(self) -> None:
        for name in tuple(self._used.keys()):
            self._used[name] = 0

    def acquire(self, class_name: str, *, units: int = 1) -> bool:
        name = str(class_name)
        requested = max(1, int(units))
        cap = self._caps.get(name, max(0, int(self._spec.default_max_units_per_update)))
        used = self._used.get(name, 0)
        if used + requested > cap:
            return False
        self._used[name] = used + requested
        return True

    def remaining(self, class_name: str) -> int:
        name = str(class_name)
        cap = self._caps.get(name, max(0, int(self._spec.default_max_units_per_update)))
        used = self._used.get(name, 0)
        return max(0, cap - used)

    def snapshot(self) -> dict[str, object]:
        return {
            "caps": dict(self._caps),
            "used": dict(self._used),
            "reserves": dict(self._reserves),
        }

    def dispose(self) -> None:
        self._caps.clear()
        self._reserves.clear()
        self._used.clear()


class CheckpointRecoveryRuntime:
    """Captures bounded runtime checkpoints and optional recovery state."""

    def __init__(
        self, feature: object, spec: CheckpointSpec, *, storage: object | None = None
    ) -> None:
        self._feature = feature
        self._spec = spec
        self._storage = storage
        self._tick = 0
        self._snapshots: list[dict[str, object]] = []
        if bool(spec.auto_restore):
            self.restore_latest()

    def begin_update(self) -> None:
        self._tick += 1
        if not self._spec.enabled:
            return
        interval = max(1, int(self._spec.interval_updates))
        if self._tick % interval == 0:
            self.capture_now(reason="interval")

    def capture_now(self, *, reason: str = "manual") -> dict[str, object]:
        if not self._spec.enabled:
            return {}
        domains: dict[str, object] = {}
        for domain in self._spec.domains:
            domains[str(domain.name)] = _invoke_callable(domain.capture, self._feature)
        if hasattr(self._feature, "save_state"):
            try:
                domains.setdefault("feature_state", self._feature.save_state())
            except Exception:
                pass
        snapshot = {
            "tick": self._tick,
            "reason": str(reason),
            "domains": domains,
        }
        self._snapshots.append(snapshot)
        max_snapshots = max(1, int(self._spec.max_snapshots))
        if len(self._snapshots) > max_snapshots:
            del self._snapshots[: len(self._snapshots) - max_snapshots]
        self._save()
        return snapshot

    def restore_latest(self) -> bool:
        loaded = self._load()
        if loaded:
            self._snapshots = list(loaded)
        if not self._snapshots:
            return False
        latest = self._snapshots[-1]
        domains = dict(cast("dict[str, object]", latest.get("domains", {})))
        for domain in self._spec.domains:
            payload = domains.get(str(domain.name))
            if payload is None or domain.restore is None:
                continue
            _invoke_callable(domain.restore, payload, self._feature)
        feature_state = domains.get("feature_state")
        if feature_state is not None and hasattr(self._feature, "restore_state"):
            try:
                self._feature.restore_state(feature_state)
            except Exception:
                pass
        return True

    def snapshots(self) -> tuple[dict[str, object], ...]:
        return tuple(self._snapshots)

    def dispose(self) -> None:
        self._save()
        self._snapshots.clear()

    def _save(self) -> None:
        if self._storage is None or not hasattr(self._storage, "save_checkpoints"):
            return
        self._storage.save_checkpoints(tuple(self._snapshots))

    def _load(self) -> tuple[dict[str, object], ...]:
        if self._storage is None or not hasattr(self._storage, "load_checkpoints"):
            return ()
        loaded = self._storage.load_checkpoints()
        if not loaded:
            return ()
        return tuple(dict(entry) for entry in loaded)


@dataclass
class SagaRun:
    """Mutable in-flight saga state."""

    run_id: str
    saga_name: str
    payload: object = None
    status: str = "pending"
    step_index: int = 0
    waiting_handle: FeatureOperationHandle | None = None
    completed_steps: list[SagaStepSpec] = field(default_factory=list)
    error: BaseException | None = None


class SagaCompensationRuntime:
    """Compensation-aware orchestration for long-running routed workflows."""

    def __init__(
        self,
        feature: object,
        specs: Sequence[SagaSpec],
        *,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._specs = {str(spec.name): spec for spec in specs}
        self._runs: dict[str, SagaRun] = {}
        self._counter = 0
        self._replay = replay_harness
        for spec in specs:
            if bool(spec.auto_start):
                self.start(str(spec.name), spec.initial_payload)

    def start(self, saga_name: str, payload: object = None) -> SagaRun:
        spec = self._specs.get(str(saga_name))
        if spec is None:
            raise KeyError(f"unknown saga: {saga_name}")
        self._counter += 1
        run = SagaRun(
            run_id=f"sg_{self._counter}",
            saga_name=str(saga_name),
            payload=payload,
            status="running",
        )
        self._runs[run.run_id] = run
        return run

    def pump(self, *, max_steps: int | None = None) -> int:
        processed = 0
        for run_id in tuple(self._runs.keys()):
            run = self._runs.get(run_id)
            if run is None:
                continue
            if run.status not in ("pending", "running", "compensating"):
                self._runs.pop(run_id, None)
                continue
            if max_steps is not None and processed >= int(max_steps):
                break
            processed += self._pump_one(run)
            if run.status in ("completed", "failed", "cancelled"):
                self._runs.pop(run_id, None)
        return processed

    def dispose(self) -> None:
        for run in self._runs.values():
            if run.waiting_handle is not None and hasattr(run.waiting_handle, "cancel"):
                try:
                    run.waiting_handle.cancel()
                except Exception:
                    pass
        self._runs.clear()

    def _pump_one(self, run: SagaRun) -> int:
        spec = self._specs.get(run.saga_name)
        if spec is None:
            run.status = "failed"
            return 1

        if run.waiting_handle is not None:
            handle = run.waiting_handle
            if handle.is_pending:
                return 0
            run.waiting_handle = None
            if handle.is_failed or handle.is_cancelled or handle.is_timed_out:
                run.error = handle.error
                run.status = "compensating"
            else:
                run.payload = handle.result
                run.step_index += 1

        if run.status == "compensating":
            self._compensate(run)
            run.status = "failed"
            return 1

        if run.step_index >= len(spec.steps):
            run.status = "completed"
            return 1

        step = spec.steps[run.step_index]
        try:
            result = _invoke_callable(step.handler, run.payload, self._feature, run)
        except Exception as exc:
            run.error = exc
            run.status = "compensating"
            self._compensate(run)
            run.status = "failed"
            return 1

        run.completed_steps.append(step)
        if isinstance(result, FeatureOperationHandle):
            run.waiting_handle = result
            return 1
        run.payload = run.payload if result is None else result
        run.step_index += 1
        if self._replay is not None:
            self._replay.record(
                "saga_step", {"saga": run.saga_name, "step": step.name, "run_id": run.run_id}
            )
        return 1

    def _compensate(self, run: SagaRun) -> None:
        for step in reversed(run.completed_steps):
            if step.compensate is None:
                continue
            try:
                _invoke_callable(step.compensate, run.payload, self._feature, run)
            except Exception:
                pass
            if self._replay is not None:
                self._replay.record(
                    "saga_compensate",
                    {"saga": run.saga_name, "step": step.name, "run_id": run.run_id},
                )


class WorkflowCoordinator:
    """Coordinates multi-step, feature-local workflows."""

    def __init__(
        self,
        feature: object,
        *,
        operation_bus: FeatureOperationBus | None = None,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._operation_bus = operation_bus
        self._replay = replay_harness
        self._specs: dict[str, WorkflowSpec] = {}
        self._runs: dict[str, WorkflowRun] = {}
        self._counter = 0

    def register(self, spec: WorkflowSpec) -> None:
        self._specs[str(spec.name)] = spec

    def start(self, workflow_name: str, payload: object = None) -> WorkflowRun:
        name = str(workflow_name)
        spec = self._specs.get(name)
        if spec is None:
            raise KeyError(f"unknown workflow: {name}")
        self._counter += 1
        run = WorkflowRun(
            run_id=f"wf_{self._counter}",
            workflow_name=name,
            payload=payload,
            status="running",
        )
        self._runs[run.run_id] = run
        if self._replay is not None:
            self._replay.record("workflow_start", {"workflow": name, "run_id": run.run_id})
        return run

    def active_runs(self) -> tuple[WorkflowRun, ...]:
        return tuple(self._runs.values())

    def cancel_all(self) -> None:
        for run in self._runs.values():
            run.status = "cancelled"
            if run.waiting_handle is not None and hasattr(run.waiting_handle, "cancel"):
                try:
                    run.waiting_handle.cancel()
                except Exception:
                    pass
        self._runs.clear()

    def pump(self, *, max_steps: int | None = None) -> int:
        processed = 0
        for run_id in tuple(self._runs.keys()):
            run = self._runs.get(run_id)
            if run is None:
                continue
            if run.status not in ("pending", "running"):
                self._runs.pop(run_id, None)
                continue
            if max_steps is not None and processed >= int(max_steps):
                break
            processed += self._pump_one(run)
            if run.status in ("completed", "failed", "cancelled"):
                self._runs.pop(run.run_id, None)
        return processed

    def _pump_one(self, run: WorkflowRun) -> int:
        spec = self._specs.get(run.workflow_name)
        if spec is None:
            run.status = "failed"
            run.error = KeyError(f"missing workflow spec: {run.workflow_name}")
            return 1

        if run.waiting_handle is not None:
            handle = run.waiting_handle
            if handle.is_pending:
                return 0
            run.waiting_handle = None
            if handle.is_failed or handle.is_timed_out:
                run.status = "failed"
                run.error = handle.error
                return 1
            if handle.is_cancelled:
                run.status = "cancelled"
                return 1
            run.payload = handle.result
            run.step_index += 1

        if run.step_index >= len(spec.steps):
            run.status = "completed"
            if self._replay is not None:
                self._replay.record(
                    "workflow_complete", {"workflow": run.workflow_name, "run_id": run.run_id}
                )
            return 1

        step = spec.steps[run.step_index]
        try:
            result = _invoke_callable(step.handler, run.payload, self._feature, run)
        except Exception as exc:
            run.status = "failed"
            run.error = exc
            if self._replay is not None:
                self._replay.record(
                    "workflow_failed",
                    {
                        "workflow": run.workflow_name,
                        "run_id": run.run_id,
                        "step": step.name,
                        "error": str(exc),
                    },
                )
            return 1

        if isinstance(result, FeatureOperationHandle):
            run.waiting_handle = result
            return 1

        run.payload = result if result is not None else run.payload
        run.step_index += 1
        if self._replay is not None:
            self._replay.record(
                "workflow_step",
                {
                    "workflow": run.workflow_name,
                    "run_id": run.run_id,
                    "step": step.name,
                    "step_index": run.step_index,
                },
            )
        return 1

    def dispose(self) -> None:
        self.cancel_all()
        self._specs.clear()


class RecomputeOrchestrator:
    """Tracks dirty derived-state nodes and recomputes deterministically."""

    def __init__(
        self,
        feature: object,
        node_specs: Sequence[RecomputeNodeSpec],
        *,
        replay_harness: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self._nodes: dict[str, RecomputeNodeSpec] = {str(spec.name): spec for spec in node_specs}
        self._order = _topological_order(self._nodes)
        self._dirty: set[str] = set(self._nodes.keys())
        self._replay = replay_harness

    def mark_dirty(self, name: str) -> None:
        if name in self._nodes:
            self._dirty.add(name)

    def mark_all_dirty(self) -> None:
        self._dirty.update(self._nodes.keys())

    def pump(self, *, max_nodes: int | None = None) -> int:
        processed = 0
        for name in self._order:
            if name not in self._dirty:
                continue
            if max_nodes is not None and processed >= int(max_nodes):
                break
            spec = self._nodes[name]
            value = _invoke_callable(spec.compute, self._feature)
            if spec.target_attr_name:
                setattr(self._feature, str(spec.target_attr_name), value)
            self._dirty.discard(name)
            processed += 1
            if self._replay is not None:
                self._replay.record("recompute", {"node": name})
        return processed

    def dispose(self) -> None:
        self._dirty.clear()
        self._nodes.clear()


class QoSPolicyRuntime:
    """Per-update work budget bookkeeping for runtime systems."""

    def __init__(self, policies: Sequence[QoSPolicySpec]) -> None:
        self._limits: dict[str, tuple[int, str]] = {
            str(policy.policy_name): (
                max(0, int(policy.max_work_units_per_update)),
                str(policy.drop_policy),
            )
            for policy in policies
        }
        self._used: dict[str, int] = dict.fromkeys(self._limits, 0)

    def begin_update(self) -> None:
        for key in tuple(self._used.keys()):
            self._used[key] = 0

    def acquire(self, policy_name: str, *, units: int = 1) -> bool:
        name = str(policy_name)
        entry = self._limits.get(name)
        if entry is None:
            return True
        limit, _drop_policy = entry
        if limit <= 0:
            return False
        next_used = self._used.get(name, 0) + max(1, int(units))
        if next_used > limit:
            return False
        self._used[name] = next_used
        return True

    def dispose(self) -> None:
        self._limits.clear()
        self._used.clear()


class FeatureHealthRuntime:
    """Evaluates feature probes and tracks aggregate health state."""

    _ORDER: ClassVar[dict[str, int]] = {"ok": 0, "degraded": 1, "failed": 2}

    def __init__(self, feature: object, probes: Sequence[HealthProbeSpec]) -> None:
        self._feature = feature
        self._probes = tuple(probes)
        self._states: dict[str, str] = {str(probe.name): "ok" for probe in self._probes}
        self._errors: dict[str, str] = {}

    @property
    def aggregate_state(self) -> str:
        highest = "ok"
        for state in self._states.values():
            if self._ORDER.get(state, 1) > self._ORDER.get(highest, 0):
                highest = state
        return highest

    def run_probes(self, host: object | None = None) -> None:
        for probe in self._probes:
            name = str(probe.name)
            try:
                result = _invoke_callable(probe.evaluator, self._feature, host)
            except Exception as exc:
                self._states[name] = "failed"
                self._errors[name] = str(exc)
                continue
            if result is True or result == "ok":
                self._states[name] = "ok"
                self._errors.pop(name, None)
            elif isinstance(result, str) and result in ("ok", "degraded", "failed"):
                self._states[name] = result
                if result == "ok":
                    self._errors.pop(name, None)
            elif result is False:
                self._states[name] = str(probe.failure_state)
            else:
                self._states[name] = "ok"

    def report_failure(self, probe_name: str, error: BaseException) -> None:
        key = str(probe_name)
        self._states[key] = "failed"
        self._errors[key] = str(error)

    def snapshot(self) -> dict[str, object]:
        return {
            "aggregate_state": self.aggregate_state,
            "probes": dict(self._states),
            "errors": dict(self._errors),
        }

    def dispose(self) -> None:
        self._states.clear()
        self._errors.clear()


class RuntimeReplayHarness:
    """Bounded in-memory record/replay buffer for runtime events."""

    def __init__(self, spec: ReplaySpec | None) -> None:
        self._spec = spec if spec is not None else ReplaySpec()
        self._records: list[dict[str, object]] = []

    @property
    def enabled(self) -> bool:
        return bool(self._spec.enabled)

    def record(self, kind: str, payload: dict[str, object] | None = None) -> None:
        if not self.enabled:
            return
        self._records.append({"kind": str(kind), "payload": dict(payload or {})})
        max_records = max(1, int(self._spec.max_records))
        if len(self._records) > max_records:
            overflow = len(self._records) - max_records
            del self._records[:overflow]

    def records(self) -> tuple[dict[str, object], ...]:
        return tuple(self._records)

    def replay(self, callback: Callable[[str, dict[str, object]], object]) -> None:
        for entry in tuple(self._records):
            payload = dict(cast("dict[str, object]", entry.get("payload", {})))
            callback(str(entry.get("kind", "")), payload)

    def dispose(self) -> None:
        self._records.clear()


class FeatureHotSwapManager:
    """Replaces one registered feature instance while preserving lifecycle order."""

    def __init__(self, feature_manager: FeatureManager, host: object) -> None:
        self._feature_manager = feature_manager
        self._host = host

    def replace(
        self,
        feature_name: str,
        factory: Callable[[], Any],
        *,
        policy: ReplacePolicySpec | None = None,
    ) -> Any:
        policy_obj = policy if policy is not None else ReplacePolicySpec()
        if not policy_obj.enabled:
            raise RuntimeError("feature hot swap is disabled by policy")

        manager = self._feature_manager
        current = manager.get(feature_name)
        if current is None:
            raise KeyError(f"unknown feature: {feature_name}")

        host_obj = manager._feature_hosts.get(current.name, self._host)
        state = None
        if policy_obj.transfer_state and hasattr(current, "save_state"):
            state = current.save_state()

        replacement = factory()
        if not policy_obj.allow_cross_type and type(replacement) is not type(current):
            raise TypeError("replacement type must match existing feature type")

        manager.unregister(current.name, host_obj)
        manager.register(replacement, host_obj)
        replacement.build(host_obj)
        replacement.bind_runtime(host_obj)
        manager._runtime_bound.add(replacement.name)
        if state is not None and hasattr(replacement, "restore_state"):
            replacement.restore_state(state)
        return replacement
