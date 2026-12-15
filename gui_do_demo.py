#!/usr/bin/env python3
from gui_do import bootstrap

from features.config import BOOTSTRAP


class GuiDoDemo:
    """Interactive demo app showcasing gui_do controls and scene workflows."""

    def __init__(self) -> None:
        bootstrap(self, BOOTSTRAP)


if __name__ == "__main__":
    GuiDoDemo().app.run_entrypoint(target_fps=BOOTSTRAP.target_fps)
