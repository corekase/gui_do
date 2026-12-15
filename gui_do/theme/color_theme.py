
from __future__ import annotations

from ..graphics.built_in_definitions import BUILT_IN_COLOURS
from .font_manager import FontManager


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

    def __getattr__(self, name: str):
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

    def font_instance(self, role_name: str, *, size: int | None = None):
        return self._fonts.font_instance(role_name, size=self._scaled_size(role_name, size))

    def get_font(self, role_name: str, *, size: int | None = None):
        return self._fonts.get_font(role_name, size=self._scaled_size(role_name, size))

    def render_text(self, text, color, *, role_name: str, size: int | None = None):
        return self._fonts.render_text(
            text, color, role_name=role_name, size=self._scaled_size(role_name, size)
        )

    def render_text_with_shadow(self, text, color, shadow_color, *, role_name: str, size: int | None = None):
        return self._fonts.render_text_with_shadow(
            text, color, shadow_color, role_name=role_name, size=self._scaled_size(role_name, size)
        )

    def scaled_size(self, ratio: float) -> int:
        """Pixel size for *ratio*, scaled by this view's render ratio.

        The design floor (8 px) is applied *before* the zoom, so a shrunk window
        shrinks its text with it; floored afterwards it kept labels at 8 px while
        the bar around them halved, which made every width derived from the text
        non-proportional in x.
        """
        design = max(8, round(self._fonts.default_size * float(ratio)))
        return max(1, round(design * self._zoom))


class ScaledThemeView:
    """Theme proxy that hands a scaled graphics factory to delegated controls.

    Everything else (palette, fonts, background) is delegated unchanged: the
    factory is where design pixel sizes are resolved, so swapping it is enough to
    make a control's derived visuals render at the given ratio.
    """

    def __init__(self, theme: ColorTheme, scale: float) -> None:
        object.__setattr__(self, "_theme", theme)
        object.__setattr__(self, "_scale", float(scale))

    @property
    def graphics_factory(self):
        return self._theme.factory_for(self._scale)

    @property
    def text_scale(self) -> float:
        """Render ratio applied to text drawn through this view."""
        return float(self._scale)

    @property
    def fonts(self):
        return self._theme.fonts_for(self._scale)

    def render_text(self, text, *, role: str = "body", size=None, color=None, shadow: bool = True):
        """Font-rendered text, scaled to this view's ratio.

        Controls call ``theme.render_text`` directly rather than the factory, so
        this is the single place that makes *their* text scale-aware too.
        """
        # Render natively at the scaled point size so glyphs stay crisp.
        scaled_size = self.fonts.font_instance(role, size=size).point_size
        return self._theme.render_text(text, role=role, size=scaled_size, color=color, shadow=shadow)

    def __getattr__(self, name: str):
        return getattr(self._theme, name)


class ColorTheme:
    """Classic gui_do-inspired palette and text services."""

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
        self._scaled_views: dict[float, object] = {}
        self._scaled_fonts: dict[float, object] = {}

    def fonts_for(self, scale: float = 1.0):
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
        """Graphics factory for a zoom factor, cached per scale.

        Window definitions declare design sizes; the factory applies one scale to
        every derived pixel size (fonts, chrome, bitmaps) so a fitted collection
        renders end to end at that ratio.
        """
        key = round(max(0.05, float(scale)), 4)
        existing = self._scaled_factories.get(key)
        if existing is not None:
            return existing
        if abs(key - 1.0) < 1e-6 and getattr(self, "graphics_factory", None) is not None:
            self._scaled_factories[key] = self.graphics_factory
            return self.graphics_factory
        from ..graphics.built_in_factory import BuiltInGraphicsFactory

        factory = BuiltInGraphicsFactory(self, scale=key)
        self._scaled_factories[key] = factory
        return factory

    @property
    def background_bitmap(self):
        return self._background_bitmap

    def render_text(self, text: str, *, role: str = "body", size: int | None = None, color=None, shadow: bool = True):
        text_color = self.text if color is None else color
        if not shadow:
            return self.fonts.render_text(text, text_color, role_name=role, size=size)
        return self.fonts.render_text_with_shadow(text, text_color, self.shadow, role_name=role, size=size)

    def register_font_role(
        self,
        role_name: str,
        *,
        size: int,
        file_path=None,
        system_name=None,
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
