## Introduction

This tutorial walks through the repository’s runnable demo as one continuous project. The goal is not just to show isolated API calls, but to explain how the pieces in [gui_do_demo.py](gui_do_demo.py), [features/config.py](features/config.py), and the feature packages under [features/](features) fit together.

The tutorial follows the same design stance as the codebase and the manual:

- use the root package exports from `gui_do` as the supported application surface;
- assemble runtime behavior from declarative specs whenever the framework already provides that path;
- treat subscriptions, feature-owned state, and routed work as lifecycle-managed resources;
- keep the demo organized by feature package, not by one-off modules.

For deeper subsystem coverage while you read, keep [MANUAL.md](MANUAL.md#title-and-purpose) open. The manual explains the architecture and the export tiers in more depth; this tutorial focuses on the sequence of decisions that gets the demo running.

Why this section now: before writing any feature code, you need the mental model for where the host lives, where feature packages live, and why the public API is intentionally tiered.

## Core Concepts

The repo’s demo is built around four concepts that recur throughout the rest of the tutorial.

1. The host bootstraps the application through `bootstrap()` and a host config built from spec objects.
2. Feature packages own scene-level behavior, runtime bindings, and any helper modules they need.
3. Observable state carries data through the runtime without requiring every consumer to poll.
4. Routed and logic features split communication and update work into ownership-aware pieces.

The public root package is the preferred import surface. That is the reason the examples in this tutorial use names such as `Feature`, `DirectFeature`, `LogicFeature`, `RoutedFeature`, `ObservableValue`, `ActionManager`, and `KeyChordManager` from `gui_do` instead of importing from private submodules.

An inferred minimal skeleton looks like this:

```python
from gui_do import Feature, ObservableValue


class CounterFeature(Feature):
    def __init__(self) -> None:
        super().__init__("counter", scene_name="main")
        self.count = ObservableValue(0)

    def increment(self) -> int:
        self.count.value += 1
        return self.count.value
```

Expected runtime outcome: the feature owns its state, and any observer subscribed to `count` can react when the value changes.

Caution: observable state is only useful when ownership is clear. If a feature creates subscriptions or background work, it should also define where that work is released.

Evidence: the repo’s feature packages, the root exports in [`gui_do/__init__.py`](gui_do/__init__.py), and the runtime contracts in [docs/runtime_operating_contracts.md](docs/runtime_operating_contracts.md).

## Installation and Setup

Install the project in editable mode without automatic dependency resolution:

```bash
python -m pip install -e . --no-deps
```

Then install the discovered dependencies manually:

- `pygame-ce`
- `numpy`
- `coverage` if you plan to run the test and coverage workflow

Manual installation matters on Windows because binary dependency builds can be fragile, and the repository intentionally avoids forcing a wheel/build decision during the editable install step.

After installation, run the demo entrypoint from the repository root:

```bash
python gui_do_demo.py
```

Expected runtime outcome: the demo opens using the configuration assembled in `features/config.py`.

Troubleshooting: if the app fails before opening a window, check that `pygame-ce` and `numpy` are installed in the active environment and that the editable install was done from the repository root. If importing `gui_do` exits immediately with a "gui_do requires pygame-ce" message, the environment has the classic `pygame` distribution installed — the package entry point checks for the pygame-ce `IS_CE` marker and fails fast with that error instead of obscure attribute errors deeper in the framework.

Why this section now: once the environment can launch the demo, every later step becomes easy to verify against a real runtime instead of a hypothetical one.

## Your First Feature

The first feature in the demo is the main-scene feature. It is the place where the host’s scene surface gets built and where the runtime behavior for the main scene is bound.

The repository entrypoint stays thin:

```python
from gui_do import bootstrap

from features.config import BOOTSTRAP


class GuiDo:
    """Interactive demo app showcasing gui_do controls and scene workflows."""

    def __init__(self) -> None:
        bootstrap(self, BOOTSTRAP)


if __name__ == "__main__":
    GuiDo().app.run()
```

Note the frame-rate choice: `run()` is called with no `target_fps`, so the loop follows the detected monitor refresh rate (falling back to 60 when it cannot be determined); pass `target_fps=` to `run()` to pin a fixed rate instead. Follow the display, or pin — an application decision, not a framework default.

The demo config also declares how the session display is opened and how geometry is authored. `features/config.py` sets `virtual_resolution=(1920, 1080)`: features author geometry against that virtual reference resolution, and the runtime maps it onto whatever physical display the session opens at. Screen setup defaults to `ScreenMode.FULLSCREEN`, which opens at the declared `display_size` when one is declared, or at the maximum resolution the display offers when `display_size=None` (auto-detect); a windowed session declares `screen_mode=ScreenMode.WINDOWED` with `windowed_size` physical pixels instead. The authored layout is identical either way — a 4K display simply renders at twice the physical fidelity. The [Resolution Independence and Virtual Coordinates](#resolution-independence-and-virtual-coordinates) section below builds on this declaration, and the manual's [Screen setup and resolution independence](MANUAL.md#screen-setup-and-resolution-independence) covers the aspect-reconciliation policy in depth.

The main feature itself is built as a normal `Feature` subclass. In the repo, [features/main/main_feature.py](features/main/main_feature.py) does two things that matter for this tutorial:

- `build()` calls a helper that constructs the main scene surface;
- `bind_runtime()` wires the runtime spec, including the exit key behavior for the main scene.

An excerpted version of that pattern is:

```python
from gui_do import Feature, ShortcutHelpOverlay, ToastSeverity


class MainFeature(Feature):
    HOST_REQUIREMENTS = {
        "build": ("app", "screen_rect", "scene_presentation", "window_presentation", "action_registry"),
        "bind_runtime": ("app",),
    }

    def __init__(self) -> None:
        super().__init__("main_demo", scene_name="main")
        self._help_overlay: ShortcutHelpOverlay | None = None

    def build(self, host) -> None:
        ...

    def bind_runtime(self, host) -> None:
        ...
```

Expected runtime outcome: the main scene becomes the host’s entry scene, the scene surface is constructed, and the runtime hooks are installed before the update loop begins.

Troubleshooting: if the scene does not appear, verify that `initial_scene_name` in the demo config points at a declared scene bundle and that the feature entry name matches the bootstrap config.

Milestone listing so far:

- `gui_do_demo.py`
- `features/config.py`
- `features/main/main_feature.py`

## Reactive State: Making the UI Respond

This section explains how the demo keeps values reactive instead of manually copying state through every layer. The repository’s showcase feature is the clearest example because it combines `ObservableValue` with an observable effect spec.

The direct pattern in [features/showcase/showcase_feature.py](features/showcase/showcase_feature.py) is:

```python
from gui_do import Feature, ObservableEffectSpec, ObservableValue, RoutedRuntimeSpec


class ShowcaseFeature(Feature):
    SLIDER_DEFAULT_VALUE = 25.0

    def __init__(self, rect=None) -> None:
        ...
        self._live_slider_value = ObservableValue(float(self.SLIDER_DEFAULT_VALUE))

    def bind_runtime(self, host) -> None:
        runtime_spec = RoutedRuntimeSpec(
            scene_name=_CONTROLS_RUNTIME_SPEC.scene_name,
            task_panel_focus_toggles=tuple(_CONTROLS_RUNTIME_SPEC.task_panel_focus_toggles),
            command_palette=_CONTROLS_RUNTIME_SPEC.command_palette,
            global_pointer_actions=tuple(_CONTROLS_RUNTIME_SPEC.global_pointer_actions),
            observable_effects=(
                ObservableEffectSpec(
                    handler=self._on_live_slider_value,
                    observable_attr_name="_live_slider_value",
                    invoke_immediately=True,
                ),
            ),
        )

    def _on_live_slider_value(self, value: object) -> None:
        ...
```

In the repository, `_CONTROLS_RUNTIME_SPEC` is a package-level runtime spec constant defined in [features/showcase/showcase_specs.py](features/showcase/showcase_specs.py); the excerpt omits its definition and the handler body.

That tells the runtime to re-run the handler when the observable value changes, and it also requests an immediate first invocation so the UI starts from a consistent state.

An inferred cleanup pattern for a feature-owned subscription looks like this:

```python
from gui_do import ObservableValue


class CounterFeature:
    def __init__(self) -> None:
        self.count = ObservableValue(0)
        self._release_callbacks = []

    def bind(self) -> None:
        unsubscribe = self.count.subscribe(self._on_count_changed)
        self._release_callbacks.append(unsubscribe)

    def shutdown(self) -> None:
        for release in self._release_callbacks:
            release()
        self._release_callbacks.clear()

    def _on_count_changed(self, value: int) -> None:
        ...
```

Expected runtime outcome: the observer sees updates while the feature is active, and teardown releases the subscription deterministically.

Caution: do not let a subscription outlive the feature that created it. The runtime contracts explicitly care about teardown discipline, so this is not a cosmetic detail.

Troubleshooting: if a handler keeps firing after a feature is gone, check whether the subscription is stored in the feature’s runtime scope or released in shutdown.

Milestone listing at this point:

- `gui_do_demo.py`
- `features/config.py`
- `features/main/main_feature.py`
- `features/showcase/showcase_feature.py`

## Feature Types

The repo uses different feature base classes for different jobs:

- `Feature` for ordinary scene-owned feature logic and lifecycle hooks;
- `DirectFeature` for drawing and update work that acts directly on the frame surface;
- `LogicFeature` for companion logic that registers runnable tasks or algorithm work;
- `RoutedFeature` for features that exchange structured messages with other parts of the runtime.

The demo gives one real example of each. `MainFeature` is a `Feature`. `MovingShapesBackdropFeature` is a `DirectFeature` that animates and draws cached sprites. `MandelbrotLogicFeature` is a `LogicFeature` that registers iterative and recursive Mandelbrot tasks. `LifeFeature` is a `RoutedFeature` that owns the Conway’s Game of Life window and message handling.

An inferred public-surface example of the four base classes is:

```python
from gui_do import DirectFeature, Feature, FeatureMessage, LogicFeature, RoutedFeature


class SceneFeature(Feature):
    ...


class BackdropFeature(DirectFeature):
    ...


class AlgorithmFeature(LogicFeature):
    ...


class RoutedSceneFeature(RoutedFeature):
    def message_handlers(self):
        return {"demo.topic": self._on_message}

    def _on_message(self, _host, message: FeatureMessage) -> None:
        ...
```

Expected runtime outcome: each feature type receives the lifecycle and routing support it is designed for, instead of inheriting a one-size-fits-all API.

Why this distinction matters: the feature base class is a design signal. When the runtime work is mostly visual and immediate, `DirectFeature` fits better; when the work is logic-only and reusable, `LogicFeature` keeps it separated; when messages or lifecycle events must cross a boundary, `RoutedFeature` makes the contract explicit.

Troubleshooting: if a feature feels overcomplicated, the most common mistake is using the wrong base class and then compensating with ad hoc hooks. Move the behavior to the closest matching feature type first.

## A Second Feature and Feature Communication

The demo becomes more interesting once the first scene is no longer alone. The repository’s second major story is feature communication, and the clearest example is the pairing between the Life feature and its logic companion.

In [features/life/life_feature.py](features/life/life_feature.py), the routed feature declares message handlers and updates local state when the companion logic sends back data:

```python
from gui_do import FeatureMessage, RoutedFeature, WindowControl


class LifeFeature(RoutedFeature):
    def __init__(self) -> None:
        super().__init__("life_simulation", scene_name="main")
        self.life_cells = set()

    def message_handlers(self):
        return {
            "life_logic": self._handle_life_logic_message,
        }

    def _handle_life_logic_message(self, _host, message: FeatureMessage) -> None:
        if message.event != "state":
            return
        cells = message.get("life_cells")
        if cells is not None:
            self.life_cells = set(cells)
```

The repository centralizes these strings as named constants — `LIFE_LOGIC_TOPIC`, `LIFE_EVENT_STATE`, `LIFE_KEY_CELLS` — in [features/life/life_specs.py](features/life/life_specs.py); the excerpt inlines the values, and the real handler normalizes the cell payload before storing it.

The companion logic feature in [features/mandelbrot/mandelbrot_logic_feature.py](features/mandelbrot/mandelbrot_logic_feature.py) shows the other side of the split: a `LogicFeature` registers runnable work during `bind_runtime()` and keeps the computational heavy lifting separate from presentation.

An inferred communication pattern that mirrors the repo is:

```python
from gui_do import FeatureMessage, LogicFeature, RoutedFeature


class LogicPart(LogicFeature):
    def bind_runtime(self, host) -> None:
        ...


class ViewPart(RoutedFeature):
    def message_handlers(self):
        return {"demo.logic": self._on_logic_message}

    def _on_logic_message(self, _host, message: FeatureMessage) -> None:
        self.latest_value = message.get("value")
```

Expected runtime outcome: the logic feature can process work independently while the routed feature reacts to the resulting messages and keeps presentation state in sync.

Troubleshooting: if the UI is not updating, check the topic name first. A routed feature only receives the messages it declares a handler for, and mismatched topics fail silently by design.

Milestone listing now includes the second feature path:

- `gui_do_demo.py`
- `features/config.py`
- `features/main/main_feature.py`
- `features/showcase/showcase_feature.py`
- `features/life/life_feature.py`
- `features/mandelbrot/mandelbrot_logic_feature.py`

Why this section now: once one feature can talk to another, you can separate compute from presentation without inventing new coupling rules for every subsystem.

## Resolution Independence and Virtual Coordinates

The demo opens on whatever display the session discovers, and the same layout must render identically on a 1080p monitor and a 4K display. The declaration you saw in `features/config.py` — `virtual_resolution=(1920, 1080)` — is what makes that possible: features author geometry against a **virtual reference resolution**, and the runtime maps those authoring coordinates onto whatever physical display the session opens at. This section shows how to declare the reference, how canvas widgets draw inside it, and how direct-draw features paint through it.

The model: `VirtualResolution` is a frozen profile (`reference_size`, `display_size`, `aspect_policy`, plus derived `scale_x`/`scale_y`/`offset`). The default `AspectPolicy.EXPAND` uses one uniform scale factor and **extends the virtual canvas on the surplus axis** — the reference resolution is the minimum guaranteed authoring region anchored at the origin, so a 1920×1080 reference on a 1280×800 windowed session renders against a 1920×1200 virtual canvas instead of letterboxing. `AspectPolicy.FIT` letterboxes with a centered offset; `AspectPolicy.STRETCH` scales per axis and distorts. When no reference is declared, the profile is the identity: authoring space equals physical pixels and every conversion is a zero-overhead pass-through.

Declaration happens at two levels. The session declares its display and authoring reference on `HostApplicationBindingSpec`; each feature window may additionally declare its own reference on `AnchoredWindowSpec.virtual_resolution`, which bootstrap calibrates against the live display geometry and propagates through the window's content subtree so the window's presenter resolves layout metrics through the window's own profile:

```python
from gui_do import AnchoredWindowSpec, HostApplicationBindingSpec, ScreenMode

# Session display + authoring reference.
config_spec = HostApplicationBindingSpec(
    display_size=(1920, 1080),        # exact physical size; None auto-detects
    virtual_resolution=(1920, 1080),  # authoring reference features are written against
    screen_mode=ScreenMode.WINDOWED,
    windowed_size=(1280, 800),
    window_title="Resolution-independent app",
    fonts={"default": {"size": 14}},
    initial_scene_name="main",
)

# Per-feature authoring reference (calibrated against the live display).
window_spec = AnchoredWindowSpec(
    control_id="life_window",
    title="Life",
    size=(640, 480),
    anchor="center",
    margin=(16, 16),
    virtual_resolution=(1280, 720),
)
```

Expected runtime outcome: the session opens at the physical 1280×800 window; features author against the 1920×1080 session reference, and the Life window authors against its own 1280×720 reference. The demo mirrors this exactly — Mandelbrot and Controls Demo windows declare `(1920, 1080)`, while Life declares `(1280, 720)` (`features/life/life_specs.py`) as a different-reference smoke test. The builder that assembles this spec into the full host config is covered in [Spec Reference for Builders](#spec-reference-for-builders) below.

Caution: keep `virtual_resolution` as the authoring reference, not the target display size — the physical geometry is chosen by screen setup (`display_size`, `screen_mode`, `windowed_size`), and features resolve their spec geometry through the runtime rather than converting coordinates by hand.

Troubleshooting: if geometry looks correct on one display and wrong on another, check whether feature code is multiplying by a scale factor — that is the defect class this whole section exists to prevent.

**Canvas widgets — `CanvasControl` logical drawing space.** A canvas control draws in a *logical* (virtual-resolution) pixel space rather than physical pixels. `logical_size` is derived from the physical rect by the app-level display scale at mount, so a feature authoring against the virtual reference receives the same drawing dimensions at any display resolution; `set_logical_size` pins an explicit logical size when the window's virtual size can change at runtime, keeping feature math keyed to the initial logical space in sync. Mouse events carry `local_pos` already mapped into logical space; physical deltas and points convert through `delta_to_logical` / `local_to_logical`. The Life presenter is the reference consumer — its origin lives in logical space, and its drag handler converts the physical lock-point delta before moving it:

```python
from pygame import Rect

from gui_do import CanvasControl

canvas = CanvasControl("viz", Rect(0, 0, 640, 480), max_events=256)
# logical_size derives from the rect / display scale at mount (e.g. 320x240 at 2x);
# pin it when the window's virtual size can change at runtime:
canvas.set_logical_size(320, 240)

# Feature math lives in logical units; convert physical input before applying:
origin = [canvas.logical_size[0] / 2.0, canvas.logical_size[1] / 2.0]
delta_logical = canvas.delta_to_logical((10, 5))      # physical drag delta -> logical
anchor_logical = canvas.local_to_logical((160, 120))  # physical local point -> logical
```

Expected runtime outcome: at display scale 2.0 the 640×480 rect presents a 320×240 logical canvas; the pinned logical space stays stable across window resizes, and the drag/wheel handlers in [features/life/life_presenter.py](features/life/life_presenter.py) convert physical input into logical coordinates exactly as shown above.

Caution: `local_pos` events are already logical — converting them again double-divides by the display scale. Convert only *physical* values (lock-point deltas, raw pointer positions measured in the rect) with `delta_to_logical` / `local_to_logical`.

**Direct drawing — the `VirtualCanvas` facade.** Features that paint straight onto a window or scene surface (backdrops, canvas effects) draw through `VirtualCanvas`: a pygame-style facade where every drawing command has a same-named equivalent taking **virtual** destinations, with widths and radii resolved through the profile. Source surfaces (fonts, factory bitmaps) are expected already physical, and `blit`'s `area` argument indexes the source in source pixels — only destinations are virtual. Under the identity profile every call delegates straight to pygame at zero overhead. The Moving Shapes backdrop is the reference consumer — shape motion integrates in virtual pixels, bounce bounds convert through the host's profile, and cached sprites are blitted at virtual coordinates:

```python
import pygame

from gui_do import VirtualCanvas, VirtualResolution

surface = pygame.Surface((3840, 2160))
resolution = VirtualResolution.for_display((3840, 2160), reference_size=(1920, 1080))
canvas = VirtualCanvas(surface, resolution)

# Author in virtual 1920x1080 coordinates; rendered at 2x physical.
canvas.rectf((30, 144, 220), pygame.Rect(100, 100, 200, 120))
canvas.circle((255, 80, 80), (960, 540), 40)  # 40 virtual px -> 80 physical px
```

Expected runtime outcome: the rect and circle paint at double physical size with the same authored virtual geometry — see [features/moving_shapes/moving_shapes_backdrop_feature.py](features/moving_shapes/moving_shapes_backdrop_feature.py) for the real `draw_direct` blit loop and the physical sprite-cache rebuild at bind time.

Caution: never mix the two drawing paths by hand. `VirtualCanvas` is for direct drawing onto a surface; `CanvasControl` is for an embedded canvas widget with its own event queue and logical space; control chrome and design-valued pixel metrics resolve through the theme graphics factory instead.

The rules that keep all three paths honest:

- never apply a scale factor by hand in feature code;
- geometry resolves through the `VirtualResolution` profile and its module-level resolvers (`virtual_resolution_for`, `resolve_virtual_size/point/metric/offset` in `gui_do/app/virtual_resolution.py` — presenters call these directly; they are not root exports, so the fenced examples above use root-exported profile methods);
- pixel metrics (chrome thicknesses, fonts, hairlines, insets) resolve through the theme graphics factory — `resolve_design_size` and `draw_ratio` — and spec constants (`*_specs.py`) stay design-valued, resolving exactly once at draw/build time.

Deeper coverage: the manual's [Screen setup and resolution independence](MANUAL.md#screen-setup-and-resolution-independence) section documents the profile model, aspect policies, and per-feature calibration; [Graphics and Audio Integration Points](MANUAL.md#graphics-and-audio-integration-points) documents the `VirtualCanvas` facade; [Controls and Control Composition](MANUAL.md#controls-and-control-composition) documents the `CanvasControl` logical space.

Milestone listing now includes the resolution-independent authoring path:

- `features/config.py` declares the session reference `(1920, 1080)`.
- `features/life/life_specs.py` declares the window reference `(1280, 720)`; `features/life/life_presenter.py` resolves metrics through it.
- `features/moving_shapes/moving_shapes_backdrop_feature.py` draws through `VirtualCanvas` in virtual coordinates.

Why this section now: geometry is now resolution-independent, so the next layer — actions and keyboard shortcuts — can bind behavior without ever touching coordinates.

## Actions and Keyboard Shortcuts

The demo’s command and shortcut layer uses the public action and input APIs to keep behavior explicit. The main ideas are:

- `ActionBindingSpec` and `build_action_specs()` normalize declarative action declarations;
- `ActionManager` stores action handlers and key bindings;
- `InputMap` records one-step key bindings;
- `KeyChordManager` handles multi-step chords.

The repository already exercises these APIs in tests. A compact example from [tests/test_new_factory_utilities.py](tests/test_new_factory_utilities.py) is:

```python
from gui_do import ActionBindingSpec, ActionSpec, build_action_specs


passthrough = ActionSpec(
    action_id="custom",
    label="Custom",
    kind="scene_nav",
    target="main",
    category="Scenes",
)

built = build_action_specs(
    (
        ActionBindingSpec(kind="exit", action_id="exit", label="Exit", category="File"),
        ActionBindingSpec(kind="scene_nav", action_id="nav_tools", label="Go Tools", target="tools", category="Scenes"),
        ActionBindingSpec(kind="palette_toggle", action_id="palette_toggle", label="Toggle Command Palette (F5)"),
        passthrough,
    )
)
```

The imperative side of the API is just as direct:

```python
from gui_do import ActionManager, ChordStep, InputMap, KeyChord, KeyChordManager


actions = ActionManager()
actions.register_action("file.save", lambda event: True)
actions.bind_key(83, "file.save")

shortcuts = InputMap()
shortcuts.declare("file.save", key=83, label="Save")

chords = KeyChordManager(actions)
chords.bind(KeyChord([ChordStep(75, 4), ChordStep(67, 4)]), "file.save")
```

Expected runtime outcome: actions can be triggered from keyboard input, scene navigation actions can be generated from bindings, and multi-step chords remain separate from single-key shortcuts.

Caution: use `InputMap` for declarative bindings and `ActionManager` for dispatch. Mixing the two responsibilities makes it harder to reason about who owns the shortcut state.

Scene hotkeys are declared, not registered ad hoc. The demo declares its shortcuts through `ActionHotkeySpec` records on the routed runtime spec, which is why the binding list is discoverable in `features/main/main_specs.py` rather than scattered through feature code:

```python
import pygame

from gui_do import ActionHotkeySpec


scene_hotkeys = (
    ActionHotkeySpec(
        action_name="palette_toggle",
        handler=lambda feature, host, event: True,
        key=pygame.K_F5,
        scene_name="main",
        global_key=True,
    ),
)
```

Expected runtime outcome: a declared hotkey becomes a scene-owned global key that dispatches to the named action while that scene is active.

Caution: only bind keys you actually want to own globally. The demo binds `F1`, `F5`, and `F9`; it deliberately declares no hotkey for window layout — automatic layout, `tile_windows()`, and `raise_window()` are caller-driven APIs (there is no public demotion entry point), and the application registers no built-in layout action. Adding a shortcut is an application decision, not a framework default.

Troubleshooting: if a shortcut does not fire, check the binding order and the action id first. The tests show that duplicate binds may be ignored, missing targets are rejected, and unknown kinds raise errors.

Milestone listing:

- `features/config.py` declares the demo actions.
- `tests/test_action_middleware_and_theme_manager.py` and `tests/test_input_map_and_chord.py` cover the public shortcut behavior.

## Spec Reference for Builders

This section is a reference for the builder functions that assemble the demo’s runtime configuration. The important takeaway is that the builders do validation and normalization, while the binding specs remain the human-authored description of what should exist.

The most important builders for the demo are:

- `build_host_application_config()` for the top-level runtime config;
- `build_scene_bundle_specs()` for scene, runtime-scene, root, and navigation spec assembly;
- `build_feature_window_bundle_specs()` for pairing features with windows and task-panel entries;
- `build_action_specs()` for validating and normalizing action declarations;
- `build_window_toggle_specs()` for scene/window visibility wiring;
- `build_scene_setup_specs()` and `build_runtime_scene_specs()` for scene-local runtime assembly.

The repository’s tests show the builder contract clearly. A direct example from [tests/test_new_factory_utilities.py](tests/test_new_factory_utilities.py) is:

```python
from gui_do import (
    ActionBindingSpec,
    CursorBindingSpec,
    HostApplicationBindingSpec,
    RuntimeSceneBindingSpec,
    SceneTransitionStyle,
    TelemetryConfig,
    WindowToggleBindingSpec,
    build_host_application_config,
)


def _make_main_feature():
    """Stand-in for the demo's real feature constructor."""
    ...


config = build_host_application_config(
    HostApplicationBindingSpec(
        display_size=(800, 600),
        window_title="Test App",
        fonts={"default": {"file": "font.ttf", "size": 12}},
        initial_scene_name="main",
        scene_entries=(("main", "Main"),),
        feature_entries=(("_main_feature", _make_main_feature),),
        window_entries=(WindowToggleBindingSpec("main", "_main_feature", task_panel_slot_index=1),),
        runtime_scene_entries=(RuntimeSceneBindingSpec("main", "asset.png", True),),
        action_entries=(ActionBindingSpec(kind="exit", action_id="exit", label="Exit"),),
        static_accessibility_entries=(("exit_button", "Exit"),),
        font_role_entries=(("title", 14, "default"),),
        cursor_entries=(CursorBindingSpec("normal", "cursor.png", (1, 1)),),
        scene_default_transition_style=SceneTransitionStyle.FADE,
        scene_default_transition_duration=0.25,
        telemetry=TelemetryConfig(enabled=False),
        target_fps=144,
    )
)
```

Expected runtime outcome: the builder returns a normalized config object whose derived scene, feature, action, cursor, and telemetry specs are ready for bootstrap.

The same spec carries the screen-setup and resolution-independence declarations. An inferred example showing the fields together:

```python
from gui_do import HostApplicationBindingSpec, ScreenMode, build_host_application_config


config = build_host_application_config(
    HostApplicationBindingSpec(
        display_size=(1920, 1080),
        window_title="Windowed app",
        fonts={"default": {"size": 14}, "window": {"size": 18}},
        virtual_resolution=(1920, 1080),
        screen_mode=ScreenMode.WINDOWED,
        windowed_size=(1280, 800),
        initial_scene_name="main",
        scene_entries=(("main", "Main"),),
    )
)
```

Expected runtime outcome: the session opens at the physical 1280×800 window; features author against the 1920×1080 virtual reference, and the virtual canvas extends on the surplus axis so the reference always fits (here 1920×1200 virtual pixels at 1280×800 physical).

Caution: keep `virtual_resolution` as the authoring reference, not the target display size — the physical geometry is chosen by screen setup, and features resolve their spec geometry through the runtime builders rather than applying the scale factor by hand.

Troubleshooting: if a builder raises a validation error, check the field family first. Most builder failures come from a missing scene target, an unsupported action kind, or a bundle entry that does not match the expected shape.

Why this section now: at this point in the tutorial, you already know what the app is doing; the builder reference explains how the repo turns a declarative description into the runtime object graph.

## Complete Project Listing

This is the runnable project that the tutorial has been describing.

```text
.
├── gui_do_demo.py
├── MANUAL.md
├── README.md
├── TUTORIAL.md
├── docs/
│   ├── architecture.md
│   ├── architecture_boundary_spec.md
│   ├── demo_feature_layout.md
│   ├── event_system_spec.md
│   ├── intent/          (normative system-intent claims; see docs/intent/index.md)
│   ├── library_demo_separation_contract.md
│   ├── package_contracts.md
│   ├── public_api_spec.md
│   ├── row_layout.md
│   ├── runtime_operating_contracts.md
│   └── unified_layout_spec.md
├── features/
│   ├── __init__.py
│   ├── config.py
│   ├── data/
│   │   ├── cursors/
│   │   ├── fonts/
│   │   ├── images/
│   │   └── sounds/
│   ├── life/
│   │   ├── __init__.py
│   │   ├── life_feature.py
│   │   ├── life_logic_feature.py
│   │   ├── life_logic_helpers.py
│   │   ├── life_presenter.py
│   │   ├── life_runtime_helpers.py
│   │   └── life_specs.py
│   ├── main/
│   │   ├── __init__.py
│   │   ├── main_build_helpers.py
│   │   ├── main_feature.py
│   │   └── main_specs.py
│   ├── mandelbrot/
│   │   ├── __init__.py
│   │   ├── mandelbrot_canvas_helpers.py
│   │   ├── mandelbrot_feature.py
│   │   ├── mandelbrot_logic_feature.py
│   │   ├── mandelbrot_presenter.py
│   │   ├── mandelbrot_runtime_helpers.py
│   │   ├── mandelbrot_scheduling_helpers.py
│   │   ├── mandelbrot_specs.py
│   │   └── mandelbrot_status_event.py
│   ├── moving_shapes/
│   │   ├── __init__.py
│   │   ├── moving_shapes_backdrop_feature.py
│   │   ├── moving_shapes_specs.py
│   │   └── shape_sprite_state.py
│   ├── showcase/
│   │   ├── __init__.py
│   │   ├── showcase_advanced_helpers.py
│   │   ├── showcase_basics_helpers.py
│   │   ├── showcase_data_helpers.py
│   │   ├── showcase_extended_helpers.py
│   │   ├── showcase_feature.py
│   │   ├── showcase_helpers.py
│   │   ├── showcase_inspectable.py
│   │   ├── showcase_runtime_helpers.py
│   │   └── showcase_specs.py
│   ├── controls_demo/
│   │   ├── __init__.py
│   │   ├── controls_demo_chrome_page.py
│   │   ├── controls_demo_composite_page.py
│   │   ├── controls_demo_data_page.py
│   │   ├── controls_demo_display_page.py
│   │   ├── controls_demo_feature.py
│   │   ├── controls_demo_input_page.py
│   │   ├── controls_demo_page_base.py
│   │   ├── controls_demo_pages.py
│   │   ├── controls_demo_presenter.py
│   │   └── controls_demo_specs.py
├── gui_do/
│   ├── __init__.py
│   ├── _version.py
│   └── ... tiered subsystem packages matching the export surface
├── tests/
│   ├── test_public_api_exports.py
│   ├── test_public_api_docs_contracts.py
│   ├── test_package_contracts_public_api.py
│   └── ... contract and behavior coverage for the runtime, builders, and demo features
├── scripts/
│   └── verify_docs_examples.py
├── tools/
│   ├── typecheck_baseline.txt
│   └── typecheck_gate.py
└── pyproject.toml
```

The important structural takeaway is that each feature package keeps its own public boundary in `__init__.py`, while bootstrap orchestration stays in `features/config.py`.

Expected runtime outcome: if you follow this layout in a new app, you get a consistent import boundary, predictable feature ownership, and a demo structure that maps directly to the runtime contract documents.

Troubleshooting: when a project starts to feel unstructured, check whether feature-specific code has leaked out of its package root. That is usually the first sign the runtime boundaries are getting blurry.

## Next Steps

1. Read [MANUAL.md](MANUAL.md#how-to-use-this-manual) for the subsystem reference and the export-tier guidance.
2. Review [docs/runtime_operating_contracts.md](docs/runtime_operating_contracts.md) before changing routing, focus, layout, or teardown behavior.
3. Run [gui_do_demo.py](gui_do_demo.py) after you make a change so the demo remains the final integration check.
