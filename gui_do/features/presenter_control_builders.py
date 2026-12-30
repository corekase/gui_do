"""
Declarative presenter control builders for specs-driven UI.
User code only provides minimal specs; all registration and instantiation is automatic.
"""
from typing import Any
from collections.abc import Callable

class ControlFactory:
    def __init__(self, registry: dict[str, Callable]) -> None:
        self.registry = registry

    def create(self, spec: dict[str, Any]) -> object:
        ctrl_type = spec["type"]
        builder = self.registry[ctrl_type]

        # Accept either {"type": ..., "params": {...}} or compact specs where
        # all fields besides `type` are treated as constructor parameters.
        params = spec.get("params")
        if params is None:
            params = {key: value for key, value in spec.items() if key != "type"}
        return builder(**params)

class PanelPresenterMixin:
    """Mixin for presenters that need custom control placement during window creation.

    Override on_create() to build controls and handle window setup.
    """
    pass


def register_control_from_spec(registry: dict[str, Callable], spec: dict[str, Any]) -> None:
    ctrl_type = spec["type"]
    registry[ctrl_type] = lambda **params: spec["factory"](**params)
