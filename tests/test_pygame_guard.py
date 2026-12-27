"""Tests for the pygame-ce library guard at the gui_do package entry point.

The guard must reject a classic-pygame install (no IS_CE marker, or
IS_CE falsy) with a clear error on stderr and exit code 1, before any
subsystem import runs. Each case imports gui_do in a subprocess with a
fake ``pygame`` module shadowing the real one.
"""

import os
import subprocess
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD_MARKER = "requires pygame-ce"


def _import_gui_do_with_fake_pygame(fake_pygame_source: str) -> subprocess.CompletedProcess[str]:
    """Import gui_do in a subprocess with a fake ``pygame`` shadowing the real one."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        with open(os.path.join(tmp_dir, "pygame.py"), "w", encoding="utf-8") as handle:
            handle.write(fake_pygame_source)
        env = dict(os.environ)
        path_parts = [tmp_dir, _REPO_ROOT]
        existing = env.get("PYTHONPATH")
        if existing:
            path_parts.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(path_parts)
        return subprocess.run(
            [sys.executable, "-c", "import gui_do"],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )


class PygameGuardTests(unittest.TestCase):
    """The package entry point must reject non-ce pygame with exit code 1."""

    def test_missing_is_ce_marker_exits_with_error(self) -> None:
        """Classic pygame has no IS_CE attribute at all."""
        result = _import_gui_do_with_fake_pygame("version = '2.6.0'\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(GUARD_MARKER, result.stderr)

    def test_is_ce_false_exits_with_error(self) -> None:
        """A module that explicitly reports IS_CE falsy is rejected too."""
        result = _import_gui_do_with_fake_pygame("IS_CE = False\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn(GUARD_MARKER, result.stderr)

    def test_is_ce_true_passes_the_guard(self) -> None:
        """With IS_CE truthy the guard lets the import proceed.

        The fake module cannot support gui_do's real subsystem imports, so
        the import fails later for unrelated reasons — but never with the
        guard's error message.
        """
        result = _import_gui_do_with_fake_pygame("IS_CE = True\n")
        self.assertNotIn(GUARD_MARKER, result.stderr)
        self.assertNotIn(GUARD_MARKER, result.stdout)


if __name__ == "__main__":
    unittest.main()
