"""The Input tab: every input-tier control hosted and wired live.

Each control sits in a labelled slot laid out in design pixels, two columns wide.
The page is a test bed, not a gallery: every control reports into the status line
(``Input status: …``), so a probe can prove that a click or drag actually reached
the control instead of only proving that something was painted.
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame
from pygame import Rect

from gui_do import (
    ButtonControl,
    ButtonGroupControl,
    ChipInputControl,
    ColorPickerControl,
    DatePickerControl,
    DropdownControl,
    DropdownOption,
    ImageButtonControl,
    LabelControl,
    LayoutAxis,
    RangeSliderControl,
    ScrollbarControl,
    SliderControl,
    SpinnerControl,
    SplitButtonControl,
    TextAreaControl,
    TextInputControl,
    TimePickerControl,
    ToggleControl,
    WindowToggleButtonControl,
    UiNode,
)

from .controls_demo_page_base import ControlsDemoPage
from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
)
from gui_do.app.virtual_resolution import resolve_virtual_metric, resolve_virtual_offset

_CAPTION_H = 16
_CAPTION_GAP = 2
_ROW_GAP = 8
_COLUMN_GAP = 16
_STATUS_H = 20

# (caption, control attribute, control height) per column, design pixels.
_ROWS: tuple[tuple[str, str, int], ...] = (
    ("Button", "button", 32),
    ("Toggle", "toggle", 28),
    ("Button group", "group", 28),
    ("Slider", "slider", 24),
    ("Range slider", "range_slider", 24),
    ("Scrollbar", "scrollbar", 24),
    ("Spinner", "spinner", 30),
    ("Text input", "text_input", 30),
    ("Text area", "text_area", 92),
    ("Dropdown", "dropdown", 30),
    ("Chip input", "chip_input", 32),
    ("Split button", "split_button", 30),
    ("Image button", "image_button", 32),
    # The color picker's design layout needs its 48px bottom strip (preview 20 +
    # hex 24) plus two 4px pads and a usable SV square; a 30px slot overflows the
    # hex field into the next row at every resolution (PD-21).
    ("Colour", "color_picker", 76),
    ("Date", "date_picker", 30),
    ("Time", "time_picker", 30),
    ("Window toggle", "window_toggle", 30),
)


@dataclass(frozen=True)
class _Slot:
    caption: LabelControl
    control: UiNode


def _image_button_bitmaps(size: tuple[int, int]) -> tuple[pygame.Surface, pygame.Surface, pygame.Surface]:
    """Three plain bitmaps for the image button (idle / hover / armed)."""
    idle = pygame.Surface(size, pygame.SRCALPHA)
    idle.fill((0, 150, 150))
    pygame.draw.rect(idle, (0, 200, 200), idle.get_rect(), 2)
    hover = pygame.Surface(size, pygame.SRCALPHA)
    hover.fill((0, 200, 200))
    pygame.draw.rect(hover, (0, 100, 100), hover.get_rect(), 2)
    armed = pygame.Surface(size, pygame.SRCALPHA)
    armed.fill((0, 100, 100))
    pygame.draw.rect(armed, (238, 230, 0), armed.get_rect(), 2)
    return idle, hover, armed


class InputPage(ControlsDemoPage):
    """Input-tier controls, wired live into a status line."""

    key = "input"
    placeholder_note = None

    def __init__(self, rect: Rect, *, caption: str, host: object | None = None) -> None:
        self._slots: dict[str, _Slot] = {}
        self.status = LabelControl(
            "controls_demo_input_status", Rect(0, 0, 1, 1), "Input status: –", align="left"
        )
        # Design-px slot metrics resolve through the host's virtual resolution.
        self._slot_caption_h = resolve_virtual_metric(host, _CAPTION_H)
        self._slot_caption_gap = resolve_virtual_metric(host, _CAPTION_GAP)
        self._row_gap = resolve_virtual_metric(host, _ROW_GAP)
        self._column_gap = resolve_virtual_metric(host, _COLUMN_GAP)
        self._status_h = resolve_virtual_metric(host, _STATUS_H)
        self._rows = tuple(
            (cap, attr, resolve_virtual_metric(host, height)) for cap, attr, height in _ROWS
        )
        self._image_inset = resolve_virtual_offset(host, 8)
        super().__init__(rect, caption=caption, host=host)

    def _init_content(self, rect: Rect) -> None:
        self.panel.add_at(self.status, self._pad, self._pad)
        self._create_controls(rect)
        self.layout(rect)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _create_controls(self, rect: Rect) -> None:
        width = max(1, int(rect.width) // 2)
        self.button = ButtonControl(
            "demo_input_button", Rect(0, 0, width, 32), "Click me",
            on_click=lambda: self._set_status("button clicked"),
        )
        self.toggle = ToggleControl(
            "demo_input_toggle", Rect(0, 0, width, 28),
            text_on="Toggle on", text_off="Toggle off",
            on_toggle=lambda pressed: self._set_status(f"toggle {'on' if pressed else 'off'}"),
        )
        self.group = ButtonGroupControl(
            "demo_input_group", Rect(0, 0, width - (width // 2) - _COLUMN_GAP, 28),
            group="demo_input_group_members", text="Option A", selected=True,
            on_activate=lambda: self._set_status("group: option A"),
        )
        self.group_b = ButtonGroupControl(
            "demo_input_group_b", Rect(0, 0, width - (width // 2) - _COLUMN_GAP, 28),
            group="demo_input_group_members", text="Option B",
            on_activate=lambda: self._set_status("group: option B"),
        )
        self.slider = SliderControl(
            "demo_input_slider", Rect(0, 0, width, 24), LayoutAxis.HORIZONTAL, 0.0, 100.0, 25.0,
            on_change=lambda value, reason=None: self._set_status(f"slider {float(value):.1f}"),
        )
        self.range_slider = RangeSliderControl(
            "demo_input_range_slider", Rect(0, 0, width, 24),
            min_value=0, max_value=100, low_value=20, high_value=70,
            on_change=lambda low, high, reason=None: self._set_status(f"range {low:.0f}–{high:.0f}"),
        )
        self.scrollbar = ScrollbarControl(
            "demo_input_scrollbar", Rect(0, 0, width, 24), LayoutAxis.HORIZONTAL,
            content_size=resolve_virtual_metric(self._host, 1000),
            viewport_size=resolve_virtual_metric(self._host, 240),
            offset=0, step=resolve_virtual_metric(self._host, 24),
            on_change=lambda offset, reason=None: self._set_status(f"scroll {int(offset)}"),
        )
        self.spinner = SpinnerControl(
            "demo_input_spinner", Rect(0, 0, width, 30), value=3,
            on_change=lambda value, reason=None: self._set_status(f"spinner {value}"),
        )
        self.text_input = TextInputControl(
            "demo_input_text_input", Rect(0, 0, width, 30), placeholder="Type here",
            on_change=lambda text: self._set_status(f"text input '{text}'"),
        )
        self.text_area = TextAreaControl(
            "demo_input_text_area", Rect(0, 0, width, 92), value="Two lines\nof sample text",
            on_change=lambda text: self._set_status(f"text area {len(text)} chars"),
        )
        self.dropdown = DropdownControl(
            "demo_input_dropdown", Rect(0, 0, width, 30),
            options=[
                DropdownOption(value="one", label="First"),
                DropdownOption(value="two", label="Second"),
                DropdownOption(value="three", label="Third"),
            ],
            on_change=lambda value, reason=None: self._set_status(f"dropdown {value}"),
        )
        self.chip_input = ChipInputControl(
            "demo_input_chip_input", Rect(0, 0, width, 32), values=["python", "pygame"],
            placeholder="Add tag…",
            on_change=lambda values: self._set_status(f"chips {len(values)}"),
        )
        self.split_button = SplitButtonControl(
            "demo_input_split_button", Rect(0, 0, width, 30), label="Run",
            on_click=lambda: self._set_status("split button action"),
        )
        image_btn_h = {attr: height for _c, attr, height in self._rows}["image_button"]
        idle, hover, armed = _image_button_bitmaps((width - self._image_inset, image_btn_h))
        self.image_button = ImageButtonControl(
            "demo_input_image_button", Rect(0, 0, width - self._image_inset, image_btn_h), idle, hover, armed,
            on_click=lambda: self._set_status("image button clicked"),
        )
        self.color_picker = ColorPickerControl(
            "demo_input_color_picker", Rect(0, 0, width, 30), (30, 160, 220),
            on_change=lambda rgb: self._set_status(f"colour {rgb}"),
        )
        self.date_picker = DatePickerControl(
            "demo_input_date_picker", Rect(0, 0, width, 30),
            on_change=lambda value: self._set_status(f"date {value}"),
        )
        self.time_picker = TimePickerControl(
            "demo_input_time_picker", Rect(0, 0, width, 30), hour=9, minute=30,
            on_change=lambda hour, minute: self._set_status(f"time {hour:02d}:{minute:02d}"),
        )
        self.window_toggle = WindowToggleButtonControl(
            "demo_input_window_toggle", Rect(0, 0, width, 30),
            window_id="life_window", text_on="Life shown", text_off="Life hidden",
            on_toggle=lambda pressed: self._set_status(f"life {'shown' if pressed else 'hidden'}"),
        )

        for caption, attr, _height in self._rows:
            panel_child = getattr(self, attr)
            self.panel.add_at(panel_child, 0, 0)
            self._slots[attr] = _Slot(
                caption=LabelControl(
                    f"demo_input_caption_{attr}", Rect(0, 0, 1, self._slot_caption_h), caption, align="left"
                ),
                control=panel_child,
            )
            self.panel.add_at(self._slots[attr].caption, 0, 0)

    # ------------------------------------------------------------------
    # Live wiring
    # ------------------------------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.text = f"Input status: {text}"

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        page = Rect(rect)
        pad = self._pad
        inner_w = max(1, int(page.width) - pad * 2)
        top = page.top + pad + self._page_caption_h + self._page_caption_gap
        self.status.set_rect(Rect(page.left + pad, top, inner_w, self._status_h))
        body_top = top + self._status_h + self._page_caption_gap
        body_bottom = page.bottom - pad
        body_h = max(1, body_bottom - body_top)

        # Flow the rows into as many columns as the available height needs, so a
        # small window still contains every control instead of clipping the last
        # rows (the demo window is resizable and the page must survive that).
        row_heights = [self._slot_caption_h + self._slot_caption_gap + height + self._row_gap
                       for _c, _a, height in self._rows]
        total = sum(row_heights)
        columns = max(2, -(-total // body_h))
        columns = min(columns, len(self._rows))
        col_w = max(1, (inner_w - self._column_gap * (columns - 1)) // columns)

        x = page.left + pad
        y = body_top
        column = 0
        for (_caption, attr, height), row_h in zip(self._rows, row_heights):
            if y + row_h - self._row_gap > body_bottom and column + 1 < columns:
                column += 1
                x = page.left + pad + column * (col_w + self._column_gap)
                y = body_top
            self._place_row(attr, x, y, col_w, height)
            y += row_h

    def _place_row(self, attr: str, left: int, top: int, col_w: int, height: int) -> None:
        slot = self._slots[attr]
        slot.caption.set_rect(Rect(left, top, col_w, self._slot_caption_h))
        control_y = top + self._slot_caption_h + self._slot_caption_gap
        if attr == "group":
            half = max(1, (col_w - self._column_gap) // 2)
            slot.control.set_rect(Rect(left, control_y, half, height))
            self.group_b.set_rect(Rect(left + half + self._column_gap, control_y, half, height))
            return
        slot.control.set_rect(Rect(left, control_y, col_w, height))

    # ------------------------------------------------------------------
    # Introspection (used by probes)
    # ------------------------------------------------------------------

    def controls(self) -> tuple[object, ...]:
        """Every control the page hosts, in layout order."""
        rows = self._rows
        found: list[object] = []
        for _caption, attr, _height in rows:
            found.append(self._slots[attr].control)
        found.append(self.group_b)
        return tuple(found)

    def captions(self) -> tuple[LabelControl, ...]:
        return tuple(self._slots[attr].caption for _caption, attr, _height in self._rows)

    def control_by_id(self, control_id: str) -> object:
        for control in self.controls():
            if getattr(control, "control_id", None) == control_id:
                return control
        return None


__all__ = ["InputPage"]
