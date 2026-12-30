#!/usr/bin/env python3
from gui_do import bootstrap

from features.config import BOOTSTRAP


class Bootstrap:
    """Materialize"""

    def __init__(self) -> None:
        bootstrap(self, BOOTSTRAP)


if __name__ == "__main__":
    # "app" will be there by the time execution gets there
    Bootstrap().app.run()  # type: ignore[attr-defined]
