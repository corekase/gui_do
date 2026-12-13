
from __future__ import annotations

from ..graphics.built_in_definitions import BUILT_IN_COLOURS
from .font_manager import FontManager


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

    def scaled(self, scale: float = 1.0) -> ScaledThemeView:
        """A view of this theme whose graphics factory is scaled."""
        key = round(max(0.05, float(scale)), 4)
        view = self._scaled_views.get(key)
        if view is None:
            view = ScaledThemeView(self, key)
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
