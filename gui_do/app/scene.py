from typing import Optional
from collections.abc import Callable
from typing import TYPE_CHECKING

from pygame import Rect

from ..events.gui_event import EventPhase, EventType, GuiEvent
from ..controls.base.ui_node import UiNode
from ..theme.color_theme import ColorTheme

if TYPE_CHECKING:
    from collections.abc import Generator
    import pygame
    from ..app.gui_application import GuiApplication
    from ..data.invalidation import InvalidationTracker


def _hit_rect(node: UiNode) -> Rect:
    """Geometry used for hit-testing: the on-screen rect when zoomed.

    A render-zoomed window keeps its natural rect for layout and draws into
    ``display_rect``; pointer routing must follow what the user sees.
    """
    display = getattr(node, "display_rect", None)
    return display if isinstance(display, Rect) else node.rect


def _shown(node: object) -> bool:
    """Visibility as rendered: the node's flag **and every ancestor's**, minus workspace
    suppression.

    Checking only the node's own flag let a control of a hidden window keep receiving (and
    consuming) events: task-bar windows that start hidden still have their pages' widgets at
    design coordinates, so a click meant for a visible window could be swallowed by a hidden
    window's control that happens to overlap the point — "the buttons sometimes do nothing".
    ``window.visible`` stays user intent (task panel, transitions); the tiler marks windows of
    non-current workspaces with ``_workspace_hidden`` so they are neither drawn nor hit-tested.
    """
    current = node
    while current is not None:
        if not bool(getattr(current, "visible", False)):
            return False
        if bool(getattr(current, "_workspace_hidden", False)):
            return False
        current = getattr(current, "parent", None)
    return True


class Scene:
    """Top-level scene graph container."""

    def __init__(self) -> None:
        self.nodes: list[UiNode] = []
        self._invalidation_tracker: InvalidationTracker | None = None
        # App-level display scale (virtual -> physical), stamped onto nodes as
        # they join the scene. Set by GuiApplication when the scene runtime is
        # created (see ``_create_scene_runtime``).
        self._display_scale: float = 1.0
        self._window_query_dirty: bool = True
        self._cached_window_nodes: list[UiNode] = []
        self._cached_task_panel_nodes: list[UiNode] = []
        self._walk_nodes_dirty: bool = True
        self._cached_walk_nodes: list[UiNode] = []

    def _invalidate_window_query_cache(self) -> None:
        self._window_query_dirty = True
        self._cached_window_nodes = []
        self._cached_task_panel_nodes = []
        self._walk_nodes_dirty = True
        self._cached_walk_nodes = []

    def _window_query_nodes(self) -> tuple[list[UiNode], list[UiNode]]:
        if not self._window_query_dirty:
            return self._cached_window_nodes, self._cached_task_panel_nodes
        windows: list[UiNode] = []
        task_panels: list[UiNode] = []
        for node in self._walk_nodes():
            if self._is_window_like(node):
                windows.append(node)
            elif self._is_task_panel(node):
                task_panels.append(node)
        self._cached_window_nodes = windows
        self._cached_task_panel_nodes = task_panels
        self._window_query_dirty = False
        return windows, task_panels

    def set_invalidation_tracker(self, tracker: "InvalidationTracker | None") -> None:
        """Attach *tracker* to the scene and all currently registered nodes.

        Called by :class:`~gui_do.GuiApplication` when the scene becomes
        active.  Subsequent :meth:`add` calls propagate the tracker to new
        nodes automatically.
        """
        self._invalidation_tracker = tracker
        for node in self.nodes:
            node.set_invalidation_tracker(tracker)

    def set_display_scale(self, scale: float) -> None:
        """Set the app-level display scale on the scene and all registered nodes.

        Called by :class:`~gui_do.GuiApplication` when a scene runtime is
        created.  Subsequent :meth:`add` calls propagate the scale to new
        nodes automatically.
        """
        self._display_scale = float(scale)
        for node in self.nodes:
            node.set_display_scale(scale)

    def add(self, node: UiNode) -> UiNode:
        self.nodes.append(node)
        node.parent = None
        if self._invalidation_tracker is not None:
            node.set_invalidation_tracker(self._invalidation_tracker)
        node.set_display_scale(self._display_scale)
        node.on_mount(None)
        node.invalidate()
        self._invalidate_window_query_cache()
        return node

    def remove(self, node: UiNode, *, dispose: bool = False) -> bool:
        try:
            self.nodes.remove(node)
        except ValueError:
            return False
        node.on_unmount(None)
        if dispose:
            node.dispose()
        self._invalidate_window_query_cache()
        return True

    def update(self, dt_seconds: float) -> None:
        for node in self.nodes:
            if _shown(node):
                node.update(dt_seconds)

    def _is_window_like(self, node: UiNode) -> bool:
        return node.is_window()

    def _is_task_panel(self, node: UiNode) -> bool:
        return node.is_task_panel()

    # --- Query helpers ---

    def find(self, control_id: str) -> "UiNode | None":
        """Return the first node in BFS order whose ``control_id`` matches, or ``None``."""
        for node in self._walk_nodes():
            if node.control_id == control_id:
                return node
        return None

    def find_all(self, predicate: "Callable[[UiNode], bool]") -> "list[UiNode]":
        """Return all nodes in BFS order that satisfy *predicate*."""
        return [node for node in self._walk_nodes() if predicate(node)]

    def contains(self, node: UiNode) -> bool:
        """Return ``True`` when *node* is reachable from this scene graph."""
        current = node
        while current.parent is not None:
            current = current.parent
        return any(current is n for n in self.nodes)

    def node_count(self) -> int:
        """Return the total number of nodes reachable from this scene (including descendants)."""
        return sum(1 for _ in self._walk_nodes())

    # --- Internal traversal ---

    def _get_cached_bfs_walk(self) -> list[UiNode]:
        """Return cached list of all nodes in BFS order. Invalidated on add/remove.

        Provides O(1) read access to the full scene walk result, avoiding
        redundant generator iterations in per-frame revalidation loops.
        """
        if not self._walk_nodes_dirty:
            return self._cached_walk_nodes
        # List-with-index BFS avoids deque object overhead and popleft cost.
        queue: list = list(self.nodes)
        i = 0
        nodes: list[UiNode] = []
        while i < len(queue):
            node = queue[i]
            i += 1
            nodes.append(node)
            if node.children:
                queue.extend(node.children)
        self._cached_walk_nodes = nodes
        self._walk_nodes_dirty = False
        return nodes

    def _walk_nodes(self) -> "Generator[UiNode, None, None]":
        # Delegate to cached walk, yielding from the cached list.
        # Maintains generator interface for backward compatibility.
        yield from self._get_cached_bfs_walk()

    def active_window(self) -> UiNode | None:
        windows, _task_panels = self._window_query_nodes()
        for node in reversed(windows):
            if bool(getattr(node, "active", False)) and _shown(node) and node.enabled:
                return node
        return None

    def _point_in_window(self, pos: tuple[int, int]) -> bool:
        if self._top_task_panel_blocking(pos) is not None:
            return False
        windows, _task_panels = self._window_query_nodes()
        for node in windows:
            if _shown(node) and node.enabled and _hit_rect(node).collidepoint(pos):
                return True
        return False

    def top_window_at(self, pos: tuple[int, int] | None) -> UiNode | None:
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return None
        if self._top_task_panel_blocking(pos) is not None:
            return None
        windows, _task_panels = self._window_query_nodes()
        for node in reversed(windows):
            if _shown(node) and node.enabled and _hit_rect(node).collidepoint(pos):
                return node
        return None

    @staticmethod
    def _has_window_ancestor(node: UiNode) -> bool:
        """True when *node* lives inside a WindowControl (i.e. it is window content)."""
        current = getattr(node, "parent", None)
        while current is not None:
            if type(current).__name__ == "WindowControl":
                return True
            current = getattr(current, "parent", None)
        return False

    def _task_panel_blocks_pointer(self, task_panel: UiNode, pos: tuple[int, int]) -> bool:
        """Whether *task_panel* should swallow the pointer at ``pos``.

        Only a task panel that is effectively interactive (its own flag *and* every
        ancestor's) and that is NOT window content may block: a hidden window's pages
        still carry widgets at design coordinates, and a task panel used as ordinary
        page content must not become a global pointer sink.
        """
        if (
            self._has_window_ancestor(task_panel)
            or not self._is_effectively_interactive(task_panel)
        ):
            return False
        blocks_pointer_at = getattr(task_panel, "blocks_pointer_at", None)
        if callable(blocks_pointer_at):
            return bool(blocks_pointer_at(pos))
        return bool(task_panel.visible and task_panel.enabled and task_panel.rect.collidepoint(pos))

    def _top_task_panel_blocking(self, pos: tuple[int, int] | None) -> UiNode | None:
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return None
        _windows, task_panels = self._window_query_nodes()
        for node in reversed(task_panels):
            if self._task_panel_blocks_pointer(node, pos):
                return node
        return None

    def _clear_window_titlebar_control_hovers(self) -> None:
        windows, _task_panels = self._window_query_nodes()
        for window in windows:
            clear_hover = getattr(window, "clear_titlebar_control_hover", None)
            if callable(clear_hover):
                clear_hover()

    def reconcile_pointer_occlusion(self, pointer_pos: tuple[int, int] | None) -> None:
        if self._top_task_panel_blocking(pointer_pos) is None:
            return
        self._clear_window_titlebar_control_hovers()

    def _consume_pointer_for_task_panel(
        self,
        event: GuiEvent,
        app: "GuiApplication",
        theme: ColorTheme | None = None,
    ) -> bool:
        pointer_capture = getattr(app, "pointer_capture", None)
        if (
            pointer_capture is not None
            and bool(getattr(pointer_capture, "is_active", False))
            and bool(getattr(pointer_capture, "use_relative_motion", False))
        ):
            # Active window titlebar drags must receive motion/up to terminate cleanly.
            return False
        pos = event.pos
        if event.kind not in {
            EventType.MOUSE_MOTION,
            EventType.MOUSE_BUTTON_DOWN,
            EventType.MOUSE_BUTTON_UP,
            EventType.MOUSE_WHEEL,
        }:
            return False
        top_task_panel = self._top_task_panel_blocking(pos)
        if top_task_panel is None:
            return False
        self._clear_window_titlebar_control_hovers()
        consumed = bool(top_task_panel.handle_routed_event(
            event.with_phase(EventPhase.TARGET),
            app,
            theme=theme,
        ))
        if consumed or event.propagation_stopped or event.default_prevented:
            return True
        event.prevent_default()
        event.stop_propagation()
        return True

    @staticmethod
    def _is_descendant_of(node: UiNode, ancestor: UiNode) -> bool:
        current: UiNode | None = node
        while current is not None:
            if current is ancestor:
                return True
            current = current.parent
        return False

    @staticmethod
    def _is_effectively_interactive(node: UiNode) -> bool:
        """Return True when node and all ancestors are visible/enabled."""
        current: UiNode | None = node
        while current is not None:
            if not _shown(current) or not current.enabled:
                return False
            current = current.parent
        return True

    def _clear_active_windows(self) -> None:
        self._invalidate_window_query_cache()
        for node in self.nodes:
            node._clear_active_windows()

    def dispatch(
        self,
        event: GuiEvent,
        app: "GuiApplication",
        theme: ColorTheme | None = None,
    ) -> bool:
        # Validate theme once at the scene level before any per-node dispatch.
        if getattr(theme, "fonts", None) is None:
            theme = ColorTheme()
        if self._consume_pointer_for_task_panel(event, app, theme=theme):
            return True
        if event.is_mouse_down(1):
            pos = event.pos
            if isinstance(pos, tuple) and len(pos) == 2:
                # Single walk to check both task-panel and window hit; avoids two
                # separate BFS traversals (_point_in_task_panel + _point_in_window).
                hit_interactive = False
                windows, task_panels = self._window_query_nodes()
                for node in task_panels:
                    if self._task_panel_blocks_pointer(node, pos):
                        hit_interactive = True
                        break
                if not hit_interactive:
                    for node in windows:
                        if _shown(node) and node.enabled and _hit_rect(node).collidepoint(pos):
                            hit_interactive = True
                            break
                if not hit_interactive:
                    self._clear_active_windows()
        capture_event = event.with_phase(EventPhase.CAPTURE)
        for node in self.nodes:
            if (
                _shown(node)
                and node.enabled
                and self._dispatch_node_event(node, capture_event, app, theme=theme)
            ):
                return True
            if capture_event.propagation_stopped:
                return True

        target_event = event.with_phase(EventPhase.TARGET)
        for node in reversed(self.nodes):
            if (
                _shown(node)
                and node.enabled
                and self._dispatch_node_event(node, target_event, app, theme=theme)
            ):
                return True
            if target_event.propagation_stopped:
                return True

        bubble_event = event.with_phase(EventPhase.BUBBLE)
        for node in self.nodes:
            if (
                _shown(node)
                and node.enabled
                and self._dispatch_node_event(node, bubble_event, app, theme=theme)
            ):
                return True
            if bubble_event.propagation_stopped:
                return True
        return False

    @staticmethod
    def _dispatch_node_event(
        node: UiNode,
        event: GuiEvent,
        app: "GuiApplication",
        theme: ColorTheme | None = None,
    ) -> bool:
        return bool(node.handle_routed_event(event, app, theme=theme))

    def top_focus_target_at(self, pos: tuple[int, int] | None) -> UiNode | None:
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return None
        _window, best = self._pointer_context_at_validated(pos)
        return best

    def _pointer_context_at_validated(
        self,
        pos: tuple[int, int],
        windows: list[UiNode] | None = None,
    ) -> tuple[UiNode | None, UiNode | None]:
        """Find (window_hit, best_focus_target) at pos. Accepts optional cached windows list.

        Args:
            pos: Mouse position tuple (x, y)
            windows: Optional pre-queried windows list to avoid redundant window query.
                     If None, windows are queried from scene.
        """
        blocking_task_panel = self._top_task_panel_blocking(pos)
        if windows is None:
            windows, _task_panels = self._window_query_nodes()
        top_window = None
        if blocking_task_panel is None:
            for node in reversed(windows):
                if _shown(node) and node.enabled and _hit_rect(node).collidepoint(pos):
                    top_window = node
                    break
        best: UiNode | None = None
        walk_nodes = self._get_cached_bfs_walk()  # Use cached walk instead of generator
        # The previous forward scan kept the last matching node as `best`.
        # Reversed iteration with first-match break is equivalent and avoids
        # evaluating the remainder once the top-most focus target is found.
        for node in reversed(walk_nodes):
            if not (_shown(node) and node.enabled):
                continue
            if (
                self._is_effectively_interactive(node)
                and node.accepts_mouse_focus()
                and node.hit_test(pos)
                and (
                    blocking_task_panel is None
                    or self._is_descendant_of(node, blocking_task_panel)
                )
                and (top_window is None or self._is_descendant_of(node, top_window))
            ):
                best = node
                break
        return top_window, best

    def pointer_context_at(
        self,
        pos: tuple[int, int] | None,
        windows: list[UiNode] | None = None,
    ) -> tuple[bool, UiNode | None]:
        """Return ``(window_hit, focus_target)`` for one pointer position in one pass.

        Args:
            pos: Mouse position tuple (x, y)
            windows: Optional pre-queried windows list for efficiency.
        """
        if not (isinstance(pos, tuple) and len(pos) == 2):
            return (False, None)
        top_window, best = self._pointer_context_at_validated(pos, windows=windows)
        return (top_window is not None, best)

    def draw(
        self,
        surface: "pygame.Surface",
        theme: "ColorTheme",
        app: "GuiApplication | None" = None,
    ) -> None:
        if (
            app is not None
            and self._top_task_panel_blocking(getattr(app, "logical_pointer_pos", None)) is not None
        ):
            self._clear_window_titlebar_control_hovers()
        # Draw all non-focused nodes first, then draw focused node last to ensure it's on top.
        focused_node = None
        if app is not None:
            focused_node = app.focus.focused_node
            if (
                (focused_node is not None and not self.contains(focused_node))
                or (focused_node is not None and focused_node not in self.nodes)
            ):
                focused_node = None

        for node in self.nodes:
            if not _shown(node):
                continue

            # Skip the focused node for now; we'll draw it last
            if node is focused_node:
                continue

            node.draw_screen_phase(surface, theme, app=app)
            if app is not None:
                app.focus_visualizer.draw_hint_for_scene_root(surface, theme, node)
            node.draw_window_phase(surface, theme, app=app)

        # Draw focused node last so it appears on top
        if focused_node is not None and focused_node.visible:
            focused_node.draw_screen_phase(surface, theme, app=app)
            if app is not None:
                app.focus_visualizer.draw_hint_for_scene_root(surface, theme, focused_node)
            focused_node.draw_window_phase(surface, theme, app=app)

        # Window focus hint (Ctrl+Tab cycling) is drawn after all windows so
        # it sits on top of window content and chrome.
        if app is not None:
            app.focus_visualizer.draw_window_focus_hint(surface, theme)
