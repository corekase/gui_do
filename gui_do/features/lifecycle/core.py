"""Feature lifecycle core: Feature/FeatureManager lifecycle classes.

Transitional facade: the placement, window-effects, and presentation seams live in
``lifecycle.placement`` / ``lifecycle.window_effects`` / ``lifecycle.presentation``
(canonical); this module re-exports every moved name so existing ``lifecycle.core``
import paths keep resolving. Canonical paths only after the P9 facade trim.
"""
from __future__ import annotations
# ---------------------------------------------------------------------------
# Type checking imports for static analysis only
# ---------------------------------------------------------------------------
from typing import TYPE_CHECKING, Optional, ClassVar
from collections.abc import Mapping
from .font_roles import setup_standard_font_roles
from .models import FrameTimer, PlacedControl
from .placement import (
    ControlPlacementSpec,
    ControlRegistry,
    WindowRelativeRect,
    add_group_label,
    apply_category_visibility,
    make_labeled_slot_height_fn,
    place_control,
    place_control_specs,
    place_control_unlabeled,
    register_placed_control,
)
from .window_effects import (
    WindowEffectsSpec,
    lower_window_in_parent,
    minimize_window_menu_entries,
    normalize_window_effects_spec,
    raise_window_in_parent,
    set_window_visible_state,
    toggle_window_visibility,
)
from .presentation import (
    FeatureWindowBinding,
    FeatureWindowPresentationModel,
    ScenePresentationModel,
    SceneSetupSpec,
    _resolve_feature_window_size,
    add_window_menu_strip,
    apply_scene_setup_specs,
    create_anchored_feature_window,
    resolve_scene_selection_callback,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from typing import Any, Optional

    from pygame import Surface

    from ...app.gui_application import GuiApplication
    from ...controls.base.ui_node import UiNode
    from ...events.gui_event import GuiEvent
    from ...theme.color_theme import ColorTheme

from ...app.error_handling import logical_error
import inspect
from ...telemetry.telemetry import telemetry_collector
from collections import deque, OrderedDict
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# TabPanelManager
# ---------------------------------------------------------------------------

class TabPanelManager:
    """Manages the mapping of tab keys to lists of child controls for a
    ``TabControl``.

    Calling :meth:`activate` hides all controls except those belonging to the
    specified tab, eliminating the hand-written ``_on_tab_change`` loop that
    every tabbed feature duplicates.

    Optional per-tab callbacks can be registered via :meth:`on_activate` to
    run arbitrary feature logic when a tab becomes visible.

    Usage::

        class MyFeature(Feature):
            def __init__(self):
                self._tabs = TabPanelManager()

            def build(self, host):
                self._tabs.register("cursor", self._build_cursor_tab(host, rect))
                self._tabs.register("filter", self._build_filter_tab(host, rect))
                self._tabs.on_activate("locale", lambda: setattr(self, "_dirty", True))
                self._tabs.activate("cursor")

            # Wire to TabControl on_change:
            tab_ctrl = TabControl(..., on_change=self._tabs.activate)
    """

    def __init__(self) -> None:
        self._panels: dict[str, list] = {}
        self._callbacks: dict[str, list[Callable[[], None]]] = {}
        self._active: str | None = None

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, key: str, controls: list[UiNode]) -> None:
        """Register a list (or single control) of controls for *key*.

        Controls are hidden immediately upon registration (they will be shown
        when :meth:`activate` is called for their key).
        """
        key = str(key)
        lst = list(controls) if not isinstance(controls, list) else controls
        self._panels[key] = lst
        should_be_visible = self._active == key if self._active is not None else False
        for ctrl in lst:
            ctrl.visible = should_be_visible

    def on_activate(self, key: str, callback: Callable[[], None]) -> None:
        """Register *callback* to be called when tab *key* is activated."""
        self._callbacks.setdefault(key, []).append(callback)

    # ------------------------------------------------------------------
    # Activation
    # ------------------------------------------------------------------

    def activate(self, key: str) -> None:
        """Show controls for *key*, hide controls for all other tabs, and fire
        any registered callbacks for *key*."""
        key = str(key)
        if key not in self._panels:
            # Preserve pre-registration selection semantics.
            if not self._panels:
                self._active = key
            return
        self._active = key
        parents_by_id = {}
        for tab_key, controls in self._panels.items():
            visible = tab_key == key
            for ctrl in controls:
                ctrl.visible = visible
                parent = getattr(ctrl, "parent", None)
                if parent is not None:
                    parents_by_id[id(parent)] = parent
        # Force redraw on the panel parent even when controls were already dirty.
        for parent in parents_by_id.values():
            tracker = getattr(parent, "_invalidation_tracker", None)
            if tracker is not None:
                tracker.invalidate_rect(parent.rect)
            elif hasattr(parent, "invalidate"):
                parent.invalidate()
        for cb in self._callbacks.get(key, []):
            cb()

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    @property
    def active_key(self) -> str | None:
        """The currently active tab key, or ``None`` if none activated yet."""
        return self._active

    def controls_for(self, key: str) -> list:
        """Return the control list registered for *key* (empty list if unknown)."""
        return list(self._panels.get(key, []))

    def append_to(self, key: str, control: UiNode) -> None:
        """Append *control* to an existing panel and set its visibility to match
        the current active tab."""
        if key not in self._panels:
            self._panels[key] = []
        self._panels[key].append(control)
        control.visible = self._active == key

    def remove_from(self, key: str, control: UiNode) -> None:
        """Remove *control* from panel *key* and hide it."""
        panel = self._panels.get(key)
        if panel is not None and control in panel:
            panel.remove(control)
        control.visible = False

    def keys(self) -> list[str]:
        """Return the registered tab keys."""
        return list(self._panels.keys())


@dataclass(slots=True)
class FeatureMessage:
    """Structured message envelope used for inter-feature transport."""

    sender: str
    target: str
    payload: dict[str, Any]

    @classmethod
    def from_payload(cls, sender: str, target: str, payload: Mapping[str, Any]) -> FeatureMessage:
        return cls(sender=str(sender), target=str(target), payload=dict(payload))

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)

    @property
    def topic(self) -> str | None:
        value = self.payload.get("topic")
        return value if isinstance(value, str) else None

    @property
    def command(self) -> str | None:
        value = self.payload.get("command")
        return value if isinstance(value, str) else None

    @property
    def event(self) -> str | None:
        value = self.payload.get("event")
        return value if isinstance(value, str) else None


class Feature:
    """Base unit for managed GUI lifecycle composition."""

    HOST_REQUIREMENTS: ClassVar[dict[str, tuple[str, ...]]] = {}

    def __init__(self, name: str, *, scene_name: str | None = None) -> None:
        normalized = str(name).strip()
        if not normalized:
            raise logical_error(
                "feature name must be a non-empty string",
                subsystem="feature_lifecycle",
                operation="Feature.__init__",
                exc_type=ValueError,
                details={"name": name},
                source_skip_frames=1,
            )
        self.name = normalized
        if scene_name is None:
            self.scene_name = None
        else:
            normalized_scene_name = str(scene_name).strip()
            if not normalized_scene_name:
                raise logical_error(
                    "scene_name must be a non-empty string when provided",
                    subsystem="feature_lifecycle",
                    operation="Feature.__init__",
                    exc_type=ValueError,
                    details={"scene_name": scene_name},
                    source_skip_frames=1,
                )
            self.scene_name = normalized_scene_name
        self._feature_manager: FeatureManager | None = None
        self._message_queue: deque[FeatureMessage] = deque()
        self._font_roles: dict[str, str] = {}
        self._runtime_subscriptions: list[Callable] = []

    def _track_runtime_subscription(self, unsubscribe: Callable | None) -> Callable | None:
        if unsubscribe is None or not callable(unsubscribe):
            return unsubscribe
        runtime_scope = getattr(self, "runtime_scope", None)
        add_cleanup = getattr(runtime_scope, "add_cleanup", None)
        if callable(add_cleanup):
            add_cleanup(unsubscribe)
            return unsubscribe
        self._runtime_subscriptions.append(unsubscribe)
        return unsubscribe

    def _release_runtime_subscriptions(self) -> None:
        subscriptions = self._runtime_subscriptions
        if not subscriptions:
            return
        for unsubscribe in reversed(subscriptions):
            try:
                unsubscribe()
            except Exception:
                pass
        subscriptions.clear()

    def on_register(self, host: object) -> None:
        return None

    def on_unregister(self, host: object) -> None:
        return None

    def build(self, host: object) -> None:
        return None

    def bind_runtime(self, host: object) -> None:
        return None

    def configure_accessibility(self, host: object, tab_index_start: int) -> int:
        return int(tab_index_start)

    def shutdown_runtime(self, host: object) -> None:
        return None

    def handle_event(self, host: object, event: GuiEvent) -> bool:
        return False

    def on_update(self, host: object) -> None:
        return None

    def draw(self, host: object, surface: Surface, theme: ColorTheme) -> None:
        return None

    def save_state(self) -> dict:
        """Return a JSON-serializable dict of persistent feature state.

        Override to capture state that should survive across sessions.
        The default implementation returns an empty dict.
        """
        return {}

    def restore_state(self, state: dict) -> None:
        """Apply previously saved state produced by :meth:`save_state`.

        Called by :meth:`FeatureManager.restore_feature_states` after
        :meth:`build` completes.  Override to apply persisted values.
        """

    def send_message(self, target_feature_name: str, message: Mapping[str, Any]) -> bool:
        if self._feature_manager is None:
            raise logical_error(
                "feature must be registered before sending messages",
                subsystem="feature_lifecycle",
                operation="Feature.send_message",
                exc_type=RuntimeError,
                details={"feature_name": self.name, "target_feature_name": target_feature_name},
                source_skip_frames=1,
            )
        return self._feature_manager.send_message(self.name, target_feature_name, message)

    def bind_logic(self, logic_feature_name: str, *, alias: str = "default") -> None:
        if self._feature_manager is None:
            raise logical_error(
                "feature must be registered before binding logic features",
                subsystem="feature_lifecycle",
                operation="Feature.bind_logic",
                exc_type=RuntimeError,
                details={
                    "feature_name": self.name,
                    "logic_feature_name": logic_feature_name,
                    "alias": alias,
                },
                source_skip_frames=1,
            )
        self._feature_manager.bind_logic(self.name, logic_feature_name, alias=alias)

    def unbind_logic(self, *, alias: str = "default") -> bool:
        if self._feature_manager is None:
            raise logical_error(
                "feature must be registered before unbinding logic features",
                subsystem="feature_lifecycle",
                operation="Feature.unbind_logic",
                exc_type=RuntimeError,
                details={"feature_name": self.name, "alias": alias},
                source_skip_frames=1,
            )
        return self._feature_manager.unbind_logic(self.name, alias=alias)

    def bound_logic_name(self, *, alias: str = "default") -> str | None:
        if self._feature_manager is None:
            raise logical_error(
                "feature must be registered before querying logic feature names",
                subsystem="feature_lifecycle",
                operation="Feature.bound_logic_name",
                exc_type=RuntimeError,
                details={"feature_name": self.name, "alias": alias},
                source_skip_frames=1,
            )
        return self._feature_manager.bound_logic_name(self.name, alias=alias)

    def send_logic_message(self, message: Mapping[str, Any], *, alias: str = "default") -> bool:
        if self._feature_manager is None:
            raise logical_error(
                "feature must be registered before sending logic messages",
                subsystem="feature_lifecycle",
                operation="Feature.send_logic_message",
                exc_type=RuntimeError,
                details={"feature_name": self.name, "alias": alias},
                source_skip_frames=1,
            )
        return self._feature_manager.send_logic_message(self.name, message, alias=alias)

    def enqueue_message(self, message: FeatureMessage) -> None:
        if not isinstance(message, FeatureMessage):
            raise logical_error(
                "feature messages must be FeatureMessage instances",
                subsystem="feature_lifecycle",
                operation="Feature.enqueue_message",
                exc_type=TypeError,
                details={"feature_name": self.name, "message_type": type(message).__name__},
                source_skip_frames=1,
            )
        self._message_queue.append(message)

    def has_messages(self) -> bool:
        return bool(self._message_queue)

    def message_count(self) -> int:
        return len(self._message_queue)

    def peek_message(self) -> FeatureMessage | None:
        if not self._message_queue:
            return None
        return self._message_queue[0]

    def pop_message(self) -> FeatureMessage | None:
        if not self._message_queue:
            return None
        return self._message_queue.popleft()

    def clear_messages(self) -> None:
        self._message_queue.clear()

    def _drain_messages(
        self,
        host: object,
        *,
        should_dispatch: Callable[[FeatureMessage], bool],
        dispatch: Callable[[object, FeatureMessage], None],
    ) -> None:
        """Drain queued messages through a shared predicate/dispatch pipeline."""
        while self.has_messages():
            message = self.pop_message()
            if message is None:
                continue
            if not should_dispatch(message):
                continue
            dispatch(host, message)

    def register_font_role(
        self,
        host: object,
        role_name: str,
        *,
        size: int,
        file_path: str | None = None,
        system_name: str | None = None,
        bold: bool = False,
        italic: bool = False,
        scene_name: str | None = None,
    ) -> str:
        """Register one namespaced font role owned by this feature."""
        local_name = self._normalize_font_role_name(role_name)
        app = self._resolve_app(host)
        qualified_name = f"feature.{self.name}.{local_name}"
        getattr(app, "register_font_role")(
            qualified_name,
            size=size,
            file_path=file_path,
            system_name=system_name,
            bold=bold,
            italic=italic,
            scene_name=scene_name,
        )
        self._font_roles[local_name] = qualified_name
        return qualified_name

    def register_font_roles(
        self,
        host: object,
        roles: dict[str, dict[str, Any]],
        *,
        scene_name: str | None = None,
    ) -> dict[str, str]:
        """Register multiple namespaced font roles owned by this feature."""
        registered: dict[str, str] = {}
        for role_name, spec in dict(roles).items():
            if not isinstance(spec, dict):
                raise logical_error(
                    "font role definitions must be dictionaries",
                    subsystem="feature_lifecycle",
                    operation="Feature.register_font_roles",
                    exc_type=TypeError,
                    details={
                        "feature_name": self.name,
                        "role_name": role_name,
                        "spec_type": type(spec).__name__,
                    },
                    source_skip_frames=1,
                )
            registered[role_name] = self.register_font_role(
                host,
                role_name,
                size=spec["size"],
                file_path=spec.get("file_path"),
                system_name=spec.get("system_name"),
                bold=bool(spec.get("bold", False)),
                italic=bool(spec.get("italic", False)),
                scene_name=scene_name,
            )
        return registered

    def use_font_roles(self, role_names: Mapping[str, str] | Iterable[str]) -> dict[str, str]:
        """Bind local feature role names to already-registered global role names."""
        registered: dict[str, str] = {}
        if isinstance(role_names, Mapping):
            items: Iterable[tuple[str, str]] = role_names.items()
        else:
            items = ((name, name) for name in role_names)

        for local_name, global_name in items:
            normalized_local = self._normalize_font_role_name(local_name)
            normalized_global = self._normalize_font_role_name(global_name)
            self._font_roles[normalized_local] = normalized_global
            registered[normalized_local] = normalized_global
        return registered

    def font_role(self, role_name: str) -> str:
        """Resolve a local feature font role name to its registered global role."""
        local_name = self._normalize_font_role_name(role_name)
        qualified_name = self._font_roles.get(local_name)
        if qualified_name is None:
            raise logical_error(
                f"unknown feature font role: {self.name}.{local_name}",
                subsystem="feature_lifecycle",
                operation="Feature.font_role",
                exc_type=KeyError,
                details={"feature_name": self.name, "role_name": local_name},
                source_skip_frames=1,
            )
        return qualified_name

    @staticmethod
    def _normalize_font_role_name(role_name: str) -> str:
        normalized = str(role_name).strip()
        if not normalized:
            raise logical_error(
                "font role name must be a non-empty string",
                subsystem="feature_lifecycle",
                operation="Feature._normalize_font_role_name",
                exc_type=ValueError,
                details={"role_name": role_name},
                source_skip_frames=1,
            )
        return normalized

    @staticmethod
    def _resolve_app(host: object) -> object:
        app = getattr(host, "app", host)
        if not hasattr(app, "register_font_role"):
            raise logical_error(
                "host does not expose an application with register_font_role()",
                subsystem="feature_lifecycle",
                operation="Feature._resolve_app",
                exc_type=AttributeError,
                details={"host_type": type(host).__name__},
                source_skip_frames=1,
            )
        return app

    def host_requirements_for(self, hook_name: str) -> tuple[str, ...]:
        """Return required host field names for a lifecycle hook."""
        requirements = dict(self.HOST_REQUIREMENTS)
        required = requirements.get(str(hook_name), ())
        return tuple(str(name) for name in required)

    def validate_host_for(self, host: object, hook_name: str) -> None:
        """Validate required host fields for one lifecycle hook."""
        required_fields = self.host_requirements_for(hook_name)
        if not required_fields:
            return
        missing = [name for name in required_fields if not hasattr(host, name)]
        if not missing:
            return
        missing_csv = ", ".join(missing)
        raise logical_error(
            f"{self.__class__.__name__}.{hook_name} requires host fields: {missing_csv}",
            subsystem="feature_lifecycle",
            operation="Feature.validate_host_for",
            exc_type=AttributeError,
            details={
                "feature_class": self.__class__.__name__,
                "hook_name": hook_name,
                "missing_fields": tuple(missing),
            },
            source_skip_frames=1,
        )


class DirectFeature(Feature):
    """Feature subtype for direct screen event/update/draw integration.

    Bypasses the control pipeline entirely, receiving raw per-frame dt_seconds
    and drawing directly to the restored pristine surface — analogous to how
    DirectX bypasses the Windows GDI for direct hardware access.
    """

    def handle_direct_event(self, host: object, event: GuiEvent) -> bool:
        return False

    def on_direct_update(self, host: object, dt_seconds: float) -> None:
        return None

    def draw_direct(self, host: object, surface: Surface, theme: ColorTheme) -> None:
        return None


class LogicFeature(Feature):
    """Feature subtype for domain logic routed through message commands."""

    def on_logic_command(self, host: object, message: FeatureMessage) -> None:
        return None

    def on_update(self, host: object) -> None:
        self._drain_messages(
            host,
            should_dispatch=lambda message: message.command is not None,
            dispatch=self.on_logic_command,
        )


class RoutedFeature(Feature):
    """Feature subtype that routes queued messages by a canonical topic key."""

    def host_requirements_for(self, hook_name: str) -> tuple[str, ...]:
        """Extend base requirements: bind_runtime always requires 'app' for scheduler wiring."""
        explicit = super().host_requirements_for(hook_name)
        if hook_name == "bind_runtime" and "app" not in explicit:
            return ("app", *explicit)
        return explicit

    def message_handlers(self) -> dict[str, Callable[[object, FeatureMessage], None]]:
        """Return mapping of topic names to message handlers."""
        return {}

    def on_message(self, host: object, message: FeatureMessage) -> None:
        """Handle one routed message; unresolved topics are ignored by default."""
        handlers = self.message_handlers()
        topic = message.topic
        if topic is None:
            return
        handler = handlers.get(topic)
        if handler is None:
            return
        handler(host, message)

    def on_update(self, host: object) -> None:
        runtime_update = getattr(self, "_routed_runtime_on_update", None)
        if callable(runtime_update):
            runtime_update(host)
        self._drain_messages(
            host,
            should_dispatch=lambda message: message.topic is not None,
            dispatch=self.on_message,
        )


class FeatureManager:
    """Coordinates lifecycle, messaging, and utility registrations for features."""

    _LIFECYCLE_HOOKS = (
        "on_register",
        "on_unregister",
        "build",
        "bind_runtime",
        "configure_accessibility",
        "shutdown_runtime",
        "handle_event",
        "on_update",
        "draw",
        "handle_direct_event",
        "on_direct_update",
        "draw_direct",
        "on_logic_command",
        "on_message",
    )

    def __init__(self, app: GuiApplication) -> None:
        self.app = app
        self._features: OrderedDict[str, Feature] = OrderedDict()
        self._feature_hosts: dict[str, object] = {}
        self._runnables: dict[str, dict[str, Callable[..., Any]]] = {}
        self._runtime_bound: set[str] = set()
        self._logic_bindings: dict[str, dict[str, str]] = {}
        # Pre-partitioned list of DirectFeature instances to avoid per-frame isinstance checks.
        self._direct_features: list[DirectFeature] = []
        self._scene_feature_entries: dict[str, tuple[tuple[Feature, object], ...]] = {}
        self._scene_direct_feature_entries: dict[str, tuple[tuple[DirectFeature, object], ...]] = {}

    def register(self, feature: Feature, host: object | None = None) -> Feature:
        if not isinstance(feature, Feature):
            raise logical_error(
                "register expects a Feature instance",
                subsystem="feature_lifecycle",
                operation="FeatureManager.register",
                exc_type=TypeError,
                details={"feature_type": type(feature).__name__},
                source_skip_frames=1,
            )
        if feature.name in self._features:
            raise logical_error(
                f"feature already registered: {feature.name}",
                subsystem="feature_lifecycle",
                operation="FeatureManager.register",
                exc_type=ValueError,
                details={"feature_name": feature.name},
                source_skip_frames=1,
            )
        self._validate_host_contract(feature)
        feature._feature_manager = self
        host_obj = self.app if host is None else host
        # Call on_register before inserting into _features so that any companion
        # features registered inside on_register appear before this feature in
        # iteration order (e.g. for correct message-passing in update_features).
        feature.on_register(host_obj)
        self._features[feature.name] = feature
        self._feature_hosts[feature.name] = host_obj
        if isinstance(feature, DirectFeature):
            self._direct_features.append(feature)
        self._runtime_bound.discard(feature.name)
        self._invalidate_scene_feature_views()
        return feature

    def unregister(self, name: str, host: object | None = None) -> bool:
        key = str(name)
        feature = self._features.get(key)
        if feature is None:
            return False
        host_obj = self._feature_hosts.get(feature.name)
        if host_obj is None:
            host_obj = self.app if host is None else host
        if feature.name in self._runtime_bound:
            feature.shutdown_runtime(host_obj)
        feature.on_unregister(host_obj)
        self._features.pop(key, None)
        self._feature_hosts.pop(feature.name, None)
        self._runtime_bound.discard(feature.name)
        self._logic_bindings.pop(feature.name, None)
        if isinstance(feature, DirectFeature):
            try:
                self._direct_features.remove(feature)
            except ValueError:
                pass
        for consumer_name, alias_map in tuple(self._logic_bindings.items()):
            aliases_to_remove = [
                alias
                for alias, provider_name in alias_map.items()
                if provider_name == feature.name
            ]
            for alias in aliases_to_remove:
                alias_map.pop(alias, None)
            if not alias_map:
                self._logic_bindings.pop(consumer_name, None)
        feature._feature_manager = None
        self._runnables.pop(feature.name, None)
        self._invalidate_scene_feature_views()
        return True

    def get(self, name: str) -> Feature | None:
        return self._features.get(str(name))

    def names(self) -> tuple[str, ...]:
        return tuple(self._features.keys())

    def features(self) -> Iterable[Feature]:
        return tuple(self._features.values())

    def send_message(
        self,
        sender_name: str,
        target_feature_name: str,
        message: Mapping[str, Any],
    ) -> bool:
        collector = telemetry_collector()
        if not isinstance(message, Mapping):
            raise logical_error(
                "feature messages must be mappings",
                subsystem="feature_lifecycle",
                operation="FeatureManager.send_message",
                exc_type=TypeError,
                details={
                    "sender_name": sender_name,
                    "target_feature_name": target_feature_name,
                    "message_type": type(message).__name__,
                },
                source_skip_frames=1,
            )
        envelope = FeatureMessage.from_payload(str(sender_name), str(target_feature_name), message)
        topic = envelope.topic or ""
        target = self._features.get(str(target_feature_name))
        if target is None:
            collector.record_duration(
                "feature_lifecycle",
                "send_message_missing_target",
                0.0,
                metadata={
                    "sender": str(sender_name),
                    "target": str(target_feature_name),
                    "topic": topic,
                },
            )
            return False
        with collector.span(
            "feature_lifecycle",
            "send_message",
            metadata={"sender": str(sender_name), "target": target.name, "topic": topic},
        ):
            envelope.target = target.name
            target.enqueue_message(envelope)
            collector.record_duration(
                "feature_lifecycle",
                "target_queue_depth",
                0.0,
                metadata={"target": target.name, "queue_depth": target.message_count()},
            )
            return True

    def register_runnable(
        self,
        feature_name: str,
        runnable_name: str,
        runnable: Callable[..., Any],
    ) -> None:
        self._require_feature(feature_name)
        if not callable(runnable):
            raise logical_error(
                "runnable must be callable",
                subsystem="feature_lifecycle",
                operation="FeatureManager.register_runnable",
                exc_type=TypeError,
                details={
                    "feature_name": feature_name,
                    "runnable_name": runnable_name,
                    "runnable_type": type(runnable).__name__,
                },
                source_skip_frames=1,
            )
        name = str(runnable_name).strip()
        if not name:
            raise logical_error(
                "runnable_name must be a non-empty string",
                subsystem="feature_lifecycle",
                operation="FeatureManager.register_runnable",
                exc_type=ValueError,
                details={"feature_name": feature_name, "runnable_name": runnable_name},
                source_skip_frames=1,
            )
        bucket = self._runnables.setdefault(str(feature_name), {})
        bucket[name] = runnable

    def bind_logic(
        self,
        consumer_feature_name: str,
        logic_feature_name: str,
        *,
        alias: str = "default",
    ) -> None:
        consumer = self._require_feature(consumer_feature_name)
        provider = self._require_feature(logic_feature_name)
        if not isinstance(provider, LogicFeature):
            raise logical_error(
                f"feature is not a LogicFeature: {provider.name}",
                subsystem="feature_lifecycle",
                operation="FeatureManager.bind_logic",
                exc_type=TypeError,
                details={"consumer": consumer.name, "provider": provider.name, "alias": alias},
                source_skip_frames=1,
            )
        alias_name = self._normalize_alias(alias)
        bucket = self._logic_bindings.setdefault(consumer.name, {})
        bucket[alias_name] = provider.name

    def unbind_logic(self, consumer_feature_name: str, *, alias: str = "default") -> bool:
        alias_name = self._normalize_alias(alias)
        bucket = self._logic_bindings.get(str(consumer_feature_name))
        if not bucket or alias_name not in bucket:
            return False
        bucket.pop(alias_name, None)
        if not bucket:
            self._logic_bindings.pop(str(consumer_feature_name), None)
        return True

    def bound_logic_name(self, consumer_feature_name: str, *, alias: str = "default") -> str | None:
        alias_name = self._normalize_alias(alias)
        bucket = self._logic_bindings.get(str(consumer_feature_name), {})
        return bucket.get(alias_name)

    def send_logic_message(
        self,
        consumer_feature_name: str,
        message: Mapping[str, Any],
        *,
        alias: str = "default",
    ) -> bool:
        provider_name = self.bound_logic_name(consumer_feature_name, alias=alias)
        if provider_name is None:
            return False
        return self.send_message(str(consumer_feature_name), provider_name, message)

    def run(self, feature_name: str, runnable_name: str, *args: Any, **kwargs: Any) -> Any:
        feature_bucket = self._runnables.get(str(feature_name), {})
        runnable = feature_bucket.get(str(runnable_name))
        if runnable is None:
            raise logical_error(
                f"unknown runnable: {feature_name}.{runnable_name}",
                subsystem="feature_lifecycle",
                operation="FeatureManager.run",
                exc_type=KeyError,
                details={"feature_name": feature_name, "runnable_name": runnable_name},
                source_skip_frames=1,
            )
        return runnable(*args, **kwargs)

    def handle_event(self, event: GuiEvent, host: object | None = None) -> bool:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "feature_handle_event",
                metadata={"feature_name": feature.name},
            ):
                if feature.handle_event(host_obj, event):
                    return True
        return False

    def update_features(self, host: object | None = None) -> None:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "feature_update",
                metadata={"feature_name": feature.name},
            ):
                feature.on_update(host_obj)

    def draw(self, surface: Surface, theme: ColorTheme, host: object | None = None) -> None:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "feature_draw",
                metadata={"feature_name": feature.name},
            ):
                feature.draw(host_obj, surface, theme)

    def handle_direct_event(self, event: GuiEvent, host: object | None = None) -> bool:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_direct_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "direct_feature_handle_event",
                metadata={"feature_name": feature.name},
            ):
                if feature.handle_direct_event(host_obj, event):
                    return True
        return False

    def update_direct_features(self, dt_seconds: float, host: object | None = None) -> None:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_direct_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "direct_feature_update",
                metadata={"feature_name": feature.name},
            ):
                feature.on_direct_update(host_obj, dt_seconds)

    def draw_direct_features(
        self,
        surface: Surface,
        theme: ColorTheme,
        host: object | None = None,
    ) -> None:
        collector = telemetry_collector()
        for feature, host_obj in self._iter_scene_direct_feature_entries(override_host=host):
            with collector.span(
                "feature_lifecycle",
                "direct_feature_draw",
                metadata={"feature_name": feature.name},
            ):
                feature.draw_direct(host_obj, surface, theme)

    def build_features(self, host: object) -> None:
        collector = telemetry_collector()
        for feature, _host_obj in self._iter_scene_feature_entries(
            scene_name=None,
            include_all=True,
        ):
            feature.validate_host_for(host, "build")
            with collector.span(
                "feature_lifecycle",
                "feature_build",
                metadata={"feature_name": feature.name},
            ):
                feature.build(host)

    def bind_runtime(self, host: object) -> None:
        collector = telemetry_collector()
        for feature, _host_obj in self._iter_scene_feature_entries(
            scene_name=None,
            include_all=True,
        ):
            feature.validate_host_for(host, "bind_runtime")
            with collector.span(
                "feature_lifecycle",
                "feature_bind_runtime",
                metadata={"feature_name": feature.name},
            ):
                feature.bind_runtime(host)
            self._runtime_bound.add(feature.name)

    def shutdown_runtime(self, host: object | None = None) -> None:
        """Call shutdown_runtime(host) for features with active runtime bindings."""
        collector = telemetry_collector()
        active_entries = self._iter_scene_feature_entries(
            scene_name=None,
            include_all=True,
            override_host=host,
        )
        for feature, host_obj in reversed(active_entries):
            if feature.name not in self._runtime_bound:
                continue
            with collector.span(
                "feature_lifecycle",
                "feature_shutdown_runtime",
                metadata={"feature_name": feature.name},
            ):
                try:
                    feature.shutdown_runtime(host_obj)
                finally:
                    release_runtime_subscriptions = getattr(
                        feature,
                        "_release_runtime_subscriptions",
                        None,
                    )
                    if callable(release_runtime_subscriptions):
                        release_runtime_subscriptions()
            self._runtime_bound.discard(feature.name)

    def configure_accessibility(self, host: object, tab_index_start: int) -> int:
        collector = telemetry_collector()
        next_index = int(tab_index_start)
        for feature, _host_obj in self._iter_scene_feature_entries(
            scene_name=None,
            include_all=True,
        ):
            feature.validate_host_for(host, "configure_accessibility")
            with collector.span(
                "feature_lifecycle",
                "feature_configure_accessibility",
                metadata={"feature_name": feature.name},
            ):
                next_index = int(feature.configure_accessibility(host, next_index))
        return next_index

    def _invalidate_scene_feature_views(self) -> None:
        self._scene_feature_entries.clear()
        self._scene_direct_feature_entries.clear()

    def _build_scene_feature_entries(self, scene_name: str) -> tuple[tuple[Feature, object], ...]:
        entries = []
        for feature in self._features.values():
            if not self._is_feature_active_for_scene(feature, scene_name=scene_name):
                continue
            entries.append((feature, self._feature_hosts.get(feature.name, self.app)))
        return tuple(entries)

    def _build_scene_direct_feature_entries(
        self,
        scene_name: str,
    ) -> tuple[tuple[DirectFeature, object], ...]:
        entries = []
        for feature in self._direct_features:
            if not self._is_feature_active_for_scene(feature, scene_name=scene_name):
                continue
            entries.append((feature, self._feature_hosts.get(feature.name, self.app)))
        return tuple(entries)

    def _iter_scene_feature_entries(
        self,
        *,
        scene_name: str | None = None,
        include_all: bool = False,
        override_host: object | None = None,
    ) -> tuple[tuple[Feature, object], ...]:
        if include_all:
            if override_host is None:
                return tuple(
                    (feature, self._feature_hosts.get(feature.name, self.app))
                    for feature in self._features.values()
                )
            return tuple((feature, override_host) for feature in self._features.values())
        target_scene_name = self.app.active_scene_name if scene_name is None else str(scene_name)
        entries = self._scene_feature_entries.get(target_scene_name)
        if entries is None:
            entries = self._build_scene_feature_entries(target_scene_name)
            self._scene_feature_entries[target_scene_name] = entries
        if override_host is None:
            return entries
        return tuple((feature, override_host) for feature, _host_obj in entries)

    def _iter_scene_direct_feature_entries(
        self,
        *,
        scene_name: str | None = None,
        include_all: bool = False,
        override_host: object | None = None,
    ) -> tuple[tuple[DirectFeature, object], ...]:
        if include_all:
            if override_host is None:
                return tuple(
                    (feature, self._feature_hosts.get(feature.name, self.app))
                    for feature in self._direct_features
                )
            return tuple((feature, override_host) for feature in self._direct_features)
        target_scene_name = self.app.active_scene_name if scene_name is None else str(scene_name)
        entries = self._scene_direct_feature_entries.get(target_scene_name)
        if entries is None:
            entries = self._build_scene_direct_feature_entries(target_scene_name)
            self._scene_direct_feature_entries[target_scene_name] = entries
        if override_host is None:
            return entries
        return tuple((feature, override_host) for feature, _host_obj in entries)

    def _require_feature(self, feature_name: str) -> Feature:
        feature = self.get(feature_name)
        if feature is None:
            raise logical_error(
                f"unknown feature: {feature_name}",
                subsystem="feature_lifecycle",
                operation="FeatureManager._require_feature",
                exc_type=KeyError,
                details={"feature_name": feature_name},
                source_skip_frames=1,
            )
        return feature

    def _resolve_host(self, feature_name: str, override_host: object | None = None) -> object:
        if override_host is not None:
            return override_host
        return self._feature_hosts.get(feature_name, self.app)

    def _is_feature_active_for_scene(
        self,
        feature: Feature,
        *,
        scene_name: str | None = None,
    ) -> bool:
        target_scene_name = self.app.active_scene_name if scene_name is None else scene_name
        feature_scene = feature.scene_name
        if feature_scene is None:
            return True
        return feature_scene == target_scene_name

    @classmethod
    def _validate_host_contract(cls, feature: Feature) -> None:
        for hook_name in cls._LIFECYCLE_HOOKS:
            method = getattr(feature, hook_name, None)
            if method is None or not callable(method):
                continue
            try:
                signature = inspect.signature(method)
            except (TypeError, ValueError):
                continue
            positional = [
                parameter
                for parameter in signature.parameters.values()
                if parameter.kind in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            ]
            if not positional:
                continue
            host_parameter_name = positional[0].name
            if host_parameter_name in ("host", "_host"):
                continue
            raise logical_error(
                f"{feature.__class__.__name__}.{hook_name} first positional parameter "
                f"must be 'host' or '_host', got {host_parameter_name!r}",
                subsystem="feature_lifecycle",
                operation="FeatureManager._validate_host_contract",
                exc_type=ValueError,
                details={
                    "feature_class": feature.__class__.__name__,
                    "hook_name": hook_name,
                    "parameter_name": host_parameter_name,
                },
                source_skip_frames=1,
            )

    @staticmethod
    def _normalize_alias(alias: str) -> str:
        alias_name = str(alias).strip()
        if not alias_name:
            raise logical_error(
                "logic binding alias must be a non-empty string",
                subsystem="feature_lifecycle",
                operation="FeatureManager._normalize_alias",
                exc_type=ValueError,
                details={"alias": alias},
                source_skip_frames=1,
            )
        return alias_name

    def save_feature_states(self) -> dict[str, dict]:
        """Collect persistent state from every registered feature.

        Returns a ``{feature_name: state_dict}`` mapping suitable for
        JSON serialisation and later passing to :meth:`restore_feature_states`.
        Features that raise during :meth:`Feature.save_state` are skipped with
        an empty dict recorded under their name.
        """
        states: dict[str, dict] = {}
        for feature in self._features.values():
            try:
                state = feature.save_state()
            except Exception:
                state = {}
            states[feature.name] = state if isinstance(state, dict) else {}
        return states

    def restore_feature_states(self, states: dict[str, dict]) -> None:
        """Distribute saved states to registered features.

        *states* should be a ``{feature_name: state_dict}`` mapping as produced
        by :meth:`save_feature_states`.  Features with no entry in *states* are
        silently skipped.  Errors during :meth:`Feature.restore_state` are
        swallowed so that a corrupt state block cannot prevent other features
        from restoring.
        """
        if not isinstance(states, dict):
            return
        for name, state in states.items():
            feature = self._features.get(str(name))
            if feature is None or not isinstance(state, dict):
                continue
            try:
                feature.restore_state(state)
            except Exception:
                pass
