"""Routed runtime systems container, dependency validation and construction.

The spec dataclasses and runtime classes live in :mod:`.systems_models`,
:mod:`.workflow_systems` and :mod:`.pipeline_systems` (shared private helpers in
:mod:`.systems_shared`). This module re-exports every moved public name so
existing import paths keep resolving, and retains the systems container,
dependency validator and routed-systems builder.
"""

from __future__ import annotations

from collections.abc import Sequence

from .facilities import FeatureOperationBus, FeatureOperationHandle, FeatureRuntimeScope
from .pipeline_systems import (
    CapabilityContractRuntime,
    ContractMigrationRuntime,
    DurableOperationQueueRuntime,
    DurableQueueRecord,
    EffectLifetimeOrchestrator,
    EventPipelineRuntime,
    PolicyDecision,
    ProjectionRuntime,
    ReactiveDependencyGraphRuntime,
    RuntimePolicyEngine,
)
from .systems_models import (
    CapabilityProviderSpec,
    CapabilityRequirementSpec,
    CheckpointDomainSpec,
    CheckpointSpec,
    ContractMigrationSpec,
    DependencyValidationError,
    DurableOperationBindingSpec,
    DurableOperationQueueSpec,
    EffectBindingSpec,
    EventPipelineSpec,
    EventPipelineStageSpec,
    ExecutionContextSpec,
    FeatureDependencySpec,
    HealthProbeSpec,
    MigrationStepSpec,
    MigrationTargetSpec,
    ProjectionNodeSpec,
    ProjectionSpec,
    QoSPolicySpec,
    ReactiveGraphSpec,
    ReactiveNodeSpec,
    ReactiveSourceSpec,
    RecomputeNodeSpec,
    ReplacePolicySpec,
    ReplaySpec,
    RuntimePolicySpec,
    SagaSpec,
    SagaStepSpec,
    WorkflowSpec,
    WorkflowStepSpec,
    WorkloadBudgetClassSpec,
    WorkloadBudgetSpec,
)
from .systems_shared import _invoke_callable
from .workflow_systems import (
    CheckpointRecoveryRuntime,
    ExecutionContext,
    ExecutionContextRuntime,
    FeatureHealthRuntime,
    FeatureHotSwapManager,
    QoSPolicyRuntime,
    RecomputeOrchestrator,
    RuntimeReplayHarness,
    SagaCompensationRuntime,
    SagaRun,
    WorkflowCoordinator,
    WorkflowRun,
    WorkloadBudgetBrokerRuntime,
)

class RoutedRuntimeSystems:
    """Container for routed runtime meta-systems updated each frame."""

    def __init__(
        self,
        feature: object,
        *,
        execution_context: ExecutionContextRuntime | None = None,
        budget_broker: WorkloadBudgetBrokerRuntime | None = None,
        checkpoint: CheckpointRecoveryRuntime | None = None,
        saga: SagaCompensationRuntime | None = None,
        reactive_graph: ReactiveDependencyGraphRuntime | None = None,
        migration: ContractMigrationRuntime | None = None,
        policy_engine: RuntimePolicyEngine | None = None,
        effects: EffectLifetimeOrchestrator | None = None,
        event_pipelines: EventPipelineRuntime | None = None,
        durable_queue: DurableOperationQueueRuntime | None = None,
        capability_contracts: CapabilityContractRuntime | None = None,
        projection: ProjectionRuntime | None = None,
        workflow_coordinator: WorkflowCoordinator | None = None,
        recompute: RecomputeOrchestrator | None = None,
        qos: QoSPolicyRuntime | None = None,
        health: FeatureHealthRuntime | None = None,
        replay: RuntimeReplayHarness | None = None,
    ) -> None:
        self._feature = feature
        self.execution_context = execution_context
        self.budget_broker = budget_broker
        self.checkpoint = checkpoint
        self.saga = saga
        self.reactive_graph = reactive_graph
        self.migration = migration
        self.policy_engine = policy_engine
        self.effects = effects
        self.event_pipelines = event_pipelines
        self.durable_queue = durable_queue
        self.capability_contracts = capability_contracts
        self.projection = projection
        self.workflow_coordinator = workflow_coordinator
        self.recompute = recompute
        self.qos = qos
        self.health = health
        self.replay = replay

    def on_update(self, host: object) -> None:
        if self.execution_context is not None:
            self.execution_context.begin_update()
        if self.budget_broker is not None:
            self.budget_broker.begin_update()
        if self.checkpoint is not None:
            self.checkpoint.begin_update()
        if self.policy_engine is not None:
            self.policy_engine.begin_update()
        if self.qos is not None:
            self.qos.begin_update()
        if self.replay is not None and self.replay.enabled:
            self.replay.record("update_begin", {"feature": getattr(self._feature, "name", "")})

        if self.event_pipelines is not None:
            max_events = None
            if self.qos is not None and not self.qos.acquire("event_pipeline", units=1):
                max_events = 0
            if self.budget_broker is not None and not self.budget_broker.acquire(
                "event_pipeline", units=1
            ):
                max_events = 0
            decision = (
                self.policy_engine.evaluate("event_pipeline", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_events = 0
            self.event_pipelines.on_update(max_events=max_events)

        if self.projection is not None:
            max_nodes = None
            if self.qos is not None and not self.qos.acquire("projection", units=1):
                max_nodes = 0
            if self.budget_broker is not None and not self.budget_broker.acquire(
                "projection", units=1
            ):
                max_nodes = 0
            decision = (
                self.policy_engine.evaluate("projection", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_nodes = 0
            self.projection.pump(max_nodes=max_nodes)

        if self.reactive_graph is not None:
            max_nodes = None
            if self.qos is not None and not self.qos.acquire("reactive_graph", units=1):
                max_nodes = 0
            if self.budget_broker is not None and not self.budget_broker.acquire(
                "reactive_graph", units=1
            ):
                max_nodes = 0
            decision = (
                self.policy_engine.evaluate("reactive_graph", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_nodes = 0
            self.reactive_graph.pump(max_nodes=max_nodes)

        if self.recompute is not None:
            max_nodes = None
            if self.qos is not None and not self.qos.acquire("recompute", units=1):
                max_nodes = 0
            decision = (
                self.policy_engine.evaluate("recompute", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_nodes = 0
            self.recompute.pump(max_nodes=max_nodes)

        if self.workflow_coordinator is not None:
            max_steps = None
            if self.qos is not None and not self.qos.acquire("workflow", units=1):
                max_steps = 0
            if self.budget_broker is not None and not self.budget_broker.acquire(
                "workflow", units=1
            ):
                max_steps = 0
            decision = (
                self.policy_engine.evaluate("workflow", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_steps = 0
            self.workflow_coordinator.pump(max_steps=max_steps)

        if self.saga is not None:
            max_steps = None
            if self.qos is not None and not self.qos.acquire("saga", units=1):
                max_steps = 0
            if self.budget_broker is not None and not self.budget_broker.acquire("saga", units=1):
                max_steps = 0
            decision = (
                self.policy_engine.evaluate("saga", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_steps = 0
            self.saga.pump(max_steps=max_steps)

        if self.durable_queue is not None:
            max_items = None
            if self.qos is not None and not self.qos.acquire("durable_queue", units=1):
                max_items = 0
            if self.budget_broker is not None and not self.budget_broker.acquire(
                "durable_queue", units=1
            ):
                max_items = 0
            decision = (
                self.policy_engine.evaluate("durable_queue", units=1)
                if self.policy_engine is not None
                else None
            )
            if decision is not None and not decision.allowed:
                max_items = 0
            self.durable_queue.pump(max_items=max_items)

        if self.health is not None:
            self.health.run_probes(host)

        if self.replay is not None and self.replay.enabled:
            self.replay.record("update_end", {"feature": getattr(self._feature, "name", "")})

    def dispose(self) -> None:
        if self.execution_context is not None:
            self.execution_context.dispose()
        if self.budget_broker is not None:
            self.budget_broker.dispose()
        if self.checkpoint is not None:
            self.checkpoint.dispose()
        if self.saga is not None:
            self.saga.dispose()
        if self.reactive_graph is not None:
            self.reactive_graph.dispose()
        if self.migration is not None:
            self.migration.dispose()
        if self.policy_engine is not None:
            self.policy_engine.dispose()
        if self.effects is not None:
            self.effects.dispose()
        if self.event_pipelines is not None:
            self.event_pipelines.dispose()
        if self.durable_queue is not None:
            self.durable_queue.dispose()
        if self.capability_contracts is not None:
            self.capability_contracts.dispose()
        if self.projection is not None:
            self.projection.dispose()
        if self.workflow_coordinator is not None:
            self.workflow_coordinator.dispose()
        if self.recompute is not None:
            self.recompute.dispose()
        if self.qos is not None:
            self.qos.dispose()
        if self.health is not None:
            self.health.dispose()
        if self.replay is not None:
            self.replay.dispose()


def validate_feature_dependencies(
    feature: object, dependency_specs: Sequence[FeatureDependencySpec]
) -> None:
    """Validate declared feature dependencies against the manager registry."""

    if not dependency_specs:
        return
    manager = getattr(feature, "_feature_manager", None)
    if manager is None:
        raise DependencyValidationError(
            "feature dependency validation requires a registered feature manager"
        )
    known = set(manager.names())
    missing = [
        spec.feature_name
        for spec in dependency_specs
        if spec.required and spec.feature_name not in known
    ]
    if missing:
        csv = ", ".join(sorted(str(name) for name in missing))
        raise DependencyValidationError(f"missing required feature dependencies: {csv}")


def build_routed_runtime_systems(
    feature: object,
    host: object,
    *,
    runtime_scope: FeatureRuntimeScope | None = None,
    operation_bus: FeatureOperationBus | None = None,
    execution_context_spec: ExecutionContextSpec | None = None,
    budget_spec: WorkloadBudgetSpec | None = None,
    checkpoint_spec: CheckpointSpec | None = None,
    saga_specs: Sequence[SagaSpec] = (),
    reactive_graph_spec: ReactiveGraphSpec | None = None,
    migration_spec: ContractMigrationSpec | None = None,
    dependency_specs: Sequence[FeatureDependencySpec] = (),
    policy_specs: Sequence[RuntimePolicySpec] = (),
    effect_bindings: Sequence[EffectBindingSpec] = (),
    event_pipeline_specs: Sequence[EventPipelineSpec] = (),
    durable_queue_spec: DurableOperationQueueSpec | None = None,
    capability_providers: Sequence[CapabilityProviderSpec] = (),
    capability_requirements: Sequence[CapabilityRequirementSpec] = (),
    projection_spec: ProjectionSpec | None = None,
    workflow_specs: Sequence[WorkflowSpec] = (),
    recompute_nodes: Sequence[RecomputeNodeSpec] = (),
    qos_policies: Sequence[QoSPolicySpec] = (),
    health_probes: Sequence[HealthProbeSpec] = (),
    replay_spec: ReplaySpec | None = None,
) -> RoutedRuntimeSystems | None:
    """Build runtime systems for routed features from declarative specs."""

    validate_feature_dependencies(feature, tuple(dependency_specs))

    execution_context = (
        ExecutionContextRuntime(execution_context_spec)
        if execution_context_spec is not None
        else None
    )
    budget_broker = WorkloadBudgetBrokerRuntime(budget_spec) if budget_spec is not None else None
    checkpoint = None
    if checkpoint_spec is not None:
        storage = (
            _invoke_callable(checkpoint_spec.storage_factory, feature, host, runtime_scope)
            if callable(checkpoint_spec.storage_factory)
            else None
        )
        checkpoint = CheckpointRecoveryRuntime(feature, checkpoint_spec, storage=storage)

    migration = (
        ContractMigrationRuntime(feature, migration_spec)
        if migration_spec is not None
        else None
    )
    if migration is not None:
        migration.apply()

    replay = RuntimeReplayHarness(replay_spec) if replay_spec is not None else None
    policy_engine = RuntimePolicyEngine(tuple(policy_specs)) if policy_specs else None
    qos = QoSPolicyRuntime(tuple(qos_policies)) if qos_policies else None
    recompute = (
        RecomputeOrchestrator(feature, tuple(recompute_nodes), replay_harness=replay)
        if recompute_nodes
        else None
    )
    health = FeatureHealthRuntime(feature, tuple(health_probes)) if health_probes else None
    effects = None
    if effect_bindings and runtime_scope is not None:
        effects = EffectLifetimeOrchestrator(feature, runtime_scope)
        for effect_spec in effect_bindings:
            effects.register(effect_spec, host=host)
    event_pipelines = (
        EventPipelineRuntime(feature, tuple(event_pipeline_specs), replay_harness=replay)
        if event_pipeline_specs
        else None
    )
    if event_pipelines is not None and runtime_scope is not None:
        event_pipelines.bind_sources(runtime_scope, host=host)

    durable_queue = None
    if durable_queue_spec is not None:
        storage = (
            _invoke_callable(durable_queue_spec.storage_factory, feature, host, runtime_scope)
            if callable(durable_queue_spec.storage_factory)
            else None
        )
        durable_queue = DurableOperationQueueRuntime(
            durable_queue_spec,
            operation_bus=operation_bus,
            storage=storage,
            replay_harness=replay,
        )

    capability_contracts = None
    if capability_providers or capability_requirements:
        capability_contracts = CapabilityContractRuntime(feature, runtime_scope=runtime_scope)
        capability_contracts.register_providers(tuple(capability_providers), host=host)
        capability_contracts.validate_requirements(tuple(capability_requirements), target=feature)

    projection = (
        ProjectionRuntime(feature, projection_spec, replay_harness=replay)
        if projection_spec is not None
        else None
    )

    workflow = None
    if workflow_specs:
        workflow = WorkflowCoordinator(feature, operation_bus=operation_bus, replay_harness=replay)
        for workflow_spec in workflow_specs:
            workflow.register(workflow_spec)
        for workflow_spec in workflow_specs:
            if workflow_spec.auto_start:
                workflow.start(workflow_spec.name, workflow_spec.initial_payload)

    saga = (
        SagaCompensationRuntime(feature, tuple(saga_specs), replay_harness=replay)
        if saga_specs
        else None
    )

    reactive_graph = (
        ReactiveDependencyGraphRuntime(feature, reactive_graph_spec, replay_harness=replay)
        if reactive_graph_spec is not None
        else None
    )
    if reactive_graph is not None and runtime_scope is not None:
        reactive_graph.bind_sources(runtime_scope, host=host)

    if (
        execution_context is None
        and budget_broker is None
        and checkpoint is None
        and saga is None
        and reactive_graph is None
        and migration is None
        and policy_engine is None
        and effects is None
        and event_pipelines is None
        and durable_queue is None
        and capability_contracts is None
        and projection is None
        and workflow is None
        and recompute is None
        and qos is None
        and health is None
        and replay is None
    ):
        return None

    return RoutedRuntimeSystems(
        feature,
        execution_context=execution_context,
        budget_broker=budget_broker,
        checkpoint=checkpoint,
        saga=saga,
        reactive_graph=reactive_graph,
        migration=migration,
        policy_engine=policy_engine,
        effects=effects,
        event_pipelines=event_pipelines,
        durable_queue=durable_queue,
        capability_contracts=capability_contracts,
        projection=projection,
        workflow_coordinator=workflow,
        recompute=recompute,
        qos=qos,
        health=health,
        replay=replay,
    )
