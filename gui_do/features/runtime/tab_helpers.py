from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from pygame import Rect

from ...app.virtual_resolution import VirtualResolution
from ...controls.chrome.window_control import WindowControl
from ...controls.data.tab_control import TabControl, TabItem
from ..lifecycle.presentation import create_anchored_feature_window
from .registration_helpers import register_window_tab_builders
from .scene_ui_helpers import (
    add_window_button,
    add_window_button_row,
    add_window_control,
    add_window_label,
)
from .spec_models import TabBuilderSpec

if TYPE_CHECKING:
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.window_presenter import WindowPresenter
    from .spec_models import AnchoredWindowSpec, WindowTitlebarControlsSpec
    from ..lifecycle.core import TabPanelManager
    from .models import ActiveTabUpdateRouter, TabbedPresenterSpec


def create_tab_control_from_specs(
    control_id: str,
    rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
    *,
    selected_key: str,
    on_change: Callable[[str], None] | None,
) -> TabControl:
    """Create a TabControl from declarative tab specs."""
    return TabControl(
        str(control_id),
        Rect(rect),
        items=[TabItem(spec.key, spec.label) for spec in tab_specs],
        selected_key=str(selected_key),
        on_change=on_change,
    )


def compute_tabbed_window_layout(
    content_rect: Rect,
    *,
    tab_height: int,
    tab_rows: int = 2,
    padding: int = 0,
    min_content_height: int = 60,
) -> tuple[Rect, Rect]:
    """Return (tab_rect, tab_content_rect) for a tabbed window content surface."""
    pad = int(padding)
    body_top = content_rect.top + pad
    body_bottom = content_rect.bottom - pad
    body_h = body_bottom - body_top
    body_content_top = body_top + (int(tab_height) * int(tab_rows))
    body_content_h = max(int(min_content_height), body_bottom - body_content_top)
    body_rect = Rect(content_rect.left + pad, body_top, content_rect.width - pad * 2, body_h)
    body_content_rect = Rect(
        content_rect.left + pad,
        body_content_top,
        content_rect.width - pad * 2,
        body_content_h,
    )
    return body_rect, body_content_rect


def register_window_tab_builder_specs(
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
) -> None:
    """Register tab content builders from TabBuilderSpec definitions."""
    register_window_tab_builders(
        tab_manager,
        feature,
        host,
        rect,
        [(spec.key, spec.builder_attr) for spec in tab_specs],
    )


def setup_feature_presenter_tabs(
    presenter: WindowPresenter,
    *,
    control_id: str,
    tab_rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
    selected_key: str,
    on_change: Callable[[str], None] | None,
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    tab_content_rect: Rect,
) -> TabControl:
    """Create, attach, and register feature tab controls/builders in one call."""
    tab_control = create_tab_control_from_specs(
        control_id,
        tab_rect,
        tab_specs,
        selected_key=selected_key,
        on_change=on_change,
    )
    presenter.add_control(tab_control)
    register_window_tab_builder_specs(
        tab_manager,
        feature,
        host,
        tab_content_rect,
        tab_specs,
    )
    # Activate the initial selected tab to show its content
    tab_manager.activate(selected_key)
    return tab_control


def setup_feature_presenter_tabs_from_window_content(
    presenter: WindowPresenter,
    *,
    window: WindowControl,
    spec: TabbedPresenterSpec,
    tab_specs: Sequence[TabBuilderSpec],
    on_change: Callable[[str], None] | None,
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    on_activate_callbacks: Sequence[tuple[str, Callable[[], None]]] = (),
    compute_tabbed_window_layout_fn: Callable[..., tuple[Rect, Rect]] | None = None,
    setup_feature_presenter_tabs_fn: Callable[..., TabControl] | None = None,
) -> TabControl:
    """Compute tab layout from window content and wire presenter tabs."""
    if compute_tabbed_window_layout_fn is None:
        compute_tabbed_window_layout_fn = compute_tabbed_window_layout
    if setup_feature_presenter_tabs_fn is None:
        setup_feature_presenter_tabs_fn = setup_feature_presenter_tabs

    tab_rect, tab_content_rect = compute_tabbed_window_layout_fn(
        window.content_rect(),
        tab_height=int(spec.tab_height),
        tab_rows=int(spec.tab_rows),
        padding=int(spec.padding),
        min_content_height=int(spec.min_content_height),
    )
    tab_control = setup_feature_presenter_tabs_fn(
        presenter,
        control_id=str(spec.control_id),
        tab_rect=tab_rect,
        tab_specs=tab_specs,
        selected_key=str(spec.selected_key),
        on_change=on_change,
        tab_manager=tab_manager,
        feature=feature,
        host=host,
        tab_content_rect=tab_content_rect,
    )
    for tab_key, callback in on_activate_callbacks:
        tab_manager.on_activate(str(tab_key), callback)
    return tab_control


def register_tab_update_handlers(
    router: ActiveTabUpdateRouter,
    handlers: Sequence[tuple[str, Callable[..., object]]],
) -> None:
    """Register multiple active-tab update handlers on a router."""
    for tab_key, handler in handlers:
        router.register(tab_key, handler)


def create_presented_anchored_window(
    host: object,
    *,
    control_id: str,
    title: str,
    size: tuple[int, int],
    anchor: str,
    margin: tuple[int, int],
    presenter: WindowPresenter,
    window_control_cls: type[WindowControl] = WindowControl,
    use_frame_backdrop: bool = True,
    titlebar_controls: WindowTitlebarControlsSpec | dict | None = None,
    virtual_resolution: tuple[int, int] | None = None,
    create_anchored_feature_window_fn: Callable[..., WindowControl] | None = None,
) -> WindowControl:
    """Create an anchored window and attach a presenter in one call."""
    if create_anchored_feature_window_fn is None:
        create_anchored_feature_window_fn = create_anchored_feature_window

    window = create_anchored_feature_window_fn(
        host,
        window_control_cls=window_control_cls,
        control_id=control_id,
        title=title,
        size=size,
        anchor=anchor,
        margin=margin,
        use_frame_backdrop=bool(use_frame_backdrop),
        titlebar_controls=titlebar_controls,
        virtual_resolution=virtual_resolution,
    )
    # Attach the feature's reference calibration BEFORE the presenter is set so
    # ``on_create`` (which builds the content) resolves geometry through the
    # window's own profile, and the profile propagates to the content subtree.
    attach_feature_virtual_resolution(host, window, virtual_resolution)
    window.set_presenter(presenter)
    return window


def attach_feature_virtual_resolution(
    host: object,
    window: WindowControl,
    reference: tuple[int, int] | None,
) -> WindowControl:
    """Calibrate a feature window's reference resolution against the live display.

    ``reference`` is the virtual resolution the feature was authored against.
    The live display geometry (fixed at bootstrap) is the calibration baseline:
    the resolved profile maps the feature's authoring space onto the actual
    screen, so the feature scales up on larger displays and down on smaller
    ones. The window carries the profile so ``virtual_resolution_for(window)``
    returns it. ``reference=None`` inherits the host/session resolution.
    """
    if reference is None:
        return window
    host_vr = getattr(host, "virtual_resolution", None)
    if host_vr is None:
        return window
    profile = VirtualResolution.for_display(host_vr.display_size, reference)
    setter = getattr(window, "set_virtual_resolution", None)
    if setter is not None:
        # Propagate through the window's subtree so the content host (mounted
        # during window construction, before this attach) and its children
        # resolve geometry through the feature's reference calibration.
        setter(profile)
    else:
        window.virtual_resolution = profile
    return window


def create_presented_window_from_spec(
    host: object,
    *,
    presenter: WindowPresenter,
    spec: AnchoredWindowSpec,
    window_control_cls: type[WindowControl] = WindowControl,
    create_presented_anchored_window_fn: Callable[..., WindowControl] | None = None,
) -> WindowControl:
    """Create and attach a presenter-backed anchored window from a typed spec."""
    if create_presented_anchored_window_fn is None:
        create_presented_anchored_window_fn = create_presented_anchored_window

    return create_presented_anchored_window_fn(
        host,
        control_id=spec.control_id,
        title=spec.title,
        size=spec.size,
        anchor=spec.anchor,
        margin=spec.margin,
        presenter=presenter,
        window_control_cls=window_control_cls,
        use_frame_backdrop=spec.use_frame_backdrop,
        titlebar_controls=getattr(spec, "titlebar_controls", None),
        virtual_resolution=getattr(spec, "virtual_resolution", None),
    )


def create_feature_presented_window(
    host: object,
    *,
    feature: object,
    presenter_cls: Callable[..., WindowPresenter],
    spec: AnchoredWindowSpec,
    window_control_cls: type[WindowControl] = WindowControl,
    create_presented_window_from_spec_fn: Callable[..., WindowControl] | None = None,
) -> WindowControl:
    """Instantiate presenter from (feature, host) and create an anchored window from spec."""
    presenter = presenter_cls(feature, host)
    if create_presented_window_from_spec_fn is None:
        create_presented_window_from_spec_fn = create_presented_window_from_spec

    return create_presented_window_from_spec_fn(
        host,
        presenter=presenter,
        spec=spec,
        window_control_cls=window_control_cls,
    )


# ---------------------------------------------------------------------------
# Tab layout context + builder spec composition
# ---------------------------------------------------------------------------


class TabLayoutContext:
    """Cursor-tracking helper for building tab content layouts.

    Carries window, control list, pad, x, and y cursor so tab build
    methods describe *what* to place rather than tracking coordinates
    manually.  Call ``build()`` to retrieve the accumulated control list.

    Usage::

        ctx = TabLayoutContext(self.window, rect)
        ctx.add_label("my_lbl", 22, "Hello")
        ctx.add_button_row(height=28, gap=8, specs=(...))
        return ctx.build()
    """

    def __init__(self, window: WindowControl, rect: Rect, *, pad: int = 8) -> None:
        self._window = window
        self._rect = Rect(rect)
        self._pad = int(pad)
        self._controls: list[UiNode] = []
        self._x = rect.left + self._pad
        self._y = rect.top + self._pad
        self._w = rect.width - self._pad * 2

    # ------------------------------------------------------------------
    # Read-only geometry accessors
    # ------------------------------------------------------------------

    @property
    def x(self) -> int:
        """Left x position for content (rect.left + pad)."""
        return self._x

    @property
    def y(self) -> int:
        """Current y cursor position."""
        return self._y

    @property
    def width(self) -> int:
        """Content width (rect.width - pad * 2)."""
        return self._w

    @property
    def pad(self) -> int:
        """Padding value supplied at construction."""
        return self._pad

    # ------------------------------------------------------------------
    # Control placement helpers
    # ------------------------------------------------------------------

    def add_control(self, control: UiNode) -> UiNode:
        """Add an already-constructed control to the window and control list.

        Does **not** advance the y cursor — call ``advance(n)`` afterwards.
        """
        return add_window_control(self._window, self._controls, control)

    def add_label(
        self,
        control_id: str,
        height: int,
        text: str,
        *,
        width: int | None = None,
        advance: int | None = None,
        align: str = "left",
    ) -> UiNode:
        """Add a label at the current cursor and advance y.

        *width* defaults to the full content width (``self.width``).
        *advance* defaults to ``height + 8``.  Pass ``advance=0`` to keep y
        unchanged (useful when placing a label beside another control).
        """
        w = int(width) if width is not None else self._w
        ctrl = add_window_label(
            self._window,
            self._controls,
            str(control_id),
            Rect(self._x, self._y, w, int(height)),
            str(text),
            align=str(align),
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return ctrl

    def add_button(
        self,
        control_id: str,
        width: int,
        height: int,
        text: str,
        on_click: Callable[[], None] | None,
        *,
        style: str | None = None,
        x_offset: int = 0,
        advance: int | None = None,
    ) -> UiNode:
        """Add a button at the current cursor and advance y.

        *x_offset* shifts the button right of the standard left margin.
        *advance* defaults to ``height + 8``.
        """
        ctrl = add_window_button(
            self._window,
            self._controls,
            str(control_id),
            Rect(self._x + int(x_offset), self._y, int(width), int(height)),
            str(text),
            on_click,
            style=style,
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return ctrl

    def add_button_row(
        self,
        *,
        height: int,
        gap: int,
        specs: Sequence[
            tuple[str, str, Callable[[], None] | None]
            | tuple[str, str, Callable[[], None] | None, str]
        ],
        width: int | None = None,
        advance: int | None = None,
    ) -> tuple[UiNode, ...]:
        """Add a horizontal button row at the current cursor and advance y.

        *width* is the per-button width.  *advance* defaults to ``height + 8``.
        """
        result = add_window_button_row(
            self._window,
            self._controls,
            x=self._x,
            y=self._y,
            width=int(width) if width is not None else self._w,
            height=int(height),
            gap=int(gap),
            specs=specs,
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return result

    def advance(self, amount: int) -> int:
        """Advance the y cursor by *amount* and return the new y."""
        self._y += int(amount)
        return self._y

    def remaining_height(self, *, margin: int = 0) -> int:
        """Return remaining vertical space to rect.bottom, minus optional margin."""
        return int(self._rect.bottom - self._y - int(margin))

    def build(self) -> list[UiNode]:
        """Return a copy of created controls for the caller."""
        return list(self._controls)


def build_tab_builder_specs(
    tab_entries: Sequence[tuple[str, str]],
    *,
    builder_prefix: str = "_build_",
    builder_suffix: str = "_tab",
) -> tuple[TabBuilderSpec, ...]:
    """Build TabBuilderSpec values from (key, label) entries with builder naming convention."""
    return tuple(
        TabBuilderSpec(
            key=str(tab_key),
            label=str(tab_label),
            builder_attr=f"{builder_prefix}{tab_key}{builder_suffix}",
        )
        for tab_key, tab_label in tab_entries
    )
