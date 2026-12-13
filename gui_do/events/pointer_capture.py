from typing import Optional, Tuple

from pygame import Rect


class PointerCapture:
    """Capture and clamp pointer coordinates during drag operations."""

    def __init__(self) -> None:
        self.owner_id: str | None = None
        # Owner-space cage. Screen conversion happens here, once, in ``clamp``.
        self.lock_rect: Rect | None = None
        self.use_relative_motion: bool = False
        self._screen_rect_for: object | None = None

    @property
    def is_active(self) -> bool:
        """Return True when pointer capture is currently owned by any owner."""
        return self.owner_id is not None

    def begin(
        self,
        owner_id: str,
        lock_rect: Rect,
        use_relative_motion: bool = False,
        screen_rect_for: object | None = None,
    ) -> None:
        """Begin pointer capture for one owner within owner-space bounds.

        ``screen_rect_for`` maps the owner-space cage into screen space; it is
        applied lazily in :meth:`clamp` so the cage follows the window's render
        zoom without any call site converting coordinates by hand.
        """
        self.owner_id = owner_id
        self.lock_rect = Rect(lock_rect)
        self.use_relative_motion = bool(use_relative_motion)
        self._screen_rect_for = screen_rect_for
        try:
            from ..app.pointer_trace import pexlog

            pexlog(
                "capture.begin",
                owner_id,
                "rect",
                tuple(self.lock_rect),
                "relative",
                self.use_relative_motion,
            )
        except Exception:
            pass

    def end(self, owner_id: str) -> None:
        """End pointer capture for owner if currently active."""
        if self.owner_id != owner_id:
            return
        self.owner_id = None
        self.lock_rect = None
        self.use_relative_motion = False
        self._screen_rect_for = None

    def force_release(self) -> str | None:
        """Release pointer capture unconditionally regardless of owner.

        Returns the previous owner id, or ``None`` if capture was already idle.
        """
        previous = self.owner_id
        self.owner_id = None
        self.lock_rect = None
        self.use_relative_motion = False
        return previous

    def is_owned_by(self, owner_id: str) -> bool:
        """Return whether capture is currently owned by the supplied id."""
        return self.owner_id == owner_id

    def screen_lock_rect(self) -> Rect | None:
        """The cage in screen space (single conversion point)."""
        if self.lock_rect is None:
            return None
        mapper = self._screen_rect_for
        if mapper is None:
            return Rect(self.lock_rect)
        mapped = mapper((self.lock_rect.x, self.lock_rect.y, self.lock_rect.width, self.lock_rect.height))
        return Rect(mapped) if not isinstance(mapped, Rect) else mapped

    def clamp(self, pos: tuple[int, int]) -> tuple[int, int]:
        """Clamp the SCREEN pointer into the screen-space cage."""
        rect = self.screen_lock_rect()
        if rect is None:
            return pos
        # A zero-thickness cage (possible after mapping) would pin every motion.
        max_x = max(rect.left, rect.right - 1)
        max_y = max(rect.top, rect.bottom - 1)
        x = min(max(pos[0], rect.left), max_x)
        y = min(max(pos[1], rect.top), max_y)
        try:
            from ..app.pointer_trace import pexlog

            pexlog("capture.clamp", "in", pos, "out", (x, y), "rect", tuple(rect))
        except Exception:
            pass
        return (x, y)
