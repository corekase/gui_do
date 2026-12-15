"""Window specification for the empty Controls Demo feature."""

from __future__ import annotations

from gui_do.features.data_driven_runtime import AnchoredWindowSpec


CONTROLS_DEMO_WINDOW_SPEC = AnchoredWindowSpec(
    control_id="controls_demo_window",
    title="Controls Demo",
    size=(1536, 864),
    anchor="center",
    margin=(0, 0),
    use_frame_backdrop=True,
)

__all__ = ["CONTROLS_DEMO_WINDOW_SPEC"]
