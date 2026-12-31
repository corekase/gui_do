"""Scheduler helpers for Mandelbrot feature task dispatch."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from .mandelbrot_feature import MandelbrotFeature


def _run_logic_task(feature: MandelbrotFeature, host: object, logic_alias: str, runnable: str, tid: str, params: dict[str, object]) -> None:
    name = feature.bound_logic_name(alias=logic_alias)
    if name is not None:
        getattr(host, "app").run_feature_runnable(name, runnable, feature._get_scheduler(host), str(tid), params)


def _apply_task_result(feature: MandelbrotFeature, task_id: str, payload: object) -> None:
    # The scheduler message bus delivers the runnable's result as a loose `object`;
    # the mandelbrot runnables always produce a tuple, so narrow it at this adapter.
    feature._apply_result(task_id, cast(tuple[Any, ...], payload))


def queue_task(feature: MandelbrotFeature, host: object, task_id: str, logic_alias: str, runnable: str, params: dict[str, object]) -> None:
    sched = feature._get_scheduler(host)
    run_method = partial(_run_logic_task, feature, host, logic_alias, runnable)
    result_method = partial(_apply_task_result, feature, task_id)
    sched.add_task(
        task_id,
        run_method,
        parameters=params,
        message_method=result_method,
    )
    feature.task_ids.add(task_id)


__all__ = [
    "queue_task",
]
