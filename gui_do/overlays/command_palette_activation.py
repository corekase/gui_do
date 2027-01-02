"""Palette entry activation seam: per-kind activation mixin for CommandPaletteManager."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from ..app.gui_application import GuiApplication
    from .command_palette_models import CommandEntry, CommandPaletteHandle

class _CommandPaletteActivationMixin:
    """Activate palette entries by render kind (mixin for CommandPaletteManager)."""

    if TYPE_CHECKING:
        # Manager state this seam reads/writes — declared for the type checker;
        # CommandPaletteManager owns the runtime attributes.
        _app: GuiApplication | None
        _open_rect: Rect | None
        _entry_selected_callback: Callable[[CommandEntry], None] | None
        _suppressed_select_entry_id: str | None
        _suppressed_window_select_entry_id: str | None
        _suppressed_command_toggle_select_entry_id: str | None
        _suppressed_command_button_select_entry_id: str | None

        @property
        def is_open(self) -> bool: ...

        def show(
            self,
            app: GuiApplication,
            *,
            rect: Rect | None = None,
            selected_entry_id: str | None = None,
        ) -> CommandPaletteHandle: ...

    def _activate_entry(
        self,
        idx: int,
        entry: CommandEntry,
        *,
        suppress_followup_select: bool = True,
    ) -> bool:
        if entry.render_kind == "window_toggle":
            return self._activate_window_toggle_at(
                idx, entry, suppress_followup_select=suppress_followup_select
            )
        if entry.render_kind == "command_toggle":
            return self._activate_command_toggle_at(
                idx, entry, suppress_followup_select=suppress_followup_select
            )
        if entry.render_kind == "command_button":
            return self._activate_command_button_at(
                idx, entry, suppress_followup_select=suppress_followup_select
            )
        return self._activate_default_entry_at(
            idx, entry, suppress_followup_select=suppress_followup_select
        )

    def _activate_window_toggle_at(
        self,
        idx: int,
        entry: CommandEntry,
        *,
        suppress_followup_select: bool = True,
    ) -> bool:
        reopen_rect = Rect(self._open_rect) if self._open_rect is not None else None
        reopen_app = self._app
        scene_before = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(self._entry_selected_callback):
            try:
                self._entry_selected_callback(entry)
            except Exception:
                pass
        if callable(entry.action):
            try:
                entry.action()
            except Exception:
                pass
        scene_after = str(getattr(reopen_app, "active_scene_name", "") or "")
        if suppress_followup_select:
            self._suppressed_select_entry_id = str(entry.entry_id)
        entry.window_visible = not entry.window_visible
        if suppress_followup_select:
            self._suppressed_window_select_entry_id = str(entry.entry_id)

        if not self.is_open and reopen_app is not None and scene_before == scene_after:
            self.show(reopen_app, rect=reopen_rect, selected_entry_id=str(entry.entry_id))
        elif not self.is_open:
            self._suppressed_select_entry_id = None
            self._suppressed_window_select_entry_id = None

        return True

    def _activate_command_toggle_at(
        self,
        idx: int,
        entry: CommandEntry,
        *,
        suppress_followup_select: bool = True,
    ) -> bool:
        _ = idx
        reopen_rect = Rect(self._open_rect) if self._open_rect is not None else None
        reopen_app = self._app
        scene_before = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(self._entry_selected_callback):
            try:
                self._entry_selected_callback(entry)
            except Exception:
                pass
        if callable(entry.action):
            try:
                entry.action()
            except Exception:
                pass
        scene_after = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(entry.refresh_after_action):
            try:
                entry.refresh_after_action(entry)
            except Exception:
                pass
        else:
            entry.toggle_state = not entry.toggle_state
        if suppress_followup_select:
            self._suppressed_select_entry_id = str(entry.entry_id)
            self._suppressed_command_toggle_select_entry_id = str(entry.entry_id)

        if not self.is_open and reopen_app is not None and scene_before == scene_after:
            self.show(reopen_app, rect=reopen_rect, selected_entry_id=str(entry.entry_id))
        elif not self.is_open:
            self._suppressed_select_entry_id = None
            self._suppressed_command_toggle_select_entry_id = None

        return True

    def _activate_command_button_at(
        self,
        idx: int,
        entry: CommandEntry,
        *,
        suppress_followup_select: bool = True,
    ) -> bool:
        _ = idx
        reopen_rect = Rect(self._open_rect) if self._open_rect is not None else None
        reopen_app = self._app
        scene_before = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(self._entry_selected_callback):
            try:
                self._entry_selected_callback(entry)
            except Exception:
                pass
        if callable(entry.action):
            try:
                entry.action()
            except Exception:
                pass
        scene_after = str(getattr(reopen_app, "active_scene_name", "") or "")
        if suppress_followup_select:
            self._suppressed_select_entry_id = str(entry.entry_id)
            self._suppressed_command_button_select_entry_id = str(entry.entry_id)

        if not self.is_open and reopen_app is not None and scene_before == scene_after:
            self.show(reopen_app, rect=reopen_rect, selected_entry_id=str(entry.entry_id))
        elif not self.is_open:
            self._suppressed_select_entry_id = None
            self._suppressed_command_button_select_entry_id = None

        return True

    def _activate_default_entry_at(
        self,
        idx: int,
        entry: CommandEntry,
        *,
        suppress_followup_select: bool = True,
    ) -> bool:
        _ = idx
        reopen_rect = Rect(self._open_rect) if self._open_rect is not None else None
        reopen_app = self._app
        scene_before = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(self._entry_selected_callback):
            try:
                self._entry_selected_callback(entry)
            except Exception:
                pass
        if callable(entry.action):
            try:
                entry.action()
            except Exception:
                pass
        scene_after = str(getattr(reopen_app, "active_scene_name", "") or "")
        if callable(entry.refresh_after_action):
            try:
                entry.refresh_after_action(entry)
            except Exception:
                pass
        if suppress_followup_select:
            self._suppressed_select_entry_id = str(entry.entry_id)

        if not self.is_open and reopen_app is not None and scene_before == scene_after:
            self.show(reopen_app, rect=reopen_rect, selected_entry_id=str(entry.entry_id))
        elif not self.is_open:
            self._suppressed_select_entry_id = None

        return True
