"""Tests for virtual-resolution geometry resolution in the runtime builders.

Spec geometry (window sizes, task-panel metrics, slot layouts, label placement,
button metrics) is authored in virtual-resolution space and resolved to
physical display pixels at the gui_do builder choke points. Under the identity
profile every resolver is an exact pass-through, preserving legacy behavior.
"""
from __future__ import annotations

import dataclasses
import types
import unittest

import pygame

from gui_do import GuiApplication, VirtualResolution, WindowControl, bootstrap
from gui_do.app.virtual_resolution import (
    IDENTITY,
    resolve_virtual_metric,
    resolve_virtual_offset,
    resolve_virtual_point,
    resolve_virtual_size,
    virtual_resolution_for,
)
from gui_do.controls.chrome.task_panel_control import TaskPanelControl
from gui_do.features.runtime.spec_models import (
    RightAnchoredTaskPanelButtonSpec,
    TaskPanelSlotLayoutSpec,
)
from gui_do.features.scene.task_panel_builder import create_task_panel_slot_layout
from gui_do.features.lifecycle.core import create_anchored_feature_window
from gui_do.features.runtime.task_panel_helpers import add_right_anchored_task_panel_button


def _scaled_host(scale: float = 2.0, reference=(1920, 1080)):
    display = (int(reference[0] * scale), int(reference[1] * scale))
    return types.SimpleNamespace(
        virtual_resolution=VirtualResolution.for_display(display, reference),
        app=None,
    )


class _StubRoot:
    def __init__(self) -> None:
        self.added: list = []

    def add(self, control):
        self.added.append(control)
        return control


class TestResolverHelpers(unittest.TestCase):
    def test_identity_is_exact_pass_through(self):
        owner = types.SimpleNamespace(virtual_resolution=IDENTITY, app=None)
        self.assertEqual(resolve_virtual_size(owner, (620, 656)), (620, 656))
        self.assertEqual(resolve_virtual_point(owner, (24, 36)), (24, 36))
        self.assertEqual(resolve_virtual_metric(owner, 8), 8)
        # Offsets may legitimately be zero and must not be clamped.
        self.assertEqual(resolve_virtual_offset(owner, 0), 0)
        self.assertEqual(resolve_virtual_offset(owner, 16), 16)

    def test_two_x_resolution(self):
        owner = _scaled_host(2.0)
        self.assertEqual(resolve_virtual_size(owner, (620, 656)), (1240, 1312))
        self.assertEqual(resolve_virtual_point(owner, (24, 36)), (48, 72))
        self.assertEqual(resolve_virtual_metric(owner, 8), 16)
        self.assertEqual(resolve_virtual_offset(owner, 10), 20)
        self.assertEqual(resolve_virtual_offset(owner, 0), 0)

    def test_metric_floors_at_one_pixel(self):
        owner = _scaled_host(0.1, reference=(1920, 1080))
        # 1 virtual px at 0.1x would round to 0; metrics must never collapse.
        self.assertEqual(resolve_virtual_metric(owner, 1), 1)
        # Offsets have no floor.
        self.assertEqual(resolve_virtual_offset(owner, 1), 0)

    def test_owner_falls_back_to_app(self):
        app = types.SimpleNamespace(
            virtual_resolution=VirtualResolution.for_display((3840, 2160), (1920, 1080))
        )
        owner = types.SimpleNamespace(app=app)
        self.assertEqual(resolve_virtual_size(owner, (100, 50)), (200, 100))

    def test_missing_profile_is_identity(self):
        for owner in (None, types.SimpleNamespace(), types.SimpleNamespace(app=None)):
            self.assertEqual(resolve_virtual_size(owner, (620, 656)), (620, 656))
            self.assertEqual(resolve_virtual_metric(owner, 8), 8)
            self.assertEqual(resolve_virtual_offset(owner, 0), 0)
        self.assertIsInstance(virtual_resolution_for(None), VirtualResolution)
        self.assertTrue(virtual_resolution_for(None).is_identity)


class TestWindowChainResolution(unittest.TestCase):
    def test_window_size_resolves_through_builder(self):
        host = _scaled_host(2.0)
        host.root = _StubRoot()
        window = create_anchored_feature_window(
            host,
            window_control_cls=WindowControl,
            control_id="probe_window",
            title="Probe",
            size=(620, 656),
            anchor="top_right",
            margin=(28, 92),
        )
        self.assertEqual(window.rect.width, 1240)
        self.assertEqual(window._content_size, (1240, 1312))

    def test_identity_window_size_is_unchanged(self):
        host = types.SimpleNamespace(
            virtual_resolution=VirtualResolution.for_display((1920, 1080)),
            root=_StubRoot(),
            app=None,
        )
        window = create_anchored_feature_window(
            host,
            window_control_cls=WindowControl,
            control_id="probe_window",
            title="Probe",
            size=(620, 656),
            anchor="top_right",
            margin=(28, 92),
        )
        self.assertEqual(window.rect.width, 620)
        self.assertEqual(window._content_size, (620, 656))


class TestTaskPanelGeometryResolution(unittest.TestCase):
    def test_slot_layout_resolves_with_host(self):
        panel = TaskPanelControl("panel", pygame.Rect(0, 0, 1600, 100), auto_hide=False)
        spec = TaskPanelSlotLayoutSpec(
            left=16, top_offset=10, item_width=110, item_height=30, spacing=10
        )
        layout = create_task_panel_slot_layout(panel, spec, host=_scaled_host(2.0))
        slot = layout.slot_rect(0)
        self.assertEqual(slot.width, 220)
        self.assertEqual(slot.height, 60)
        self.assertEqual(slot.x, 32)
        self.assertEqual(slot.y, 20)

    def test_slot_layout_without_host_is_pass_through(self):
        panel = TaskPanelControl("panel", pygame.Rect(0, 0, 800, 50), auto_hide=False)
        spec = TaskPanelSlotLayoutSpec(
            left=16, top_offset=10, item_width=110, item_height=30, spacing=10
        )
        layout = create_task_panel_slot_layout(panel, spec)
        slot = layout.slot_rect(0)
        self.assertEqual(slot.width, 110)
        self.assertEqual(slot.height, 30)
        self.assertEqual(slot.x, 16)
        self.assertEqual(slot.y, 10)

    def test_right_anchored_button_resolves(self):
        host = _scaled_host(2.0)
        panel = TaskPanelControl("panel", pygame.Rect(0, 0, 1600, 100), auto_hide=False)
        spec = RightAnchoredTaskPanelButtonSpec(
            attr_name="help_button",
            control_id="show_help",
            label="Help",
            on_click=lambda: None,
            width=100,
            height=36,
            top_offset=10,
            right_padding=16,
        )
        button = add_right_anchored_task_panel_button(host, panel, spec)
        # right edge: 1600 - 2*16 - 2*100 = 1368; top: 0 + 2*10 = 20
        self.assertEqual(button.rect.x, 1368)
        self.assertEqual(button.rect.y, 20)
        self.assertEqual(button.rect.width, 200)
        self.assertEqual(button.rect.height, 72)

    def test_right_anchored_button_identity_unchanged(self):
        host = types.SimpleNamespace(
            virtual_resolution=VirtualResolution.for_display((1920, 1080)),
            app=None,
        )
        panel = TaskPanelControl("panel", pygame.Rect(0, 0, 800, 50), auto_hide=False)
        spec = RightAnchoredTaskPanelButtonSpec(
            attr_name="help_button",
            control_id="show_help",
            label="Help",
            on_click=lambda: None,
            width=100,
            height=36,
            top_offset=10,
            right_padding=16,
        )
        button = add_right_anchored_task_panel_button(host, panel, spec)
        self.assertEqual(button.rect.x, 800 - 16 - 100)
        self.assertEqual(button.rect.y, 10)
        self.assertEqual(button.rect.width, 100)
        self.assertEqual(button.rect.height, 36)


class TestDemoGeometryAtFourK(unittest.TestCase):
    """The demo laid out at 3840x2160 against the 1920x1080 reference renders
    every spec-driven element at exactly twice its 1080p geometry."""

    @classmethod
    def setUpClass(cls):
        pygame.init()

    def _bootstrap_demo(self, display_size, reference):
        from features.config import BOOTSTRAP

        config = dataclasses.replace(
            BOOTSTRAP, display_size=display_size, virtual_resolution=reference
        )

        class GuiDo:
            def __init__(self):
                bootstrap(self, config)

        return GuiDo()

    def test_identity_demo_geometry(self):
        host = self._bootstrap_demo((1920, 1080), None)
        strip = host.desktop_menu_bar
        self.assertEqual(strip.rect.height, 28)
        self.assertEqual(strip.rect.width, 1920)
        title = host.screen_title
        self.assertEqual((title.rect.x, title.rect.y), (24, 36))
        windows = {
            c.control_id: c
            for c in host.root.children
            if isinstance(c, WindowControl)
        }
        # Life declares its own reference (1280x720), so it calibrates against
        # the display independently of the session: at 1920x1080 that is a 1.5x
        # scale, not the session's identity scale. Its coordinates are authored
        # in the 1280x720 reference space (rescaled ~2/3 from the original
        # 1920x1080 values, rounded to even) so the window keeps its original
        # relative size.
        self.assertEqual(windows["life_window"]._content_size, (618, 654))
        self.assertEqual(windows["controls_demo_window"]._content_size, (1536, 864))

    def test_four_k_demo_geometry_is_exactly_doubled(self):
        host = self._bootstrap_demo((3840, 2160), (1920, 1080))
        strip = host.desktop_menu_bar
        self.assertEqual(strip.rect.height, 56)
        self.assertEqual(strip.rect.width, 3840)
        title = host.screen_title
        self.assertEqual((title.rect.x, title.rect.y), (48, 72))
        windows = {
            c.control_id: c
            for c in host.root.children
            if isinstance(c, WindowControl)
        }
        # Life's own reference (1280x720) scales 3.0x at 4K (vs the session's
        # 2.0x); it is still exactly double its own 1080p geometry (618 -> 1236).
        self.assertEqual(windows["life_window"]._content_size, (1236, 1308))
        self.assertEqual(windows["controls_demo_window"]._content_size, (3072, 1728))
        # The opt-out window measures its physical text at the display scale;
        # its padding resolves too. Font metrics are not strictly linear across
        # pixel sizes, so the text-driven window scales up but is not asserted
        # to double exactly — the spec-driven windows above carry the parity.
        opt_out = windows["opt_out_test_window"]
        self.assertGreater(opt_out.rect.width, 162)
        self.assertGreater(opt_out.rect.height, 58)


class TestTitlebarStabilityAtDisplayScale(unittest.TestCase):
    """Regression: the titlebar height is a *physical* pixel count, but the
    chrome factory resolves sizes through the display scale. Feeding the
    resolved bar height back in as design pixels (dividing only by the window
    zoom) doubled it on every rebuild at display scales above 1 — the window
    grew taller every frame (24 -> 49 -> 98 -> 196 ...) and the app thrashed
    at startup on 4K displays."""

    @classmethod
    def setUpClass(cls):
        pygame.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))

    def _settle_heights(self, reference, display, frames=6):
        app = GuiApplication(
            pygame.Surface((900, 700)),
            virtual_resolution=VirtualResolution.for_display(display, reference),
        )
        for role in ("title", "body"):
            app.register_font_role(role, size=14)
        window = WindowControl("probe", (360, 240), "Probe")
        window.rect.topleft = (10, 10)
        window.visible = True
        surface = pygame.Surface((900, 700))
        heights: list[int] = []
        for _ in range(frames):
            window.draw(surface, app.theme)
            heights.append(int(window.titlebar_height))
        return heights

    def test_titlebar_settles_at_display_scale(self):
        heights = self._settle_heights((1920, 1080), (3840, 2160))
        self.assertEqual(
            len(set(heights[1:])),
            1,
            f"titlebar height must settle after the first chrome build, got {heights}",
        )
        identity = self._settle_heights((1920, 1080), (1920, 1080))
        self.assertGreater(
            heights[0],
            identity[0],
            "the 4K titlebar must scale with the display scale, not stay at design pixels",
        )

    def test_titlebar_settles_at_identity(self):
        heights = self._settle_heights((1920, 1080), (1920, 1080))
        self.assertEqual(
            len(set(heights)), 1, f"identity titlebar must not drift, got {heights}"
        )


if __name__ == "__main__":
    unittest.main()
