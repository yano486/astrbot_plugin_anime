from __future__ import annotations

import asyncio
from datetime import datetime
import io
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import ImageDraw

from astrbot_plugin_anime.core.models import AnimeItem, Schedule, Subscription, Target
from astrbot_plugin_anime.rendering.push_tables import render_notification_card
from astrbot_plugin_anime.services import scheduler as scheduler_module
from astrbot_plugin_anime.services.scheduler import ReminderScheduler


class FakeStore:
    def __init__(self, item: AnimeItem, sub: Subscription):
        self.items = [item]
        self.subs = [sub]
        self.state = {"targets": {sub.target_id: Target(sub.target_id, whitelisted=True, subscribed=True).__dict__}, "receipts": []}

    def get_items(self):
        return self.items

    def get_subscriptions(self):
        return self.subs

    def has_receipt(self, key):
        return key in self.state["receipts"]

    def add_receipt(self, key):
        self.state["receipts"].append(key)

    def save(self):
        pass


class SchedulerTests(unittest.TestCase):
    def test_confirmed_final_episode_stops_reminders_without_using_bgm_airdate(self):
        item = AnimeItem("finite", "Finite", item_type="tv", episode_count=12, schedules=[Schedule(2, 22, 0, "22:00", "fixture", start_date="2026-10-06")])
        item.episode_count_confirmed = True
        store = FakeStore(item, Subscription("group:finite", item.key, lead_minutes=15))
        delivered = []

        async def deliver(target, message):
            delivered.append(message)
            return True

        scheduler = ReminderScheduler(store, deliver)
        self.assertEqual(asyncio.run(scheduler.check_once(datetime(2026, 12, 22, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai")))), 1)
        self.assertEqual(asyncio.run(scheduler.check_once(datetime(2027, 1, 5, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai")))), 0)
        item.episode_count_confirmed = False
        self.assertEqual(asyncio.run(scheduler.check_once(datetime(2027, 1, 5, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai")))), 1)
        self.assertEqual(len(delivered), 2)

    def test_custom_reminder_variables_receive_subscription_and_target_context(self):
        item = AnimeItem("variables", "Test", item_type="tv", schedules=[Schedule(2, 22, 0, "22:00", "fixture")])
        store = FakeStore(item, Subscription("group:variables", item.key, lead_minutes=15))
        store.state["targets"]["group:variables"]["display_name"] = "测试群"
        store.get_preferences = lambda: {"push_mode": "text", "message_templates": {"reminder_lead": "{target}|{lead_minutes}|{title}"}}
        messages = []

        async def deliver(target, message):
            messages.append(message)
            return True

        count = asyncio.run(ReminderScheduler(store, deliver).check_once(datetime(2026, 11, 3, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai"))))
        self.assertEqual(count, 1)
        self.assertEqual(messages, ["测试群|15|Test"])
        self.assertEqual(len(store.state["receipts"]), 1)

    def test_scheduled_card_renders_episode_without_matching_bangumi_chapter(self):
        schedule = Schedule(
            weekday=2,
            hour=22,
            minute=0,
            raw_time="22:00",
            source="fixture",
            start_date="2026-10-06",
        )
        item = AnimeItem(
            key="bangumi:card-episode",
            title="Card episode",
            title_cn="卡片集数回归",
            item_type="tv",
            episode_count=13,
            schedules=[schedule],
        )
        store = FakeStore(item, Subscription("group:card-episode", item.key, lead_minutes=15))
        store.get_preferences = lambda: {"push_mode": "card"}
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def capture_text(draw, xy, text, *args, **kwargs):
            drawn.append(str(text))
            return real_text(draw, xy, text, *args, **kwargs)

        async def run():
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "scheduled-reminder.png"

                async def deliver_card(_target, card_item, mode, **options):
                    with patch.object(ImageDraw.ImageDraw, "text", capture_text):
                        render_notification_card(
                            card_item,
                            mode,
                            output,
                            "Asia/Shanghai",
                            **options,
                        )
                    return True

                scheduler = ReminderScheduler(store, lambda *_: asyncio.sleep(0), deliver_card=deliver_card)
                now = datetime(2026, 12, 15, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai"))
                self.assertEqual(await scheduler.check_once(now), 1)
                return output.is_file()

        self.assertTrue(asyncio.run(run()))
        self.assertIn("第 11 / 13 集", drawn)

    def test_card_mode_delivers_occurrence_and_lead_label_without_text_message(self):
        item = AnimeItem(key="card", title="动画", item_type="tv", schedules=[Schedule(2, 22, 0, "22:00", "fixture")])
        store = FakeStore(item, Subscription("group:card", "card", lead_minutes=15))
        store.get_preferences = lambda: {"push_mode": "card"}
        cards, texts = [], []

        async def deliver_text(*args):
            texts.append(args)
            return True

        async def deliver_card(*args, **kwargs):
            cards.append((args, kwargs))
            return True

        async def run():
            scheduler = ReminderScheduler(store, deliver_text, deliver_card=deliver_card)
            now = datetime(2026, 11, 3, 20, 45, tzinfo=ZoneInfo("Asia/Shanghai"))
            self.assertEqual(await scheduler.check_once(now), 1)
            self.assertEqual(await scheduler.check_once(now), 0)

        asyncio.run(run())
        self.assertEqual(texts, [])
        self.assertEqual(cards[0][0][:2], ("group:card", item))
        self.assertEqual(cards[0][1]["reminder_label"], "还有 15 分钟开播")
        self.assertEqual(cards[0][1]["occurrence"].hour, 21)
        self.assertIs(cards[0][1]["schedule"], item.schedules[0])

    def test_card_failure_does_not_mark_reminder_as_sent(self):
        item = AnimeItem(key="card", title="Test", schedules=[Schedule(2, 22, 0, "22:00", "fixture")])
        store = FakeStore(item, Subscription("group:card", "card", lead_minutes=0))
        store.get_preferences = lambda: {"push_mode": "card"}

        async def fail(*args, **kwargs):
            raise RuntimeError("renderer unavailable")

        with self.assertLogs(scheduler_module.logger, level="ERROR"):
            count = asyncio.run(ReminderScheduler(store, fail, deliver_card=fail).check_once(datetime(2026, 11, 3, 21, tzinfo=ZoneInfo("Asia/Shanghai"))))
        self.assertEqual(count, 0)
        self.assertEqual(store.state["receipts"], [])

    def test_scheduler_loop_continues_after_a_cycle_raises(self) -> None:
        async def run():
            item = AnimeItem(key="anime:loop", title="Test")
            sub = Subscription("group:loop", item.key)
            scheduler = ReminderScheduler(FakeStore(item, sub), lambda *_: asyncio.sleep(0), interval=0.001)
            calls = 0

            async def check_once(now=None):
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise RuntimeError("temporary store failure")
                scheduler._stopped.set()
                return 0

            scheduler.check_once = check_once
            await scheduler._run()
            return calls

        logger = scheduler_module.logger
        handler = logging.StreamHandler(io.StringIO())
        previous_level = logger.level
        logger.setLevel(logging.ERROR)
        logger.addHandler(handler)
        try:
            calls = asyncio.run(run())
            logs = handler.stream.getvalue()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)
        self.assertEqual(calls, 2)
        self.assertIn("scheduler cycle failed", logs)

    def test_delivery_exception_is_logged_and_receipt_is_not_written(self) -> None:
        item = AnimeItem(
            key="anime:delivery",
            title="Test",
            schedules=[Schedule(weekday=2, hour=22, minute=0, raw_time="22:00", source="fixture")],
        )
        store = FakeStore(item, Subscription("group:delivery", item.key, lead_minutes=0))

        async def fail_delivery(target, message):
            raise RuntimeError("network unavailable")

        logger = scheduler_module.logger
        handler = logging.StreamHandler(io.StringIO())
        previous_level = logger.level
        logger.setLevel(logging.ERROR)
        logger.addHandler(handler)
        try:
            count = asyncio.run(ReminderScheduler(store, fail_delivery).check_once(
                datetime(2026, 11, 3, 21, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
            ))
            logs = handler.stream.getvalue()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)

        self.assertEqual(count, 0)
        self.assertEqual(store.state["receipts"], [])
        self.assertIn("reminder delivery failed", logs)

    def test_delivery_false_return_is_logged_and_receipt_is_not_written(self) -> None:
        item = AnimeItem(
            key="anime:not-sent",
            title="Test",
            schedules=[Schedule(weekday=2, hour=22, minute=0, raw_time="22:00", source="fixture")],
        )
        store = FakeStore(item, Subscription("group:not-sent", item.key, lead_minutes=0))

        async def reject_delivery(target, message):
            return False

        logger = scheduler_module.logger
        handler = logging.StreamHandler(io.StringIO())
        previous_level = logger.level
        logger.setLevel(logging.ERROR)
        logger.addHandler(handler)
        try:
            count = asyncio.run(ReminderScheduler(store, reject_delivery).check_once(
                datetime(2026, 11, 3, 21, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
            ))
            logs = handler.stream.getvalue()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)

        self.assertEqual(count, 0)
        self.assertEqual(store.state["receipts"], [])
        self.assertIn("reminder delivery was not accepted", logs)

    def test_due_lead_reminder_sends_once_and_records_receipt(self) -> None:
        schedule = Schedule(weekday=2, hour=22, minute=0, raw_time="22:00", source="fixture")
        item = AnimeItem(key="bangumi:1", title="Test", title_cn="测试", schedules=[schedule], sources=["fixture"], data_status="ok")
        sub = Subscription("group:1", item.key, lead_minutes=10, on_time=False)
        store = FakeStore(item, sub)
        sent = []

        async def deliver(target, message):
            sent.append((target, message))
            return True

        scheduler = ReminderScheduler(store, deliver, interval=30)
        now = datetime(2026, 11, 3, 20, 50, 10, tzinfo=ZoneInfo("Asia/Shanghai"))
        count = asyncio.run(scheduler.check_once(now))
        self.assertEqual(count, 1)
        self.assertEqual(len(sent), 1)
        self.assertIn("按排期提醒", sent[0][1])

    def test_display_timezone_changes_labels_not_the_trigger_instant(self) -> None:
        schedule = Schedule(weekday=3, hour=23, minute=0, raw_time="23:00", source="fixture")
        item = AnimeItem(key="anime:tz", title="Test", schedules=[schedule], data_status="ok")
        sub = Subscription("group:tz", item.key, lead_minutes=15, on_time=False)
        store = FakeStore(item, sub)
        store.get_preferences = lambda: {"display_timezone": "Asia/Tokyo", "schedule_source": "earliest"}
        sent = []

        async def deliver(target, message):
            sent.append(message)
            return True

        now = datetime(2026, 11, 4, 21, 45, tzinfo=ZoneInfo("Asia/Shanghai"))
        count = asyncio.run(ReminderScheduler(store, deliver).check_once(now))
        self.assertEqual(count, 1)
        self.assertIn("日本时间：周三 23:00", sent[0])
        self.assertIn("北京时间：周三 22:00", sent[0])

    def test_legacy_conflicted_schedule_is_not_silently_paused(self) -> None:
        item = AnimeItem(key="anime:1", title="Test", schedules=[Schedule(2, 22, 0, "22:00", "x")], data_status="conflict")
        store = FakeStore(item, Subscription("group:1", item.key, lead_minutes=0))
        sent = []

        async def deliver(target, message):
            sent.append(message)
            return True

        count = asyncio.run(ReminderScheduler(store, deliver).check_once(datetime(2026, 11, 3, 21, 0, tzinfo=ZoneInfo("Asia/Shanghai"))))
        self.assertEqual(count, 1)
        self.assertEqual(len(sent), 1)

    def test_target_must_be_whitelisted_and_subscribed(self) -> None:
        item = AnimeItem(key="anime:1", title="Test", schedules=[Schedule(2, 22, 0, "22:00", "x")], data_status="ok")
        store = FakeStore(item, Subscription("group:1", item.key, lead_minutes=0))
        store.state["targets"]["group:1"]["whitelisted"] = False
        sent = []

        async def deliver(target, message):
            sent.append(message)
            return True

        count = asyncio.run(ReminderScheduler(store, deliver).check_once(datetime(2026, 11, 3, 22, 0, tzinfo=ZoneInfo("Asia/Shanghai"))))
        self.assertEqual(count, 0)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
