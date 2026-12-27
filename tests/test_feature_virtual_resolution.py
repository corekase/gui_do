"""Tests for per-feature virtual-resolution calibration.

Each feature window may declare its own reference virtual resolution — the
canvas its layout was authored against. At runtime that reference is
calibrated against the live display geometry (fixed at bootstrap), so a
feature scales up on larger displays and down on smaller ones. Because every
feature carries its own reference, features written by different authors
against different references all resolve onto the same end screen geometry.

A feature that declares nothing (``virtual_resolution=None``) inherits the
host/session resolution and is left untouched.
"""
from __future__ import annotations

import types
import unittest

import pygame

from gui_do import VirtualResolution
from gui_do.app.virtual_resolution import (
    IDENTITY,
    resolve_virtual_metric,
    resolve_virtual_size,
    virtual_resolution_for,
)
from gui_do.controls.base.ui_node import UiNode
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.controls.chrome.window_presenter import WindowPresenter
from gui_do.features.data_driven_runtime import AnchoredWindowSpec
from gui_do.features.feature_lifecycle import _resolve_feature_window_size
from gui_do.features.runtime_tab_helpers import (
    attach_feature_virtual_resolution,
    create_presented_anchored_window,
    create_presented_window_from_spec,
)


def _host(display, reference=(1920, 1080)):
    """A host whose live display geometry (fixed at bootstrap) is ``display``."""
    return types.SimpleNamespace(
        virtual_resolution=VirtualResolution.for_display(display, reference),
        app=None,
    )


class _StubWindow:
    def __init__(self):
        self.presenter = None

    def set_presenter(self, presenter):
        self.presenter = presenter


class _OrderRecordingStubWindow(_StubWindow):
    """Records whether the profile was already attached when set_presenter fires."""

    def __init__(self):
        super().__init__()
        self.profile_at_presenter_set = "unset"

    def set_presenter(self, presenter):
        self.profile_at_presenter_set = getattr(self, "virtual_resolution", None)
        self.presenter = presenter


class TestAnchoredWindowSpecVirtualResolutionField(unittest.TestCase):
    def test_virtual_resolution_defaults_to_none(self):
        spec = AnchoredWindowSpec(
            control_id="demo_window",
            title="Demo",
            size=(420, 260),
            anchor="top_left",
            margin=(12, 14),
        )
        self.assertIsNone(spec.virtual_resolution)

    def test_virtual_resolution_can_be_declared(self):
        spec = AnchoredWindowSpec(
            control_id="demo_window",
            title="Demo",
            size=(420, 260),
            anchor="top_left",
            margin=(12, 14),
            virtual_resolution=(1280, 720),
        )
        self.assertEqual((1280, 720), spec.virtual_resolution)


class TestAttachFeatureVirtualResolution(unittest.TestCase):
    def test_none_reference_inherits_and_leaves_window_untouched(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        result = attach_feature_virtual_resolution(host, window, None)
        self.assertIs(window, result)
        self.assertFalse(hasattr(window, "virtual_resolution"))

    def test_none_reference_preserves_existing_profile(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        window.virtual_resolution = IDENTITY
        result = attach_feature_virtual_resolution(host, window, None)
        self.assertIs(window, result)
        self.assertIs(IDENTITY, window.virtual_resolution)

    def test_host_without_profile_is_no_op(self):
        host = types.SimpleNamespace(app=None)  # no virtual_resolution
        window = _StubWindow()
        result = attach_feature_virtual_resolution(host, window, (1280, 720))
        self.assertIs(window, result)
        self.assertFalse(hasattr(window, "virtual_resolution"))

    def test_calibrates_reference_against_live_display(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        attach_feature_virtual_resolution(host, window, (1280, 720))
        profile = window.virtual_resolution
        self.assertEqual((1920, 1080), profile.display_size)
        self.assertEqual((1280, 720), profile.reference_size)
        self.assertAlmostEqual(1.5, profile.scale_factor)

    def test_attached_profile_is_resolvable_through_the_window(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        attach_feature_virtual_resolution(host, window, (1280, 720))
        self.assertIs(window.virtual_resolution, virtual_resolution_for(window))
        self.assertEqual((960, 720), resolve_virtual_size(window, (640, 480)))

    def test_scales_up_on_larger_display(self):
        host = _host((3840, 2160))
        window = _StubWindow()
        attach_feature_virtual_resolution(host, window, (1920, 1080))
        self.assertAlmostEqual(2.0, window.virtual_resolution.scale_factor)
        self.assertEqual((1240, 1312), resolve_virtual_size(window, (620, 656)))

    def test_scales_down_on_smaller_display(self):
        host = _host((960, 540))
        window = _StubWindow()
        attach_feature_virtual_resolution(host, window, (1920, 1080))
        self.assertAlmostEqual(0.5, window.virtual_resolution.scale_factor)
        self.assertEqual((310, 328), resolve_virtual_size(window, (620, 656)))

    def test_matching_reference_is_identity(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        attach_feature_virtual_resolution(host, window, (1920, 1080))
        self.assertTrue(window.virtual_resolution.is_identity)
        self.assertEqual((620, 656), resolve_virtual_size(window, (620, 656)))


class TestIndependentReferencesOntoOneScreen(unittest.TestCase):
    """Features authored against different references all calibrate onto the
    same live display — the multi-source end-user scenario."""

    def test_different_references_scale_differently_onto_one_display(self):
        host = _host((1920, 1080))
        scales = {}
        for name, reference in (
            ("session", (1920, 1080)),
            ("smaller_author", (1280, 720)),
            ("larger_author", (3840, 2160)),
        ):
            window = _StubWindow()
            attach_feature_virtual_resolution(host, window, reference)
            scales[name] = window.virtual_resolution.scale_factor
        self.assertAlmostEqual(1.0, scales["session"])
        self.assertAlmostEqual(1.5, scales["smaller_author"])
        self.assertAlmostEqual(0.5, scales["larger_author"])


class TestCreatePresentedAnchoredWindowAttachesResolution(unittest.TestCase):
    """The reference calibration is attached inside create_presented_anchored_window
    BEFORE the presenter is set, so ``on_create`` (content build) resolves through
    the window's own profile and the profile propagates to the content subtree."""

    def _anchored_window(self, host, window, virtual_resolution):
        return create_presented_anchored_window(
            host,
            control_id="demo_window",
            title="Demo",
            size=(420, 260),
            anchor="top_left",
            margin=(12, 14),
            presenter=object(),
            virtual_resolution=virtual_resolution,
            create_anchored_feature_window_fn=lambda host, **kwargs: window,
        )

    def test_reference_is_attached_to_window(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        result = self._anchored_window(host, window, (1280, 720))
        self.assertIs(window, result)
        self.assertEqual((1920, 1080), window.virtual_resolution.display_size)
        self.assertEqual((1280, 720), window.virtual_resolution.reference_size)
        self.assertAlmostEqual(1.5, window.virtual_resolution.scale_factor)

    def test_reference_attached_before_presenter_set(self):
        host = _host((1920, 1080))
        window = _OrderRecordingStubWindow()
        self._anchored_window(host, window, (1280, 720))
        # The profile was already on the window when set_presenter fired, so
        # on_create would resolve content through the feature's reference.
        self.assertIsNotNone(window.profile_at_presenter_set)
        self.assertEqual((1280, 720), window.profile_at_presenter_set.reference_size)

    def test_without_reference_leaves_window_inherited(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        self._anchored_window(host, window, None)
        self.assertFalse(hasattr(window, "virtual_resolution"))


class TestCreatePresentedWindowFromSpecThreadsResolution(unittest.TestCase):
    def test_spec_threads_virtual_resolution_to_anchored_window(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        spec = AnchoredWindowSpec(
            control_id="demo_window",
            title="Demo",
            size=(420, 260),
            anchor="top_left",
            margin=(12, 14),
            virtual_resolution=(1280, 720),
        )
        captured = {}

        def fake_anchored(host, **kwargs):
            captured.update(kwargs)
            return window

        result = create_presented_window_from_spec(
            host,
            presenter=object(),
            spec=spec,
            create_presented_anchored_window_fn=fake_anchored,
        )
        self.assertIs(window, result)
        self.assertEqual((1280, 720), captured["virtual_resolution"])

    def test_spec_without_virtual_resolution_threads_none(self):
        host = _host((1920, 1080))
        window = _StubWindow()
        spec = AnchoredWindowSpec(
            control_id="demo_window",
            title="Demo",
            size=(420, 260),
            anchor="top_left",
            margin=(12, 14),
        )
        captured = {}

        def fake_anchored(host, **kwargs):
            captured.update(kwargs)
            return window

        create_presented_window_from_spec(
            host,
            presenter=object(),
            spec=spec,
            create_presented_anchored_window_fn=fake_anchored,
        )
        self.assertIsNone(captured["virtual_resolution"])


class _VirtualSizeTrackingPresenter(WindowPresenter):
    """Records ``on_virtual_size_changed`` calls."""

    def __init__(self):
        super().__init__(None)
        self.virtual_size_changes: list[tuple[int, int]] = []

    def on_virtual_size_changed(self, width: int, height: int):
        self.virtual_size_changes.append((width, height))


class TestWindowControlSetVirtualSize(unittest.TestCase):
    """``set_virtual_size`` resizes in the window's own authoring space.

    The virtual size is converted to physical pixels through the window's own
    virtual-resolution profile (the feature's reference calibration, set by
    ``attach_feature_virtual_resolution``), then the presenter's
    ``on_virtual_size_changed`` hook fires with the virtual size.
    """

    @classmethod
    def setUpClass(cls):
        pygame.init()

    def _window_with_reference(self, reference=(1280, 720), display=(1920, 1080)):
        window = WindowControl("w", (100, 100), "Window", titlebar_height=24)
        window.virtual_resolution = VirtualResolution.for_display(display, reference)
        return window

    def test_set_virtual_size_converts_through_window_own_profile(self):
        # Reference (1280,720) calibrated onto display (1920,1080) -> scale 1.5.
        window = self._window_with_reference()
        window.set_virtual_size(200, 100)
        self.assertEqual((300, 150), window.content_rect().size)

    def test_set_virtual_size_hook_fires_with_virtual_size(self):
        window = self._window_with_reference()
        presenter = _VirtualSizeTrackingPresenter()
        window.set_presenter(presenter)
        window.set_virtual_size(200, 100)
        self.assertEqual([(200, 100)], presenter.virtual_size_changes)

    def test_set_virtual_size_without_presenter_still_resizes(self):
        # The hook is optional: a window with no presenter resizes cleanly.
        window = self._window_with_reference()
        window.set_virtual_size(200, 100)
        self.assertEqual((300, 150), window.content_rect().size)

    def test_set_virtual_size_full_rect_includes_titlebar(self):
        window = self._window_with_reference()
        window.set_virtual_size(200, 100)
        # Content (300, 150) plus the 24px titlebar.
        self.assertEqual((300, 174), window.rect.size)


class TestUiNodeVirtualResolutionPropagation(unittest.TestCase):
    """The window's reference profile propagates down the UiNode tree the way
    _display_scale already does, so the whole content subtree resolves through
    the feature's reference calibration."""

    def test_default_profile_is_none(self):
        self.assertIsNone(UiNode("node", pygame.Rect(0, 0, 10, 10)).virtual_resolution)

    def test_add_child_inherits_parent_profile(self):
        parent = UiNode("parent", pygame.Rect(0, 0, 100, 100))
        child = UiNode("child", pygame.Rect(0, 0, 50, 50))
        profile = VirtualResolution.for_display((1920, 1080), (1280, 720))
        parent.set_virtual_resolution(profile)
        parent.add_child(child)
        self.assertIs(profile, child.virtual_resolution)

    def test_set_virtual_resolution_recurses_to_subtree(self):
        parent = UiNode("parent", pygame.Rect(0, 0, 100, 100))
        child = UiNode("child", pygame.Rect(0, 0, 50, 50))
        grandchild = UiNode("grandchild", pygame.Rect(0, 0, 25, 25))
        parent.add_child(child)
        child.add_child(grandchild)
        profile = VirtualResolution.for_display((1920, 1080), (1280, 720))
        parent.set_virtual_resolution(profile)
        self.assertIs(profile, child.virtual_resolution)
        self.assertIs(profile, grandchild.virtual_resolution)

    def test_child_resolves_geometry_through_inherited_profile(self):
        parent = UiNode("parent", pygame.Rect(0, 0, 100, 100))
        child = UiNode("child", pygame.Rect(0, 0, 50, 50))
        parent.set_virtual_resolution(
            VirtualResolution.for_display((1920, 1080), (1280, 720))
        )
        parent.add_child(child)
        # The child resolves a virtual metric through the inherited 1.5x profile.
        self.assertEqual(15, resolve_virtual_metric(child, 10))


class TestFeatureWindowSizeResolution(unittest.TestCase):
    """A window that declares its own reference resolves its authoring size
    through that reference's calibration; one that declares nothing uses the
    host/session profile."""

    def test_size_resolves_through_feature_reference(self):
        host = _host((1920, 1080))
        # Reference (1280,720) on display (1920,1080) -> scale 1.5.
        self.assertEqual(
            _resolve_feature_window_size(host, (620, 656), (1280, 720)),
            (930, 984),
        )

    def test_size_without_reference_uses_host_profile(self):
        host = _host((1920, 1080))
        # No reference -> host/session profile (identity on 1920x1080).
        self.assertEqual(_resolve_feature_window_size(host, (620, 656), None), (620, 656))

    def test_size_reference_scales_down_on_smaller_display(self):
        host = _host((960, 540))
        # Reference (1280,720) on display (960,540) -> scale 0.75.
        self.assertEqual(
            _resolve_feature_window_size(host, (620, 656), (1280, 720)),
            (465, 492),
        )


if __name__ == "__main__":
    unittest.main()
