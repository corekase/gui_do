"""Runtime effect/service/scope/operation-bus bindings for routed features.

Extracted from the assembly facade (module-split campaign T1.2). Holds the
self-contained binding primitives that ``setup_routed_runtime`` /
``shutdown_routed_runtime`` compose: event-subscription tokens,
service-scope/factory resolution, runtime-scope creation, store/observable/
signal effect bindings, and the feature-scoped operation bus. The routed-
runtime orchestrators remain in ``assembly`` because they also wire scene-UI
helpers (hotkeys, palette, shortcut overlay, task-panel focus toggles).
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from ...app.service_scope import ServiceScope
from .facilities import FeatureOperationBus, FeatureRuntimeScope
from .spec_models import (
    EventSubscriptionSpec,
    ObservableEffectSpec,
    RoutedRuntimeSpec,
    ServiceBindingSpec,
    ServiceConsumerSpec,
    SignalEffectSpec,
    StoreSelectorSpec,
    StoreSubscriptionSpec,
)

if TYPE_CHECKING:
    from ...events.event_bus import EventBus


def bind_feature_event_subscription(
    feature: object,
    app_events: EventBus | None,
    spec: EventSubscriptionSpec,
) -> object:
    """Create and store an event subscription token on a feature attribute."""
    if app_events is None or not hasattr(app_events, "subscribe"):
        setattr(feature, str(spec.attr_name), None)
        return None
    token = app_events.subscribe(str(spec.topic), spec.handler, scope=spec.scope)
    setattr(feature, str(spec.attr_name), token)
    return token


def unbind_feature_event_subscription(
    feature: object,
    app_events: EventBus | None,
    *,
    attr_name: str,
) -> bool:
    """Unsubscribe and clear a feature-owned event subscription token attribute."""
    token = getattr(feature, str(attr_name), None)
    if token is None:
        return False
    if app_events is None or not hasattr(app_events, "unsubscribe"):
        setattr(feature, str(attr_name), None)
        return False
    app_events.unsubscribe(token)
    setattr(feature, str(attr_name), None)
    return True


def _resolve_parent_runtime_service_scope(host: object) -> ServiceScope | None:
    runtime_scope = getattr(host, "runtime_scope", None)
    scope = getattr(runtime_scope, "service_scope", None)
    if isinstance(scope, ServiceScope):
        return scope
    app = getattr(host, "app", None)
    app_scope = getattr(app, "service_scope", None)
    if isinstance(app_scope, ServiceScope):
        return app_scope
    return None


def _invoke_runtime_factory(
    factory: Callable[..., object],
    feature: object,
    host: object | None,
    runtime_scope: FeatureRuntimeScope,
) -> object:
    try:
        signature = inspect.signature(factory)
    except (TypeError, ValueError):
        return factory(feature, host, runtime_scope)
    parameters = tuple(signature.parameters.values())
    if any(parameter.kind is inspect.Parameter.VAR_POSITIONAL for parameter in parameters):
        return factory(feature, host, runtime_scope)
    positional = [
        parameter
        for parameter in parameters
        if parameter.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    argc = len(positional)
    if argc <= 0:
        return factory()
    if argc == 1:
        return factory(feature)
    if argc == 2:
        return factory(feature, host)
    return factory(feature, host, runtime_scope)


def create_feature_runtime_scope(
    feature: object,
    host: object,
    spec: RoutedRuntimeSpec,
) -> FeatureRuntimeScope:
    """Create and attach a lifecycle-owned runtime scope for a feature."""
    scope = FeatureRuntimeScope(parent_scope=_resolve_parent_runtime_service_scope(host))
    attr_name = str(getattr(spec, "runtime_scope_attr_name", "runtime_scope") or "")
    if attr_name:
        setattr(feature, attr_name, scope)
    return scope


def bind_feature_runtime_services(
    feature: object,
    host: object,
    runtime_scope: FeatureRuntimeScope,
    bindings: Sequence[ServiceBindingSpec],
) -> None:
    """Instantiate and publish feature-owned runtime services."""
    for binding in bindings:
        instance = _invoke_runtime_factory(binding.factory, feature, host, runtime_scope)
        runtime_scope.bind_service(binding.key, instance, owned=bool(binding.owned))
        attr_name = str(binding.attr_name)
        if attr_name:
            setattr(feature, attr_name, instance)


def resolve_feature_runtime_services(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    consumers: Sequence[ServiceConsumerSpec],
) -> None:
    """Resolve runtime services into feature attributes."""
    for consumer in consumers:
        attr_name = str(consumer.attr_name)
        if bool(consumer.required):
            instance = runtime_scope.get_service(consumer.key)
        else:
            instance = runtime_scope.get_optional_service(consumer.key)
        setattr(feature, attr_name, instance)


def _resolve_runtime_store(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    *,
    store_attr_name: str,
    service_key: object | None,
) -> object:
    if service_key is not None:
        return runtime_scope.get_service(service_key)
    return getattr(feature, str(store_attr_name))


def _resolve_runtime_observable(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    spec: ObservableEffectSpec,
) -> object:
    if spec.observable_attr_name:
        return getattr(feature, str(spec.observable_attr_name))
    if spec.service_key is not None:
        return runtime_scope.get_service(spec.service_key)
    if spec.observable_factory is not None:
        return _invoke_runtime_factory(spec.observable_factory, feature, None, runtime_scope)
    raise ValueError(
        "ObservableEffectSpec requires observable_attr_name, service_key, or observable_factory"
    )


def _resolve_runtime_signal(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    spec: SignalEffectSpec,
) -> object:
    if spec.signal_attr_name:
        return getattr(feature, str(spec.signal_attr_name))
    if spec.service_key is not None:
        return runtime_scope.get_service(spec.service_key)
    if spec.signal_factory is not None:
        return _invoke_runtime_factory(spec.signal_factory, feature, None, runtime_scope)
    raise ValueError("SignalEffectSpec requires signal_attr_name, service_key, or signal_factory")


def bind_store_subscriptions(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    subscriptions: Sequence[StoreSubscriptionSpec],
) -> None:
    """Bind AppStateStore key subscriptions into the runtime scope."""
    for spec in subscriptions:
        store = _resolve_runtime_store(
            feature,
            runtime_scope,
            store_attr_name=str(spec.store_attr_name),
            service_key=spec.service_key,
        )
        unsubscribe = getattr(store, "subscribe")(str(spec.state_key), spec.handler)
        runtime_scope.add_cleanup(unsubscribe)
        if spec.invoke_immediately:
            spec.handler(getattr(store, "get")(str(spec.state_key)))


def bind_store_selectors(
    feature: object,
    runtime_scope: FeatureRuntimeScope,
    selectors: Sequence[StoreSelectorSpec],
) -> None:
    """Bind selector-backed AppStateStore effects into the runtime scope."""
    for spec in selectors:
        store = _resolve_runtime_store(
            feature,
            runtime_scope,
            store_attr_name=str(spec.store_attr_name),
            service_key=spec.service_key,
        )
        selector = getattr(store, "select")(
            spec.selector,
            depends_on=(set(spec.depends_on) if spec.depends_on else None),
        )
        if spec.attr_name:
            setattr(feature, str(spec.attr_name), selector)
        runtime_scope.add_cleanup(selector.subscribe(spec.handler))
        if spec.invoke_immediately:
            spec.handler(selector.value)


def bind_observable_effects(
    feature: object,
    host: object,
    runtime_scope: FeatureRuntimeScope,
    effects: Sequence[ObservableEffectSpec],
) -> None:
    """Bind observable subscriptions into the runtime scope."""
    for spec in effects:
        if spec.observable_factory is not None:
            observable = _invoke_runtime_factory(
                spec.observable_factory, feature, host, runtime_scope
            )
        else:
            observable = _resolve_runtime_observable(feature, runtime_scope, spec)
        runtime_scope.subscribe(observable, spec.handler)
        if spec.invoke_immediately and hasattr(observable, "value"):
            spec.handler(observable.value)


def bind_signal_effects(
    feature: object,
    host: object,
    runtime_scope: FeatureRuntimeScope,
    effects: Sequence[SignalEffectSpec],
) -> None:
    """Bind signal connections into the runtime scope."""
    for spec in effects:
        if spec.signal_factory is not None:
            signal = _invoke_runtime_factory(spec.signal_factory, feature, host, runtime_scope)
        else:
            signal = _resolve_runtime_signal(feature, runtime_scope, spec)
        connection = (
            getattr(signal, "connect_once")(spec.handler)
            if spec.once
            else getattr(signal, "connect")(spec.handler)
        )
        runtime_scope.own_connection(connection)


def create_feature_operation_bus(
    feature: object,
    host: object,
    runtime_scope: FeatureRuntimeScope,
    spec: RoutedRuntimeSpec,
) -> FeatureOperationBus | None:
    """Create and configure a feature-scoped operation bus when requested."""
    needs_bus = bool(
        spec.operations
        or spec.failure_policies
        or spec.operation_service_key is not None
        or spec.operation_bus_attr_name
    )
    if not needs_bus:
        return None
    app = getattr(host, "app", None)
    bus = FeatureOperationBus(
        feature=feature,
        host=host,
        runtime_scope=runtime_scope,
        timers=getattr(app, "timers", None),
        event_bus=getattr(app, "events", None),
    )
    runtime_scope.own_disposable(bus)
    if spec.operation_bus_attr_name:
        setattr(feature, str(spec.operation_bus_attr_name), bus)
    if spec.operation_service_key is not None:
        runtime_scope.bind_service(spec.operation_service_key, bus, owned=False)
    for policy in spec.failure_policies:
        bus.register_failure_policy(
            str(policy.name),
            retries=int(policy.retries),
            retry_delay_seconds=float(policy.retry_delay_seconds),
            timeout_seconds=policy.timeout_seconds,
            publish_topic=policy.publish_topic,
            publish_scope=policy.publish_scope,
        )
    for operation in spec.operations:
        runtime_scope.add_cleanup(
            bus.register(
                str(operation.name),
                operation.handler,
                failure_policy=operation.failure_policy,
            )
        )
    return bus
