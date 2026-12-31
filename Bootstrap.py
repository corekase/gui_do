#!/usr/bin/env python3
from gui_do import bootstrap

from features.config import BOOTSTRAP


class Host:
    """Materialize"""

    def __init__(self) -> None:
        bootstrap(self, BOOTSTRAP)

    def run(self) -> None:
        self.app.run()  # type: ignore[attr-defined]


if __name__ == "__main__":
    Host().run()
