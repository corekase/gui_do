"""Data-category builders for the controls showcase feature."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from gui_do import (
    CanvasControl,
    CanvasViewport,
    DropdownControl,
    DropdownOption,
    FrameControl,
    GridLayout,
    GridPlacement,
    LabelControl,
    LayoutAxis,
    ListItem,
    ListViewControl,
    PanelControl,
    ScrollViewControl,
    SplitterControl,
    TreeControl,
    TreeNode,
)
from gui_do.features.scene.control_spec import ControlDefinition

if TYPE_CHECKING:
    from .showcase_feature import ShowcaseFeature


def data_defs(feature: ShowcaseFeature, col_w: int) -> list[ControlDefinition]:
    # Inline design-px metrics resolve through the feature's virtual resolution.
    resolve = feature.resolve_metric
    row_h = resolve(24)
    scroll_pad = resolve(20)
    sv_h = resolve(140)
    tree_h = resolve(150)
    dropdown_h = resolve(32)
    splitter_h = resolve(60)
    canvas_h = resolve(100)
    viewport_cell_h = resolve(112)
    viewport_canvas_h = resolve(72)
    viewport_info_h = resolve(34)
    viewport_gap = resolve(6)
    content_x = feature.resolve_offset(4)
    min_pane = resolve(16)
    border_w = resolve(2)
    scroll_items = [
        "Alpha",
        "Bravo",
        "Charlie",
        "Delta",
        "Echo",
        "Foxtrot",
        "Golf",
        "Hotel",
        "India",
        "Juliet",
    ]

    def _make_scroll_view() -> ScrollViewControl:
        content_w = col_w - scroll_pad
        content_h = row_h * len(scroll_items)
        sv = ScrollViewControl(
            "control_scroll_view",
            Rect(0, 0, col_w, sv_h),
            content_width=content_w,
            content_height=content_h,
            scroll_y=True,
        )
        inner = ListViewControl(
            "sv_select_list",
            Rect(0, 0, content_w, content_h),
            [ListItem(label=item, value=item) for item in scroll_items],
            # Design row height: the control resolves it through the theme's
            # factory for the draw. Passing the already-resolved pitch here
            # scaled the rows twice (4K painted 4x design rows).
            row_height=24,
            show_scrollbar=False,
        )
        inner.set_tab_index(-1)
        inner.set_accessibility(role="listbox", label="Scroll view list")
        sv.add(inner, content_x=content_x, content_y=0)
        sv.set_content_size(content_w, content_h)
        return sv

    def _make_canvas_viewport_panel() -> PanelControl:
        panel = PanelControl("control_canvas_viewport_cell", Rect(0, 0, col_w, viewport_cell_h), draw_background=False)
        viewport = CanvasViewport(
            content_size=(2048, 1024),
            initial_offset=(192.0, 128.0),
            initial_scale=1.25,
            min_scale=0.5,
            max_scale=4.0,
        )
        canvas = CanvasControl("control_canvas_viewport_canvas", Rect(0, 0, col_w, viewport_canvas_h), max_events=64)
        world_sample = viewport.to_canvas((96, 32))
        screen_sample = viewport.to_screen((320, 240))
        offset_x, offset_y = viewport.offset
        info = LabelControl(
            "control_canvas_viewport_info",
            Rect(0, 0, col_w, viewport_info_h),
            (
                f"CanvasViewport offset ({int(offset_x)}, {int(offset_y)}) "
                f"scale {viewport.scale:.2f} | screen(96,32)->world({int(world_sample[0])},{int(world_sample[1])}) "
                f"| world(320,240)->screen({int(screen_sample[0])},{int(screen_sample[1])})"
            ),
            align="left",
        )
        layout = GridLayout(
            row_tracks=[viewport_canvas_h, viewport_gap, viewport_info_h],
            col_tracks=["1fr"],
            gap=0,
            padding=0,
        )
        layout.place(canvas, GridPlacement(row=0, col=0))
        layout.place(info, GridPlacement(row=2, col=0))
        layout.apply(Rect(0, 0, max(1, col_w), viewport_cell_h))
        panel.add_at(canvas, canvas.rect.left, canvas.rect.top)
        panel.add_at(info, info.rect.left, info.rect.top)
        return panel

    return [
        ControlDefinition(
            "list_view",
            "List View",
            sv_h,
            60,
            lambda: ListViewControl(
                "control_list_view",
                Rect(0, 0, col_w, sv_h),
                [ListItem(label=f"Item {i + 1}", value=i) for i in range(10)],
                # Design row height — the control resolves it for the draw
                # (passing the resolved pitch scaled rows twice at 4K).
                row_height=24,
                selected_index=0,
            ),
            accessibility_role="listbox",
            accessibility_label="List view",
        ),
        ControlDefinition(
            "scroll_view",
            "Scroll View",
            sv_h,
            61,
            _make_scroll_view,
            accessibility_role="group",
            accessibility_label="Scroll view",
        ),
        ControlDefinition(
            "tree",
            "Tree",
            tree_h,
            62,
            lambda: TreeControl(
                "control_tree",
                Rect(0, 0, col_w, tree_h),
                [
                    TreeNode("Desktop", expanded=True, children=[TreeNode("Window A"), TreeNode("Window B")]),
                    TreeNode("Scenes", expanded=True, children=[TreeNode("Main"), TreeNode("Control Showcase")]),
                ],
            ),
            accessibility_role="tree",
            accessibility_label="Tree control",
        ),
        ControlDefinition(
            "dropdown",
            "Dropdown",
            dropdown_h,
            63,
            lambda: DropdownControl(
                "control_dropdown",
                Rect(0, 0, col_w, dropdown_h),
                [DropdownOption(label=f"Option {i + 1}", value=i) for i in range(4)],
                placeholder="Choose",
            ),
            accessibility_role="combobox",
            accessibility_label="Dropdown",
        ),
        ControlDefinition(
            "splitter",
            "Splitter",
            splitter_h,
            64,
            lambda: SplitterControl(
                "control_splitter",
                Rect(0, 0, col_w, splitter_h),
                axis=LayoutAxis.HORIZONTAL,
                ratio=0.5,
                min_pane_size=min_pane,
            ),
            accessibility_role="separator",
            accessibility_label="Splitter",
        ),
        ControlDefinition(
            "canvas",
            "Canvas",
            canvas_h,
            67,
            lambda: CanvasControl("control_canvas", Rect(0, 0, col_w, canvas_h), max_events=64),
        ),
        ControlDefinition(
            "frame",
            "Frame",
            splitter_h,
            68,
            lambda: FrameControl("control_frame", Rect(0, 0, col_w, splitter_h), border_width=border_w),
        ),
        ControlDefinition(
            "panel",
            "Panel",
            splitter_h,
            69,
            lambda: PanelControl("control_panel", Rect(0, 0, col_w, splitter_h), draw_background=True),
        ),
        ControlDefinition(
            "canvas_viewport",
            "Canvas Viewport",
            viewport_cell_h,
            70,
            _make_canvas_viewport_panel,
            accessibility_role="group",
            accessibility_label="Canvas viewport transform sample",
        ),
    ]


__all__ = ["data_defs"]
