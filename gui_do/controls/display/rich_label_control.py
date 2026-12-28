"""RichLabelControl — read-only word-wrapping text display with inline styles."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ..base.ui_node import UiNode
from ..base._hit_space import draw_ratio
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance

_V_PAD = 4
_H_PAD = 6


class RichLabelControl(UiNode):
    """Read-only multi-line label with automatic word wrapping.

    Text is reflowed when the control's rect or text changes. Vertical
    overflow is silently clipped; horizontal padding is ``6`` pixels on
    each side. Inline style markers are supported:

    - ``**bold**``
    - ``_italic_``
    - ```code```

    Usage::

        label = RichLabelControl("desc", Rect(10, 10, 300, 200), text="Hello world!")
        panel.add(label)
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        text: str = "",
        font_role: str = "body",
        font_size: int | None = None,
        align: str = "left",
        color: tuple[int, int, int] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._text = str(text)
        self._font_role = str(font_role) or "body"
        self._font_size: int | None = None if font_size is None else max(6, int(font_size))
        align = str(align)
        if align not in ("left", "center", "right"):
            align = "left"
        self._align = align
        self._color: tuple[int, int, int] | None = color
        # Render cache
        self._lines: list[pygame.Surface] = []
        self._cache_key: tuple | None = None
        self._style_role_cache: dict[tuple[str, int], dict[str, str]] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        new = str(value)
        if self._text == new:
            return
        self._text = new
        self._cache_key = None
        self.invalidate()

    @property
    def font_role(self) -> str:
        return self._font_role

    @font_role.setter
    def font_role(self, value: str) -> None:
        role = str(value).strip() or "body"
        if self._font_role == role:
            return
        self._font_role = role
        self._cache_key = None
        self.invalidate()

    @property
    def font_size(self) -> int | None:
        return self._font_size

    @font_size.setter
    def font_size(self, value: int) -> None:
        size = max(6, int(value))
        if self._font_size == size:
            return
        self._font_size = size
        self._cache_key = None
        self.invalidate()

    @property
    def align(self) -> str:
        return self._align

    @align.setter
    def align(self, value: str) -> None:
        a = str(value) if str(value) in ("left", "center", "right") else "left"
        if self._align == a:
            return
        self._align = a
        self._cache_key = None
        self.invalidate()

    def accepts_mouse_focus(self) -> bool:
        return False

    _FONT_SCALE: float = 1.0   # 16/16 — body-size rich label text

    def _resolve_fs(self, theme: ColorTheme | None) -> int:
        """Return the effective font size for the theme in effect.

        An explicit ``font_size`` is a design value, so it resolves through the
        graphics factory of the draw; ``theme=None`` means no draw ratio is in
        effect (geometry-only callers) and the design value stands. With neither
        a theme nor an explicit size, the body-size design value stands
        (mirrors ``TextAreaControl._resolve_fs``).
        """
        if self._font_size is not None:
            return resolve_design_size(theme, self._font_size)
        if theme is not None and theme.fonts is not None:
            return theme.fonts.scaled_size(self._FONT_SCALE)
        return max(8, round(16 * float(self._FONT_SCALE)))

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        color = self._color if self._color is not None else (theme.text if self.enabled else theme.medium)
        font_revision = theme.fonts.revision
        fs = self._resolve_fs(theme)
        cache_key = (
            self._text,
            self._font_role,
            fs,
            color,
            font_revision,
            self.rect.width,
            self._align,
        )
        if self._cache_key != cache_key:
            self._lines = self._wrap_text(theme, color)
            self._cache_key = cache_key

        y = self.rect.top + self._vpad(theme)
        max_y = self.rect.bottom
        for surf in self._lines:
            if y >= max_y:
                break
            lw, lh = surf.get_size()
            x = self._x_for_line(lw, theme)
            if y + lh <= max_y:
                surface.blit(surf, (x, y))
            y += lh

    def _wrap_text(self, theme: ColorTheme, color: tuple) -> list[pygame.Surface]:
        """Word-wrap styled text into rendered line surfaces."""
        max_width = self.rect.width - self._pad(theme) * 2
        if max_width < 1:
            return []

        resolved_size = self._resolve_fs(theme)
        style_roles = self._style_roles(theme)
        style_fonts = {
            style: theme.fonts.font_instance(role, size=resolved_size)
            for style, role in style_roles.items()
        }

        result: list[pygame.Surface] = []
        paragraphs = self._text.split("\n")
        for para in paragraphs:
            if not para:
                # Blank line — emit a small spacer
                result.append(
                    theme.render_text(
                        " ",
                        role=self._font_role,
                        size=resolved_size,
                        color=color,
                    )
                )
                continue

            line_tokens: list[tuple[str, str]] = []
            line_width = 0
            for segment_text, segment_style in self._parse_inline_segments(para):
                for token in re.findall(r"\s+|\S+", segment_text):
                    if not line_tokens and token.isspace():
                        continue
                    token_width = self._measure_text(
                        theme,
                        token,
                        segment_style,
                        resolved_size=resolved_size,
                        style_roles=style_roles,
                        style_fonts=style_fonts,
                    )
                    if line_tokens and (line_width + token_width) > max_width:
                        result.append(
                            self._render_line(
                                theme,
                                line_tokens,
                                color,
                                resolved_size=resolved_size,
                                style_roles=style_roles,
                                style_fonts=style_fonts,
                            )
                        )
                        line_tokens = []
                        line_width = 0
                        if token.isspace():
                            continue
                    line_tokens.append((token, segment_style))
                    line_width += token_width

            if line_tokens:
                result.append(
                    self._render_line(
                        theme,
                        line_tokens,
                        color,
                        resolved_size=resolved_size,
                        style_roles=style_roles,
                        style_fonts=style_fonts,
                    )
                )
        return result

    def _parse_inline_segments(self, text: str) -> list[tuple[str, str]]:
        """Parse a line with simple inline style markers into text/style segments."""
        segments: list[tuple[str, str]] = []
        buf: list[str] = []
        bold = False
        italic = False
        code = False
        i = 0

        def style_name() -> str:
            if code:
                return "code"
            if bold and italic:
                return "bold_italic"
            if bold:
                return "bold"
            if italic:
                return "italic"
            return "base"

        def flush() -> None:
            if not buf:
                return
            piece = "".join(buf)
            buf.clear()
            if segments and segments[-1][1] == style_name():
                prev_text, prev_style = segments[-1]
                segments[-1] = (prev_text + piece, prev_style)
            else:
                segments.append((piece, style_name()))

        while i < len(text):
            if text.startswith("**", i) and not code:
                flush()
                bold = not bold
                i += 2
                continue
            ch = text[i]
            if ch == "_" and not code:
                flush()
                italic = not italic
                i += 1
                continue
            if ch == "`":
                flush()
                code = not code
                i += 1
                continue
            buf.append(ch)
            i += 1
        flush()
        return segments

    def _style_roles(self, theme: ColorTheme) -> dict[str, str]:
        size = self._resolve_fs(theme)
        cache_key = (self._font_role, size)
        cached = self._style_role_cache.get(cache_key)
        if cached is not None:
            return cached

        base = self._font_role
        roles = {
            "base": base,
            "bold": f"{base}.rich.bold.{size}",
            "italic": f"{base}.rich.italic.{size}",
            "bold_italic": f"{base}.rich.bold_italic.{size}",
            "code": f"{base}.rich.code.{size}",
        }

        if not theme.fonts.has_role(roles["bold"]):
            theme.fonts.register_role(roles["bold"], size=size, bold=True)
        if not theme.fonts.has_role(roles["italic"]):
            theme.fonts.register_role(roles["italic"], size=size, italic=True)
        if not theme.fonts.has_role(roles["bold_italic"]):
            theme.fonts.register_role(roles["bold_italic"], size=size, bold=True, italic=True)
        if not theme.fonts.has_role(roles["code"]):
            theme.fonts.register_role(roles["code"], size=size, system_name="consolas")

        self._style_role_cache[cache_key] = roles
        return roles

    def _role_for_style(self, theme: ColorTheme, style: str) -> str:
        roles = self._style_roles(theme)
        return roles.get(style, self._font_role)

    def _measure_text(
        self,
        theme: ColorTheme,
        text: str,
        style: str,
        *,
        resolved_size: int | None = None,
        style_roles: dict[str, str] | None = None,
        style_fonts: dict[str, _FontInstance] | None = None,
    ) -> int:
        if style_fonts is not None:
            font_inst = style_fonts.get(style) or style_fonts.get("base")
            if font_inst is not None:
                width, _ = font_inst.text_size(text)
                return int(width)
        if style_roles is None:
            style_roles = self._style_roles(theme)
        role = style_roles.get(style, self._font_role)
        size = self._resolve_fs(theme) if resolved_size is None else int(resolved_size)
        width, _ = theme.fonts.font_instance(role, size=size).text_size(text)
        return int(width)

    def _render_piece(
        self,
        theme: ColorTheme,
        text: str,
        style: str,
        base_color: tuple,
        *,
        resolved_size: int | None = None,
        style_roles: dict[str, str] | None = None,
    ) -> pygame.Surface:
        if style_roles is None:
            style_roles = self._style_roles(theme)
        role = style_roles.get(style, self._font_role)
        color = theme.highlight if style == "code" else base_color
        size = self._resolve_fs(theme) if resolved_size is None else int(resolved_size)
        return theme.render_text(text, role=role, size=size, color=color)

    def _render_line(
        self,
        theme: ColorTheme,
        tokens: list[tuple[str, str]],
        color: tuple,
        *,
        resolved_size: int | None = None,
        style_roles: dict[str, str] | None = None,
        style_fonts: dict[str, _FontInstance] | None = None,
    ) -> pygame.Surface:
        _ = style_fonts
        pieces = [
            self._render_piece(
                theme,
                token,
                style,
                color,
                resolved_size=resolved_size,
                style_roles=style_roles,
            )
            for token, style in tokens
        ]
        width = sum(piece.get_width() for piece in pieces)
        height = max((piece.get_height() for piece in pieces), default=1)
        line_surface = pygame.Surface((max(1, width), max(1, height)), pygame.SRCALPHA)
        x = 0
        for piece in pieces:
            line_surface.blit(piece, (x, 0))
            x += piece.get_width()
        return line_surface

    def _pad(self, theme: ColorTheme | None) -> int:
        """Resolved horizontal padding — the font scales, the raw inset does not."""
        if theme is None:
            return _H_PAD
        return max(1, round(_H_PAD * draw_ratio(theme)))

    def _vpad(self, theme: ColorTheme | None) -> int:
        """Resolved vertical padding — see :meth:`_pad`."""
        if theme is None:
            return _V_PAD
        return max(1, round(_V_PAD * draw_ratio(theme)))

    def _x_for_line(self, line_width: int, theme: ColorTheme | None = None) -> int:
        if self._align == "center":
            return self.rect.left + max(0, (self.rect.width - line_width) // 2)
        if self._align == "right":
            return self.rect.right - line_width
        return self.rect.left + self._pad(theme)
