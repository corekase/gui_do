"""Workspace persistence — coordinated save/restore of scene, feature, and settings state."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .scene_snapshot import SceneSnapshot
from ..layout.dock_workspace import DockWorkspace


# Default on-disk location for persisted workspace/session state.
DEFAULT_WORKSPACE_STATE_PATH = Path.home() / ".gui_do" / "workspace_state.json"


@dataclass(slots=True)
class WorkspaceState:
    """Serializable workspace/session payload."""

    version: int = 1
    active_scene_name: str = "default"
    scene_snapshot: dict[str, Any] = field(default_factory=dict)
    feature_states: dict[str, dict] = field(default_factory=dict)
    settings_blocks: dict[str, dict[str, Any]] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    dock_state: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": int(self.version),
            "active_scene_name": str(self.active_scene_name),
            "scene_snapshot": dict(self.scene_snapshot),
            "feature_states": {k: dict(v) for k, v in self.feature_states.items()},
            "settings_blocks": {k: dict(v) for k, v in self.settings_blocks.items()},
            "metadata": dict(self.metadata),
            "dock_state": dict(self.dock_state),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkspaceState:
        return cls(
            version=int(data.get("version", 1)),
            active_scene_name=str(data.get("active_scene_name", "default")),
            scene_snapshot=dict(data.get("scene_snapshot", {})),
            feature_states={str(k): dict(v) for k, v in dict(data.get("feature_states", {})).items() if isinstance(v, dict)},
            settings_blocks={str(k): dict(v) for k, v in dict(data.get("settings_blocks", {})).items() if isinstance(v, dict)},
            metadata=dict(data.get("metadata", {})),
            dock_state=dict(data.get("dock_state", {})),
        )

    def save(self, path: str | Path) -> None:
        location = Path(path)
        location.parent.mkdir(parents=True, exist_ok=True)
        location.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> WorkspaceState:
        location = Path(path)
        if not location.exists():
            return cls()
        return cls.from_dict(json.loads(location.read_text(encoding="utf-8")))


class _SettingsRegistryProtocol(Protocol):
    """Structural contract for settings registries accepted by the manager.

    :class:`~gui_do.persistence.settings_registry.SettingsRegistry` satisfies
    it; any stub or feature registry exposing the same four methods satisfies
    it too (registrations are never type-checked at runtime).
    """

    def namespaces(self) -> list[str]: ...
    def keys(self, namespace: str) -> list[str]: ...
    def get_value(self, namespace: str, key: str) -> Any: ...
    def set_value(self, namespace: str, key: str, value: Any) -> None: ...


class _AppProtocol(Protocol):
    """Structural contract for the application accepted by the manager.

    :class:`~gui_do.app.gui_application.GuiApplication` satisfies it; any stub
    exposing the same three members satisfies it too.  The concrete type is
    not imported here because the app tier imports this module (runtime cycle).
    """

    @property
    def scene(self) -> object: ...

    @property
    def active_scene_name(self) -> str: ...

    def switch_scene(self, name: str) -> None: ...


class _FeatureManagerProtocol(Protocol):
    """Structural contract for the feature manager accepted by the manager.

    :class:`~gui_do.features.feature_lifecycle.FeatureManager` satisfies it;
    any stub exposing the same two methods satisfies it too.
    """

    def save_feature_states(self) -> dict[str, dict]: ...
    def restore_feature_states(self, states: dict[str, dict]) -> None: ...


class WorkspacePersistenceManager:
    """Coordinates save/restore across scene snapshots, features, and settings."""

    def __init__(self) -> None:
        self._settings_registries: dict[str, _SettingsRegistryProtocol] = {}

    def register_settings(self, block_name: str, registry: _SettingsRegistryProtocol) -> None:
        name = str(block_name).strip()
        if not name:
            raise ValueError("block_name must be a non-empty string")
        self._settings_registries[name] = registry

    def unregister_settings(self, block_name: str) -> bool:
        return bool(self._settings_registries.pop(str(block_name), None))

    def registered_blocks(self) -> list[str]:
        return sorted(self._settings_registries.keys())

    def capture(self, app: _AppProtocol, *, feature_manager: _FeatureManagerProtocol | None = None, metadata: dict[str, Any] | None = None) -> WorkspaceState:
        scene_snapshot = SceneSnapshot.capture(app.scene).to_dict()
        feature_states = {} if feature_manager is None else feature_manager.save_feature_states()
        settings_blocks: dict[str, dict[str, Any]] = {}
        for block_name, registry in self._settings_registries.items():
            settings_blocks[block_name] = self._registry_values(registry)
        return WorkspaceState(
            active_scene_name=str(app.active_scene_name),
            scene_snapshot=scene_snapshot,
            feature_states=feature_states,
            settings_blocks=settings_blocks,
            metadata=dict(metadata or {}),
        )

    def restore(self, state: WorkspaceState, app: _AppProtocol, *, feature_manager: _FeatureManagerProtocol | None = None) -> dict[str, Any]:
        """Restore workspace state and return a structured summary report."""
        report: dict[str, Any] = {
            "target_scene": str(state.active_scene_name),
            "switched_scene": False,
            "restored_feature_states": bool(feature_manager is not None),
            "restored_scene_nodes": 0,
            "applied_settings": 0,
            "skipped_settings": 0,
            "missing_settings_blocks": [],
        }

        if str(app.active_scene_name) != str(state.active_scene_name):
            app.switch_scene(state.active_scene_name)
            report["switched_scene"] = True

        if feature_manager is not None:
            feature_manager.restore_feature_states(state.feature_states)

        snapshot = SceneSnapshot.from_dict(state.scene_snapshot)
        report["restored_scene_nodes"] = int(snapshot.restore(app.scene))

        missing_settings_blocks = report["missing_settings_blocks"]
        for block_name, values in state.settings_blocks.items():
            registry = self._settings_registries.get(block_name)
            if registry is None:
                missing_settings_blocks.append(str(block_name))
                continue
            if not isinstance(values, dict):
                report["skipped_settings"] += 1
                continue
            for namespace, namespace_values in values.items():
                if not isinstance(namespace_values, dict):
                    report["skipped_settings"] += 1
                    continue
                for key, value in namespace_values.items():
                    try:
                        registry.set_value(namespace, key, value)
                        report["applied_settings"] += 1
                    except KeyError:
                        report["skipped_settings"] += 1
                        continue

        return report

    @staticmethod
    def _registry_values(registry: _SettingsRegistryProtocol) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for namespace in registry.namespaces():
            result[namespace] = {}
            for key in registry.keys(namespace):
                result[namespace][key] = registry.get_value(namespace, key)
        return result

    # ------------------------------------------------------------------
    # DockWorkspace integration
    # ------------------------------------------------------------------

    @staticmethod
    def capture_dock(workspace: DockWorkspace) -> dict[str, Any]:
        """Serialize a :class:`DockWorkspace` layout to a plain dict.

        The returned dict can be stored in :attr:`WorkspaceState.dock_state`
        and later passed to :meth:`restore_dock` to reconstruct the layout.
        """
        return workspace.to_dict()

    @staticmethod
    def restore_dock(data: dict[str, Any], workspace: DockWorkspace) -> None:
        """Apply a previously captured dock layout to an existing *workspace*.

        The workspace root is replaced with the deserialized layout.
        """
        restored = DockWorkspace.from_dict(data)
        workspace.root = restored.root
