"""Command palette data models: the registry record and the open-session handle."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from .command_palette_manager import CommandPaletteManager

@dataclass
class CommandEntry:
    """A single entry in the command palette registry.

    Attributes:
        entry_id:    Unique identifier used for deregistration.
        title:       Short display name shown in the palette list.
        description: Optional longer description shown as a sub-label.
        action:      Zero-argument callable invoked when the entry is selected.
        category:    Optional category prefix used in fuzzy filtering.
    """

    entry_id: str
    title: str
    action: Callable[[], None]
    description: str = ""
    category: str = ""
    scene_name: str = ""
    render_kind: str = ""
    window_visible: bool = False
    toggle_state: bool = False
    refresh_after_action: Callable[[CommandEntry], None] | None = None


class CommandPaletteHandle:
    """Handle for an open command palette session.

    Returned by :meth:`CommandPaletteManager.show`.
    """

    def __init__(self, manager: CommandPaletteManager) -> None:
        self._manager = manager

    def close(self) -> None:
        """Close the palette without executing a command."""
        self._manager.hide()

    @property
    def is_open(self) -> bool:
        return self._manager.is_open
