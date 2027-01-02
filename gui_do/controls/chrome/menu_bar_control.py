"""Menu strip control with static and dynamic scene/window menu sections."""
from __future__ import annotations

from collections import OrderedDict
from collections import Counter
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, cast
from collections.abc import Callable, Sequence

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ...theme.design_metrics import resolve_design_size
from ...theme.font_manager import _FontInstance
from ...app.error_handling import logical_error
from ...overlays.context_menu_manager import ContextMenuItem
from ...overlays.menu_overlay_panel_base import _MenuOverlayPanelBase
from ..base._hit_space import draw_ratio
from ..base.ui_node import UiNode

if TYPE_CHECKING:
    from typing import Protocol

    from ...app.gui_application import GuiApplication
    from ...app.scene import Scene
    from ...theme.color_theme import ColorTheme, Theme

    class _WindowPresentation(Protocol):
        """Contract MenuStripControl needs from a window-presentation model.

        The runtime model is FeatureWindowPresentationModel (features tier —
        not importable from controls); stubs satisfy it duck-typed.
        """

        def toggle_window(self, window: UiNode) -> bool: ...


_ENTRY_PADDING_X = 12
_TEXT_CACHE_LIMIT = 128


@dataclass
class MenuEntry:
    """One top-level menu in the menu strip (for example File/Edit/View)."""

    label: str
    items: list[ContextMenuItem] = field(default_factory=list)
    enabled: bool = True
    flyout_min_width: int | None = None


@dataclass(frozen=True)
class SceneMenuOptions:
    """Configuration for automatic Scene menu population."""

    label: str = "Scene"
    insert_index: int = 0
    mode: str = "add_all"  # add_all | opt_in
    opt_in_scene_names: Sequence[str] = field(default_factory=tuple)
    include_current_scene: bool = False
    shown: bool = True


@dataclass(frozen=True)
class WindowMenuOptions:
    """Configuration for automatic Window menu population."""

    label: str = "Window"
    insert_index: int = 1
    shown: bool = True


class _FlyoutPanel(_MenuOverlayPanelBase):
    """Internal overlay panel rendering one flyout sub-menu."""

    _ITEM_H = 26
    _SEP_H = 8
    _PAD = 4
    _TEXT_PAD = 12
    _MIN_W = 140
    _FONT_SIZE = 17

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ContextMenuItem],
        on_close: Callable[[], None],
        *,
        scale: float = 1.0,
    ) -> None:
        # A flyout opened from a render-zoomed window belongs to that window: its
        # rows, padding and text follow the same ratio it is drawn at.
        scale = max(0.05, float(scale))
        super().__init__(
            control_id,
            rect,
            items,
            on_close,
            item_height=max(1, round(self._ITEM_H * scale)),
            separator_height=max(1, round(self._SEP_H * scale)),
            padding=max(1, round(self._PAD * scale)),
            text_padding=max(1, round(self._TEXT_PAD * scale)),
            min_width=max(1, round(self._MIN_W * scale)),
            font_size=max(1, round(self._FONT_SIZE * scale)),
        )

    @classmethod
    # Flyout sizing classmethod: the name accidentally collides with the base
    # _MenuOverlayPanelBase.measure and the inherited UiNode.measure (LayoutPass
    # alias) — deliberately different contracts.
    def measure(  # type: ignore[override]
        cls,
        items: list[ContextMenuItem],
        *,
        theme: Theme | None = None,
        min_width: int | None = None,
        scale: float = 1.0,
    ) -> tuple[int, int]:
        # The metrics are design constants; a flyout that belongs to a zoomed
        # window must be measured at that window's ratio, or the panel comes out
        # design-sized around scaled rows.
        ratio = max(0.05, float(scale))
        resolved_min_width = max(
            1, round((cls._MIN_W if min_width is None else max(1, int(min_width))) * ratio)
        )
        return _MenuOverlayPanelBase.measure(
            items,
            item_height=max(1, round(cls._ITEM_H * ratio)),
            separator_height=max(1, round(cls._SEP_H * ratio)),
            padding=max(1, round(cls._PAD * ratio)),
            text_padding=max(1, round(cls._TEXT_PAD * ratio)),
            min_width=resolved_min_width,
            # Measure text at the same scaled point size the panel draws at, or
            # the measured widths are design-sized around scaled rows.
            font_size=max(1, round(cls._FONT_SIZE * ratio)),
            theme=theme,
        )


class MenuStripControl(UiNode):
    """Unified menu strip for static entries and dynamic Scene/Window menus."""

    _FONT_SCALE: float = 1.0625

    def __init__(
        self,
        control_id: str,
        entries: list[MenuEntry] | None = None,
        *,
        app: GuiApplication | None = None,
        scene_name: str | None = None,
        scene_menu: SceneMenuOptions | None = None,
        window_menu: WindowMenuOptions | None = None,
        scene_items_provider: Callable[[], list[ContextMenuItem]] | None = None,
        window_items_provider: Callable[[], list[ContextMenuItem]] | None = None,
        on_scene_selected: Callable[[str], None] | None = None,
        on_window_toggled: Callable[[UiNode, bool], object] | None = None,
        window_presentation: _WindowPresentation | None = None,
    ) -> None:
        # The strip is scene chrome: its design height rides on the app's
        # display scale (virtual resolution), resolved exactly once here.
        strip_scale = 1.0
        virtual_resolution = getattr(app, "virtual_resolution", None)
        if virtual_resolution is not None:
            strip_scale = float(virtual_resolution.scale_factor)
        super().__init__(
            control_id,
            Rect(0, 0, 0, self.__class__.preferred_height(strip_scale)),
        )
        self._app = app
        # The strip's display scale (virtual-resolution factor). The flyout is a
        # scene-level overlay whose rows must be physical pixels matching the
        # bar, so it composes this with the window render zoom at open time.
        self._strip_scale = strip_scale
        self._scene_name = scene_name
        self._scene_menu = scene_menu if scene_menu is not None else SceneMenuOptions(shown=False)
        self._window_menu = (
            window_menu
            if window_menu is not None
            else WindowMenuOptions(shown=False)
        )
        self._scene_items_provider = scene_items_provider
        self._window_items_provider = window_items_provider
        self._on_scene_selected = on_scene_selected
        self._on_window_toggled = on_window_toggled
        self._window_presentation = window_presentation

        self._base_entries: list[MenuEntry] = list(entries) if entries else []
        self._entries: list[MenuEntry] = []
        self._open_index: int = -1
        self._hovered_index: int = -1
        self._open_flyout_rect: Rect | None = None
        self._last_app: GuiApplication | None = None
        self.tab_index = 0
        self._draw_font_role: str = "menu_bar.entry"
        self._entry_rects_cache_key: tuple | None = None
        self._entry_rects_cache: list[Rect] = []
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._dynamic_flyout_min_width_by_label: dict[str, int] = {}
        self._window_order_rank_by_scene: dict[str, dict[str, int]] = {}
        self._window_order_next_by_scene: dict[str, int] = {}
        self.refresh_entries()

    def on_mount(self, parent: UiNode | None) -> None:
        """Infer position and width from parent on attachment."""
        if parent is not None:
            existing = next(
                (c for c in parent.children if isinstance(c, MenuStripControl) and c is not self),
                None,
            )
            if existing is not None:
                raise logical_error(
                    "can only have one menu bar in this scope",
                    subsystem="controls",
                    operation="add_child",
                    details={
                        "scope": getattr(parent, "control_id", repr(parent)),
                        "existing": existing.control_id,
                    },
                    source_skip_frames=1,
                )
            self.rect.topleft = (int(parent.rect.x), int(parent.rect.y))
            self.rect.width = parent.rect.width

    def is_menu_bar(self) -> bool:
        return True

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @classmethod
    def preferred_height(cls, scale: float = 1.0) -> int:
        """Return the standard height for a menu strip bar.

        Menu strips are always positioned at (0, 0) and fill the full width of
        their parent panel or window — both are inferred automatically on mount.
        The height alone needs no caller input (it is set from this value), but
        the classmethod is exposed so layout code can reserve the right vertical
        space before the control is added::

            MenuStripControl("my_menu", entries=[...])

        ``scale`` is the display scale (virtual-resolution factor): the design
        height is authored in virtual pixels and resolved to physical pixels.
        """
        return max(1, round(28 * max(0.05, float(scale))))

    def set_entries(self, entries: list[MenuEntry]) -> None:
        self._base_entries = list(entries)
        self.refresh_entries()

    def append_entry(self, entry: MenuEntry) -> None:
        self._base_entries.append(entry)
        self.refresh_entries()

    def insert_entry(self, index: int, entry: MenuEntry) -> None:
        target = max(0, min(int(index), len(self._base_entries)))
        self._base_entries.insert(target, entry)
        self.refresh_entries()

    def accepts_focus(self) -> bool:
        return True

    def on_focus_changed(self, is_focused: bool) -> None:
        if is_focused:
            return
        if self._open_index < 0:
            return
        if self._last_app is None:
            return
        self._dismiss_flyout(self._last_app)

    @property
    def entries(self) -> list[MenuEntry]:
        return list(self._entries)

    def refresh_entries(self) -> None:
        merged_entries: list[MenuEntry] = list(self._base_entries)
        dynamic_insertions: list[tuple[int, MenuEntry]] = []

        if self._scene_menu.shown:
            scene_items = self._build_scene_items()
            dynamic_insertions.append(
                (
                    int(self._scene_menu.insert_index),
                    MenuEntry(
                        str(self._scene_menu.label),
                        scene_items,
                        enabled=True,
                        flyout_min_width=self._dynamic_flyout_min_width_by_label.get(
                            str(self._scene_menu.label),
                        ),
                    ),
                )
            )

        if self._window_menu.shown:
            window_items = self._build_window_items()
            dynamic_insertions.append(
                (
                    int(self._window_menu.insert_index),
                    MenuEntry(
                        str(self._window_menu.label),
                        window_items,
                        enabled=True,
                        flyout_min_width=self._dynamic_flyout_min_width_by_label.get(
                            str(self._window_menu.label),
                        ),
                    ),
                )
            )

        for offset, (insert_index, entry) in enumerate(
            sorted(dynamic_insertions, key=lambda item: item[0]),
        ):
            target = max(0, min(int(insert_index) + offset, len(merged_entries)))
            merged_entries.insert(target, entry)

        self._set_entries_preserving_state(merged_entries)

    # ------------------------------------------------------------------
    # Geometry helpers
    # ------------------------------------------------------------------

    def _entry_padding_x(self, theme: Theme | None = None) -> int:
        """Horizontal padding inside a menu entry, in the caller's space.

        The padding is a design value: used raw inside a scaled draw it made every
        entry ~3x wider than its label at small zooms, so the hitboxes no longer
        lined up with the text (and the strip overflowed the bar).
        """
        if theme is None:
            return int(_ENTRY_PADDING_X)
        return max(2, resolve_design_size(theme, _ENTRY_PADDING_X))

    def _entry_rects(self, theme: Theme | None) -> list[Rect]:
        if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
            raise RuntimeError(
                "MenuStripControl requires a non-None theme with a valid 'fonts' attribute.",
            )
        scaled_size = theme.fonts.scaled_size(self._FONT_SCALE)
        labels = tuple(entry.label for entry in self._entries)
        font_revision = getattr(theme.fonts, "revision", 0)
        cache_key = (
            self.rect.x,
            self.rect.y,
            self.rect.height,
            labels,
            font_revision,
            scaled_size,
            self._entry_padding_x(theme),
        )
        if self._entry_rects_cache_key == cache_key:
            return self._entry_rects_cache

        rects: list[Rect] = []
        x = self.rect.x
        y = self.rect.y
        h = self.rect.height
        pad = self._entry_padding_x(theme)
        font = theme.fonts.font_instance(self._draw_font_role, size=scaled_size)
        for entry in self._entries:
            if font:
                if hasattr(font, "text_size"):
                    tw = cast(_FontInstance, font).text_size(entry.label)[0]
                else:
                    tw = cast(pygame.font.Font, font).size(entry.label)[0]
            else:
                tw = len(entry.label) * 8
            w = tw + pad * 2
            rects.append(Rect(x, y, w, h))
            x += w
        self._entry_rects_cache_key = cache_key
        self._entry_rects_cache = rects
        return rects

    def _hover_index_from_pointer(self, pointer_pos: tuple[int, int] | None, er: list[Rect]) -> int:
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return -1
        for i, r in enumerate(er):
            if r.collidepoint(pointer_pos):
                return i
        return -1

    def _sync_open_menu_with_highlight(self, app: GuiApplication, er: list[Rect]) -> None:
        if self._open_index < 0 or self._hovered_index < 0:
            return
        if self._hovered_index == self._open_index:
            return
        if self._hovered_index >= len(self._entries):
            return
        if not self._entries[self._hovered_index].enabled:
            return
        self._dismiss_flyout(app)
        self._open_flyout(self._hovered_index, app, er)

    def _navigable_entry_indices(self) -> list[int]:
        return [
            i
            for i, entry in enumerate(self._entries)
            if entry.enabled and bool(entry.items)
        ]

    @staticmethod
    def _cycle_entry_index(indices: list[int], current: int, step: int) -> int:
        if not indices:
            return -1
        if current not in indices:
            return indices[0]
        current_pos = indices.index(current)
        return indices[(current_pos + step) % len(indices)]

    def _open_for_keyboard(
        self,
        app: GuiApplication,
        er: list[Rect],
        *,
        index: int | None = None,
    ) -> bool:
        indices = self._navigable_entry_indices()
        if not indices:
            return False
        target = indices[0] if index is None else int(index)
        if target not in indices:
            target = indices[0]
        self._dismiss_flyout(app)
        self._open_flyout(target, app, er)
        self._hovered_index = target
        self.invalidate()
        return True

    def _cycle_top_level_menu(self, app: GuiApplication, er: list[Rect], *, step: int) -> bool:
        indices = self._navigable_entry_indices()
        if not indices:
            return False
        current = self._open_index if self._open_index >= 0 else self._hovered_index
        target = self._cycle_entry_index(indices, current, step)
        if target < 0:
            return False
        return self._open_for_keyboard(app, er, index=target)

    def _pointer_in_open_menu_elements(self, pointer_pos: tuple[int, int] | None) -> bool:
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return False
        if self.rect.collidepoint(pointer_pos):
            return True
        return bool(
            self._open_flyout_rect is not None
            and self._open_flyout_rect.collidepoint(pointer_pos)
        )

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        if not self.visible or not self.enabled:
            return False
        if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
            raise RuntimeError(
                "MenuStripControl.handle_event requires a "
                "non-None theme with a valid 'fonts' attribute."
            )

        self._last_app = app
        if getattr(event, "kind", None) in (
            EventType.MOUSE_MOTION,
            EventType.MOUSE_BUTTON_DOWN,
            EventType.KEY_DOWN,
        ):
            self.refresh_entries()
        er = self._entry_rects(theme)

        if event.kind == EventType.MOUSE_MOTION:
            pos = event.pos
            if pos is None:
                return False
            self._hovered_index = -1
            for i, r in enumerate(er):
                if r.collidepoint(pos):
                    self._hovered_index = i
                    break
            if (
                self._hovered_index >= 0
                and self._open_index < 0
                and self._entries[self._hovered_index].enabled
                and self._entries[self._hovered_index].items
            ):
                self._open_flyout(self._hovered_index, app, er)
            self._sync_open_menu_with_highlight(app, er)
            if self._hovered_index < 0 and not self._pointer_in_open_menu_elements(pos):
                if self._open_index >= 0:
                    self._dismiss_flyout(app)
                self._hovered_index = -1
            self.invalidate()
            return self.rect.collidepoint(pos)

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None:
                return False
            for i, r in enumerate(er):
                if r.collidepoint(pos) and self._entries[i].enabled:
                    if self._open_index == i:
                        self._dismiss_flyout(app)
                    else:
                        self._dismiss_flyout(app)
                        self._open_flyout(i, app, er)
                    return True
            if self._open_index >= 0:
                self._dismiss_flyout(app)
            return self.rect.collidepoint(pos)

        if event.kind == EventType.KEY_DOWN:
            if event.key == pygame.K_LEFT:
                return self._cycle_top_level_menu(app, er, step=-1)
            if event.key == pygame.K_RIGHT:
                return self._cycle_top_level_menu(app, er, step=1)
            if event.key in (pygame.K_DOWN, pygame.K_UP):
                if self._open_index >= 0:
                    return False
                return self._open_for_keyboard(app, er)
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if self._open_index >= 0:
                    self._dismiss_flyout(app)
                    return True
                return self._open_for_keyboard(app, er)
            if event.key == pygame.K_ESCAPE and self._open_index >= 0:
                self._dismiss_flyout(app)
                return True

        return False

    def update(self, dt_seconds: float) -> None:
        super().update(dt_seconds)
        self._refresh_open_flyout_if_needed()

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return

        bar_bg = getattr(theme, "panel", (40, 40, 50))
        text_col = theme.text
        disabled_col = (text_col[0] >> 1, text_col[1] >> 1, text_col[2] >> 1)
        hover_col = theme.highlight
        border_col = getattr(theme, "border", (60, 60, 70))

        font_size = theme.fonts.scaled_size(self._FONT_SCALE)
        font = theme.fonts.font_instance(self._draw_font_role, size=font_size)

        pygame.draw.rect(surface, bar_bg, self.rect)
        # PD-28: the bottom border is a design hairline; resolve it through the
        # draw ratio so a 4K session paints 2x weight (identity byte-exact).
        hairline = max(1, round(1 * draw_ratio(theme)))
        pygame.draw.line(
            surface, border_col,
            (self.rect.left, self.rect.bottom - hairline),
            (self.rect.right, self.rect.bottom - hairline),
            width=hairline,
        )

        er = self._entry_rects(theme)
        if self._last_app is not None and hasattr(self._last_app, "logical_pointer_pos"):
            pointer_pos = self._last_app.logical_pointer_pos
        else:
            pointer_pos = (0, 0)
        pointer_hovered = self._hover_index_from_pointer(pointer_pos, er)
        if pointer_hovered != self._hovered_index:
            self._hovered_index = pointer_hovered
            if self._last_app is not None:
                self._sync_open_menu_with_highlight(self._last_app, er)
        draw_hovered_index = pointer_hovered if pointer_hovered >= 0 else self._hovered_index

        for i, (entry, r) in enumerate(zip(self._entries, er)):
            if (i == self._open_index or i == draw_hovered_index) and entry.enabled:
                pygame.draw.rect(surface, hover_col, r)
            col = disabled_col if not entry.enabled else text_col
            if font:
                # The point size belongs in the key: without it the first draw's bitmap
                # (often the design-size one taken while the window paints natively
                # during a tab switch) was reused at every zoom, so the labels stayed at
                # the wrong size until something cleared the cache.
                cache_key = (self._draw_font_role, font_size, entry.label, col)
                txt = self._get_cached_text_surface(font, cache_key, entry.label, col)
                surface.blit(
                    txt,
                    (r.x + self._entry_padding_x(theme), r.y + (r.height - txt.get_height()) // 2),
                )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _set_entries_preserving_state(self, entries: list[MenuEntry]) -> None:
        old_open_label = None
        old_hover_label = None
        if 0 <= self._open_index < len(self._entries):
            old_open_label = self._entries[self._open_index].label
        if 0 <= self._hovered_index < len(self._entries):
            old_hover_label = self._entries[self._hovered_index].label

        self._entries = list(entries)
        self._entry_rects_cache_key = None
        self._entry_rects_cache = []
        self._text_cache.clear()

        def _index_for_label(label: str | None) -> int:
            if label is None:
                return -1
            for i, entry in enumerate(self._entries):
                if entry.label == label:
                    return i
            return -1

        self._open_index = _index_for_label(old_open_label)
        self._hovered_index = _index_for_label(old_hover_label)
        self.invalidate()

    @staticmethod
    def _entry_state_signature(entry: MenuEntry) -> tuple:
        items = [
            (
                str(getattr(item, "label", "")),
                bool(getattr(item, "enabled", True)),
                bool(getattr(item, "separator", False)),
                bool(getattr(item, "_menu_window_checkbox", False)),
                bool(getattr(item, "_menu_window_visible", False)),
            )
            for item in entry.items
        ]
        return (str(entry.label), bool(entry.enabled), tuple(items), entry.flyout_min_width)

    def _get_cached_text_surface(
        self,
        font: _FontInstance,
        cache_key: tuple,
        label: str,
        color: tuple[int, ...],
    ) -> pygame.Surface:
        surface = self._text_cache.get(cache_key)
        if surface is not None:
            self._text_cache.move_to_end(cache_key)
            return surface
        surface = font.render(label, True, color)
        self._text_cache[cache_key] = surface
        if len(self._text_cache) > _TEXT_CACHE_LIMIT:
            self._text_cache.popitem(last=False)
        return surface

    def _refresh_open_flyout_if_needed(self) -> None:
        app = self._last_app if self._last_app is not None else self._app
        if app is None or self._open_index < 0:
            return

        old_index = int(self._open_index)
        old_label = None
        old_signature = None
        if 0 <= old_index < len(self._entries):
            old_entry = self._entries[old_index]
            old_label = str(old_entry.label)
            old_signature = self._entry_state_signature(old_entry)

        self.refresh_entries()

        if self._open_index < 0:
            if old_label is not None:
                app.overlay.hide(f"_menubar_{self.control_id}_{old_index}")
            return

        if not (0 <= self._open_index < len(self._entries)):
            return

        refreshed_entry = self._entries[self._open_index]
        refreshed_signature = self._entry_state_signature(refreshed_entry)
        if refreshed_signature == old_signature:
            return

        theme = getattr(app, "theme", None)
        if theme is None or getattr(theme, "fonts", None) is None:
            return
        target_index = int(self._open_index)
        er = self._entry_rects(theme)
        self._dismiss_flyout(app)
        self._open_flyout(target_index, app, er)

    def _dismiss_flyout(self, app: GuiApplication) -> None:
        if self._open_index >= 0:
            owner = f"_menubar_{self.control_id}_{self._open_index}"
            app.overlay.hide(owner)
            self._open_index = -1
            self._open_flyout_rect = None
            self.invalidate()

    def _resolve_strip_scale(self, app: GuiApplication | None) -> float:
        """Display scale for flyout geometry, resolved at call time.

        ``_strip_scale`` is read from the app's virtual resolution at
        construction; a strip built app-less (embedded chrome such as the
        controls demo tab) keeps 1.0 there. The flyout is a scene-level
        overlay that must match the resolved bar, so prefer the live app's
        scale when one is reachable (PD-17).
        """
        virtual_resolution = (
            getattr(app, "virtual_resolution", None) if app is not None else None
        )
        if virtual_resolution is not None:
            return float(virtual_resolution.scale_factor)
        return self._strip_scale

    def _open_flyout(self, index: int, app: GuiApplication, er: list[Rect]) -> None:
        if index < 0 or index >= len(self._entries):
            return
        entry = self._entries[index]
        if not entry.items:
            return
        from ..base._hit_space import display_rect, display_scale

        owner = f"_menubar_{self.control_id}_{index}"
        # The flyout is a scene-level overlay in screen space: its rows are
        # physical pixels. Compose the window render zoom (display_scale(self),
        # 1.0 for scene chrome) with the strip's display scale so the flyout
        # matches the bar instead of staying at design pixels on a 4K display.
        # The scale is resolved at call time: an app-less strip keeps 1.0 in
        # ``_strip_scale`` (see ``_resolve_strip_scale``).
        scale = display_scale(self) * self._resolve_strip_scale(app)
        # The entry rect is in this control's space; the flyout is a scene-level
        # overlay, so it is anchored where the entry is *painted* and sized at the
        # window's ratio (a design-space anchor opened it far below the bar).
        er_rect = display_rect(self, er[index])
        flyout_theme = (
            app.theme.scaled(scale)
            if hasattr(getattr(app, "theme", None), "scaled")
            else getattr(app, "theme", None)
        )
        w, h = _FlyoutPanel.measure(
            entry.items,
            theme=flyout_theme,
            min_width=entry.flyout_min_width,
            scale=scale,
        )
        # Ensure each dropdown is never narrower than its top-level menu entry.
        if w < er_rect.width:
            w = int(er_rect.width)
        screen = app.surface.get_rect()
        fx = er_rect.x
        fy = er_rect.bottom
        if fx + w > screen.right:
            fx = screen.right - w
        if fy + h > screen.bottom:
            fy = er_rect.y - h

        panel = _FlyoutPanel(
            owner, Rect(fx, fy, w, h), entry.items,
            on_close=lambda: self._dismiss_flyout(app),
            scale=scale,
        )
        app.overlay.show(
            owner,
            panel,
            dismiss_on_outside_click=True,
            dismiss_on_escape=True,
            on_dismiss=lambda: self._on_flyout_dismissed(index),
            theme=flyout_theme,
        )
        self._open_index = index
        self._open_flyout_rect = Rect(fx, fy, w, h)
        self.invalidate()

    def _on_flyout_dismissed(self, index: int) -> None:
        if self._open_index == index:
            self._open_index = -1
            self._open_flyout_rect = None
            self.invalidate()

    def _build_scene_items(self) -> list[ContextMenuItem]:
        if self._scene_items_provider is not None:
            try:
                provider_items = self._scene_items_provider() or []
            except Exception:
                provider_items = []
            for item in provider_items:
                item._menu_scene_compact = True
            self._set_auto_scene_menu_flyout_min_width(
                self._scene_menu.label,
                provider_items,
                theme=getattr(self._app, "theme", None),
            )
            return provider_items

        if self._app is None:
            self._set_auto_scene_menu_flyout_min_width(self._scene_menu.label, [])
            return []

        active = str(getattr(self._app, "active_scene_name", ""))
        scene_pretty_name_fn = getattr(self._app, "scene_pretty_name", None)
        items: list[ContextMenuItem] = []
        for scene in self._allowed_scene_names():
            if scene == active and not bool(self._scene_menu.include_current_scene):
                continue
            pretty = str(scene)
            if callable(scene_pretty_name_fn):
                pretty = str(scene_pretty_name_fn(scene))
            item = ContextMenuItem(pretty, action=partial(self._select_scene, scene))
            item._menu_scene_compact = True
            items.append(item)
        self._set_auto_scene_menu_flyout_min_width(
            self._scene_menu.label,
            items,
            theme=getattr(self._app, "theme", None),
        )
        return items

    def _set_auto_scene_menu_flyout_min_width(
        self,
        menu_label: str,
        items: list[ContextMenuItem],
        theme: ColorTheme | None = None,
    ) -> None:
        longest = 0
        font: _FontInstance | pygame.font.Font | None = None
        if theme is not None and getattr(theme, "fonts", None) is not None:
            try:
                font = theme.fonts.font_instance("title", size=_FlyoutPanel._FONT_SIZE)
            except Exception:
                font = None
        for item in items:
            if bool(getattr(item, "separator", False)):
                continue
            text = str(getattr(item, "label", ""))
            try:
                if font is None:
                    font = pygame.font.SysFont(None, int(_FlyoutPanel._FONT_SIZE))
                text_w = (
                    cast(_FontInstance, font).text_size(text)[0]
                    if hasattr(font, "text_size")
                    else cast(pygame.font.Font, font).size(text)[0]
                )
            except Exception:
                text_w = len(text) * 8
            # 5px inset + longest entry text width + 5px end gutter.
            entry_width = 5 + int(text_w) + 5
            longest = max(longest, entry_width)
        if longest > 0:
            self._dynamic_flyout_min_width_by_label[str(menu_label)] = int(longest)
            return
        self._dynamic_flyout_min_width_by_label.pop(str(menu_label), None)

    def _allowed_scene_names(self) -> list[str]:
        if self._app is None:
            return []
        scene_names_fn = getattr(self._app, "scene_names", None)
        if not callable(scene_names_fn):
            return []
        names = [str(name) for name in scene_names_fn()]

        mode = str(self._scene_menu.mode).strip().lower()
        if mode == "opt_in":
            allowed_opt_in = {str(name) for name in self._scene_menu.opt_in_scene_names}
            return [name for name in names if name in allowed_opt_in]

        features = getattr(self._app, "features", None)
        feature_map = getattr(features, "_features", None)
        active = str(getattr(self._app, "active_scene_name", ""))
        if feature_map is None or not hasattr(feature_map, "values"):
            return [name for name in names if name != "default"]

        scene_counts: Counter[str] = Counter()
        for feature in feature_map.values():
            scene_name = getattr(feature, "scene_name", None)
            if isinstance(scene_name, str) and scene_name:
                scene_counts[scene_name] += 1

        allowed: list[str] = []
        for name in names:
            if name == "default" and scene_counts.get("default", 0) <= 0:
                continue
            if scene_counts and scene_counts.get(name, 0) <= 0 and name != active:
                continue
            allowed.append(name)
        return allowed

    def _build_window_items(self) -> list[ContextMenuItem]:
        if self._window_items_provider is not None:
            try:
                provider_items = self._window_items_provider() or []
            except Exception:
                provider_items = []
            self._set_dynamic_flyout_min_width(
                self._window_menu.label,
                provider_items,
                theme=getattr(self._app, "theme", None),
            )
            return provider_items

        scene = self._resolve_scene()
        if scene is None:
            self._set_dynamic_flyout_min_width(self._window_menu.label, [])
            return []

        presentation_menu_windows = getattr(self._window_presentation, "menu_windows", None)
        if callable(presentation_menu_windows):
            try:
                active_scene_name = (
                    str(getattr(self._app, "active_scene_name", "") or "")
                    if self._app is not None
                    else ""
                )
                pairs = tuple(
                    presentation_menu_windows(
                        scene_name=active_scene_name if active_scene_name else None,
                    )
                    or ()
                )
            except Exception:
                pairs = None

            if pairs is not None:
                window_items: list[ContextMenuItem] = []
                for _binding, window in pairs:
                    window_name = str(getattr(window, "title", "") or window.control_id)
                    item = ContextMenuItem(window_name, action=partial(self._toggle_window, window))
                    item._menu_window_checkbox = True
                    item._menu_window_visible = bool(window.visible)
                    window_items.append(item)
                self._set_auto_window_menu_flyout_min_width(
                    self._window_menu.label,
                    window_items,
                    theme=getattr(self._app, "theme", None),
                )
                return window_items

        # Get all windows from the scene
        windows: list[UiNode] = [node for node in scene._walk_nodes() if node.is_window()]

        # Filter by presentation-model registration when available; otherwise include all.
        if self._window_presentation is not None and hasattr(self._window_presentation, "bindings"):
            bindings = self._window_presentation.bindings() or ()
            registered_bindings = {
                str(getattr(b, "key", "")): b
                for b in bindings
            }
            # Map windows to their binding keys via the presentation model.
            windows_by_key = {}
            for binding_key in registered_bindings:
                get_window = getattr(self._window_presentation, "get_window", None)
                if callable(get_window):
                    window = get_window(binding_key)
                    if window is not None:
                        windows_by_key[id(window)] = window
            # Only include windows that are registered in the presentation model.
            windows = [w for w in windows if id(w) in windows_by_key]

        scene_order_key = self._window_scene_order_key(scene)
        windows.sort(key=lambda window: self._window_order_rank(scene_order_key, window))
        items: list[ContextMenuItem] = []
        for window in windows:
            window_name = str(getattr(window, "title", "") or window.control_id)
            item = ContextMenuItem(window_name, action=partial(self._toggle_window, window))
            # Tag auto-generated window items so flyout drawing can render checkbox glyphs.
            item._menu_window_checkbox = True
            item._menu_window_visible = bool(window.visible)
            items.append(item)
        self._set_auto_window_menu_flyout_min_width(
            self._window_menu.label,
            items,
            theme=getattr(self._app, "theme", None),
        )
        return items

    def _set_auto_window_menu_flyout_min_width(
        self,
        menu_label: str,
        items: list[ContextMenuItem],
        theme: ColorTheme | None = None,
    ) -> None:
        longest = 0
        line_height = int(_FlyoutPanel._ITEM_H)
        checkbox_size = max(1, line_height - 4)
        font: _FontInstance | pygame.font.Font | None = None
        if theme is not None and getattr(theme, "fonts", None) is not None:
            try:
                font = theme.fonts.font_instance("title", size=_FlyoutPanel._FONT_SIZE)
            except Exception:
                font = None
        for item in items:
            if bool(getattr(item, "separator", False)):
                continue
            text = str(getattr(item, "label", ""))
            try:
                if font is None:
                    font = pygame.font.SysFont(None, int(_FlyoutPanel._FONT_SIZE))
                text_w = (
                    cast(_FontInstance, font).text_size(text)[0]
                    if hasattr(font, "text_size")
                    else cast(pygame.font.Font, font).size(text)[0]
                )
            except Exception:
                text_w = len(text) * 8
            entry_width = 3 + checkbox_size + 3 + int(text_w) + 3 + 5
            longest = max(longest, entry_width)
        if longest > 0:
            self._dynamic_flyout_min_width_by_label[str(menu_label)] = int(longest)
            return
        self._dynamic_flyout_min_width_by_label.pop(str(menu_label), None)

    def _measure_item_label_width(self, label: str, theme: ColorTheme | None = None) -> int:
        text = str(label)
        try:
            font: _FontInstance | pygame.font.Font | None = None
            if theme is not None and getattr(theme, "fonts", None) is not None:
                font = theme.fonts.font_instance("title", size=17)
            if font is None:
                font = pygame.font.SysFont(None, 17)
            text_w = (
                cast(_FontInstance, font).text_size(text)[0]
                if hasattr(font, "text_size")
                else cast(pygame.font.Font, font).size(text)[0]
            )
        except Exception:
            text_w = len(text) * 8
        return int(text_w) + 40

    def _set_dynamic_flyout_min_width(
        self,
        menu_label: str,
        items: list[ContextMenuItem],
        theme: ColorTheme | None = None,
    ) -> None:
        longest = 0
        for item in items:
            if bool(getattr(item, "separator", False)):
                continue
            longest = max(
                longest,
                self._measure_item_label_width(getattr(item, "label", ""), theme=theme),
            )
        if longest > 0:
            self._dynamic_flyout_min_width_by_label[str(menu_label)] = longest
            return
        self._dynamic_flyout_min_width_by_label.pop(str(menu_label), None)

    def _window_scene_order_key(self, scene: object) -> str:
        if self._scene_name:
            return str(self._scene_name)
        if self._app is not None:
            active_scene_name = str(getattr(self._app, "active_scene_name", "")).strip()
            if active_scene_name:
                return active_scene_name
        scene_name = str(getattr(scene, "name", "")).strip()
        if scene_name:
            return scene_name
        return f"scene:{id(scene)}"

    @staticmethod
    def _window_order_key(window: UiNode) -> str:
        control_id = str(getattr(window, "control_id", "")).strip()
        if control_id:
            return control_id
        title = str(getattr(window, "title", "")).strip()
        if title:
            return f"title:{title}"
        return f"window:{id(window)}"

    def _window_order_rank(self, scene_order_key: str, window: UiNode) -> int:
        ranks = self._window_order_rank_by_scene.setdefault(scene_order_key, {})
        key = self._window_order_key(window)
        existing = ranks.get(key)
        if existing is not None:
            return existing
        next_rank = self._window_order_next_by_scene.get(scene_order_key, 0)
        ranks[key] = next_rank
        self._window_order_next_by_scene[scene_order_key] = next_rank + 1
        return next_rank

    def _select_scene(self, scene_name: str) -> None:
        if self._app is None:
            return
        active_scene = str(getattr(self._app, "active_scene_name", ""))
        if str(scene_name) == active_scene:
            return
        if self._on_scene_selected is not None:
            self._on_scene_selected(scene_name)
            return
        switch_scene = getattr(self._app, "switch_scene", None)
        if callable(switch_scene):
            switch_scene(scene_name)

    def _toggle_window(self, window: UiNode) -> None:
        if (
            self._window_presentation is not None
            and self._window_presentation.toggle_window(window)
        ):
            return
        next_visible = not bool(window.visible)
        setter = (
            self._resolve_builtin_visibility_setter(self._app, window)
            if self._app is not None
            else None
        )
        if setter is not None:
            setter(next_visible)
            return
        if self._app is not None and next_visible:
            raise_window = getattr(self._app, "raise_window", None)
            if callable(raise_window):
                raise_window(window, relayout=False)
        window.visible = next_visible
        if self._on_window_toggled is not None:
            self._on_window_toggled(window, next_visible)
            return
        if self._app is not None:
            tile_windows = getattr(self._app, "tile_windows", None)
            if callable(tile_windows):
                if next_visible:
                    tile_windows(
                        newly_visible=(window,),
                        raised_windows=(window,),
                        as_visibility_event=True,
                    )
                else:
                    try:
                        tile_windows(as_visibility_event=True, force=True)
                    except TypeError:
                        tile_windows()

    @staticmethod
    def _resolve_builtin_visibility_setter(
        app: GuiApplication,
        window: object,
    ) -> Callable[[bool], None] | None:
        control_id = str(getattr(window, "control_id", "")).strip()
        if not control_id.endswith("_window"):
            return None
        window_key = control_id[: -len("_window")]
        if not window_key:
            return None
        method_name = f"set_{window_key}_window_visible"

        app_method = getattr(app, method_name, None)
        if callable(app_method):
            return app_method

        features = getattr(app, "features", None)
        feature_hosts = getattr(features, "_feature_hosts", None)
        if isinstance(feature_hosts, dict):
            for host in feature_hosts.values():
                host_method = getattr(host, method_name, None)
                if callable(host_method):
                    return host_method
        return None

    def _resolve_scene(self) -> Scene | None:
        if self._app is None:
            return None
        current_scene = getattr(self._app, "scene", None)
        active_scene_name = getattr(self._app, "active_scene_name", None)
        if self._scene_name is None or active_scene_name == self._scene_name:
            return current_scene
        has_scene = getattr(self._app, "has_scene", None)
        create_scene = getattr(self._app, "create_scene", None)
        if callable(has_scene) and callable(create_scene) and has_scene(self._scene_name):
            return create_scene(self._scene_name)
        return None


__all__ = [
    "MenuEntry",
    "MenuStripControl",
    "SceneMenuOptions",
    "WindowMenuOptions",
    "_FlyoutPanel",
]
