"""Tests for ToastManager and NotificationCenter.

Both modules are tested for state-management logic only; draw() is not called
so no pygame display is required.
"""
import unittest
from types import SimpleNamespace

import pygame
from gui_do.events.gui_event import GuiEvent, EventType
from gui_do.controls.chrome.notification_panel_control import NotificationPanelControl

from gui_do.overlays.toast_manager import ToastManager, ToastHandle, ToastSeverity
from gui_do.overlays.notification_center import NotificationCenter, NotificationRecord
from tests import scaling_probe as probe


# ---------------------------------------------------------------------------
# pygame minimal init — needed for pygame.Rect
# ---------------------------------------------------------------------------
pygame.init()
_SCREEN = pygame.Rect(0, 0, 1280, 720)


# ===========================================================================
# ToastManager
# ===========================================================================


class TestToastManagerInitialState(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN)

    def test_visible_count_zero_initially(self):
        self.assertEqual(0, self.mgr.visible_count)

    def test_dismiss_all_on_empty_returns_zero(self):
        self.assertEqual(0, self.mgr.dismiss_all())


class TestToastManagerShow(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN)

    def test_show_returns_handle(self):
        h = self.mgr.show("hello")
        self.assertIsInstance(h, ToastHandle)

    def test_show_increments_visible_count(self):
        self.mgr.show("one")
        self.assertEqual(1, self.mgr.visible_count)

    def test_show_handle_is_visible(self):
        h = self.mgr.show("msg")
        self.assertTrue(h.is_visible)

    def test_show_multiple(self):
        self.mgr.show("a")
        self.mgr.show("b")
        self.mgr.show("c")
        self.assertEqual(3, self.mgr.visible_count)

    def test_max_visible_respected(self):
        mgr = ToastManager(_SCREEN, max_visible=2)
        mgr.show("a")
        mgr.show("b")
        mgr.show("c")   # oldest dropped
        self.assertEqual(2, mgr.visible_count)

    def test_show_severity_default_info(self):
        # Just verify no exception and default works
        h = self.mgr.show("info msg")
        self.assertTrue(h.is_visible)

    def test_show_custom_severity(self):
        h = self.mgr.show("error!", severity=ToastSeverity.ERROR)
        self.assertTrue(h.is_visible)

    def test_show_persistent_returns_handle(self):
        h = self.mgr.show_persistent("stay here")
        self.assertIsInstance(h, ToastHandle)
        self.assertTrue(h.is_visible)


class TestToastManagerDismiss(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN)

    def test_dismiss_removes_toast(self):
        h = self.mgr.show("bye")
        h.dismiss()
        self.assertFalse(h.is_visible)
        self.assertEqual(0, self.mgr.visible_count)

    def test_dismiss_all(self):
        self.mgr.show("one")
        self.mgr.show("two")
        count = self.mgr.dismiss_all()
        self.assertEqual(2, count)
        self.assertEqual(0, self.mgr.visible_count)

    def test_dismiss_one_leaves_others(self):
        h1 = self.mgr.show("keep")
        h2 = self.mgr.show("drop")
        h2.dismiss()
        self.assertTrue(h1.is_visible)
        self.assertFalse(h2.is_visible)
        self.assertEqual(1, self.mgr.visible_count)

    def test_dismiss_already_gone_no_error(self):
        h = self.mgr.show("msg")
        h.dismiss()
        h.dismiss()   # second dismiss should not raise


class TestToastManagerUpdate(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN, default_duration_seconds=1.0)

    def test_update_removes_expired_toast(self):
        self.mgr.show("transient", duration_seconds=0.5)
        self.mgr.update(0.6)
        self.assertEqual(0, self.mgr.visible_count)

    def test_update_keeps_unexpired_toast(self):
        self.mgr.show("alive", duration_seconds=2.0)
        self.mgr.update(0.5)
        self.assertEqual(1, self.mgr.visible_count)

    def test_persistent_toast_not_expired_by_update(self):
        self.mgr.show_persistent("persistent")
        self.mgr.update(999.0)
        self.assertEqual(1, self.mgr.visible_count)

    def test_update_expires_only_old_toasts(self):
        self.mgr.show("short", duration_seconds=0.5)
        self.mgr.show("long", duration_seconds=5.0)
        self.mgr.update(1.0)
        self.assertEqual(1, self.mgr.visible_count)


class TestToastManagerEventBusMessage(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN)

    def test_dict_payload_shows_toast(self):
        self.mgr.on_event_bus_message({"message": "from bus"})
        self.assertEqual(1, self.mgr.visible_count)

    def test_non_dict_payload_ignored(self):
        self.mgr.on_event_bus_message("plain string")
        # no assertion — should not raise; toast may or may not be added
        # but the important thing is no exception

    def test_empty_dict_no_error(self):
        self.mgr.on_event_bus_message({})


class _StubToastFont:
    point_size = 18

    @staticmethod
    def text_size(text):
        return (max(8, len(str(text)) * 8), 18)


class _StubToastFonts:
    def font_instance(self, *_args, **_kwargs):
        return _StubToastFont()


class _StubToastTheme:
    fonts = _StubToastFonts()


class _CountingNotificationFont:
    def __init__(self):
        self.render_calls = 0

    def render(self, text, _antialias, _color):
        self.render_calls += 1
        return pygame.Surface((max(8, len(str(text)) * 8), 18)).convert_alpha()

    def size(self, text):
        return (max(8, len(str(text)) * 8), 18)

    def text_size(self, text):
        return self.size(text)


class _CountingNotificationFonts:
    def __init__(self):
        self._fonts = {}

    def scaled_size(self, scale):
        return int(16 * scale)

    def font_instance(self, role, **_kwargs):
        if role not in self._fonts:
            self._fonts[role] = _CountingNotificationFont()
        return self._fonts[role]

    @property
    def total_render_calls(self):
        return sum(font.render_calls for font in self._fonts.values())


class _CountingNotificationTheme:
    def __init__(self):
        self.fonts = _CountingNotificationFonts()
        self.panel = (30, 30, 40)
        self.accent = (0, 60, 120)
        self.text = (220, 220, 220)
        self.medium = (150, 150, 160)
        self.border = (70, 70, 85)
        self.surface = (40, 40, 55)
        self.dark = (15, 15, 20)


class TestToastManagerClickHandling(unittest.TestCase):
    def setUp(self):
        self.mgr = ToastManager(_SCREEN)
        self.app = SimpleNamespace(theme=_StubToastTheme())

    def _click(self, *, x: int, y: int, kind: EventType = EventType.MOUSE_BUTTON_DOWN):
        event_type = pygame.MOUSEBUTTONDOWN if kind is EventType.MOUSE_BUTTON_DOWN else pygame.MOUSEBUTTONUP
        ev = GuiEvent(kind=kind, type=event_type, pos=(x, y), button=1)
        return self.mgr.route_event(ev, self.app)

    def _pointer_event(self, *, x: int, y: int, kind: EventType, button: int | None = None):
        if kind is EventType.MOUSE_BUTTON_DOWN:
            event_type = pygame.MOUSEBUTTONDOWN
        elif kind is EventType.MOUSE_BUTTON_UP:
            event_type = pygame.MOUSEBUTTONUP
        elif kind is EventType.MOUSE_MOTION:
            event_type = pygame.MOUSEMOTION
        elif kind is EventType.MOUSE_WHEEL:
            event_type = pygame.MOUSEWHEEL
        else:
            event_type = 0
        ev = GuiEvent(kind=kind, type=event_type, pos=(x, y), button=button)
        return self.mgr.route_event(ev, self.app)

    def test_click_inside_toast_consumes_by_default(self):
        self.mgr.show("hello")
        consumed = self._click(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24)
        self.assertTrue(consumed)

    def test_click_inside_toast_invokes_callback(self):
        fired = []
        self.mgr.show("hello", on_click=lambda: fired.append("ok"))
        consumed = self._click(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24)
        self.assertTrue(consumed)
        self.assertEqual(["ok"], fired)

    def test_click_inside_toast_mouse_up_consumes_without_callback(self):
        fired = []
        self.mgr.show("hello", on_click=lambda: fired.append("ok"))
        consumed = self._click(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24, kind=EventType.MOUSE_BUTTON_UP)
        self.assertTrue(consumed)
        self.assertEqual([], fired)

    def test_click_outside_toast_not_consumed(self):
        self.mgr.show("hello")
        consumed = self._click(x=8, y=8)
        self.assertFalse(consumed)

    def test_mouse_motion_inside_toast_consumed(self):
        self.mgr.show("hello")
        consumed = self._pointer_event(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24, kind=EventType.MOUSE_MOTION)
        self.assertTrue(consumed)

    def test_mouse_wheel_inside_toast_consumed(self):
        self.mgr.show("hello")
        consumed = self._pointer_event(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24, kind=EventType.MOUSE_WHEEL)
        self.assertTrue(consumed)

    def test_non_left_click_inside_toast_consumed_without_callback(self):
        fired = []
        self.mgr.show("hello", on_click=lambda: fired.append("ok"))
        consumed = self._pointer_event(
            x=_SCREEN.right - 24,
            y=_SCREEN.bottom - 24,
            kind=EventType.MOUSE_BUTTON_DOWN,
            button=3,
        )
        self.assertTrue(consumed)
        self.assertEqual([], fired)

    def test_suspend_and_restore_preserves_remaining_duration_and_isolates_callback(self):
        fired = []
        handle = self.mgr.show("hello", duration_seconds=5.0, on_click=lambda: fired.append("ok"))
        self.mgr.update(2.0)

        self.assertEqual(1, self.mgr.suspend_for_scene("scene_a"))
        self.assertEqual(0, self.mgr.visible_count)
        self.assertFalse(handle.is_visible)

        consumed_while_suspended = self._click(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24)
        self.assertFalse(consumed_while_suspended)
        self.assertEqual([], fired)

        self.assertEqual(1, self.mgr.restore_for_scene("scene_a"))
        self.assertTrue(handle.is_visible)

        consumed_after_restore = self._click(x=_SCREEN.right - 24, y=_SCREEN.bottom - 24)
        self.assertTrue(consumed_after_restore)
        self.assertEqual(["ok"], fired)

        self.mgr.update(2.9)
        self.assertEqual(1, self.mgr.visible_count)
        self.mgr.update(0.2)
        self.assertEqual(0, self.mgr.visible_count)


class TestToastManagerScalingAtDisplayScale(unittest.TestCase):
    """PD-29: toast geometry is design pixels — the font size, padding, gap,
    margin, box width and outline chrome stayed design-sized at 4K while the
    event area must follow the painted rect (a toast consumes events over its
    area)."""

    def _mgr(self):
        mgr = ToastManager(_SCREEN)
        mgr.show("hi")
        return mgr

    def test_font_size_resolves_at_display_scale(self):
        mgr_id = self._mgr()
        theme_id = probe.theme()
        self.assertEqual(mgr_id._ensure_draw_font(theme_id).point_size, 18)
        mgr = self._mgr()
        theme = probe.scaled_theme(2.0)
        self.assertEqual(mgr._ensure_draw_font(theme).point_size, 36)

    def test_layout_geometry_resolves_at_display_scale(self):
        mgr_id = self._mgr()
        theme_id = probe.theme()
        font_id = mgr_id._ensure_draw_font(theme_id)
        rect_id = mgr_id._layout_toasts(font_id, theme_id)[0][1]
        # Design box: width floor 280, margin 16 (themeless keeps the design
        # contract too).
        self.assertEqual(rect_id.width, 280)
        self.assertEqual(rect_id.right, _SCREEN.right - 16)
        self.assertEqual(rect_id.bottom, _SCREEN.bottom - 16)
        self.assertGreaterEqual(rect_id.height, 40)
        rect_id2 = mgr_id._layout_toasts(font_id)[0][1]
        self.assertEqual(tuple(rect_id2), tuple(rect_id))

        mgr = self._mgr()
        theme = probe.scaled_theme(2.0)
        font = mgr._ensure_draw_font(theme)
        rect = mgr._layout_toasts(font, theme)[0][1]
        # Every metric resolves at 2x: width floor 560, margin 32.
        self.assertEqual(rect.width, 560)
        self.assertEqual(rect.right, _SCREEN.right - 32)
        self.assertEqual(rect.bottom, _SCREEN.bottom - 32)
        self.assertGreaterEqual(rect.height, 80)
        self.assertGreater(rect.height, rect_id.height)

    def test_event_area_follows_the_painted_rect(self):
        mgr = ToastManager(_SCREEN)
        fired = []
        mgr.show("hi", on_click=lambda: fired.append("ok"))
        theme = probe.scaled_theme(2.0)
        app = SimpleNamespace(theme=theme)

        def press(x, y):
            return mgr.route_event(
                GuiEvent(
                    kind=EventType.MOUSE_BUTTON_DOWN,
                    type=pygame.MOUSEBUTTONDOWN,
                    pos=(x, y),
                    button=1,
                ),
                app,
            )

        # The resolved 2x box spans x 688..1248, bottom 688: a press over it
        # is consumed and fires the callback.
        self.assertTrue(press(_SCREEN.right - 580, _SCREEN.bottom - 100))
        self.assertEqual(["ok"], fired)
        # The identity-sized spot (inside the design rect) is outside the
        # resolved area at 4K and must not be consumed.
        self.assertFalse(press(_SCREEN.right - 24, _SCREEN.bottom - 24))
        # Left of the resolved box (margin 32): not consumed either.
        self.assertFalse(press(_SCREEN.right - 600, _SCREEN.bottom - 100))

    def test_draw_resolves_at_display_scale(self):
        mgr = self._mgr()
        mgr.draw(pygame.Surface(_SCREEN.size), probe.scaled_theme(2.0))
        mgr_id = self._mgr()
        mgr_id.draw(pygame.Surface(_SCREEN.size), probe.theme())


class TestNotificationPanelControlCaching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.display.set_mode((1, 1))

    def test_draw_reuses_cached_text_surfaces(self):
        center = NotificationCenter(None)
        center.add(
            NotificationRecord(
                message="Build succeeded cleanly.",
                title="Build",
                timestamp="2026-05-23T10:00:00",
            )
        )
        panel = NotificationPanelControl("notif", pygame.Rect(0, 0, 360, 240), center)
        theme = _CountingNotificationTheme()
        surface = pygame.Surface((360, 240)).convert_alpha()

        panel.draw(surface, theme)
        first_render_calls = theme.fonts.total_render_calls

        panel.draw(surface, theme)

        self.assertGreater(first_render_calls, 0)
        self.assertEqual(first_render_calls, theme.fonts.total_render_calls)


# ===========================================================================
# NotificationCenter
# ===========================================================================


class TestNotificationCenterInitialState(unittest.TestCase):
    def setUp(self):
        self.nc = NotificationCenter()

    def test_unread_count_zero_initially(self):
        self.assertEqual(0, self.nc.unread_count.value)

    def test_records_empty_initially(self):
        self.assertEqual([], self.nc.records.value)

    def test_all_records_empty(self):
        self.assertEqual([], self.nc.all_records)


class TestNotificationCenterAdd(unittest.TestCase):
    def setUp(self):
        self.nc = NotificationCenter()

    def test_add_record_appears_in_all_records(self):
        r = NotificationRecord("test message")
        self.nc.add(r)
        self.assertIn(r, self.nc.all_records)

    def test_add_increments_unread_count(self):
        self.nc.add(NotificationRecord("msg"))
        self.assertEqual(1, self.nc.unread_count.value)

    def test_add_updates_records_observable(self):
        self.nc.add(NotificationRecord("msg"))
        self.assertEqual(1, len(self.nc.records.value))

    def test_add_most_recent_first(self):
        r1 = NotificationRecord("first")
        r2 = NotificationRecord("second")
        self.nc.add(r1)
        self.nc.add(r2)
        self.assertIs(r2, self.nc.all_records[0])

    def test_add_respects_max_records(self):
        nc = NotificationCenter(max_records=3)
        for i in range(5):
            nc.add(NotificationRecord(f"msg {i}"))
        self.assertEqual(3, len(nc.all_records))

    def test_add_fires_subscriber_on_records(self):
        events = []
        self.nc.records.subscribe(events.append)
        self.nc.add(NotificationRecord("ping"))
        self.assertEqual(1, len(events))

    def test_add_fires_subscriber_on_unread_count(self):
        events = []
        self.nc.unread_count.subscribe(events.append)
        self.nc.add(NotificationRecord("ping"))
        self.assertEqual(1, len(events))


class TestNotificationCenterMarkRead(unittest.TestCase):
    def setUp(self):
        self.nc = NotificationCenter()

    def test_mark_read_decrements_unread(self):
        r = NotificationRecord("msg")
        self.nc.add(r)
        self.nc.mark_read(r)
        self.assertEqual(0, self.nc.unread_count.value)

    def test_mark_all_read(self):
        self.nc.add(NotificationRecord("a"))
        self.nc.add(NotificationRecord("b"))
        self.nc.mark_all_read()
        self.assertEqual(0, self.nc.unread_count.value)

    def test_mark_read_sets_flag(self):
        r = NotificationRecord("msg")
        self.nc.add(r)
        self.nc.mark_read(r)
        self.assertTrue(r.read)

    def test_mark_read_twice_no_error(self):
        r = NotificationRecord("msg")
        self.nc.add(r)
        self.nc.mark_read(r)
        self.nc.mark_read(r)   # idempotent

    def test_mark_all_read_sets_all_flags(self):
        r1, r2 = NotificationRecord("a"), NotificationRecord("b")
        self.nc.add(r1)
        self.nc.add(r2)
        self.nc.mark_all_read()
        self.assertTrue(r1.read)
        self.assertTrue(r2.read)


class TestNotificationCenterClear(unittest.TestCase):
    def setUp(self):
        self.nc = NotificationCenter()

    def test_clear_removes_all_records(self):
        self.nc.add(NotificationRecord("x"))
        self.nc.add(NotificationRecord("y"))
        self.nc.clear()
        self.assertEqual([], self.nc.all_records)

    def test_clear_resets_unread_count(self):
        self.nc.add(NotificationRecord("x"))
        self.nc.clear()
        self.assertEqual(0, self.nc.unread_count.value)

    def test_clear_resets_records_observable(self):
        self.nc.add(NotificationRecord("x"))
        self.nc.clear()
        self.assertEqual([], self.nc.records.value)


class TestNotificationCenterSubscribe(unittest.TestCase):
    """Subscribe without a real EventBus — verifies graceful no-op."""

    def test_subscribe_without_event_bus_no_error(self):
        nc = NotificationCenter(event_bus=None)
        nc.subscribe("topic.x")   # should not raise

    def test_unsubscribe_all_no_error(self):
        nc = NotificationCenter()
        nc.subscribe("a")
        nc.unsubscribe_all()   # should not raise


class TestNotificationCenterBusIntegration(unittest.TestCase):
    """Use a real EventBus to verify subscribe + delivery."""

    def setUp(self):
        from gui_do.events.event_bus import EventBus
        self.bus = EventBus()
        self.nc = NotificationCenter(self.bus)

    def test_message_creates_record(self):
        self.nc.subscribe("build.done")
        self.bus.publish("build.done", "Build finished")
        self.assertEqual(1, len(self.nc.all_records))

    def test_message_uses_subscribed_severity(self):
        self.nc.subscribe("build.error", severity=ToastSeverity.ERROR)
        self.bus.publish("build.error", "oops")
        self.assertEqual(ToastSeverity.ERROR, self.nc.all_records[0].severity)

    def test_dict_payload_extracts_message(self):
        self.nc.subscribe("info")
        self.bus.publish("info", {"message": "hello"})
        self.assertEqual("hello", self.nc.all_records[0].message)

    def test_dict_payload_can_override_severity(self):
        self.nc.subscribe("ev", severity=ToastSeverity.INFO)
        self.bus.publish("ev", {"message": "warn", "severity": "WARNING"})
        self.assertEqual(ToastSeverity.WARNING, self.nc.all_records[0].severity)

    def test_record_topic_set_correctly(self):
        self.nc.subscribe("build.done")
        self.bus.publish("build.done", "ok")
        self.assertEqual("build.done", self.nc.all_records[0].topic)

    def test_unsubscribed_topic_ignored(self):
        self.bus.publish("unmonitored", "data")
        self.assertEqual(0, len(self.nc.all_records))


if __name__ == "__main__":
    unittest.main()
