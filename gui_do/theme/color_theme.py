
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

import pygame

from ..graphics.built_in_definitions import BUILT_IN_COLOURS
from .font_manager import FontManager, _FontInstance

if TYPE_CHECKING:
    from ..graphics.built_in_factory import BuiltInGraphicsFactory


class FontFacade(Protocol):
    """Structural font surface controls reach through ``theme.fonts``.

    Both :class:`FontManager` and the scaled :class:`_ScaledFonts` facade
    satisfy this protocol, so a :class:`Theme` reference can hand out fonts
    without the caller knowing which concrete facade it carries.
    """

    @property
    def revision(self) -> int: ...

    def font_instance(self, role_name: str, *, size: int | None = None) -> _FontInstance: ...

    def scaled_size(self, ratio: float) -> int: ...

    def has_role(self, role_name: str) -> bool: ...

    def register_role(
        self,
        role_name: str,
        *,
        size: int,
        file_path: str | None = None,
        system_name: str | None = None,
        bold: bool = False,
        italic: bool = False,
    ) -> None: ...

    def get_font(self, role_name: str, *, size: int | None = None) -> pygame.font.Font: ...

    def render_text(
        self,
        text: str,
        color: tuple[int, int, int],
        *,
        role_name: str,
        size: int | None = None,
    ) -> pygame.Surface: ...

    def render_text_with_shadow(
        self,
        text: str,
        color: tuple[int, int, int],
        shadow_color: tuple[int, int, int],
        *,
        role_name: str,
        size: int | None = None,
    ) -> pygame.Surface: ...


class Theme(Protocol):
    """Structural interface shared by :class:`ColorTheme` and :class:`ScaledThemeView`.

    Draw/handoff signatures accept ``Theme`` so a scaled view -- a duck-typed
    proxy that is not a static ``ColorTheme`` subclass -- flows through them
    without a cast (see AGENTS.md "Theme typing").
    """

    @property
    def light(self) -> tuple[int, int, int]: ...

    @property
    def medium(self) -> tuple[int, int, int]: ...

    @property
    def dark(self) -> tuple[int, int, int]: ...

    @property
    def background(self) -> tuple[int, int, int]: ...

    @property
    def highlight(self) -> tuple[int, int, int]: ...

    @property
    def text(self) -> tuple[int, int, int]: ...

    @property
    def shadow(self) -> tuple[int, int, int]: ...

    @property
    def fonts(self) -> FontFacade: ...

    @property
    def graphics_factory(self) -> BuiltInGraphicsFactory: ...

    def render_text(
        self,
        text: str,
        *,
        role: str = "body",
        size: int | None = None,
        color: tuple[int, int, int] | None = None,
        shadow: bool = True,
    ) -> pygame.Surface: ...

    def scaled(self, scale: float) -> Theme: ...


class _ScaledFonts:
    """Font facade that resolves roles at this view's render ratio.

    Controls obtain fonts either through ``theme.render_text`` or directly via
    ``theme.fonts`` (``get_font`` / ``font_instance``). Scaling the facade makes
    both paths scale-aware, and ``line_height``/``point_size`` stay consistent
    for layout maths.
    """

    def __init__(self, fonts: FontManager, zoom: float) -> None:
        object.__setattr__(self, "_fonts", fonts)
        object.__setattr__(self, "_zoom", float(zoom))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fonts, name)

    def _scaled_size(self, role_name: str, size: int | None) -> int:
        # A size the caller passes in already came from `scaled_size()` or
        # `resolve_design_size()`, which applied this view's ratio. Scaling it
        # again here applied the ratio twice: at zoom 0.5 controls asked for the
        # resolved 8 px and got 4 px, so labels rendered at a quarter of their
        # design size and every layout derived from them drifted.
        if size is not None:
            return max(1, int(size))
        base = self._fonts.font_instance(role_name).point_size
        return max(1, round(base * self._zoom))

    def font_instance(self, role_name: str, *, size: int | None = None) -> _FontInstance:
        return self._fonts.font_instance(role_name, size=self._scaled_size(role_name, size))

    def get_font(self, role_name: str, *, size: int | None = None) -> pygame.font.Font:
        return self._fonts.get_font(role_name, size=self._scaled_size(role_name, size))

    def render_text(
        self,
        text: str,
        color: tuple[int, int, int],
        *,
        role_name: str,
        size: int | None = None,
    ) -> pygame.Surface:
        return self._fonts.render_text(
            text, color, role_name=role_name, size=self._scaled_size(role_name, size)
        )

    def render_text_with_shadow(
        self,
        text: str,
        color: tuple[int, int, int],
        shadow_color: tuple[int, int, int],
        *,
        role_name: str,
        size: int | None = None,
    ) -> pygame.Surface:
        return self._fonts.render_text_with_shadow(
            text, color, shadow_color, role_name=role_name, size=self._scaled_size(role_name, size)
        )

    def scaled_size(self, ratio: float) -> int:
        """Pixel size for *ratio*, scaled by this view's render ratio.

        The design floor (8 px) is applied *before* the zoom, so a shrunk window
        shrinks its text with it; floored afterwards it kept labels at 8 px while
        the bar around them halved, which made every width derived from the text
        non-proportional in x.

        The display scale lives on the wrapped font manager and is applied here
        exactly once (``design * zoom * display_scale``); unresolved font sizes
        pick it up through the manager itself, so no path applies it twice.
        """
        design = max(8, round(self._fonts.default_size * float(ratio)))
        display = max(0.05, float(getattr(self._fonts, "display_scale", 1.0)))
        return max(1, round(design * self._zoom * display))

    # Declared explicitly (not just via ``__getattr__``) so this facade statically
    # satisfies :class:`FontFacade`; each delegates to the wrapped manager.
    @property
    def revision(self) -> int:
        return self._fonts.revision

    def has_role(self, role_name: str) -> bool:
        return self._fonts.has_role(role_name)

    def register_role(
        self,
        role_name: str,
        *,
        size: int,
        file_path: str | None = None,
        system_name: str | None = None,
        bold: bool = False,
        italic: bool = False,
    ) -> None:
        self._fonts.register_role(
            role_name,
            size=size,
            file_path=file_path,
            system_name=system_name,
            bold=bold,
            italic=italic,
        )


class ScaledThemeView:
    """Theme proxy that hands a scaled graphics factory to delegated controls.

    Everything else (palette, fonts, background) is delegated unchanged: the
    factory is where design pixel sizes are resolved, so swapping it is enough to
    make a control's derived visuals render at the given ratio.
    """

    def __init__(self, theme: ColorTheme, scale: float) -> None:
        object.__setattr__(self, "_theme", theme)
        object.__setattr__(self, "_scale", float(scale))

    # Palette members are declared explicitly so this view statically satisfies
    # the Theme protocol; ``__getattr__`` delegation is invisible to type checkers.
    # Each delegates to the wrapped theme, so behaviour is unchanged.
    @property
    def light(self) -> tuple[int, int, int]:
        return self._theme.light

    @property
    def medium(self) -> tuple[int, int, int]:
        return self._theme.medium

    @property
    def dark(self) -> tuple[int, int, int]:
        return self._theme.dark

    @property
    def background(self) -> tuple[int, int, int]:
        return self._theme.background

    @property
    def highlight(self) -> tuple[int, int, int]:
        return self._theme.highlight

    @property
    def text(self) -> tuple[int, int, int]:
        return self._theme.text

    @property
    def shadow(self) -> tuple[int, int, int]:
        return self._theme.shadow

    @property
    def graphics_factory(self) -> BuiltInGraphicsFactory:
        return self._theme.factory_for(self._scale)

    @property
    def text_scale(self) -> float:
        """Render ratio applied to text drawn through this view."""
        return float(self._scale)

    @property
    def fonts(self) -> _ScaledFonts:
        return self._theme.fonts_for(self._scale)

    def render_text(
        self,
        text: str,
        *,
        role: str = "body",
        size: int | None = None,
        color: tuple[int, int, int] | None = None,
        shadow: bool = True,
    ) -> pygame.Surface:
        """Font-rendered text, scaled to this view's ratio.

        Controls call ``theme.render_text`` directly rather than the factory, so
        this is the single place that makes *their* text scale-aware too.
        """
        # Render natively at the scaled point size so glyphs stay crisp.
        scaled_size = self.fonts.font_instance(role, size=size).point_size
        return self._theme.render_text(
            text,
            role=role,
            size=scaled_size,
            color=color,
            shadow=shadow,
        )

    def scaled(self, scale: float) -> ScaledThemeView:
        """Compose this view's ratio with an additional factor.

        ``ColorTheme.scaled`` caches views by *absolute* ratio; a view that
        already carries a ratio (a window's render zoom, for example) must be
        able to layer another factor on top — the feature-reference ratio —
        without losing the existing one. Composition returns a fresh view at
        ``self._scale * scale`` rather than delegating to the wrapped theme
        (which would drop the parent ratio and reset the animation zoom).
        """
        return ScaledThemeView(self._theme, self._scale * float(scale))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._theme, name)


class ColorTheme:
    """Classic gui_do-inspired palette and text services."""

    # Assigned at bootstrap (GuiApplication._create_scene_runtime) before any
    # control draws. ``factory_for`` reads it defensively via getattr, so a
    # theme used before bootstrap still works; the direct
    # ``theme.graphics_factory`` access sites assume it is set.
    graphics_factory: BuiltInGraphicsFactory

    def __init__(self) -> None:
        self.light = BUILT_IN_COLOURS["light"]
        self.medium = BUILT_IN_COLOURS["medium"]
        self.dark = BUILT_IN_COLOURS["dark"]
        self.background = BUILT_IN_COLOURS["background"]
        self.highlight = BUILT_IN_COLOURS["highlight"]
        self.text = BUILT_IN_COLOURS["text"]
        self.shadow = BUILT_IN_COLOURS["none"]
        self.fonts = FontManager()
        self._background_bitmap = None
        self._scaled_factories: dict[float, object] = {}
        self._scaled_views: dict[float, ScaledThemeView] = {}
        self._scaled_fonts: dict[float, _ScaledFonts] = {}

    @property
    def display_scale(self) -> float:
        """Resolution-independence base scale (virtual -> physical pixels).

        Set once at bootstrap from the display's :class:`VirtualResolution`
        before any scaled factory/view is created; the font manager is the
        single storage so fonts, factories and views all read the same factor.
        """
        return float(self.fonts.display_scale)

    @display_scale.setter
    def display_scale(self, value: float) -> None:
        self.fonts.display_scale = max(0.05, float(value))

    def fonts_for(self, scale: float = 1.0) -> _ScaledFonts:
        """Font facade for a render ratio (cached per ratio).

        The cache key is rounded so near-identical ratios share one facade; the
        facade itself carries the *requested* ratio, because callers compare it
        against a live zoom (a rounded key would read as a different ratio).
        """
        key = round(max(0.05, float(scale)), 4)
        fonts = self._scaled_fonts.get(key)
        if fonts is None:
            fonts = _ScaledFonts(self.fonts, float(scale))
            self._scaled_fonts[key] = fonts
        return fonts

    def scaled(self, scale: float = 1.0) -> ScaledThemeView:
        """A view of this theme whose graphics factory is scaled."""
        key = round(max(0.05, float(scale)), 4)
        view = self._scaled_views.get(key)
        if view is None:
            view = ScaledThemeView(self, float(scale))
            self._scaled_views[key] = view
        return view

    def factory_for(self, scale: float = 1.0) -> object:
        """Graphics factory for a render ratio, cached per effective scale.

        Window definitions declare design sizes; the factory applies one scale
        to every derived pixel size (fonts, chrome, bitmaps) so a fitted
        collection renders end to end at that ratio.

        Resolution independence composes here: the effective scale is
        ``display_scale * ratio`` (the app-level display factor times the
        window/flyout zoom). A ratio of 1.0 still returns the app's assigned
        factory, which bootstrap builds at the display scale. Set
        ``display_scale`` before the first ``factory_for`` call — cached
        factories key on the effective scale.
        """
        ratio = max(0.05, float(scale))
        display = max(0.05, float(self.display_scale))
        if abs(ratio - 1.0) < 1e-6:
            assigned = getattr(self, "graphics_factory", None)
            if assigned is not None:
                # Returned directly, never written to the effective-scale cache:
                # a non-identity ratio can resolve to the same effective key
                # (e.g. zoom 0.5 at display scale 2.0), and the assigned factory
                # must not leak into it.
                return assigned
        effective = round(ratio * display, 4)
        existing = self._scaled_factories.get(effective)
        if existing is not None:
            return existing
        from ..graphics.built_in_factory import BuiltInGraphicsFactory

        factory = BuiltInGraphicsFactory(self, scale=effective)
        self._scaled_factories[effective] = factory
        return factory

    @property
    def background_bitmap(self) -> pygame.Surface | None:
        return self._background_bitmap

    def render_text(
        self,
        text: str,
        *,
        role: str = "body",
        size: int | None = None,
        color: tuple[int, int, int] | None = None,
        shadow: bool = True,
    ) -> pygame.Surface:
        text_color = self.text if color is None else color
        if not shadow:
            return self.fonts.render_text(text, text_color, role_name=role, size=size)
        return self.fonts.render_text_with_shadow(
            text,
            text_color,
            self.shadow,
            role_name=role,
            size=size,
        )

    def register_font_role(
        self,
        role_name: str,
        *,
        size: int,
        file_path: str | None = None,
        system_name: str | None = None,
        bold: bool = False,
        italic: bool = False,
    ) -> None:
        """Create or update which typeface and size a named role uses."""
        self.fonts.register_role(
            role_name,
            size=size,
            file_path=file_path,
            system_name=system_name,
            bold=bold,
            italic=italic,
        )

    def font_roles(self) -> tuple[str, ...]:
        return self.fonts.role_names()
