"""LayoutRegistry — extensible registry for layout handlers."""

from typing import ClassVar


class LayoutRegistry:
    """Registry for named layout handler classes."""
    _registry: ClassVar[dict[str, type]] = {}

    @classmethod
    def register(cls, name: str, handler: type) -> None:
        cls._registry[name] = handler

    @classmethod
    def get(cls, name: str) -> type:
        return cls._registry[name]

    @classmethod
    def all(cls) -> dict[str, type]:
        return dict(cls._registry)

# Example usage:
# LayoutRegistry.register('flex', FlexLayout)
# LayoutRegistry.get('flex')
