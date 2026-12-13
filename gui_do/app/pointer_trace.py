"""Opt-in pointer/scroll tracing.

Enable with ``GUI_DO_DEBUG_POINTER=1``. Lines are prefixed ``[PTR]`` so they can
be filtered out of a demo log. This exists to diagnose coordinate-space bugs in
zoomed windows without changing behaviour: every call is a no-op unless enabled.
"""

from __future__ import annotations

import os
import sys


def pointer_trace_enabled() -> bool:
    return os.getenv("GUI_DO_DEBUG_POINTER", "").strip().lower() in {"1", "true", "yes", "on"}


def pexlog(*parts: object) -> None:
    """Write one ``[PTR]`` line to stderr when tracing is enabled."""
    if not pointer_trace_enabled():
        return
    try:
        text = " ".join(str(part) for part in parts)
    except Exception:
        text = " ".join(repr(part) for part in parts)
    print(f"[PTR] {text}", file=sys.stderr, flush=True)
