from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from pygame import Rect

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from .spec_models import (
        FeatureSpec,
        WindowSpec,
        WindowTitlebarControlsSpec,
    )
    from ..lifecycle.core import TabPanelManager
    from ..lifecycle.presentation import FeatureWindowPresentationModel


def _normalize_titlebar_controls_spec(
    spec: WindowTitlebarControlsSpec | dict | None,
) -> dict[str, bool]:
    if spec is None:
        return {
            "include_window_hide_image_button": True,
            "menus_enabled": True,
        }
    if isinstance(spec, dict):
        raw = spec
    else:
        raw = {
            "include_window_hide_image_button": getattr(spec, "include_window_hide_image_button", None),
            "menus_enabled": getattr(spec, "menus_enabled", None),
        }
    hide_value = raw.get("include_window_hide_image_button")
    menus_enabled_value = raw.get("menus_enabled")
    return {
        "include_window_hide_image_button": True if hide_value is None else bool(hide_value),
        "menus_enabled": True if menus_enabled_value is None else bool(menus_enabled_value),
    }


def instantiate_features_from_specs(
    host: object, feature_specs: Sequence[FeatureSpec]
) -> None:
    """Instantiate feature objects from specs and attach them to host attributes."""
    for spec in feature_specs:
        setattr(host, spec.attr_name, spec.factory())


def register_features_from_specs(
    app: GuiApplication, host: object, feature_specs: Sequence[FeatureSpec]
) -> None:
    """Register instantiated host feature attributes to the application."""
    for spec in feature_specs:
        feature = getattr(host, spec.attr_name)
        app.register_feature(feature, host=host)


def register_window_presentation_specs(
    window_presentation: FeatureWindowPresentationModel, window_specs: Sequence[WindowSpec]
) -> None:
    """Register feature-window presentation bindings from declarative window specs."""
    for spec in window_specs:
        kwargs: dict[str, Any] = {
            "feature_attribute_name": spec.feature_attribute_name,
            "toggle_attribute_name": spec.toggle_attribute_name,
            "action_name": spec.action_name,
            "action_label": spec.action_label,
            "task_panel_toggle_button_id": spec.task_panel_toggle_button_id,
            "task_panel_label": spec.task_panel_label,
            "task_panel_style": spec.task_panel_style,
            "task_panel_slot_index": spec.task_panel_slot_index,
            "accessibility_label": spec.accessibility_label,
        }
        if hasattr(spec, "window_effects"):
            kwargs["window_effects"] = spec.window_effects
        if hasattr(spec, "titlebar_controls"):
            kwargs["titlebar_controls"] = _normalize_titlebar_controls_spec(spec.titlebar_controls)
        if hasattr(spec, "startup_visible"):
            kwargs["startup_visible"] = bool(spec.startup_visible)
        window_presentation.register_feature_window(spec.key, **kwargs)


def register_window_tab_builders(
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    rect: Rect,
    tab_specs: Iterable[tuple[str, str]],
) -> None:
    """Register tab content builders from declarative (tab_key, builder_attr) specs."""
    for tab_key, builder_attr in tab_specs:
        builder = getattr(feature, str(builder_attr), None)
        if not callable(builder):
            raise AttributeError(f"Missing tab builder '{builder_attr}' for tab '{tab_key}'")
        tab_manager.register(str(tab_key), builder(host, Rect(rect)))
