"""OverlayManager — z-ordered transient UI layer above the scene graph."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..events.gui_event import EventType, GuiEvent

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..controls.composite.overlay_panel_control import OverlayPanelControl
    from ..theme.color_theme import ColorTheme


@dataclass
class OverlayRecord:
    owner_id: str
    control: OverlayPanelControl
    dismiss_on_outside_click: bool = True
    dismiss_on_escape: bool = True
    dismiss_on_focus_lost: bool = False
    focus_owner_id: str | None = None
    consume_unhandled_keys: bool = False
    on_dismiss: Callable[[], None] | None = None
    #: Theme to draw this overlay with (e.g. a scaled view when the control that
    #: opened it lives inside a render-zoomed window). ``None`` = the scene theme.
    theme: object | None = None


@dataclass
class OverlayHandle:
    owner_id: str
    _manager: OverlayManager

    def dismiss(self) -> None:
        self._manager.hide(self.owner_id)

    @property
    def is_open(self) -> bool:
        return self._manager.has_overlay(self.owner_id)


class OverlayManager:
    """Manages transient overlay controls drawn above the scene graph."""

    def __init__(self) -> None:
        self._records: list[OverlayRecord] = []
        self._record_by_owner: dict[str, OverlayRecord] = {}
        self._index_by_owner: dict[str, int] = {}

    def show(
        self,
        owner_id: str,
        control: OverlayPanelControl,
        *,
        dismiss_on_outside_click: bool = True,
        dismiss_on_escape: bool = True,
        dismiss_on_focus_lost: bool = False,
        focus_owner_id: str | None = None,
        consume_unhandled_keys: bool = False,
        on_dismiss: Callable[[], None] | None = None,
        theme: object | None = None,
    ) -> OverlayHandle:
        """Register and show an overlay. Replaces any existing overlay with the same id."""
        self.hide(owner_id)
        record = OverlayRecord(
            owner_id=owner_id,
            control=control,
            dismiss_on_outside_click=dismiss_on_outside_click,
            dismiss_on_escape=dismiss_on_escape,
            dismiss_on_focus_lost=dismiss_on_focus_lost,
            focus_owner_id=focus_owner_id,
            consume_unhandled_keys=consume_unhandled_keys,
            on_dismiss=on_dismiss,
            theme=theme,
        )
        self._records.append(record)
        self._record_by_owner[owner_id] = record
        self._index_by_owner[owner_id] = len(self._records) - 1
        return OverlayHandle(owner_id, self)

    def hide(self, owner_id: str) -> bool:
        """Dismiss an overlay by id. Returns True if it was open."""
        record = self._record_by_owner.pop(owner_id, None)
        idx = self._index_by_owner.pop(owner_id, None)
        if record is None or idx is None:
            # Keep maps consistent in pathological partial-state scenarios.
            self._record_by_owner.pop(owner_id, None)
            self._index_by_owner.pop(owner_id, None)
            return False

        self._records.pop(idx)
        for i in range(idx, len(self._records)):
            self._index_by_owner[self._records[i].owner_id] = i

        if record.on_dismiss is not None:
            try:
                record.on_dismiss()
            except Exception:
                pass
        return True

    def hide_all(self) -> int:
        """Dismiss all overlays. Returns count dismissed."""
        count = len(self._records)
        records = self._records
        self._records = []
        self._record_by_owner.clear()
        self._index_by_owner.clear()
        for rec in records:
            if rec.on_dismiss is not None:
                try:
                    rec.on_dismiss()
                except Exception:
                    pass
        return count

    def has_overlay(self, owner_id: str) -> bool:
        return owner_id in self._record_by_owner

    def overlay_count(self) -> int:
        return len(self._records)

    def dismiss_for_focus(self, focused_control_id: str | None) -> int:
        """Dismiss overlays that opt into blur behavior when focus moves away."""
        owner_ids: list[str] = []
        for rec in self._records:
            if not rec.dismiss_on_focus_lost:
                continue
            if not rec.focus_owner_id:
                continue
            if rec.focus_owner_id != focused_control_id:
                owner_ids.append(rec.owner_id)
        dismissed = 0
        for owner_id in owner_ids:
            if self.hide(owner_id):
                dismissed += 1
        return dismissed

    def point_in_any_overlay(self, pos: tuple) -> bool:
        """Return True if pos is inside any registered overlay control's rect."""
        return any(rec.control.rect.collidepoint(pos) for rec in self._records)

    def point_in_overlay(self, owner_id: str, pos: tuple) -> bool:
        """Return True if pos lies within the specific overlay owner's rect."""
        rec = self._record_by_owner.get(owner_id)
        if rec is None:
            return False
        return bool(rec.control.rect.collidepoint(pos))

    def route_event(self, event: GuiEvent, app: GuiApplication) -> bool:
        """Route an event to overlays. Returns True only if event was consumed.

        Each control is dispatched with the SAME theme its draw used (``rec.theme``).
        Hit-testing resolves its row metrics from that theme, so an overlay opened
        from a render-zoomed window is clicked in the space it is painted in.
        """
        if not self._records:
            return False
        theme_default = getattr(app, "theme", None)

        # ESCAPE: dismiss topmost dismiss_on_escape overlay
        if event.kind == EventType.KEY_DOWN and event.key == pygame.K_ESCAPE:
            for i in range(len(self._records) - 1, -1, -1):
                rec = self._records[i]
                if rec.dismiss_on_escape:
                    owner_id = rec.owner_id
                    self.hide(owner_id)
                    return True
            return False

        # Left-button MOUSEBUTTONDOWN outside overlays: dismiss dismiss_on_outside_click overlays
        # Important: does NOT consume the event (returns False) so scene can still handle it
        pointer_down = event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1
        pointer_pos = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        await_inside_hit = bool(pointer_down and pointer_pos is not None)
        inside_hit = False
        deferred_records: list[OverlayRecord] | None = [] if await_inside_hit else None
        dismissible_owner_ids: list[str] | None = [] if pointer_down else None
        consume_unhandled_keys = False

        # rec.theme may be a ScaledThemeView — a duck-typed proxy that is not a
        # static ColorTheme subclass (see AGENTS.md "Theme-typing debt"); the
        # routed-event handoffs below carry it duck-typed (targeted ignores).
        for rec in reversed(self._records):
            if pointer_down and rec.dismiss_on_outside_click and dismissible_owner_ids is not None:
                dismissible_owner_ids.append(rec.owner_id)
            if not (rec.control.visible and rec.control.enabled):
                continue
            if event.kind in (EventType.KEY_DOWN, EventType.KEY_UP, EventType.TEXT_INPUT, EventType.TEXT_EDITING):
                consume_unhandled_keys = consume_unhandled_keys or rec.consume_unhandled_keys
            # await_inside_hit implies pointer_pos is not None; the explicit
            # conjunct narrows the Optional (mypy doesn't narrow through bool aliases).
            if await_inside_hit and pointer_pos is not None:
                if rec.control.rect.collidepoint(pointer_pos):
                    inside_hit = True
                    await_inside_hit = False
                    if deferred_records is not None:
                        for pending in deferred_records:
                            if pending.control.handle_routed_event(event, app, theme=rec.theme):  # type: ignore[arg-type]
                                return True
                        deferred_records.clear()
                    if rec.control.handle_routed_event(event, app, theme=rec.theme or theme_default):  # type: ignore[arg-type]
                        return True
                else:
                    if deferred_records is not None:
                        deferred_records.append(rec)
                continue
            if rec.control.handle_routed_event(event, app, theme=rec.theme or theme_default):  # type: ignore[arg-type]
                return True

        if pointer_down and pointer_pos is not None and not inside_hit:
            if dismissible_owner_ids is not None:
                for owner_id in dismissible_owner_ids:
                    self.hide(owner_id)
            return False

        return bool(consume_unhandled_keys)

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        """Draw all overlay controls in registration order (bottom to top).

        An overlay opened from inside a render-zoomed window carries that window's
        scaled theme, so its content scales with the window it belongs to.
        """
        for rec in self._records:
            if rec.control.visible:
                # rec.theme may be a ScaledThemeView — a duck-typed proxy that is
                # not a static ColorTheme subclass (see AGENTS.md "Theme-typing debt").
                rec.control.draw(surface, rec.theme or theme)  # type: ignore[arg-type]

    @staticmethod
    def anchor_position(
        control_size: tuple[int, int],
        target_rect: Rect,
        *,
        side: str = "below",
        align: str = "left",
        screen_rect: Rect | None = None,
    ) -> tuple[int, int]:
        """Compute overlay top-left position anchored to target_rect.

        side: "below" | "above" | "right" | "left"
        align: "left" | "right" | "center" (for below/above)
                "top" | "bottom" | "center" (for right/left)
        """
        cw, ch = int(control_size[0]), int(control_size[1])

        if side == "below":
            y = target_rect.bottom
            if align == "left":
                x = target_rect.left
            elif align == "right":
                x = target_rect.right - cw
            else:  # center
                x = target_rect.centerx - cw // 2
        elif side == "above":
            y = target_rect.top - ch
            if align == "left":
                x = target_rect.left
            elif align == "right":
                x = target_rect.right - cw
            else:
                x = target_rect.centerx - cw // 2
        elif side == "right":
            x = target_rect.right
            if align == "top":
                y = target_rect.top
            elif align == "bottom":
                y = target_rect.bottom - ch
            else:
                y = target_rect.centery - ch // 2
        else:  # left
            x = target_rect.left - cw
            if align == "top":
                y = target_rect.top
            elif align == "bottom":
                y = target_rect.bottom - ch
            else:
                y = target_rect.centery - ch // 2

        if screen_rect is not None:
            x = max(screen_rect.left, min(x, screen_rect.right - cw))
            y = max(screen_rect.top, min(y, screen_rect.bottom - ch))

        return (x, y)
