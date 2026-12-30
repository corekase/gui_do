from features.controls_demo.controls_demo_feature import ControlsDemoFeature
from features.life.life_feature import LifeFeature
from features.main.main_feature import MainFeature
from features.mandelbrot.mandelbrot_feature import MandelbrotFeature
from features.moving_shapes.moving_shapes_backdrop_feature import MovingShapesBackdropFeature
from features.showcase.showcase_feature import ShowcaseFeature

from gui_do import (
    ActionBindingSpec,
    CursorBindingSpec,
    FeatureWindowBundleBindingSpec,
    FontRoleBindingSpec,
    HostApplicationBindingSpec,
    PaletteBindingSpec,
    SceneBundleBindingSpec,
    SceneTransitionStyle,
    TelemetryConfig,
    build_host_application_config,
)


def _build_demo_palette_entries(app: object) -> tuple:
    feature_manager = getattr(app, "features", None)
    get_feature = getattr(feature_manager, "get", None)
    if not callable(get_feature):
        return ()
    main_feature = get_feature("main_demo")
    if main_feature is None:
        return ()

    return ()


BOOTSTRAP = build_host_application_config(
    HostApplicationBindingSpec(
        # --- Screen setup: the three primary knobs ---
        # display_size: None auto-detects the maximum resolution the display
        #   offers for the session; a (width, height) tuple declares the
        #   exact size instead (honoured in both FULLSCREEN and WINDOWED).
        display_size=None,
        # virtual_resolution: the standard-reference resolution features are
        #   authored against. When the display runs larger (e.g. 3840x2160) the
        #   same authored layout renders at the matching scale; when it is
        #   smaller the GUI scales down to match; identity when equal.
        virtual_resolution=(1920, 1080),
        # fullscreen: True opens fullscreen, False opens windowed. None (the
        #   default) defers to ``screen_mode``/``windowed_size``, e.g.:
        #     screen_mode=ScreenMode.WINDOWED, windowed_size=(1280, 800)
        # The physical geometry chosen here is what the virtual resolution
        # above resolves against, so authored layout is identical either way.
        fullscreen=True,
        window_title="gui_do demo",
        fonts={
            "default": {"file": "features/data/fonts/Gimbot.ttf", "size": 14},
            "window": "features/data/fonts/Ubuntu-B.ttf",
        },
        initial_scene_name="main",
        scene_bundle_entries=(
            SceneBundleBindingSpec(
                scene_name="main",
                pretty_name="Desktop Demo",
                transition_style=SceneTransitionStyle.SLIDE_RIGHT,
                transition_duration=0.5,
                tiling_enabled=True,
                pristine_asset="features/data/images/backdrop.jpg",
                emit_nav_action_spec=True,
                nav_action_id="nav_main",
                nav_label="Go to Main Scene",
            ),
            SceneBundleBindingSpec(
                scene_name="control_showcase",
                pretty_name="Control Showcase",
                transition_style=SceneTransitionStyle.SLIDE_LEFT,
                transition_duration=0.5,
                pristine_asset="features/data/images/backdrop.jpg",
                emit_scene_root_spec=True,
                scene_root_id="control_showcase_root",
                scene_root_draw_background=False,
                emit_nav_action_spec=True,
                nav_action_id="nav_showcase",
                nav_label="Go to Controls Showcase",
            ),
        ),
        feature_entries=(
            (
                "_shapes_feature",
                lambda: MovingShapesBackdropFeature(total_shapes=49),
            ),
            ("_main_feature", MainFeature),
            ("_controls_feature", ShowcaseFeature),
        ),
        feature_window_bundle_entries=(
            FeatureWindowBundleBindingSpec(
                "_controls_demo_feature",
                ControlsDemoFeature,
                "controls_demo",
                task_panel_label="Controls Demo",
                task_panel_style="round",
                task_panel_slot_index=1,
                window_effects={"hide_show_enabled": True},
            ),
            FeatureWindowBundleBindingSpec(
                "_life_feature",
                LifeFeature,
                "life",
                task_panel_label="Life",
                task_panel_style="round",
                task_panel_slot_index=2,
                window_effects={"hide_show_enabled": True},
            ),
            FeatureWindowBundleBindingSpec(
                "_mandel_feature",
                MandelbrotFeature,
                "mandel",
                task_panel_label="Mandelbrot",
                task_panel_style="round",
                task_panel_slot_index=3,
                window_effects={"hide_show_enabled": True},
            ),
        ),
        action_entries=(
            ActionBindingSpec(kind="exit", action_id="exit", label="Exit", category="File"),
            ActionBindingSpec(
                kind="palette_toggle",
                action_id="palette_toggle",
                label="Toggle Command Palette",
            ),
        ),
        static_accessibility_entries=(
            ("exit_button", "Exit"),
        ),
        font_role_entries=(
            FontRoleBindingSpec("title", 14, "window"),
        ),
        cursor_entries=(
            CursorBindingSpec("normal", "features/data/cursors/cursor.png", (1, 1)),
            CursorBindingSpec("hand", "features/data/cursors/hand.png", (12, 12)),
        ),
        telemetry=TelemetryConfig(enabled=False),
        palette_spec=PaletteBindingSpec(
            enable_builtin_entries=True,
            include_scene_entries=True,
            include_window_entries=True,
            group_order=("windows", "scenes", "custom"),
            custom_entries_provider=_build_demo_palette_entries,
            connect_window_presentation=True,
        ),
    )
)

RUNTIME_SCENE_SPECS = BOOTSTRAP.runtime_scene_specs
ACTION_SPECS = BOOTSTRAP.action_specs
STATIC_ACCESSIBILITY_SPECS = BOOTSTRAP.static_accessibility_specs
