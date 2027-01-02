from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from collections.abc import Callable

import pygame

from .focus_hint_constants import FOCUS_TRAVERSAL_HINT_TIMEOUT_SECONDS
from ..controls.base.ui_node import UiNode

if TYPE_CHECKING:
    from ..app.scene import Scene
    from ..app.gui_application import GuiApplication
    from ..events.gui_event import GuiEvent

_MODIFIER_KEYS: frozenset = frozenset((
    pygame.K_LSHIFT, pygame.K_RSHIFT,
    pygame.K_LCTRL, pygame.K_RCTRL,
    pygame.K_LALT, pygame.K_RALT,
    pygame.K_LGUI, pygame.K_RGUI,
))



class FocusManager:
    """Tracks keyboard focus independently from window activation.

    Optionally displays a visual focus indicator via an attached FocusVisualizer.
    """

    def __init__(self) -> None:
        self._focused_node: UiNode | None = None
        self._hint_visible = False
        self._hint_elapsed_seconds = 0.0
        self._armed_focus_target: UiNode | None = None
        self._armed_focus_elapsed_seconds = 0.0
        self._scope_focus_memory: dict[object, UiNode | None] = {"__screen__": None}
        # Stack of root nodes that constrain Tab traversal (focus scopes).
        self._scope_stack: list[UiNode] = []
        self._focus_change_listeners: list[Callable[[UiNode | None, UiNode | None], None]] = []
        self._last_hover_probe: tuple[int, int, int, int] | None = None

    def add_focus_change_listener(
        self,
        listener: Callable[[UiNode | None, UiNode | None], None],
    ) -> None:
        if listener in self._focus_change_listeners:
            return
        self._focus_change_listeners.append(listener)

    def remove_focus_change_listener(
        self,
        listener: Callable[[UiNode | None, UiNode | None], None],
    ) -> None:
        try:
            self._focus_change_listeners.remove(listener)
        except ValueError:
            return

    @property
    def focused_node(self) -> UiNode | None:
        return self._focused_node

    @property
    def focused_control_id(self) -> str | None:
        """Return the ``control_id`` of the currently focused node, or ``None``."""
        if self._focused_node is None:
            return None
        return self._focused_node.control_id

    def clear_focus(self) -> None:
        self.set_focus(None)

    def set_focus(self, node: UiNode | None, *, via_keyboard: bool = False) -> None:
        previous = self._focused_node
        if previous is node:
            if node is None:
                self._hint_visible = False
                self._hint_elapsed_seconds = 0.0
            elif via_keyboard:
                self._hint_visible = True
                self._hint_elapsed_seconds = 0.0
            return
        if previous is not None:
            previous._set_focused(False)
        self._focused_node = node
        self._hint_visible = bool(node is not None and via_keyboard)
        self._hint_elapsed_seconds = 0.0
        if node is not None:
            node._set_focused(True)
            scope_key = self._scope_key_for_window(self._find_ancestor_window(node))
            self._scope_focus_memory[scope_key] = node
        if self._focus_change_listeners:
            listeners = self._focus_change_listeners
            i = 0
            while i < len(listeners):
                listener = listeners[i]
                try:
                    listener(previous, node)
                except Exception:
                    pass
                # If the current listener remained at position i, advance.
                # If it was removed during callback, process the element that shifted into i.
                if i < len(listeners) and listeners[i] is listener:
                    i += 1

    def show_keyboard_hint_for_current_focus(self) -> None:
        """Expose hint for existing focus due to keyboard interaction."""
        if self._focused_node is not None:
            self._hint_visible = True
            self._hint_elapsed_seconds = 0.0

    def should_draw_focus_hint(self) -> bool:
        """Return whether the visual focus hint should currently be rendered."""
        return bool(self._hint_visible and self._focused_node is not None)

    @staticmethod
    def _scope_key_for_window(window: UiNode | None) -> object:
        return "__screen__" if window is None else window

    def _remembered_focus_for_scope(
        self,
        *,
        window: UiNode | None,
        candidates: list[UiNode],
    ) -> UiNode | None:
        scope_key = self._scope_key_for_window(window)
        remembered = self._scope_focus_memory.get(scope_key)
        if remembered is None:
            return None
        if remembered in candidates:
            return remembered
        self._scope_focus_memory[scope_key] = None
        return None

    def _preferred_scope_entry_target(
        self,
        *,
        _scene: Scene,
        window: UiNode | None,
        candidates: list[UiNode],
    ) -> UiNode:
        """Pick the initial focus target when entering a scope.

        For window scope: prefer remembered target, else first candidate.
        For screen scope: prefer remembered target, else first candidate.
        """
        remembered = self._remembered_focus_for_scope(window=window, candidates=candidates)
        return remembered if remembered is not None else candidates[0]

    def set_focus_by_id(self, scene: Scene, control_id: str) -> bool:
        """Find the first focusable node with *control_id* in *scene* and focus it.

        Returns ``True`` when a matching focusable node was found and focused,
        ``False`` otherwise (missing, hidden, disabled, or non-focusable).
        """
        for node in scene._walk_nodes():
            if node.control_id != control_id:
                continue
            if not node.visible or not node.enabled or not node.accepts_focus():
                return False
            self.set_focus(node)
            return True
        return False

    def restore_remembered_focus_for_window(self, scene: Scene, window: UiNode | None) -> bool:
        """Restore the remembered focused control for *window* if one is still valid.

        Returns ``True`` when a remembered focus target was restored or the
        current focus is already valid inside *window*. When no remembered
        target exists, focus is cleared so keyboard focus does not remain on a
        control from a different inactive window.
        """
        if window is None:
            return False

        candidates = self._focusable_nodes(scene, window=window)
        focused = self._focused_node
        if focused in candidates:
            return True

        remembered = self._remembered_focus_for_scope(window=window, candidates=candidates)
        if remembered is None:
            self.clear_focus()
            return False

        self.set_focus(remembered)
        return True

    def route_key_event(self, event: GuiEvent, app: GuiApplication) -> bool:
        target = self._focused_node
        if target is None:
            return False
        # Check scene membership via parent chain (O(depth)) instead of a full
        # BFS list creation (O(nodes)), which matters on every key event.
        if self._should_preserve_overlay_focus(target, app):
            return False
        if not self._is_node_in_scene(target, app.scene):
            self.clear_focus()
            return False
        if not target.visible or not target.enabled:
            self.clear_focus()
            return False
        if not self._is_focus_window_context_valid(target):
            self.clear_focus()
            return False
        # Any routed non-modifier keyboard event re-arms the hint display so the
        # next traversal interaction starts from a visible focus context.
        # Modifier-only keys (Shift, Ctrl, Alt, Meta) are excluded: they are pressed
        # before combinations such as Shift+Tab and must not pre-arm _hint_visible,
        # which would cause the subsequent Tab to skip the traversal-initiation gate.
        if not self._is_modifier_key_event(event):
            self._hint_visible = True
            self._hint_elapsed_seconds = 0.0
        if self._try_activate_focused_button(event, target):
            return True
        self._try_arm_focused_control_for_adjustment_event(event, target)
        return bool(target.handle_routed_event(event, app, theme=app.theme))

    @staticmethod
    def _should_preserve_overlay_focus(target: UiNode, app: GuiApplication) -> bool:
        control_id = str(getattr(target, "control_id", "") or "")
        if control_id != "__command_palette___list":
            return False
        overlay = getattr(app, "overlay", None)
        has_overlay = getattr(overlay, "has_overlay", None)
        return bool(callable(has_overlay) and has_overlay("__command_palette__"))

    def update(self, dt_seconds: float) -> None:
        """Advance focus-driven cosmetic states."""
        if dt_seconds <= 0.0:
            return

        if self._hint_visible:
            self._hint_elapsed_seconds += dt_seconds
            if self._hint_elapsed_seconds >= FOCUS_TRAVERSAL_HINT_TIMEOUT_SECONDS:
                self._hint_visible = False

        if self._armed_focus_target is None:
            return

        self._armed_focus_elapsed_seconds += dt_seconds
        if self._armed_focus_elapsed_seconds < FOCUS_TRAVERSAL_HINT_TIMEOUT_SECONDS:
            return

        target = self._armed_focus_target
        self._armed_focus_target = None
        self._armed_focus_elapsed_seconds = 0.0
        target.end_focus_activation_visual()

    def _try_activate_focused_button(self, event: GuiEvent, target: UiNode) -> bool:
        """
        Handle focused keyboard activation for push buttons in one place.

        Activation still occurs exactly once here. The control activation fires first,
        then the armed state (visual-only) is started and held for the shared
        focus-hint timeout.
        """
        if not (event.is_key_down(pygame.K_RETURN) or event.is_key_down(pygame.K_SPACE)):
            return False
        if not getattr(target, 'key_activatable', True):
            return False
        target._invoke_click()
        self._begin_focus_activation_visual(target)
        return True

    def _begin_focus_activation_visual(self, target: UiNode) -> None:
        if self._armed_focus_target is not None and self._armed_focus_target is not target:
            previous = self._armed_focus_target
            previous.end_focus_activation_visual()
        self._armed_focus_target = target
        self._armed_focus_elapsed_seconds = 0.0
        target.begin_focus_activation_visual()

    def _try_arm_focused_control_for_adjustment_event(
        self,
        event: GuiEvent,
        target: UiNode,
    ) -> None:
        """Arm a focused control's activation visual for non-click adjustment keys.

        This is non-consuming: key handling still flows through to ``target.handle_event``.
        """
        if bool(target.should_arm_focus_activation_for_event(event)):
            self._begin_focus_activation_visual(target)

    @staticmethod
    def _is_actionable_focus_target(node: UiNode) -> bool:
        """Return True for key-activatable controls even when excluded from Tab order."""
        invokes_click = getattr(type(node), "_invoke_click", None) is not UiNode._invoke_click
        arms_focus_visual = (
            getattr(type(node), "should_arm_focus_activation_for_event", None)
            is not UiNode.should_arm_focus_activation_for_event
        )
        if not (invokes_click or arms_focus_visual):
            return False
        return bool(getattr(node, "key_activatable", True))

    @staticmethod
    def _is_modifier_key_event(event: GuiEvent) -> bool:
        """Return True when the event's key is a bare modifier (Shift, Ctrl, Alt, Meta)."""
        return event.key in _MODIFIER_KEYS

    @staticmethod
    def _is_node_in_scene(node: UiNode, scene: Scene) -> bool:
        """Return True when *node* is reachable from *scene* via parent-chain walk.

        O(depth) instead of a full BFS list creation — safe to call on every key event.
        """
        current = node
        while current.parent is not None:
            current = current.parent
        return current in scene.nodes

    @staticmethod
    def _is_descendant(node: UiNode, ancestor: UiNode) -> bool:
        current: UiNode | None = node
        while current is not None:
            if current is ancestor:
                return True
            current = current.parent
        return False

    @staticmethod
    def _find_ancestor_task_panel(node: UiNode) -> UiNode | None:
        current: UiNode | None = node
        while current is not None:
            if current.is_task_panel():
                return current
            current = current.parent
        return None

    def _focusable_nodes(
        self,
        scene: Scene,
        *,
        window: UiNode | None = None,
        cached_walk_nodes: list[UiNode] | None = None,
    ) -> list[UiNode]:
        """Return focusable nodes from scene. Accepts optional cached BFS walk for efficiency.

        Args:
            scene: Scene to search
            window: Optional window to filter nodes to descendants of this window
            cached_walk_nodes: Optional pre-computed BFS walk list from scene._get_cached_bfs_walk()
        """
        scope_root = self.active_scope_root
        ordered: list[tuple[int, UiNode]] = []
        walk_source = cached_walk_nodes if cached_walk_nodes is not None else scene._walk_nodes()
        for walk_index, node in enumerate(walk_source):
            if not node.accepts_focus():
                continue
            # Task panels are traversed via TaskPanelFocusManager, not regular Tab.
            if self._find_ancestor_task_panel(node) is not None:
                continue
            # Combined ancestor walk: check visible/enabled chain AND find nearest
            # ancestor window in a single pass — avoids two separate ancestor walks
            # that the old _is_effectively_interactive + _is_focus_window_context_valid
            # pair would have performed.
            if not node.visible or not node.enabled:
                continue
            ancestor_window = None
            current = node.parent
            interactive = True
            while current is not None:
                if not current.visible or not current.enabled:
                    interactive = False
                    break
                if ancestor_window is None and current.is_window():
                    ancestor_window = current
                current = current.parent
            if not interactive:
                continue
            if ancestor_window is not None and not (
                ancestor_window.visible
                and ancestor_window.enabled
                and getattr(ancestor_window, "active", False)
            ):
                continue
            if window is not None and not self._is_descendant(node, window):
                continue
            if scope_root is not None and not self._is_descendant(node, scope_root):
                continue
            ordered.append((walk_index, node))
        ordered.sort(key=lambda item: (item[1].tab_index, item[0]))
        return [node for _, node in ordered]

    def cycle_focus(
        self,
        scene: Scene,
        *,
        forward: bool = True,
        window: UiNode | None = None,
        pointer_pos: tuple[int, int] | None = None,
        cached_walk_nodes: list[UiNode] | None = None,
    ) -> bool:
        focused = self._focused_node
        if focused is not None and not self._is_focus_window_context_valid(focused):
            self.clear_focus()

        if cached_walk_nodes is None:
            cached_walk_nodes = scene._get_cached_bfs_walk()
        self._reconcile_hover_state(
            scene,
            pointer_pos=pointer_pos,
            window=window,
            cached_walk_nodes=cached_walk_nodes,
        )

        candidates = self._focusable_nodes(
            scene,
            window=window,
            cached_walk_nodes=cached_walk_nodes,
        )
        if not candidates:
            self.clear_focus()
            return False

        focused = self._focused_node

        if focused is None or focused not in candidates:
            target = self._preferred_scope_entry_target(
                _scene=scene,
                window=window,
                candidates=candidates,
            )
            self.set_focus(target, via_keyboard=True)
            return True

        # Traversal initiation: with an existing focused node but no visible hint,
        # first Tab only reveals the hint. A follow-up Tab before timeout cycles.
        if not self._hint_visible:
            self.show_keyboard_hint_for_current_focus()
            return True

        current_index = next(
            (i for i, c in enumerate(candidates) if c is focused), 0
        )
        offset = 1 if forward else -1
        next_index = (current_index + offset) % len(candidates)
        next_node = candidates[next_index]
        self.set_focus(next_node, via_keyboard=True)
        return True

    def _reconcile_hover_state(
        self,
        scene: Scene,
        *,
        pointer_pos: tuple[int, int] | None,
        window: UiNode | None = None,
        cached_walk_nodes: list[UiNode] | None = None,
    ) -> None:
        """Normalize hover flags against the latest pointer position during traversal."""
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            self._last_hover_probe = None
            return
        x = int(pointer_pos[0])
        y = int(pointer_pos[1])
        probe = (x, y)
        walk_nodes = (
            cached_walk_nodes
            if cached_walk_nodes is not None
            else scene._get_cached_bfs_walk()
        )
        probe_key = (x, y, id(window), id(walk_nodes))
        if self._last_hover_probe == probe_key:
            return
        self._last_hover_probe = probe_key

        for node in walk_nodes:
            if window is not None and not self._is_descendant(node, window):
                continue
            wants_hover = bool(node.visible and node.enabled and node.rect.collidepoint(probe))
            node.reconcile_hover(wants_hover)

    def revalidate_focus(
        self,
        scene: Scene,
        cached_walk_nodes: list[UiNode] | None = None,
        app: GuiApplication | None = None,
    ) -> None:
        """If the focused node is no longer focusable, move to the nearest valid node or clear.

        Searches within the same enclosing window as the previously focused node first.
        Focus is moved without showing the keyboard hint (it is an automatic transition).

        Args:
            scene: Scene to search
            cached_walk_nodes: Optional pre-computed BFS walk list from scene._get_cached_bfs_walk()
        """
        focused = self._focused_node
        if focused is None:
            return
        if app is not None and self._should_preserve_overlay_focus(focused, app):
            return
        if not self._is_node_in_scene(focused, scene):
            self.clear_focus()
            return
        if not self._is_focus_window_context_valid(focused):
            self.clear_focus()
            return
        if focused.visible and focused.enabled and (
            focused.accepts_focus() or self._is_actionable_focus_target(focused)
        ):
            return  # still valid, nothing to do

        window = self._find_ancestor_window(focused)
        candidates = self._focusable_nodes(
            scene,
            window=window,
            cached_walk_nodes=cached_walk_nodes,
        )

        if not candidates:
            self.clear_focus()
            return

        focused_tab = focused.tab_index
        for candidate in candidates:
            if candidate.tab_index >= focused_tab:
                self.set_focus(candidate)
                return
        self.set_focus(candidates[0])

    @staticmethod
    def _find_ancestor_window(node: UiNode) -> UiNode | None:
        """Walk ancestors to find the nearest enclosing WindowControl, or None."""
        current = node.parent
        while current is not None:
            if current.is_window():
                return current
            current = current.parent
        return None

    def _is_focus_window_context_valid(self, node: UiNode) -> bool:
        """Return whether *node* is eligible for focus given ancestor window state."""
        window = self._find_ancestor_window(node)
        if window is None:
            return True
        return bool(window.visible and window.enabled and getattr(window, "active", False))

    def focusable_count(self, scene: Scene, *, window: UiNode | None = None) -> int:
        """Return the number of focusable nodes in *scene*, optionally scoped to *window*."""
        return len(self._focusable_nodes(scene, window=window))

    # ------------------------------------------------------------------
    # Focus Scope — modal focus trapping
    # ------------------------------------------------------------------

    @property
    def active_scope_root(self) -> UiNode | None:
        """Return the current scope-constraint root node, or ``None`` if unconstrained."""
        return self._scope_stack[-1] if self._scope_stack else None
