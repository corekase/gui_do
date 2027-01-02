from __future__ import annotations

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from .spec_models import (
        ActionSpec,
        CursorBindingSpec,
        CursorSpec,
        FeatureSpec,
        FontRoleBindingSpec,
        HostApplicationBindingSpec,
        RuntimeSceneBindingSpec,
        RuntimeSceneSpec,
        SceneBundleBindingSpec,
        SceneRootBindingSpec,
        SceneRootSpec,
        SceneSetupBindingSpec,
        StaticAccessibilitySpec,
        WindowSpec,
        WindowToggleBindingSpec,
    )
    from ..lifecycle.presentation import SceneSetupSpec
    from ...persistence.scene_transition_manager import SceneTransitionStyle
    from .models import HostApplicationConfig, TelemetryConfig


def build_scene_setup_specs(
    entries: Sequence[SceneSetupBindingSpec | SceneSetupSpec | tuple],
    *,
    scene_setup_binding_spec_cls: type[SceneSetupBindingSpec],
    scene_setup_spec_cls: type[SceneSetupSpec],
    default_transition_style: SceneTransitionStyle | None = None,
    default_transition_duration: float | None = None,
    initial_scene_name: str | None = None,
) -> tuple[SceneSetupSpec, ...]:
    specs = []
    for entry in entries:
        if isinstance(entry, scene_setup_spec_cls):
            make_initial = bool(
                entry.make_initial
                or (initial_scene_name is not None and str(entry.name) == str(initial_scene_name))
            )
            specs.append(
                scene_setup_spec_cls(
                    name=str(entry.name),
                    pretty_name=entry.pretty_name,
                    transition_style=entry.transition_style,
                    transition_duration=entry.transition_duration,
                    tiling_enabled=bool(entry.tiling_enabled),
                    tiling_gap=entry.tiling_gap,
                    tiling_padding=entry.tiling_padding,
                    tiling_avoid_task_panel=entry.tiling_avoid_task_panel,
                    tiling_relayout=bool(entry.tiling_relayout),
                    make_initial=make_initial,
                )
            )
            continue

        if isinstance(entry, scene_setup_binding_spec_cls):
            transition_style = (
                entry.transition_style
                if entry.transition_style is not None
                else default_transition_style
            )
            transition_duration = (
                entry.transition_duration
                if entry.transition_duration is not None
                else default_transition_duration
            )
            make_initial = bool(
                entry.make_initial
                or (initial_scene_name is not None and str(entry.name) == str(initial_scene_name))
            )
            specs.append(
                scene_setup_spec_cls(
                    name=str(entry.name),
                    pretty_name=entry.pretty_name,
                    transition_style=transition_style,
                    transition_duration=transition_duration,
                    tiling_enabled=bool(entry.tiling_enabled),
                    tiling_gap=entry.tiling_gap,
                    tiling_padding=entry.tiling_padding,
                    tiling_avoid_task_panel=entry.tiling_avoid_task_panel,
                    tiling_relayout=bool(entry.tiling_relayout),
                    make_initial=make_initial,
                )
            )
            continue

        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the shorthand tuple by contract.
        entry = cast(tuple, entry)

        if len(entry) == 2:
            name, pretty_name = entry
            transition_style = default_transition_style
            transition_duration = default_transition_duration
        elif len(entry) == 3:
            name, pretty_name, transition_style = entry
            transition_duration = default_transition_duration
        elif len(entry) == 4:
            name, pretty_name, transition_style, transition_duration = entry
        else:
            raise ValueError("Scene setup tuple entries must contain 2-4 values")

        specs.append(
            scene_setup_spec_cls(
                name=str(name),
                pretty_name=None if pretty_name is None else str(pretty_name),
                transition_style=transition_style,
                transition_duration=transition_duration,
                make_initial=bool(
                    initial_scene_name is not None
                    and str(name) == str(initial_scene_name)
                ),
            )
        )
    return tuple(specs)


def build_runtime_scene_specs(
    entries: Sequence[RuntimeSceneBindingSpec | RuntimeSceneSpec | str | tuple],
    *,
    runtime_scene_binding_spec_cls: type[RuntimeSceneBindingSpec],
    runtime_scene_spec_cls: type[RuntimeSceneSpec],
    pristine_asset: str | None = None,
    bind_escape_to_exit: bool = False,
) -> tuple[RuntimeSceneSpec, ...]:
    specs = []
    for entry in entries:
        if isinstance(entry, runtime_scene_spec_cls):
            specs.append(entry)
            continue
        if isinstance(entry, runtime_scene_binding_spec_cls):
            specs.append(
                runtime_scene_spec_cls(
                    scene_name=str(entry.scene_name),
                    pristine_asset=entry.pristine_asset,
                    bind_escape_to_exit=bool(entry.bind_escape_to_exit),
                )
            )
            continue
        if isinstance(entry, str):
            specs.append(
                runtime_scene_spec_cls(
                    scene_name=str(entry),
                    pristine_asset=pristine_asset,
                    bind_escape_to_exit=bool(bind_escape_to_exit),
                )
            )
            continue

        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the shorthand tuple by contract.
        entry = cast(tuple, entry)

        if len(entry) == 2:
            scene_name, scene_asset = entry
            scene_bind_escape = bind_escape_to_exit
        elif len(entry) == 3:
            scene_name, scene_asset, scene_bind_escape = entry
        else:
            raise ValueError("Runtime scene tuple entries must contain 2-3 values")

        specs.append(
            runtime_scene_spec_cls(
                scene_name=str(scene_name),
                pristine_asset=None if scene_asset is None else str(scene_asset),
                bind_escape_to_exit=bool(scene_bind_escape),
            )
        )
    return tuple(specs)


def build_scene_root_specs(
    entries: Sequence[
        SceneRootBindingSpec | SceneRootSpec | tuple[str, str] | tuple[str, str, bool]
    ],
    *,
    scene_root_binding_spec_cls: type[SceneRootBindingSpec],
    scene_root_spec_cls: type[SceneRootSpec],
) -> tuple[SceneRootSpec, ...]:
    specs = []
    for entry in entries:
        if isinstance(entry, scene_root_spec_cls):
            specs.append(entry)
            continue
        if isinstance(entry, scene_root_binding_spec_cls):
            specs.append(
                scene_root_spec_cls(
                    scene_name=str(entry.scene_name),
                    control_id=str(entry.control_id),
                    draw_background=bool(entry.draw_background),
                )
            )
            continue
        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the shorthand tuple by contract.
        entry = cast(tuple, entry)
        if len(entry) == 2:
            scene_name, control_id = entry
            draw_background = False
        elif len(entry) == 3:
            scene_name, control_id, draw_background = entry
        else:
            raise ValueError("Scene root tuple entries must contain 2-3 values")
        specs.append(
            scene_root_spec_cls(
                scene_name=str(scene_name),
                control_id=str(control_id),
                draw_background=bool(draw_background),
            )
        )
    return tuple(specs)


def build_cursor_specs(
    entries: Sequence[
        CursorBindingSpec | CursorSpec | tuple[str, str] | tuple[str, str, tuple[int, int]]
    ],
    *,
    cursor_binding_spec_cls: type[CursorBindingSpec],
    cursor_spec_cls: type[CursorSpec],
    default_hotspot: tuple[int, int] = (0, 0),
) -> tuple[CursorSpec, ...]:
    specs = []
    for entry in entries:
        if isinstance(entry, cursor_spec_cls):
            specs.append(entry)
            continue
        if isinstance(entry, cursor_binding_spec_cls):
            specs.append(
                cursor_spec_cls(
                    name=str(entry.name),
                    path=str(entry.path),
                    hotspot=(int(entry.hotspot[0]), int(entry.hotspot[1])),
                )
            )
            continue
        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the shorthand tuple by contract.
        entry = cast(tuple, entry)
        if len(entry) == 2:
            name, path = entry
            hotspot = default_hotspot
        elif len(entry) == 3:
            name, path, hotspot = entry
        else:
            raise ValueError("Cursor tuple entries must contain 2-3 values")
        specs.append(
            cursor_spec_cls(
                name=str(name),
                path=str(path),
                hotspot=(int(hotspot[0]), int(hotspot[1])),
            )
        )
    return tuple(specs)


def build_font_role_specs(
    entries: Sequence[
        FontRoleBindingSpec
        | tuple[str, int, str]
        | tuple[str, int, str, bool, bool]
        | Mapping[str, Mapping[str, object]]
    ],
    *,
    font_role_binding_spec_cls: type[FontRoleBindingSpec],
    mapping_cls: type[Mapping[str, object]],
) -> tuple[dict, ...]:
    role_map = {}
    passthrough_blocks = []

    for entry in entries:
        if isinstance(entry, mapping_cls):
            passthrough_blocks.append({str(k): dict(v) for k, v in entry.items()})
            continue
        if isinstance(entry, font_role_binding_spec_cls):
            role = str(entry.role)
            role_map[role] = {
                "size": int(entry.size),
                "font": str(entry.font),
                "bold": bool(entry.bold),
                "italic": bool(entry.italic),
            }
            continue
        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the shorthand tuple by contract.
        entry = cast(tuple, entry)
        if len(entry) == 3:
            role, size, font = entry
            bold = False
            italic = False
        elif len(entry) == 5:
            role, size, font, bold, italic = entry
        else:
            raise ValueError("Font role tuple entries must contain 3 or 5 values")
        role_map[str(role)] = {
            "size": int(size),
            "font": str(font),
            "bold": bool(bold),
            "italic": bool(italic),
        }

    blocks = []
    if role_map:
        blocks.append(role_map)
    blocks.extend(passthrough_blocks)
    return tuple(blocks)


def build_scene_bundle_specs(
    entries: Sequence[
        SceneBundleBindingSpec | SceneSetupSpec | RuntimeSceneSpec | SceneRootSpec | ActionSpec
    ],
    *,
    scene_setup_spec_cls: type[SceneSetupSpec],
    runtime_scene_spec_cls: type[RuntimeSceneSpec],
    scene_root_spec_cls: type[SceneRootSpec],
    action_spec_cls: type[ActionSpec],
    default_transition_style: SceneTransitionStyle | None = None,
    default_transition_duration: float | None = None,
    default_nav_category: str = "Scenes",
    initial_scene_name: str | None = None,
) -> tuple[
    tuple[SceneSetupSpec, ...],
    tuple[RuntimeSceneSpec, ...],
    tuple[SceneRootSpec, ...],
    tuple[ActionSpec, ...],
]:
    scene_specs = []
    runtime_specs = []
    root_specs = []
    action_specs = []

    for entry in entries:
        if isinstance(entry, scene_setup_spec_cls):
            scene_specs.append(entry)
            continue
        if isinstance(entry, runtime_scene_spec_cls):
            runtime_specs.append(entry)
            continue
        if isinstance(entry, scene_root_spec_cls):
            root_specs.append(entry)
            continue
        if isinstance(entry, action_spec_cls):
            action_specs.append(entry)
            continue

        # The injected-class isinstance() checks do not negatively narrow in
        # mypy; the remainder is the bundle spec by contract.
        entry = cast("SceneBundleBindingSpec", entry)

        scene_name = str(entry.scene_name)
        if entry.emit_scene_setup_spec:
            scene_specs.append(
                scene_setup_spec_cls(
                    name=scene_name,
                    pretty_name=entry.pretty_name,
                    transition_style=(
                        entry.transition_style
                        if entry.transition_style is not None
                        else default_transition_style
                    ),
                    transition_duration=(
                        entry.transition_duration
                        if entry.transition_duration is not None
                        else default_transition_duration
                    ),
                    tiling_enabled=bool(entry.tiling_enabled),
                    tiling_gap=entry.tiling_gap,
                    tiling_padding=entry.tiling_padding,
                    tiling_avoid_task_panel=entry.tiling_avoid_task_panel,
                    tiling_relayout=bool(entry.tiling_relayout),
                    make_initial=bool(
                        entry.make_initial
                        or (
                            initial_scene_name is not None
                            and scene_name == str(initial_scene_name)
                        )
                    ),
                )
            )

        if entry.emit_runtime_scene_spec:
            runtime_specs.append(
                runtime_scene_spec_cls(
                    scene_name=scene_name,
                    pristine_asset=entry.pristine_asset,
                    bind_escape_to_exit=bool(entry.bind_escape_to_exit),
                )
            )

        if entry.emit_scene_root_spec:
            root_id = entry.scene_root_id or f"{scene_name}_root"
            root_specs.append(
                scene_root_spec_cls(
                    scene_name=scene_name,
                    control_id=str(root_id),
                    draw_background=bool(entry.scene_root_draw_background),
                )
            )

        if entry.emit_nav_action_spec:
            action_specs.append(
                action_spec_cls(
                    action_id=str(entry.nav_action_id or f"nav_{scene_name}"),
                    label=str(
                        entry.nav_label
                        or f"Go to {entry.pretty_name or scene_name.replace('_', ' ').title()}"
                    ),
                    kind="scene_nav",
                    target=scene_name,
                    category=(
                        None
                        if entry.nav_category is None
                        else str(entry.nav_category or default_nav_category)
                    ),
                )
            )

    return (
        tuple(scene_specs),
        tuple(runtime_specs),
        tuple(root_specs),
        tuple(action_specs),
    )


def build_host_application_config(
    config: HostApplicationBindingSpec | HostApplicationConfig,
    *,
    host_application_binding_spec_cls: type[HostApplicationBindingSpec],
    host_application_config_cls: type[HostApplicationConfig],
    telemetry_config_cls: type[TelemetryConfig],
    build_scene_bundle_specs_fn: Callable[..., tuple[
        tuple[SceneSetupSpec, ...],
        tuple[RuntimeSceneSpec, ...],
        tuple[SceneRootSpec, ...],
        tuple[ActionSpec, ...],
    ]],
    build_scene_setup_specs_fn: Callable[..., tuple[SceneSetupSpec, ...]],
    build_runtime_scene_specs_fn: Callable[..., tuple[RuntimeSceneSpec, ...]],
    build_action_specs_fn: Callable[..., tuple[ActionSpec, ...]],
    build_scene_root_specs_fn: Callable[..., tuple[SceneRootSpec, ...]],
    build_feature_window_bundle_specs_fn: Callable[..., tuple[
        tuple[FeatureSpec, ...],
        tuple[WindowSpec, ...],
    ]],
    build_feature_specs_fn: Callable[..., tuple[FeatureSpec, ...]],
    build_window_toggle_specs_fn: Callable[..., tuple[WindowSpec, ...]],
    build_font_role_specs_fn: Callable[..., tuple[dict, ...]],
    build_cursor_specs_fn: Callable[..., tuple[CursorSpec, ...]],
    build_static_accessibility_specs_fn: Callable[..., tuple[StaticAccessibilitySpec, ...]],
) -> HostApplicationConfig:
    if isinstance(config, host_application_config_cls):
        return config
    if not isinstance(config, host_application_binding_spec_cls):
        raise TypeError("config must be HostApplicationBindingSpec or HostApplicationConfig")

    telemetry = config.telemetry if config.telemetry is not None else telemetry_config_cls()

    (
        bundle_scene_specs,
        bundle_runtime_specs,
        bundle_root_specs,
        bundle_action_specs
    ) = build_scene_bundle_specs_fn(
        config.scene_bundle_entries,
        default_transition_style=config.scene_default_transition_style,
        default_transition_duration=config.scene_default_transition_duration,
        initial_scene_name=str(config.initial_scene_name),
    )

    explicit_scene_specs = build_scene_setup_specs_fn(
        config.scene_entries,
        default_transition_style=config.scene_default_transition_style,
        default_transition_duration=config.scene_default_transition_duration,
        initial_scene_name=str(config.initial_scene_name),
    )
    explicit_runtime_specs = build_runtime_scene_specs_fn(
        config.runtime_scene_entries,
        pristine_asset=config.runtime_default_pristine_asset,
        bind_escape_to_exit=bool(config.runtime_default_bind_escape_to_exit),
    )
    explicit_action_specs = build_action_specs_fn(config.action_entries)
    explicit_root_specs = build_scene_root_specs_fn(config.scene_root_entries)

    bundle_feature_specs, bundle_window_specs = build_feature_window_bundle_specs_fn(
        config.feature_window_bundle_entries
    )

    scene_specs = (*bundle_scene_specs, *explicit_scene_specs)
    runtime_scene_specs = (*bundle_runtime_specs, *explicit_runtime_specs)
    action_specs = (*bundle_action_specs, *explicit_action_specs)
    scene_roots = (*bundle_root_specs, *explicit_root_specs)
    feature_specs = (*build_feature_specs_fn(config.feature_entries), *bundle_feature_specs)
    window_specs = (*bundle_window_specs, *build_window_toggle_specs_fn(config.window_entries))

    return host_application_config_cls(
        display_size=(
            None
            if config.display_size is None
            else (int(config.display_size[0]), int(config.display_size[1]))
        ),
        window_title=str(config.window_title),
        fonts=dict(config.fonts),
        virtual_resolution=(
            None
            if config.virtual_resolution is None
            else (int(config.virtual_resolution[0]), int(config.virtual_resolution[1]))
        ),
        fullscreen=config.fullscreen,
        font_role_specs=build_font_role_specs_fn(config.font_role_entries),
        cursors=build_cursor_specs_fn(config.cursor_entries),
        scene_specs=scene_specs,
        feature_specs=feature_specs,
        window_specs=window_specs,
        runtime_scene_specs=runtime_scene_specs,
        action_specs=action_specs,
        static_accessibility_specs=build_static_accessibility_specs_fn(
            config.static_accessibility_entries,
            role=str(config.static_accessibility_role),
        ),
        initial_scene_name=str(config.initial_scene_name),
        scene_roots=scene_roots,
        telemetry=telemetry,
        target_fps=int(config.target_fps),
        palette_spec=config.palette_spec,
        screen_mode=config.screen_mode,
        windowed_size=(
            None
            if config.windowed_size is None
            else (int(config.windowed_size[0]), int(config.windowed_size[1]))
        ),
    )
