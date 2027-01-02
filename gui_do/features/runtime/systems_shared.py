"""Shared private support helpers for the runtime systems modules.

Extracted from :mod:`gui_do.features.runtime.systems`; the helpers are
imported directly by the cluster modules, never re-exported.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from .systems_models import ProjectionNodeSpec, ReactiveNodeSpec, RecomputeNodeSpec


def _invoke_callable(handler: Callable[..., object], *args: object) -> object:
    for argc in range(len(args), -1, -1):
        try:
            return handler(*args[:argc])
        except TypeError:
            continue
    return handler()


# The node-spec dataclasses are frozen (read-only attributes); a Protocol variable
# member is settable and mypy rejects read-only implementations against it
# (probe-verified), so accept the Union of the concrete specs instead.
_NodeSpec = ReactiveNodeSpec | RecomputeNodeSpec | ProjectionNodeSpec


def _topological_order(nodes: Mapping[str, _NodeSpec]) -> tuple[str, ...]:
    order: list[str] = []
    temporary: set[str] = set()
    permanent: set[str] = set()

    def _visit(name: str) -> None:
        if name in permanent:
            return
        if name in temporary:
            raise ValueError(f"cycle in recompute graph at node: {name}")
        temporary.add(name)
        spec = nodes.get(name)
        if spec is not None:
            for dependency in spec.depends_on:
                dep = str(dependency)
                if dep in nodes:
                    _visit(dep)
        temporary.remove(name)
        permanent.add(name)
        order.append(name)

    for node_name in nodes:
        _visit(node_name)
    return tuple(order)
