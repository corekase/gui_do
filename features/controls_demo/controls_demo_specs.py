"""Window and tab-bar specification for the Controls Demo feature.

All values here are design (natural) pixels: the window keeps its natural
geometry and a render-zoomed draw scales the whole subtree, so nothing in this
module may read a live zoom.
"""

from __future__ import annotations

from pygame import Rect

from gui_do.app.virtual_resolution import resolve_virtual_metric
from gui_do.features.data_driven_runtime import AnchoredWindowSpec


CONTROLS_DEMO_WINDOW_SPEC = AnchoredWindowSpec(
    control_id="controls_demo_window",
    title="Controls Demo",
    size=(1536, 864),
    anchor="center",
    margin=(0, 0),
    use_frame_backdrop=True,
    virtual_resolution=(1920, 1080),
)

# Category tabs, identical (key, label, order) to the showcase's top bar. Drift
# between the two bars is a defect; tests/test_controls_demo_tab_shell.py pins it.
CONTROLS_DEMO_TABS: tuple[tuple[str, str], ...] = (
    ("input", "Input"),
    ("display", "Display"),
    ("chrome", "Chrome"),
    ("composite", "Composite"),
    ("data_bound", "Data-Bound"),
)

CONTROLS_DEMO_DEFAULT_TAB = "input"

CONTROLS_DEMO_TAB_STRIP_HEIGHT = 34
CONTROLS_DEMO_TAB_STRIP_GAP = 8

CONTROLS_DEMO_PAGE_PADDING = 10
CONTROLS_DEMO_PAGE_CAPTION_HEIGHT = 20
CONTROLS_DEMO_PAGE_CAPTION_GAP = 6


def controls_demo_layout(content_rect: Rect, host: object | None = None) -> tuple[Rect, Rect]:
    """Return ``(tab_strip_rect, page_rect)`` for the window's content area.

    The strip takes the top of the content area at the showcase's bar height;
    every page shares the remaining rect, so switching tabs never re-solves
    layout. The strip height and gap are design-px constants resolved through
    *host*'s virtual resolution (identity when none is configured).
    """
    content = Rect(content_rect)
    strip_h = min(resolve_virtual_metric(host, CONTROLS_DEMO_TAB_STRIP_HEIGHT), max(1, int(content.height)))
    strip_rect = Rect(content.left, content.top, max(1, int(content.width)), strip_h)
    page_top = content.top + strip_h + int(resolve_virtual_metric(host, CONTROLS_DEMO_TAB_STRIP_GAP))
    page_rect = Rect(
        content.left,
        page_top,
        max(1, int(content.width)),
        max(1, int(content.bottom - page_top)),
    )
    return strip_rect, page_rect


__all__ = [
    "CONTROLS_DEMO_DEFAULT_TAB",
    "CONTROLS_DEMO_PAGE_CAPTION_GAP",
    "CONTROLS_DEMO_PAGE_CAPTION_HEIGHT",
    "CONTROLS_DEMO_PAGE_PADDING",
    "CONTROLS_DEMO_TABS",
    "CONTROLS_DEMO_TAB_STRIP_GAP",
    "CONTROLS_DEMO_TAB_STRIP_HEIGHT",
    "CONTROLS_DEMO_WINDOW_SPEC",
    "controls_demo_layout",
]
