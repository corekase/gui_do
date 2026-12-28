"""FlexLayout — row/column flow layout with grow, shrink, gap, and alignment."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional, Protocol

from pygame import Rect

from .distribution import distribute
from .rect_source import RectSource, resolve_rect


class FlexDirection(Enum):
    """Primary axis direction for a :class:`FlexLayout`."""

    ROW = "row"
    COLUMN = "column"


class FlexAlign(Enum):
    """Cross-axis alignment of children within a flex container."""

    START = "start"
    CENTER = "center"
    END = "end"
    STRETCH = "stretch"


class FlexJustify(Enum):
    """Main-axis distribution of children within a flex container."""

    START = "start"
    CENTER = "center"
    END = "end"
    SPACE_BETWEEN = "space_between"
    SPACE_AROUND = "space_around"


class _FlexNode(Protocol):
    """Duck contract for flex children: any object with a mutable ``rect``.

    ``UiNode`` satisfies this; lightweight rect holders (e.g. the task-panel
    slot adapter) participate in layout without joining the control tree.
    """

    rect: Rect


@dataclass
class FlexItem:
    """Describes how one child node participates in a flex layout.

    Attributes:
        node: The :class:`~gui_do.UiNode` to position.
        grow: Flex-grow factor — how much surplus space this item absorbs.
            ``0`` means the item does not grow.
        shrink: Flex-shrink factor — how much the item shrinks when space is
            tight.  ``0`` means the item does not shrink below its basis.
        basis: Base size along the main axis in pixels.  ``None`` uses the
            node's current rect dimension.
        min_size: Minimum main-axis size in pixels.  ``None`` = unconstrained.
        max_size: Maximum main-axis size in pixels.  ``None`` = unconstrained.
        align_self: Override the container's *align* for this item only.
            ``None`` inherits the container's *align* setting.
    """

    node: _FlexNode
    grow: float = 0.0
    shrink: float = 1.0
    basis: int | None = None
    min_size: int | None = None
    max_size: int | None = None
    align_self: FlexAlign | None = None



from .layout_registry import LayoutRegistry

class FlexLayout:
    """Row or column flex layout engine with standardized padding, gap, inset, and margin.

    :meth:`apply` computes and mutates child rects in place given a
    *container_rect*.  It does **not** call ``invalidate()`` on children;
    callers should do that after applying layout.

    Parameters
    ----------
    direction: FlexDirection
    gap: int
    align: FlexAlign
    justify: FlexJustify
    padding: int
    inset: int or tuple (left, top, right, bottom)
    margin: int or tuple (left, top, right, bottom)
    items: Optional[List[FlexItem]]
    """

    def __init__(
        self,
        *,
        # Enum or its string member value: the constructor coerces str
        # (FlexDirection(direction) / FlexAlign(align) / FlexJustify(justify)).
        direction: FlexDirection | str = FlexDirection.ROW,
        gap: int = 0,
        align: FlexAlign | str = FlexAlign.START,
        justify: FlexJustify | str = FlexJustify.START,
        padding: int = 0,
        inset: int | tuple = 0,
        margin: int | tuple = 0,
        items: list | None = None,
    ) -> None:
        self.direction: FlexDirection = FlexDirection(direction) if isinstance(direction, str) else direction
        self.gap: int = max(0, int(gap))
        self.align: FlexAlign = FlexAlign(align) if isinstance(align, str) else align
        self.justify: FlexJustify = FlexJustify(justify) if isinstance(justify, str) else justify
        self.padding: int = max(0, int(padding))
        self.inset = self._parse_box_param(inset)
        self.margin = self._parse_box_param(margin)
        self.items: list = list(items) if items else []
        self._scratch_bases: list[int] = []
        self._scratch_sizes: list[int] = []

    @staticmethod
    def _parse_box_param(val: int | tuple[int, ...] | list[int]) -> tuple[int, ...]:
        if isinstance(val, int):
            return (val, val, val, val)
        if isinstance(val, (tuple, list)) and len(val) == 4:
            return tuple(int(x) for x in val)
        return (0, 0, 0, 0)

    # ------------------------------------------------------------------
    # Layout computation
    # ------------------------------------------------------------------

    def apply(self, container_rect: RectSource) -> None:
        """Compute and mutate child rects so they fill *container_rect*.

        The *container_rect* is treated as the available space.  ``padding``
        is subtracted from each side before distributing space.
        """
        items = self.items
        if not items:
            return


        container = resolve_rect(container_rect)
        pad = self.padding
        inset_l, inset_t, inset_r, inset_b = self.inset
        margin_l, margin_t, margin_r, margin_b = self.margin
        cx = container.x + pad + inset_l + margin_l
        cy = container.y + pad + inset_t + margin_t
        cw = container.width - 2 * pad - inset_l - inset_r - margin_l - margin_r
        ch = container.height - 2 * pad - inset_t - inset_b - margin_t - margin_b

        is_row = self.direction is FlexDirection.ROW
        main_size = cw if is_row else ch
        cross_size = ch if is_row else cw

        n = len(items)
        bases = self._scratch_bases
        sizes = self._scratch_sizes
        if len(bases) < n:
            bases.extend(0 for _ in range(n - len(bases)))
        else:
            del bases[n:]
        if len(sizes) < n:
            sizes.extend(0 for _ in range(n - len(sizes)))
        else:
            del sizes[n:]

        # Resolve bases
        for i, item in enumerate(items):
            if item.basis is not None:
                b = int(item.basis)
            else:
                b = item.node.rect.width if is_row else item.node.rect.height
            if item.min_size is not None:
                b = max(b, int(item.min_size))
            if item.max_size is not None:
                b = min(b, int(item.max_size))
            bases[i] = b
            sizes[i] = b

        # Total gap space
        total_gap = self.gap * (n - 1)
        available = main_size - total_gap

        # Compute initial sizes from bases, then grow/shrink
        total_used = sum(sizes)
        surplus = available - total_used

        if surplus > 0:
            total_grow = sum(item.grow for item in items)
            if total_grow > 0:
                # Largest-remainder distribution: the surplus partitions
                # exactly.  Per-item truncation used to strand pixels
                # (101px over 3 growers gave 33/33/33 = 99).
                extras = distribute(surplus, [item.grow for item in items])
                for i, item in enumerate(items):
                    if item.grow > 0:
                        new_s = sizes[i] + extras[i]
                        if item.max_size is not None:
                            new_s = min(new_s, int(item.max_size))
                        sizes[i] = new_s
        elif surplus < 0:
            deficit = -surplus
            shrink_weights = [item.shrink * bases[i] for i, item in enumerate(items)]
            total_shrink = sum(shrink_weights)
            if total_shrink > 0:
                # Largest-remainder distribution: the deficit partitions
                # exactly.  Truncation under-applied it (3x50 basis in 100px
                # reduced each by int(50/3)=16 -> 34/34/34 = 102, overflow).
                reductions = distribute(deficit, shrink_weights)
                for i, item in enumerate(items):
                    if item.shrink > 0:
                        new_s = max(0, sizes[i] - reductions[i])
                        if item.min_size is not None:
                            new_s = max(new_s, int(item.min_size))
                        sizes[i] = new_s

        # Distribute justify offsets
        total_sizes = sum(sizes)
        total_actual = total_sizes + total_gap
        remaining_main = max(0, available - total_sizes)
        justify_offset = 0
        gap_extras: list[int] = []
        if self.justify is FlexJustify.CENTER:
            justify_offset = (available - total_actual + total_gap) // 2
        elif self.justify is FlexJustify.END:
            justify_offset = available - total_actual + total_gap
        elif self.justify is FlexJustify.SPACE_BETWEEN and n > 1:
            # Exact distribution: the n-1 gaps partition remaining_main so the
            # last item lands flush with the container end (uniform truncation
            # stranded the remainder -- 43px over 2 gaps gave 21/21 = 42).
            gap_extras = distribute(remaining_main, [1.0] * (n - 1))
        elif self.justify is FlexJustify.SPACE_AROUND and n > 0:
            # CSS space-around: half-space at both edges, full space between.
            # Weights [0.5, 1..(n-1), 0.5] partition remaining_main exactly;
            # the old uniform around//n stranded pixels and left the edges
            # asymmetric.
            slots = distribute(remaining_main, [0.5] + [1.0] * (n - 1) + [0.5])
            justify_offset = slots[0]
            gap_extras = slots[1:-1]

        # Assign rects
        pos = (cx if is_row else cy) + justify_offset
        for i, (item, main) in enumerate(zip(items, sizes)):
            eff_align = item.align_self if item.align_self is not None else self.align
            # Cross dimension
            node_cross = item.node.rect.height if is_row else item.node.rect.width
            if eff_align is FlexAlign.STRETCH:
                cross = cross_size
                cross_pos = cy if is_row else cx
            elif eff_align is FlexAlign.CENTER:
                cross = node_cross
                cross_pos = (cy if is_row else cx) + (cross_size - cross) // 2
            elif eff_align is FlexAlign.END:
                cross = node_cross
                cross_pos = (cy if is_row else cx) + cross_size - cross
            else:  # START
                cross = node_cross
                cross_pos = cy if is_row else cx

            if is_row:
                item.node.rect = Rect(int(pos), int(cross_pos), int(main), int(cross))
            else:
                item.node.rect = Rect(int(cross_pos), int(pos), int(cross), int(main))

            pos += main + self.gap
            if i < len(gap_extras):
                pos += gap_extras[i]

    # ------------------------------------------------------------------
    # Convenience helpers
    # ------------------------------------------------------------------

    def add(self, node: _FlexNode, **kwargs: Any) -> FlexItem:
        """Append a new :class:`FlexItem` for *node* and return it."""
        item = FlexItem(node, **kwargs)
        self.items.append(item)
        return item

    def remove(self, node: _FlexNode) -> bool:
        """Remove the :class:`FlexItem` wrapping *node*.  Returns True if found."""
        for i, item in enumerate(self.items):
            if item.node is node:
                self.items.pop(i)
                return True
        return False

    def clear(self) -> None:
        """Remove all items."""
        self.items.clear()


# Register in LayoutRegistry
LayoutRegistry.register('flex', FlexLayout)
