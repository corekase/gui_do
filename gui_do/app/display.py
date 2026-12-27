"""Display surface creation helpers."""
from __future__ import annotations

import os
import warnings
from enum import Enum

import pygame


DEFAULT_DISPLAY_REFRESH_RATE = 60


class ScreenMode(str, Enum):
    """How the session display surface is presented.

    ``FULLSCREEN`` (default) opens at the maximum resolution the display
    offers for the session; ``WINDOWED`` opens a borderless-by-default window
    at ``windowed_size`` (physical pixels). The physical geometry chosen here
    is what :class:`~gui_do.app.virtual_resolution.VirtualResolution` is
    computed against, so authored virtual geometry is identical in either mode.
    """

    FULLSCREEN = "fullscreen"
    WINDOWED = "windowed"


def discover_max_display_size() -> tuple[int, int] | None:
    """Return the largest display mode the driver offers, or ``None``.

    Queries ``pygame.display.list_modes()`` (largest by area) and falls back
    to ``pygame.display.get_desktop_sizes()``. Headless drivers with no
    meaningful mode list yield ``None``.

    The video system is initialized on demand: callers such as bootstrap
    resolve the session size *before* ``create_display`` runs ``pygame.init``,
    and every mode query raises ``video system not initialized`` without it —
    which would silently degrade discovery to ``None`` and pin real displays
    to the declared ``display_size`` floor.
    """
    try:
        if not pygame.display.get_init():
            pygame.display.init()
    except (pygame.error, AttributeError):
        # No video system available; the queries below degrade to None.
        pass
    sizes: list[tuple[int, int]] = []
    try:
        sizes = [(int(mode[0]), int(mode[1])) for mode in pygame.display.list_modes()]
    except (pygame.error, AttributeError, TypeError):
        sizes = []
    if not sizes:
        try:
            sizes = [(int(size[0]), int(size[1])) for size in pygame.display.get_desktop_sizes()]
        except (pygame.error, AttributeError, TypeError):
            sizes = []
    if not sizes:
        return None
    return max(sizes, key=lambda size: size[0] * size[1])


def resolve_session_display_size(
    display_size: tuple[int, int] | None,
    screen_mode: ScreenMode | str = ScreenMode.FULLSCREEN,
    windowed_size: tuple[int, int] | None = None,
    fallback: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Resolve the physical display size for the session.

    ``display_size`` may be ``None`` -- auto-detect the maximum resolution the
    display offers -- or an explicit ``(width, height)`` tuple.

    - ``WINDOWED``: ``windowed_size``, else the declared ``display_size``, else
      the discovered maximum, else ``fallback``.
    - ``FULLSCREEN`` with a declared ``display_size``: the discovered maximum
      when it is at least ``display_size`` on both axes (the declared size is
      the floor -- headless/CI keeps the declared geometry while real displays
      open at their maximum), otherwise ``display_size``.
    - ``FULLSCREEN`` with ``display_size=None``: the discovered maximum, else
      ``fallback``.

    ``fallback`` is consulted only when no size could be declared or detected;
    it defaults to a sane headless geometry so the session always resolves.
    """
    mode = ScreenMode(screen_mode)
    if mode is ScreenMode.WINDOWED:
        if windowed_size is not None:
            return (int(windowed_size[0]), int(windowed_size[1]))
        if display_size is not None:
            return (int(display_size[0]), int(display_size[1]))
    else:
        discovered = discover_max_display_size()
        if display_size is not None:
            if (
                discovered is not None
                and discovered[0] >= int(display_size[0])
                and discovered[1] >= int(display_size[1])
            ):
                return discovered
            return (int(display_size[0]), int(display_size[1]))
        if discovered is not None:
            return discovered
    # Windowed with neither windowed_size nor display_size, or fullscreen with
    # display_size=None and no discoverable mode: try discovery, then fallback.
    if mode is ScreenMode.WINDOWED:
        discovered = discover_max_display_size()
        if discovered is not None:
            return discovered
    if fallback is not None:
        return (int(fallback[0]), int(fallback[1]))
    return (1280, 720)


def detect_display_refresh_rate(fallback: int = DEFAULT_DISPLAY_REFRESH_RATE) -> int:
    """Return the current display's refresh rate, falling back to *fallback*.

    Prefers the live window's rate (:func:`pygame.display.get_current_refresh_rate`);
    falls back to the desktop rates (:func:`pygame.display.get_desktop_refresh_rates`)
    when the window rate is unknown (0) or unavailable (no open window).  Returns
    *fallback* when nothing positive can be determined (e.g. headless drivers).
    """
    try:
        rate = pygame.display.get_current_refresh_rate()
    except (pygame.error, AttributeError):
        rate = 0
    if rate > 0:
        return int(rate)
    try:
        rates = pygame.display.get_desktop_refresh_rates()
    except (pygame.error, AttributeError):
        rates = []
    positive = [int(rate) for rate in rates if int(rate) > 0]
    if positive:
        return max(positive)
    return int(fallback)


def create_display(
    size: tuple[int, int],
    *,
    fullscreen: bool = True,
    scaled: bool = True,
    vsync: bool = True,
) -> pygame.Surface:
    """Create and return a pygame display surface.

    Requests vsync when *vsync* is ``True`` and silently degrades to no-vsync
    when the display driver cannot satisfy the request (the pygame-ce warning
    ``"no fast renderer available"`` is suppressed in that case).

    Parameters
    ----------
    size:
        Desired display resolution as an ``(width, height)`` tuple.
    fullscreen:
        Pass ``pygame.FULLSCREEN`` to ``set_mode`` when ``True``.
    scaled:
        Pass ``pygame.SCALED`` to ``set_mode`` when ``True`` (letterbox/scale
        to fit the physical display).
    vsync:
        Request vertical synchronization.  Silently falls back to no-vsync
        when the driver cannot provide it.
    """
    force_windows_hardware_renderer = os.getenv("GUI_DO_WINDOWS_FORCE_HARDWARE_RENDERER", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    allow_windows_vsync = os.getenv("GUI_DO_WINDOWS_ALLOW_VSYNC", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if os.name == "nt" and not force_windows_hardware_renderer:
        # Force SDL renderer to software to avoid GPU overlay/compositor paths
        # that can show monitor-only artifacts not present in captures.
        os.environ.setdefault("SDL_RENDER_DRIVER", "software")
        if not allow_windows_vsync:
            vsync = False

    # Centralize pygame startup in display creation for top-level apps.
    pygame.init()

    # Windows fullscreen presentation paths can exhibit monitor-only artifacts
    # (not visible in framebuffer captures) when desktop resolution already
    # matches the requested logical size. Use borderless fallback only in that
    # specific mode so high-resolution desktops can still use SCALED.
    force_windows_true_fullscreen = os.getenv("GUI_DO_WINDOWS_FORCE_TRUE_FULLSCREEN", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    use_windows_borderless_fallback = False
    if os.name == "nt" and fullscreen and not force_windows_true_fullscreen:
        requested_size = (int(size[0]), int(size[1]))
        desktop_sizes = pygame.display.get_desktop_sizes()
        if desktop_sizes:
            desktop_size = (int(desktop_sizes[0][0]), int(desktop_sizes[0][1]))
            if desktop_size[0] > requested_size[0] or desktop_size[1] > requested_size[1]:
                scaled = True
            # Fallback is only for panel-desktop mode where no scaling is needed.
            if desktop_size == requested_size:
                size = desktop_size
                fullscreen = False
                scaled = False
                use_windows_borderless_fallback = True

    # Windows + FULLSCREEN + SCALED has shown compositor artifacts in runtime
    # despite clean framebuffer captures; default to the safer non-SCALED path.
    allow_windows_scaled_fullscreen = os.getenv("GUI_DO_WINDOWS_ALLOW_SCALED_FULLSCREEN", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if (
        os.name == "nt"
        and fullscreen
        and scaled
        and force_windows_true_fullscreen
        and not allow_windows_scaled_fullscreen
    ):
        scaled = False

    flags = 0
    if fullscreen:
        flags |= pygame.FULLSCREEN
    elif os.name == "nt" and use_windows_borderless_fallback:
        flags |= pygame.NOFRAME
    if scaled:
        flags |= pygame.SCALED

    def _attempt(request_flags: int, request_vsync: int) -> pygame.Surface | None:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="no fast renderer available")
            try:
                return pygame.display.set_mode(
                    size, flags=request_flags, vsync=request_vsync
                )
            except Exception:
                return None

    # Degrade progressively instead of raising. A headless/CI driver (SDL_VIDEODRIVER=dummy)
    # has no renderer, so the accelerated FULLSCREEN|SCALED request fails there *and* the
    # no-vsync retry fails with it; the previous two-step fallback therefore crashed every
    # bootstrap on such a host. Each step drops one presentation request:
    # flags+vsync -> flags -> flags without SCALED -> no flags -> offscreen surface.
    attempts = [(flags, 1 if vsync else 0), (flags, 0)]
    if scaled:
        attempts.append((flags & ~pygame.SCALED, 0))
    attempts.append((0, 0))

    for request_flags, request_vsync in attempts:
        surface = _attempt(request_flags, request_vsync)
        if surface is not None and surface.get_size() == (int(size[0]), int(size[1])):
            if (request_flags, request_vsync) != attempts[0]:
                warnings.warn(
                    f"display: degraded to flags={request_flags} vsync={request_vsync} "
                    f"(requested flags={flags} vsync={int(vsync)})",
                    RuntimeWarning,
                    stacklevel=2,
                )
            return surface

    # The driver accepted the call but handed back a different size. Classic pygame does
    # this for the SDL dummy driver once another ``set_mode`` already exists (it returns
    # the driver's default 1024x768), and an application laid out for the requested size
    # then cannot fit its windows at all. Ask once more first.
    retry = _attempt(0, 0)
    if retry is not None and retry.get_size() == (int(size[0]), int(size[1])):
        warnings.warn(
            "display: driver returned a different size; re-requested successfully",
            RuntimeWarning,
            stacklevel=2,
        )
        return retry

    got = surface.get_size() if surface is not None else None
    try:
        driver = str(pygame.display.get_driver() or "").lower()
    except pygame.error:
        # No video system at all: treat it as headless.
        driver = ""
    if surface is not None and driver and driver not in {"dummy", "offscreen", "headless"}:
        # A real device that clamps the request (e.g. a small monitor): what it gave is
        # what the user sees, so keep it and say so rather than silently running offscreen.
        warnings.warn(
            f"display: driver provided {got} for a requested {tuple(size)}; using {got}",
            RuntimeWarning,
            stacklevel=2,
        )
        return surface

    # Headless: there is nothing to present, so honour the requested geometry — a
    # surface of the wrong size silently breaks every layout input built on it.
    warnings.warn(
        f"display: headless driver {'(' + driver + ') ' if driver else ''}would not "
        f"provide {tuple(size)} (got {got}); returning an offscreen surface at the "
        "requested size",
        RuntimeWarning,
        stacklevel=2,
    )
    return pygame.Surface(size)
