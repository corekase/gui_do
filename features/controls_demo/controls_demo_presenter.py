"""Window presenter for the Controls Demo window.

The window carries the same category tab bar as the showcase scene. One page per
tab is built once at design (natural) size; switching tabs toggles page
visibility, so no page geometry depends on the window's render zoom and no
layout is re-solved on every switch.

Design-space only: this presenter never reads ``window.zoom``. A render-zoomed
draw re-places the subtree and hands every control a theme whose graphics factory
carries the ratio, which is how the bar and the pages scale.
"""

from __future__ import annotations

from pygame import Rect

from gui_do import TabControl, build_tab_builder_specs, create_tab_control_from_specs
from gui_do.controls.chrome.window_presenter import WindowPresenter

from .controls_demo_pages import ControlsDemoPage, controls_demo_page_classes
from .controls_demo_specs import (
    CONTROLS_DEMO_DEFAULT_TAB,
    CONTROLS_DEMO_TABS,
    controls_demo_layout,
)


def shown_in_tree(node: object | None) -> bool:
    """True when *node* and every ancestor is visible and enabled.

    A page hides itself and leaves its children's own flags alone, so focus and
    hit decisions must read effective visibility rather than one node's flag.
    """
    current = node
    while current is not None:
        if not getattr(current, "visible", True) or not getattr(current, "enabled", True):
            return False
        current = getattr(current, "parent", None)
    return True


class ControlsDemoPresenter(WindowPresenter):
    """Presenter shell for the Controls Demo window: a tab bar plus one page per tab."""

    def __init__(self, feature: object, host: object) -> None:
        super().__init__(None)
        self.feature = feature
        self.host = host
        self.tabs: TabControl | None = None
        self._active_key: str = CONTROLS_DEMO_DEFAULT_TAB
        self._pages: dict[str, ControlsDemoPage] = {}

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    def on_create(self) -> None:
        # The window is managed by the task bar and must start hidden.
        window = self.window
        if window is None:
            return
        window.visible = False
        self._build_shell()

    def on_resize(self, new_rect: Rect) -> None:
        self._layout_shell()

    def after_update(self, dt_seconds: float) -> None:
        """Tick the pages that animate (animated image, indeterminate bar)."""
        for page in self._pages.values():
            page.update(dt_seconds)

    # ------------------------------------------------------------------
    # Shell construction / layout (design pixels)
    # ------------------------------------------------------------------

    def _build_shell(self) -> None:
        content_rect = self._content_rect()
        if content_rect is None:
            return
        strip_rect, page_rect = controls_demo_layout(content_rect, self.host)

        tabs = create_tab_control_from_specs(
            "controls_demo_tabs",
            strip_rect,
            build_tab_builder_specs(CONTROLS_DEMO_TABS, builder_prefix="", builder_suffix=""),
            selected_key=self._active_key,
            on_change=self._on_tab_change,
        )
        tabs.set_accessibility(role="tablist", label="Controls demo categories")
        self.add_control(tabs)
        self.tabs = tabs

        page_classes = controls_demo_page_classes()
        for page_cls, (key, label) in zip(page_classes, CONTROLS_DEMO_TABS):
            page = page_cls(page_rect, caption=label, host=self.host)
            self.add_control(page.panel)
            self._pages[key] = page

        self._apply_active_page()

    def _layout_shell(self) -> None:
        content_rect = self._content_rect()
        if content_rect is None or self.tabs is None:
            return
        strip_rect, page_rect = controls_demo_layout(content_rect, self.host)
        self.tabs.set_rect(strip_rect)
        for page in self._pages.values():
            page.panel.set_rect(page_rect)
            page.layout(page_rect)

    def _content_rect(self) -> Rect | None:
        content_rect_fn = getattr(self.window, "content_rect", None)
        if not callable(content_rect_fn):
            return None
        rect = content_rect_fn()
        return Rect(rect) if isinstance(rect, Rect) else None

    # ------------------------------------------------------------------
    # Tab switching
    # ------------------------------------------------------------------

    @property
    def active_page_key(self) -> str:
        """Key of the tab whose page is currently shown."""
        return self._active_key

    def page(self, key: str) -> ControlsDemoPage | None:
        """Return the page for *key* (``None`` when unknown)."""
        return self._pages.get(str(key))

    def show_page(self, key: str) -> bool:
        """Select *key* as the active tab. Returns ``True`` when the key is valid."""
        valid = {tab_key for tab_key, _label in CONTROLS_DEMO_TABS}
        if key not in valid:
            return False
        if key != self._active_key:
            self._active_key = str(key)
            self._apply_active_page()
        return True

    def _on_tab_change(self, key: str) -> None:
        valid = {tab_key for tab_key, _label in CONTROLS_DEMO_TABS}
        if key not in valid or key == self._active_key:
            return
        self._active_key = str(key)
        self._apply_active_page()

    def _apply_active_page(self) -> None:
        for key, page in self._pages.items():
            active = key == self._active_key
            page.panel.visible = active
            page.panel.enabled = active
        self._focus_tab_strip_if_focus_hidden()

    def _focus_tab_strip_if_focus_hidden(self) -> None:
        """Move focus to the tab strip when the focused control is no longer shown."""
        app = getattr(self.host, "app", None)
        focus = getattr(app, "focus", None)
        focused = getattr(focus, "focused", None)
        if focused is None or shown_in_tree(focused):
            return
        if self.tabs is None:
            return
        if not (getattr(self.tabs, "visible", False) and getattr(self.tabs, "enabled", False)):
            return
        set_focus = getattr(focus, "set_focus", None)
        if callable(set_focus):
            set_focus(self.tabs)


__all__ = ["ControlsDemoPresenter", "shown_in_tree"]
