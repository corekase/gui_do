"""Controls showcase feature — tabbed gallery of all gui_do controls."""
from __future__ import annotations

from typing import ClassVar

from gui_do import (
    AnimatedImageControl,
    ControlRegistry,
    Feature,
    FrameTimer,
    LabelControl,
    NotificationCenter,
    NotificationSpec,
    ObservableValue,
    ProgressBarControl,
    TabControl,
    TaskPanelControl,
    ToastSeverity,
    UiNode,
    build_multi_column_grid_specs,
    build_notification_center,
    make_labeled_slot_height_fn,
)
from pygame import Rect
from gui_do.app.virtual_resolution import (
    resolve_virtual_metric,
    resolve_virtual_offset,
    virtual_resolution_for,
)
from gui_do.features.runtime.spec_models import (
    ObservableEffectSpec,
    RoutedRuntimeSpec,
    MenuStripSpec,
)
from gui_do.features.runtime.scene_ui_helpers import add_menu_strip_from_spec
from gui_do.features.runtime.tab_helpers import build_tab_builder_specs
from gui_do.features.runtime.assembly import (
    bind_feature_runtime,
    create_tab_control_from_specs,
    shutdown_feature_runtime,
)
from gui_do.features.scene.control_spec import ControlDefinition
from gui_do.features.lifecycle.core import ControlPlacementSpec
from .showcase_advanced_helpers import advanced_defs as advanced_defs_helper
from .showcase_basics_helpers import build_basics_specs as build_basics_specs_helper
from .showcase_data_helpers import data_defs as data_defs_helper
from .showcase_extended_helpers import extended_defs as extended_defs_helper
from .showcase_runtime_helpers import (
    apply_active_category_visibility as apply_active_category_visibility_helper,
    build_scene_task_panel as build_scene_task_panel_helper,
    col_width as col_width_helper,
    default_rect as default_rect_helper,
    on_update as on_update_helper,
    set_active_category as set_active_category_helper,
)
from .showcase_specs import (
    _CONTROLS_RUNTIME_SPEC,
    SHOWCASE_ADVANCED_COLUMNS,
    SHOWCASE_BASICS_COL_GAP,
    SHOWCASE_BASICS_COLUMNS,
    SHOWCASE_BASICS_INNER_GAP,
    SHOWCASE_CATEGORY_TAB_STRIP_GAP,
    SHOWCASE_CATEGORY_TAB_STRIP_HEIGHT,
    SHOWCASE_CATEGORY_TABS as SHOWCASE_CATEGORY_TABS_SPEC,
    SHOWCASE_CONTENT_PADDING_X,
    SHOWCASE_CONTENT_PADDING_Y,
    SHOWCASE_DATA_COLUMNS,
    SHOWCASE_EXTENDED_COLUMNS,
    SHOWCASE_IMAGE_PATH,
    SHOWCASE_LABEL_GAP,
    SHOWCASE_LABEL_HEIGHT,
    SHOWCASE_MENU_TOOLS_EXCLUDE_LABELS,
    SHOWCASE_ROOT_MARGIN_BOTTOM,
    SHOWCASE_ROOT_MARGIN_TOP,
    SHOWCASE_ROOT_MARGIN_X,
    SHOWCASE_ROW_GAP,
    SHOWCASE_SCROLLBAR_CONTENT_SIZE,
    SHOWCASE_SCROLLBAR_DEFAULT_OFFSET,
    SHOWCASE_SCROLLBAR_STEP,
    SHOWCASE_SCROLLBAR_VIEWPORT_SIZE,
    SHOWCASE_SLIDER_DEFAULT_VALUE,
    SHOWCASE_SLIDER_MAXIMUM,
    SHOWCASE_SLIDER_MINIMUM,
    SHOWCASE_TASK_PANEL_ANIMATION_STEP_PX,
    SHOWCASE_TASK_PANEL_BUTTON_HEIGHT,
    SHOWCASE_TASK_PANEL_BUTTON_LEFT,
    SHOWCASE_TASK_PANEL_BUTTON_TOP_OFFSET,
    SHOWCASE_TASK_PANEL_BUTTON_WIDTH,
    SHOWCASE_TASK_PANEL_HEIGHT,
    SHOWCASE_TASK_PANEL_HIDDEN_PEEK_PIXELS,
    SHOWCASE_TASK_PANEL_SLOT_SPACING,
)


# ---------------------------------------------------------------------------
# ShowcaseFeature
# ---------------------------------------------------------------------------

class ShowcaseFeature(Feature):
    """Tabbed control gallery showcasing standalone gui_do controls.

    Window/task-panel chrome is intentionally demonstrated in the main scene,
    where host-managed window presentation and scene task panel behavior are
    exercised with realistic toggle workflows.
    """

    HOST_REQUIREMENTS: ClassVar[dict[str, tuple[str, ...]]] = {
        "build": ("app", "scene_presentation", "control_showcase_root"),
        "bind_runtime": ("app",),
        "on_update": ("app",),
    }

    # Layout
    ROOT_MARGIN_X = SHOWCASE_ROOT_MARGIN_X
    ROOT_MARGIN_TOP = SHOWCASE_ROOT_MARGIN_TOP
    ROOT_MARGIN_BOTTOM = SHOWCASE_ROOT_MARGIN_BOTTOM
    CONTENT_PADDING_X = SHOWCASE_CONTENT_PADDING_X
    CONTENT_PADDING_Y = SHOWCASE_CONTENT_PADDING_Y
    LABEL_HEIGHT = SHOWCASE_LABEL_HEIGHT
    LABEL_GAP = SHOWCASE_LABEL_GAP
    CATEGORY_TAB_STRIP_HEIGHT = SHOWCASE_CATEGORY_TAB_STRIP_HEIGHT
    CATEGORY_TAB_STRIP_GAP = SHOWCASE_CATEGORY_TAB_STRIP_GAP
    ROW_GAP = SHOWCASE_ROW_GAP
    BASICS_COL_GAP = SHOWCASE_BASICS_COL_GAP
    BASICS_INNER_GAP = SHOWCASE_BASICS_INNER_GAP

    # Control values
    SLIDER_MINIMUM = SHOWCASE_SLIDER_MINIMUM
    SLIDER_MAXIMUM = SHOWCASE_SLIDER_MAXIMUM
    SLIDER_DEFAULT_VALUE = SHOWCASE_SLIDER_DEFAULT_VALUE
    SCROLLBAR_CONTENT_SIZE = SHOWCASE_SCROLLBAR_CONTENT_SIZE
    SCROLLBAR_VIEWPORT_SIZE = SHOWCASE_SCROLLBAR_VIEWPORT_SIZE
    SCROLLBAR_DEFAULT_OFFSET = SHOWCASE_SCROLLBAR_DEFAULT_OFFSET
    SCROLLBAR_STEP = SHOWCASE_SCROLLBAR_STEP

    IMAGE_PATH = SHOWCASE_IMAGE_PATH

    # Task panel
    TASK_PANEL_HEIGHT = SHOWCASE_TASK_PANEL_HEIGHT
    TASK_PANEL_HIDDEN_PEEK_PIXELS = SHOWCASE_TASK_PANEL_HIDDEN_PEEK_PIXELS
    TASK_PANEL_ANIMATION_STEP_PX = SHOWCASE_TASK_PANEL_ANIMATION_STEP_PX
    TASK_PANEL_BUTTON_WIDTH = SHOWCASE_TASK_PANEL_BUTTON_WIDTH
    TASK_PANEL_BUTTON_HEIGHT = SHOWCASE_TASK_PANEL_BUTTON_HEIGHT
    TASK_PANEL_BUTTON_LEFT = SHOWCASE_TASK_PANEL_BUTTON_LEFT
    TASK_PANEL_BUTTON_TOP_OFFSET = SHOWCASE_TASK_PANEL_BUTTON_TOP_OFFSET
    TASK_PANEL_SLOT_SPACING = SHOWCASE_TASK_PANEL_SLOT_SPACING

    # Category tab definitions: (key, label)
    SHOWCASE_CATEGORY_TABS = SHOWCASE_CATEGORY_TABS_SPEC

    # Column counts per category (controls laid out left-to-right across columns)
    BASICS_COLUMNS = SHOWCASE_BASICS_COLUMNS
    DATA_COLUMNS = SHOWCASE_DATA_COLUMNS
    ADVANCED_COLUMNS = SHOWCASE_ADVANCED_COLUMNS
    EXTENDED_COLUMNS = SHOWCASE_EXTENDED_COLUMNS

    def __init__(self, rect: Rect | None = None) -> None:
        super().__init__("controls_showcase", scene_name="control_showcase")
        self.rect = Rect(rect) if rect is not None else Rect(0, 0, 0, 0)

        self._host: object | None = None
        self._registry: ControlRegistry | None = None
        self._category_tabs: TabControl | None = None
        self._active_category_key: str = "input"
        self._showcase_root = None
        self._showcase_notification_center: NotificationCenter | None = None
        self._indeterminate_bar: ProgressBarControl | None = None
        self._showcase_anim_ctrl: AnimatedImageControl | None = None
        self._live_slider_value = ObservableValue(float(self.SLIDER_DEFAULT_VALUE))
        self._live_slider_label: LabelControl | None = None
        self._runtime_spec: RoutedRuntimeSpec | None = None
        self._frame_timer = FrameTimer()
        self._initial_focus_control = None
        self._pending_initial_focus = False
        self.task_panel: TaskPanelControl | None = None
        self.showcase_return_button: UiNode | None = None

    def _resolve_geometry(self, host: object) -> None:
        """Resolve design-px layout constants to physical pixels.

        Each geometry class constant is shadowed by an instance attribute
        computed from the module-level design value (never from ``self.*``),
        so repeated builds stay idempotent and the class defaults remain the
        virtual-resolution authoring values.
        """
        vr = virtual_resolution_for(host)
        self.ROOT_MARGIN_X = vr.resolve(SHOWCASE_ROOT_MARGIN_X)
        self.ROOT_MARGIN_TOP = vr.resolve(SHOWCASE_ROOT_MARGIN_TOP)
        self.ROOT_MARGIN_BOTTOM = vr.resolve(SHOWCASE_ROOT_MARGIN_BOTTOM)
        self.CONTENT_PADDING_X = vr.resolve(SHOWCASE_CONTENT_PADDING_X)
        self.CONTENT_PADDING_Y = vr.resolve(SHOWCASE_CONTENT_PADDING_Y)
        self.LABEL_HEIGHT = vr.resolve(SHOWCASE_LABEL_HEIGHT)
        self.LABEL_GAP = vr.resolve(SHOWCASE_LABEL_GAP)
        self.CATEGORY_TAB_STRIP_HEIGHT = vr.resolve(SHOWCASE_CATEGORY_TAB_STRIP_HEIGHT)
        self.CATEGORY_TAB_STRIP_GAP = vr.resolve(SHOWCASE_CATEGORY_TAB_STRIP_GAP)
        self.ROW_GAP = vr.resolve(SHOWCASE_ROW_GAP)
        self.BASICS_COL_GAP = vr.resolve(SHOWCASE_BASICS_COL_GAP)
        self.BASICS_INNER_GAP = vr.resolve(SHOWCASE_BASICS_INNER_GAP)
        self.SCROLLBAR_CONTENT_SIZE = vr.resolve(SHOWCASE_SCROLLBAR_CONTENT_SIZE)
        self.SCROLLBAR_VIEWPORT_SIZE = vr.resolve(SHOWCASE_SCROLLBAR_VIEWPORT_SIZE)
        # Scroll offset is an offset, not a size: zero is legitimate (no floor).
        self.SCROLLBAR_DEFAULT_OFFSET = resolve_virtual_offset(host, SHOWCASE_SCROLLBAR_DEFAULT_OFFSET)
        self.SCROLLBAR_STEP = vr.resolve(SHOWCASE_SCROLLBAR_STEP)

    def resolve_metric(self, px: float) -> int:
        """Resolve one design-px metric to physical pixels via the host."""
        return resolve_virtual_metric(self._host, px)

    def resolve_offset(self, px: float) -> int:
        """Resolve one design-px offset (no pixel floor) via the host."""
        return resolve_virtual_offset(self._host, px)

    def build(self, host: object) -> None:
        self._host = host
        # Geometry class constants are authored in virtual-resolution space;
        # resolve them once into instance attributes so every consumer (this
        # method and the category helpers) reads physical values. Task-panel
        # constants stay design-valued: the gui_do builders resolve them.
        self._resolve_geometry(host)
        showcase_root = getattr(host, "control_showcase_root")
        self._showcase_root = showcase_root
        showcase_menu_bar = add_menu_strip_from_spec(
            showcase_root,
            host,
            MenuStripSpec(
                control_id="control_showcase_menu_bar",
                scene_name="control_showcase",
                scenes_shown=True,
                windows_shown=False,
                scene_menu_label="Scene",
                window_menu_label="Window",
                scene_menu_insert_index=0,
                window_menu_insert_index=1,
                scene_menu_mode="add_all",
                scene_menu_include_current_scene=False,
                tools_exclude_labels=SHOWCASE_MENU_TOOLS_EXCLUDE_LABELS,
            ),
        )
        setattr(host, "control_showcase_menu_bar", showcase_menu_bar)

        if self.rect.width <= 0 or self.rect.height <= 0:
            self.rect = default_rect_helper(self, host)

        self._registry = ControlRegistry(showcase_root)

        root_content_rect = Rect(
            self.rect.left + self.CONTENT_PADDING_X,
            self.rect.top + self.CONTENT_PADDING_Y,
            max(1, self.rect.width - self.CONTENT_PADDING_X * 2),
            max(1, self.rect.height - self.CONTENT_PADDING_Y * 2),
        )

        # Category tab strip
        tab_strip_h = self.CATEGORY_TAB_STRIP_HEIGHT
        tab_strip_gap = self.CATEGORY_TAB_STRIP_GAP
        category_tabs = create_tab_control_from_specs(
            "control_showcase_category_tabs",
            Rect(root_content_rect.left, root_content_rect.top, root_content_rect.width, tab_strip_h),
            build_tab_builder_specs(self.SHOWCASE_CATEGORY_TABS, builder_prefix="", builder_suffix=""),
            selected_key=self._active_category_key,
            on_change=lambda key: set_active_category_helper(self, host, key),
        )
        category_tabs.set_accessibility(role="tablist", label="Showcase categories")
        self._registry.add_control(category_tabs)
        self._category_tabs = category_tabs

        # Content area below the tab strip.
        # All categories occupy this same rect; only the active one is visible.
        content_rect = Rect(
            root_content_rect.left,
            root_content_rect.top + tab_strip_h + tab_strip_gap,
            root_content_rect.width,
            max(1, root_content_rect.height - tab_strip_h - tab_strip_gap),
        )

        slot_h = make_labeled_slot_height_fn(self.LABEL_HEIGHT, self.LABEL_GAP)
        row_gap = self.ROW_GAP

        # Pre-compute column widths per category so control factories get correct dimensions
        data_col_w = col_width_helper(self, content_rect, self.DATA_COLUMNS)
        advanced_col_w = col_width_helper(self, content_rect, self.ADVANCED_COLUMNS)
        extended_col_w = col_width_helper(self, content_rect, self.EXTENDED_COLUMNS)

        self._showcase_notification_center = build_notification_center(
            (
                NotificationSpec("Build succeeded", title="Pipeline", severity=ToastSeverity.SUCCESS),
                NotificationSpec("Unsaved changes", title="Editor", severity=ToastSeverity.WARNING),
            ),
            max_records=6,
        )

        basics_specs = self._build_basics_specs(content_rect)
        self._registry.register(basics_specs)

        for defs, num_cols in (
            (self._data_defs(data_col_w), self.DATA_COLUMNS),
            (self._advanced_defs(advanced_col_w, host), self.ADVANCED_COLUMNS),
            (self._extended_defs(extended_col_w, host), self.EXTENDED_COLUMNS),
        ):
            specs, _ = build_multi_column_grid_specs(
                defs,
                bounds=content_rect,
                num_cols=num_cols,
                content_bottom=content_rect.bottom,
                row_gap=row_gap,
                slot_height_for=slot_h,
            )
            self._registry.register(specs)

        build_scene_task_panel_helper(self, host)
        apply_active_category_visibility_helper(self, host)
        self._initial_focus_control = getattr(host, "control_showcase_menu_bar")
        self._pending_initial_focus = True

    def bind_runtime(self, host: object) -> None:
        runtime_spec = RoutedRuntimeSpec(
            scene_name=_CONTROLS_RUNTIME_SPEC.scene_name,
            task_panel_focus_toggles=tuple(_CONTROLS_RUNTIME_SPEC.task_panel_focus_toggles),
            command_palette=_CONTROLS_RUNTIME_SPEC.command_palette,
            global_pointer_actions=tuple(_CONTROLS_RUNTIME_SPEC.global_pointer_actions),
            observable_effects=(
                ObservableEffectSpec(
                    handler=self._on_live_slider_value,
                    observable_attr_name="_live_slider_value",
                    invoke_immediately=True,
                ),
            ),
        )
        bind_feature_runtime(
            self,
            host,
            runtime_spec=runtime_spec,
            runtime_spec_attr_name="_runtime_spec",
            bind_escape_to_exit_scene="control_showcase",
        )


    def shutdown_runtime(self, host: object) -> None:
        shutdown_feature_runtime(
            self,
            host,
            runtime_spec=self._runtime_spec,
            runtime_spec_attr_name="_runtime_spec",
            bind_escape_to_exit_scene="control_showcase",
        )

    def on_update(self, host: object) -> None:
        dt = self._frame_timer.tick()
        on_update_helper(self, host, dt)

    def _on_live_slider_value(self, value: object) -> None:
        if self._live_slider_label is None:
            return
        try:
            # Observable-effect contracts hand us loose ``object`` payloads; the
            # except below catches any non-numeric value, so this conversion is safe.
            numeric = float(value)  # type: ignore[arg-type]
        except Exception:
            numeric = float(self.SLIDER_DEFAULT_VALUE)
        self._live_slider_label.text = f"Slider observable value: {numeric:.1f}"

    # ------------------------------------------------------------------
    # Control definition builders (one method per category)
    # ------------------------------------------------------------------

    def _build_basics_specs(self, bounds: Rect) -> tuple[ControlPlacementSpec, ...]:
        return build_basics_specs_helper(self, bounds)


    def _data_defs(self, col_w: int) -> list[ControlDefinition]:
        return data_defs_helper(self, col_w)

    def _advanced_defs(self, col_w: int, host: object) -> list[ControlDefinition]:
        return advanced_defs_helper(self, col_w, host)

    def _extended_defs(self, col_w: int, host: object) -> list[ControlDefinition]:
        return extended_defs_helper(self, col_w, host)
