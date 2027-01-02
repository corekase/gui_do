"""Build/helpers for the main demo feature."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from gui_do import LabelControl, PanelControl, TooltipManager, WindowControl
from gui_do.app.virtual_resolution import resolve_virtual_metric
from gui_do.features.runtime.task_panel_helpers import add_right_anchored_task_panel_button
from gui_do.features.runtime.spec_models import RightAnchoredTaskPanelButtonSpec
from gui_do.features.runtime.scene_ui_helpers import (
    add_menu_strip_from_spec,
    create_auto_sized_styled_label,
    register_tooltip_attr_specs,
)
from gui_do.features.runtime.assembly import register_window_toggle_tooltips
from gui_do.features.scene.task_panel_builder import SceneTaskPanelBuilder

from .main_specs import (
    MAIN_OPT_OUT_TEST_WINDOW_TITLEBAR_CONTROLS,
    MAIN_OPT_OUT_TEST_WINDOW_VISIBLE,
    MAIN_TASK_PANEL_LAYOUT_SPEC,
    MAIN_TASK_PANEL_SCENE_NAV_SPECS,
    MAIN_TASK_PANEL_SPEC,
    MAIN_TASK_PANEL_WINDOW_TOGGLE_GROUP_SPEC,
    MAIN_TITLE_SPEC,
    MAIN_TOOLTIP_BINDINGS,
    build_main_menu_strip_spec,
    build_main_task_panel_button_specs,
)

if TYPE_CHECKING:
    from .main_feature import MainFeature


def _add_opt_out_test_window(host: object) -> None:
    text = "Non-Menu Window"
    text_w = 0
    text_h = 0
    theme = getattr(getattr(host, "app"), "theme", None)
    font_manager = getattr(theme, "fonts", None)
    if font_manager is not None and hasattr(font_manager, "font_instance"):
        try:
            size = int(font_manager.scaled_size(1.0))
            font = font_manager.font_instance("body", size=size)
            text_w, text_h = font.text_surface_size(text)
        except Exception:
            text_w = 0
            text_h = 0
    if text_w <= 0 or text_h <= 0:
        text_font = pygame.font.Font(None, resolve_virtual_metric(host, 14))
        text_w, text_h = text_font.size(text)
    # Content padding is authored in virtual-resolution space; the measured
    # text size is already physical (the font rides on the display scale).
    content_pad = resolve_virtual_metric(host, 8)
    window_w = int(text_w + (content_pad * 2))
    window_h = int(text_h + (content_pad * 2))

    window = getattr(host, "root").add(
        WindowControl(
            "opt_out_test_window",
            (window_w, window_h),
            "Non-Menu",
            use_frame_backdrop=True,
            titlebar_controls=MAIN_OPT_OUT_TEST_WINDOW_TITLEBAR_CONTROLS,
        )
    )
    setattr(host, "opt_out_test_window", window)
    window.visible = bool(MAIN_OPT_OUT_TEST_WINDOW_VISIBLE)
    content_rect = window.content_rect()
    window.add(
        LabelControl(
            "opt_out_test_label",
            Rect(content_rect.left + content_pad, content_rect.top + content_pad, int(text_w), int(text_h)),
            text,
            align="left",
        )
    )

    # Register in presentation with default window-management participation.
    setattr(host, "_opt_out_test_window_feature", SimpleNamespace(window=window))
    getattr(host, "window_presentation").register_feature_window(
        "opt_out_test",
        feature_attribute_name="_opt_out_test_window_feature",
        titlebar_controls=MAIN_OPT_OUT_TEST_WINDOW_TITLEBAR_CONTROLS,
        startup_visible=MAIN_OPT_OUT_TEST_WINDOW_VISIBLE,
    )


def build_main_scene(feature: MainFeature, host: object) -> None:
    app = getattr(host, "app")
    screen_rect = getattr(host, "screen_rect")
    window_presentation = getattr(host, "window_presentation")

    root = app.add(
        PanelControl("main_root", Rect(0, 0, screen_rect.width, screen_rect.height), draw_background=False),
        scene_name="main",
    )
    setattr(host, "root", root)

    setattr(host, "desktop_menu_bar", add_menu_strip_from_spec(
        root,
        host,
        build_main_menu_strip_spec(screen_rect.width, window_presentation.handle_window_toggle),
    ))
    setattr(host, "screen_title", root.add(
        create_auto_sized_styled_label(
            host,
            MAIN_TITLE_SPEC,
            scene_name="main",
        )
    ))

    builder = (
        SceneTaskPanelBuilder(host)
        .panel_runtime(MAIN_TASK_PANEL_SPEC)
        .slots_runtime(MAIN_TASK_PANEL_LAYOUT_SPEC)
        .add_buttons(build_main_task_panel_button_specs(host))
    )
    for nav_spec in MAIN_TASK_PANEL_SCENE_NAV_SPECS:
        builder = builder.add_scene_nav_runtime(nav_spec)
    builder = builder.with_window_toggles(
        group_spec=MAIN_TASK_PANEL_WINDOW_TOGGLE_GROUP_SPEC,
        window_presentation=window_presentation,
        attr_owner=host,
        tab_sequence_start=0,
    )

    task_panel, _task_panel_layout, task_panel_items = builder.build()
    setattr(host, "task_panel", task_panel)
    toggle_controls = task_panel_items.window_toggle_controls

    # The help button mirrors slot 0's geometry. Pass the *design* values from
    # the layout spec: add_right_anchored_task_panel_button resolves them once
    # (passing the already-physical slot rect would scale twice).
    setattr(host, "help_button", add_right_anchored_task_panel_button(
        host,
        task_panel,
        RightAnchoredTaskPanelButtonSpec(
            attr_name="help_button",
            control_id="show_help",
            label="Help (F9)",
            on_click=feature._toggle_help_overlay,
            width=int(MAIN_TASK_PANEL_LAYOUT_SPEC.item_width),
            height=int(MAIN_TASK_PANEL_LAYOUT_SPEC.item_height),
            top_offset=int(MAIN_TASK_PANEL_LAYOUT_SPEC.top_offset),
            right_padding=16,
            style="angle",
        ),
    ))

    tooltip_manager = TooltipManager(default_delay_ms=500)
    setattr(host, "_main_tooltip_manager", tooltip_manager)
    register_tooltip_attr_specs(
        host,
        tooltip_manager,
        MAIN_TOOLTIP_BINDINGS,
    )
    register_window_toggle_tooltips(tooltip_manager, toggle_controls)

    app.tile_windows()
    _add_opt_out_test_window(host)


def toggle_help_overlay(feature: MainFeature) -> None:
    overlay = feature._help_overlay
    if overlay is None:
        return
    overlay.toggle()


__all__ = [
    "build_main_scene",
    "toggle_help_overlay",
]
