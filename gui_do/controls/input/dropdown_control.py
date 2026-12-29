"""DropdownControl — single-select dropdown backed by OverlayManager."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode
from ...theme.design_metrics import resolve_design_size
from ..data.list_view_control import ListItem

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance


@dataclass
class DropdownOption:
    label: str
    value: Any = field(default=None)
    enabled: bool = True
    data: Any = None

    def __post_init__(self) -> None:
        if self.value is None:
            self.value = self.label


ChangeCallback = Callable[[Any, int], None] | None

_ARROW = "▼"
_ITEM_ROW_HEIGHT = 28      # design px per popup row
_OVERLAY_ID_PREFIX = "__dropdown_overlay__"


class DropdownControl(UiNode):
    """A dropdown control that opens a list overlay on click."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        options: list[DropdownOption] | None = None,
        *,
        selected_index: int = -1,
        on_change: ChangeCallback = None,
        placeholder: str = "Select…",
        font_role: str = "medium",
        max_visible_items: int = 8,
    ) -> None:
        super().__init__(control_id, rect)
        self._options: list[DropdownOption] = list(options) if options else []
        self._selected_index: int = -1
        self._on_change: ChangeCallback = on_change
        self._placeholder: str = placeholder
        self._font_role: str = font_role
        self._max_visible_items: int = max(1, int(max_visible_items))
        self._is_open: bool = False
        self._arrow_cache: dict[tuple[int, tuple[int, int, int]], pygame.Surface] = {}
        self.tab_index = 0
        self._draw_font_role: str = "dropdown.option"

        if 0 <= selected_index < len(self._options):
            self._selected_index = selected_index
        self._ensure_selection_invariant()

    _FONT_SCALE: float = 1.125   # 18/16 — slightly larger for readability in a list

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def selected_index(self) -> int:
        return self._selected_index

    @selected_index.setter
    def selected_index(self, value: int) -> None:
        if 0 <= value < len(self._options):
            self._selected_index = value
        else:
            self._selected_index = -1
        self._ensure_selection_invariant()
        self.invalidate()

    @property
    def selected_option(self) -> DropdownOption | None:
        if 0 <= self._selected_index < len(self._options):
            return self._options[self._selected_index]
        return None

    @property
    def is_open(self) -> bool:
        return self._is_open

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_options(self, options: list[DropdownOption]) -> None:
        self._options = list(options)
        self._selected_index = -1
        self._ensure_selection_invariant()
        self.invalidate()

    def _ensure_selection_invariant(self) -> None:
        """Keep one selected option whenever options exist."""
        if not self._options:
            self._selected_index = -1
            return
        if 0 <= self._selected_index < len(self._options):
            return
        self._selected_index = 0

    def open(self, app: GuiApplication) -> None:
        if self._is_open or not self._options:
            return
        self._is_open = True
        self._show_overlay(app)
        self.invalidate()

    def close(self, app: GuiApplication) -> None:
        if not self._is_open:
            return
        self._is_open = False
        overlay_id = self._overlay_id()
        app.overlay.hide(overlay_id)
        self.invalidate()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _overlay_id(self) -> str:
        return f"{_OVERLAY_ID_PREFIX}{self.control_id}"

    def _show_overlay(self, app: GuiApplication) -> None:
        from ..composite.overlay_panel_control import OverlayPanelControl
        from ..data.list_view_control import ListViewControl

        # The popup is a scene-level overlay: screen space, and at the size the
        # control is *drawn*. Anchoring it to the design rect put it far below the
        # button inside a render-zoomed window.
        from ..base._hit_space import display_rect, display_scale

        # A popup belongs to the window that opened it: scaled rows, scaled text
        # (the overlay draws with the scaled theme handed to ``show``) and anchored
        # where the control is actually painted.
        scale = display_scale(self)
        # The list is drawn by the overlay with an already-scaled theme, so it must be
        # given the DESIGN row height: handing it the pre-scaled pixels made the draw
        # project them a second time (6 px rows became 1 px) and left blank rows in
        # the popup. That view's factory composes the app display scale on top of the
        # zoom (``factory_for`` effective = display_scale × ratio), so painted rows are
        # design × zoom × display — the panel is sized to that. The width tracks the
        # painted control (its rect is already in the control's space).
        theme_obj = getattr(app, "theme", None)
        app_display = float(getattr(theme_obj, "display_scale", 1.0) or 1.0)
        n_visible = min(self._max_visible_items, len(self._options))
        row_height = max(1, round(_ITEM_ROW_HEIGHT * scale * app_display))
        panel_height = max(1, n_visible * row_height)
        panel_width = max(1, round(self.rect.width * scale))

        pos = app.overlay.anchor_position(
            (panel_width, panel_height),
            display_rect(self),
            side="below",
            align="left",
        )
        panel_rect = Rect(pos[0], pos[1], panel_width, panel_height)
        panel = OverlayPanelControl(self._overlay_id() + "_panel", panel_rect)

        list_items = [
            ListItem(label=opt.label, value=opt.value, enabled=opt.enabled, data=opt.data)
            for opt in self._options
        ]
        list_ctrl = ListViewControl(
            self._overlay_id() + "_list",
            Rect(panel_rect.left, panel_rect.top, panel_width, panel_height),
            list_items,
            row_height=_ITEM_ROW_HEIGHT,
            selected_index=self._selected_index,
            on_select=lambda idx, item: self._on_list_select(idx, app),
        )
        panel.children.append(list_ctrl)
        list_ctrl.parent = panel

        app.overlay.show(
            self._overlay_id(),
            panel,
            theme=app.theme.scaled(scale) if hasattr(app.theme, "scaled") else None,
            dismiss_on_outside_click=True,
            dismiss_on_escape=True,
            dismiss_on_focus_lost=True,
            focus_owner_id=self.control_id,
            on_dismiss=lambda: self._on_overlay_dismiss(),
        )

    def _on_list_select(self, idx: int, app: GuiApplication) -> None:
        old_idx = self._selected_index
        self._selected_index = idx
        self.close(app)
        if old_idx != idx and self._on_change is not None:
            try:
                self._on_change(self._options[idx].value, idx)
            except Exception:
                pass
        self.invalidate()

    def _on_overlay_dismiss(self) -> None:
        self._is_open = False
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled and self.tab_index >= 0

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        if (
            event.kind == EventType.MOUSE_BUTTON_DOWN
            and event.button == 1
            and event.pos is not None
            and self.rect.collidepoint(event.pos)
        ):
            if self._is_open:
                self.close(app)
            else:
                self.open(app)
            return True

        if event.kind == EventType.KEY_DOWN and self._focused:
            k = event.key
            if k in (pygame.K_RETURN, pygame.K_SPACE):
                if not self._is_open:
                    self.open(app)
                else:
                    self.close(app)
                return True
            if k == pygame.K_ESCAPE and self._is_open:
                self.close(app)
                return True
            if not self._is_open:
                if k == pygame.K_UP:
                    new_idx = max(0, self._selected_index - 1) if self._selected_index > 0 else self._selected_index
                    if new_idx != self._selected_index:
                        self._selected_index = new_idx
                        if self._on_change is not None and 0 <= new_idx < len(self._options):
                            try:
                                self._on_change(self._options[new_idx].value, new_idx)
                            except Exception:
                                pass
                        self.invalidate()
                    return True
                if k == pygame.K_DOWN:
                    new_idx = min(len(self._options) - 1, self._selected_index + 1) if self._options else -1
                    if new_idx != self._selected_index and new_idx >= 0:
                        self._selected_index = new_idx
                        if self._on_change is not None:
                            try:
                                self._on_change(self._options[new_idx].value, new_idx)
                            except Exception:
                                pass
                        self.invalidate()
                    return True

        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self.visible:
            return
        r = self.rect
        corner = max(1, resolve_design_size(theme, 3))
        pad = max(1, resolve_design_size(theme, 6))
        pygame.draw.rect(surface, theme.medium, r, border_radius=corner)
        pygame.draw.rect(surface, theme.text, r, 1, border_radius=corner)

        font_size = theme.fonts.scaled_size(self._FONT_SCALE)
        font = theme.fonts.font_instance(self._draw_font_role, size=font_size)
        opt = self.selected_option
        label = opt.label if opt is not None else self._placeholder
        text_color = theme.text
        text_surf = font.render(label, True, text_color)
        surface.blit(text_surf, (r.x + pad, r.y + (r.height - text_surf.get_height()) // 2))

        arrow_surf = self._get_arrow_surface(font, font_size, text_color)
        surface.blit(arrow_surf, (r.right - arrow_surf.get_width() - pad, r.y + (r.height - arrow_surf.get_height()) // 2))

    def _get_arrow_surface(self, font: _FontInstance, font_size: int, color: tuple[int, int, int]) -> pygame.Surface:
        cache_key = (font_size, color)
        cached = self._arrow_cache.get(cache_key)
        if cached is not None:
            return cached
        rendered = font.render(_ARROW, True, color)
        self._arrow_cache[cache_key] = rendered
        return rendered
