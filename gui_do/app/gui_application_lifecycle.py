"""GuiApplication lifecycle mixin: screen lifecycle base/layer registry,
fallthrough chaining and composed callback application.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .runtime_entries import _FallthroughEntry, _ScreenLifecycleEntry

if TYPE_CHECKING:
    from collections.abc import Callable


class _GuiApplicationLifecycleMixin:
    """Screen lifecycle chain and fallthrough handlers
    (mixin for GuiApplication)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # GuiApplication owns the runtime attributes.
        _screen_lifecycle_base: _ScreenLifecycleEntry
        _screen_lifecycle_layers: list[_ScreenLifecycleEntry]
        _screen_lifecycle_next_layer_id: int
        _screen_preamble: Callable[[], None] | None
        _screen_event_handler: Callable[[object], bool] | None
        _screen_postamble: Callable[[], None] | None
        _screen_lifecycle_active: bool
        _fallthrough_handlers: list[_FallthroughEntry]
        _fallthrough_next_id: int
        _active_scene_name: str

    def set_screen_lifecycle(
        self,
        preamble: Callable[[], None] | None = None,
        event_handler: Callable[[object], bool] | None = None,
        postamble: Callable[[], None] | None = None,
        scene_name: str | None = None,
    ) -> None:
        self._screen_lifecycle_base = _ScreenLifecycleEntry(
            preamble=preamble,
            event_handler=event_handler,
            postamble=postamble,
            scene_name=scene_name,
        )
        self._screen_lifecycle_layers.clear()
        self._apply_screen_lifecycle_chain()

    def chain_screen_fallthrough(
        self, event_handler: Callable[[object], bool], *, scene_name: str | None = None
    ) -> Callable[[], bool]:
        """Register a handler that fires only when no earlier handler consumed an event.

        The *event_handler* is called at the very end of :meth:`process_event`,
        after the scene graph dispatch, only if the event is still unconsumed.
        Returns a disposer callable that removes this handler when invoked.
        """
        layer_id = self._fallthrough_next_id
        self._fallthrough_next_id += 1
        entry = _FallthroughEntry(
            event_handler=event_handler, scene_name=scene_name, entry_id=layer_id
        )
        self._fallthrough_handlers.append(entry)

        def _dispose() -> bool:
            removed = False
            retained = []
            for h in self._fallthrough_handlers:
                if h.entry_id == layer_id:
                    removed = True
                    continue
                retained.append(h)
            if removed:
                self._fallthrough_handlers = retained
            return removed

        return _dispose

    def chain_screen_lifecycle(
        self,
        preamble: Callable[[], None] | None = None,
        event_handler: Callable[[object], bool] | None = None,
        postamble: Callable[[], None] | None = None,
        scene_name: str | None = None,
    ) -> Callable[[], bool]:
        """Compose additional lifecycle callbacks without replacing existing ones.

        Returns a disposer callback that removes this layer when invoked.
        """
        layer_id = self._screen_lifecycle_next_layer_id
        self._screen_lifecycle_next_layer_id += 1
        self._screen_lifecycle_layers.append(
            _ScreenLifecycleEntry(
                preamble=preamble,
                event_handler=event_handler,
                postamble=postamble,
                scene_name=scene_name,
                entry_id=layer_id,
            )
        )
        self._apply_screen_lifecycle_chain()

        def _dispose() -> bool:
            removed = False
            retained_layers = []
            for layer in self._screen_lifecycle_layers:
                if layer.entry_id == layer_id:
                    removed = True
                    continue
                retained_layers.append(layer)
            if removed:
                self._screen_lifecycle_layers = retained_layers
                self._apply_screen_lifecycle_chain()
            return removed

        return _dispose

    def _apply_screen_lifecycle_chain(self) -> None:
        callbacks = [
            entry
            for entry in [self._screen_lifecycle_base, *self._screen_lifecycle_layers]
            if self._screen_callback_matches_scene(entry)
        ]

        preambles = [entry.preamble for entry in callbacks if callable(entry.preamble)]
        if not preambles:
            self._screen_preamble = None
        elif len(preambles) == 1:
            self._screen_preamble = preambles[0]
        else:
            def _composed_preamble() -> None:
                for callback in preambles:
                    callback()

            self._screen_preamble = _composed_preamble

        handlers = [entry.event_handler for entry in callbacks if callable(entry.event_handler)]
        if not handlers:
            self._screen_event_handler = None
        elif len(handlers) == 1:
            self._screen_event_handler = handlers[0]
        else:
            def _composed_event_handler(event: object) -> bool:
                return any(bool(callback(event)) for callback in handlers)

            self._screen_event_handler = _composed_event_handler

        postambles = [entry.postamble for entry in callbacks if callable(entry.postamble)]
        if not postambles:
            self._screen_postamble = None
        elif len(postambles) == 1:
            self._screen_postamble = postambles[0]
        else:
            def _composed_postamble() -> None:
                for callback in postambles:
                    callback()

            self._screen_postamble = _composed_postamble

        self._screen_lifecycle_active = bool(preambles or handlers or postambles)

    def _screen_callback_matches_scene(self, callback_entry: _ScreenLifecycleEntry) -> bool:
        scene_name = callback_entry.scene_name
        if scene_name is None:
            return True
        return str(scene_name) == str(self._active_scene_name)
