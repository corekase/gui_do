"""Declarative spec dataclasses for the routed runtime systems.

Extracted from :mod:`gui_do.features.runtime.systems`, which re-exports
every name declared here so existing import paths keep resolving.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class FeatureDependencySpec:
    """Declarative dependency on another registered feature name."""

    feature_name: str
    required: bool = True


class DependencyValidationError(ValueError):
    """Raised when declared feature dependencies are not satisfied."""


@dataclass(frozen=True)
class WorkflowStepSpec:
    """One workflow step handler with optional compensator metadata."""

    name: str
    handler: Callable[..., object]
    compensate: Callable[..., object] | None = None
    failure_policy: str | None = None


@dataclass(frozen=True)
class WorkflowSpec:
    """Declarative multi-step workflow definition."""

    name: str
    steps: Sequence[WorkflowStepSpec]
    auto_start: bool = False
    initial_payload: object | None = None


@dataclass(frozen=True)
class RecomputeNodeSpec:
    """Declarative derived-state compute node for scene update passes."""

    name: str
    compute: Callable[..., object]
    depends_on: Sequence[str] = field(default_factory=tuple)
    target_attr_name: str | None = None


@dataclass(frozen=True)
class QoSPolicySpec:
    """Declarative per-update budget policy for runtime work classes."""

    policy_name: str
    max_work_units_per_update: int = 16
    drop_policy: str = "defer"


@dataclass(frozen=True)
class HealthProbeSpec:
    """Declarative health probe that evaluates one runtime condition."""

    name: str
    evaluator: Callable[..., object]
    failure_state: str = "degraded"


@dataclass(frozen=True)
class ReplaySpec:
    """Declarative runtime replay/capture settings."""

    enabled: bool = False
    max_records: int = 1024
    capture_updates: bool = True
    capture_workflows: bool = True


@dataclass(frozen=True)
class ReplacePolicySpec:
    """Declarative hot-swap policy for feature replacement."""

    enabled: bool = True
    transfer_state: bool = True
    allow_cross_type: bool = False


@dataclass(frozen=True)
class ExecutionContextSpec:
    """Declarative context propagation defaults for runtime work."""

    enabled: bool = True
    default_priority: int = 0
    default_deadline_updates: int | None = None
    propagate_cancellation: bool = True


@dataclass(frozen=True)
class WorkloadBudgetClassSpec:
    """Declarative budget class entry for cross-system work arbitration."""

    name: str
    max_units_per_update: int = 16
    reserve_units: int = 0
    weight: int = 1


@dataclass(frozen=True)
class WorkloadBudgetSpec:
    """Declarative global budget broker configuration."""

    classes: Sequence[WorkloadBudgetClassSpec] = field(default_factory=tuple)
    default_max_units_per_update: int = 16


@dataclass(frozen=True)
class CheckpointDomainSpec:
    """Declarative checkpoint domain callbacks for capture/restore."""

    name: str
    capture: Callable[..., object]
    restore: Callable[..., object] | None = None


@dataclass(frozen=True)
class CheckpointSpec:
    """Declarative checkpoint/recovery configuration."""

    enabled: bool = True
    interval_updates: int = 120
    max_snapshots: int = 8
    domains: Sequence[CheckpointDomainSpec] = field(default_factory=tuple)
    storage_factory: Callable[..., object] | None = None
    auto_restore: bool = False


@dataclass(frozen=True)
class SagaStepSpec:
    """Declarative saga step with optional compensation handler."""

    name: str
    handler: Callable[..., object]
    compensate: Callable[..., object] | None = None
    failure_policy: str | None = None


@dataclass(frozen=True)
class SagaSpec:
    """Declarative saga specification for compensation-aware orchestration."""

    name: str
    steps: Sequence[SagaStepSpec]
    auto_start: bool = False
    initial_payload: object | None = None


@dataclass(frozen=True)
class ReactiveSourceSpec:
    """Declarative invalidation source in a reactive dependency graph."""

    name: str
    subscribe: Callable[..., object]
    invalidates: Sequence[str] = field(default_factory=tuple)


@dataclass(frozen=True)
class ReactiveNodeSpec:
    """Declarative reactive node for incremental dependency graph updates."""

    name: str
    compute: Callable[..., object]
    depends_on: Sequence[str] = field(default_factory=tuple)
    target_attr_name: str | None = None


@dataclass(frozen=True)
class ReactiveGraphSpec:
    """Declarative reactive graph with sources and derived nodes."""

    sources: Sequence[ReactiveSourceSpec] = field(default_factory=tuple)
    nodes: Sequence[ReactiveNodeSpec] = field(default_factory=tuple)
    max_nodes_per_update: int | None = None


@dataclass(frozen=True)
class MigrationStepSpec:
    """Declarative one-hop migration step for contract payloads."""

    contract: str
    from_version: str
    to_version: str
    migrate: Callable[..., object]


@dataclass(frozen=True)
class MigrationTargetSpec:
    """Declarative migration target stored on the feature object."""

    name: str
    contract: str
    version_attr: str
    payload_attr: str
    target_version: str


@dataclass(frozen=True)
class ContractMigrationSpec:
    """Declarative runtime migration configuration."""

    steps: Sequence[MigrationStepSpec] = field(default_factory=tuple)
    targets: Sequence[MigrationTargetSpec] = field(default_factory=tuple)
    strict: bool = True


@dataclass(frozen=True)
class RuntimePolicySpec:
    """Declarative runtime policy rule evaluated per update."""

    name: str
    target: str
    action: str = "allow"  # allow | deny | limit
    max_units: int | None = None
    priority: int = 0
    cooldown_updates: int = 0
    predicate: Callable[[Mapping[str, object]], bool] | None = None


@dataclass(frozen=True)
class EffectBindingSpec:
    """Declarative effect registration entry for lifecycle-owned runtime effects."""

    name: str
    factory: Callable[..., object]
    group: str = "default"


@dataclass(frozen=True)
class EventPipelineStageSpec:
    """One declarative stage for an event pipeline."""

    kind: str
    predicate: Callable[[object], bool] | None = None
    mapper: Callable[[object], object] | None = None
    interval_updates: int = 0
    window_size: int = 0


@dataclass(frozen=True)
class EventPipelineSpec:
    """Declarative event stream pipeline."""

    name: str
    handler: Callable[..., object]
    source: Callable[..., object] | None = None
    stages: Sequence[EventPipelineStageSpec] = field(default_factory=tuple)
    max_queue_size: int = 128


@dataclass(frozen=True)
class DurableOperationBindingSpec:
    """Declarative mapping from queue operation names to operation-bus names."""

    queue_operation: str
    operation_name: str
    idempotency_key_selector: Callable[[object], str | None] | None = None


@dataclass(frozen=True)
class DurableOperationQueueSpec:
    """Declarative durable operation queue configuration."""

    queue_name: str = "default"
    bindings: Sequence[DurableOperationBindingSpec] = field(default_factory=tuple)
    max_inflight: int = 1
    max_records: int = 512
    storage_factory: Callable[..., object] | None = None


@dataclass(frozen=True)
class CapabilityProviderSpec:
    """Declarative provider entry for capability contract negotiation."""

    capability: str
    version: str = "1.0"
    value_factory: Callable[..., object] | None = None
    service_key: object | None = None


@dataclass(frozen=True)
class CapabilityRequirementSpec:
    """Declarative consumer requirement for a capability contract."""

    capability: str
    min_version: str = "1.0"
    optional: bool = False
    attr_name: str | None = None


@dataclass(frozen=True)
class ProjectionNodeSpec:
    """Declarative node in an incremental projection graph."""

    name: str
    compute: Callable[..., object]
    depends_on: Sequence[str] = field(default_factory=tuple)
    target_attr_name: str | None = None


@dataclass(frozen=True)
class ProjectionSpec:
    """Declarative projection runtime configuration."""

    nodes: Sequence[ProjectionNodeSpec] = field(default_factory=tuple)
    max_nodes_per_update: int | None = None
