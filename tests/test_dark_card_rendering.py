from __future__ import annotations

import sys
import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import ImageDraw

from astrbot_plugin_anime.core.models import AnimeItem, Episode, Schedule
from astrbot_plugin_anime.rendering.card_layouts import render_notice
from astrbot_plugin_anime.rendering.push_tables import Airing, render_airings_image, render_weekly_image


class DarkCardRenderingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.item = AnimeItem(
            key="dark:1",
            title="Dark Anime Original",
            title_cn="暗色玻璃番组",
            item_type="tv",
            genres=["音乐", "青春"],
            schedules=[Schedule(weekday=3, hour=24, minute=30, raw_time="24:30", source="fixture")],
        )

    def _episode_module(self):
        calls = []
        module = types.ModuleType("astrbot_plugin_anime.core.episodes")

        def episode_label(item, on_date=None, *, schedule=None, airing_at=None):
            calls.append((item.key, on_date, schedule, airing_at))
            if item.item_type in {"movie", "ova"}:
                return ""
            return "第 3 集"

        module.episode_label = episode_label
        return module, calls

    def test_notice_uses_confirmed_two_column_glass_layout_and_episode_contract(self):
        module, calls = self._episode_module()
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((xy, str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {module.__name__: module}), patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_notice(
                self.item,
                "reminder",
                Path(directory) / "notice.png",
                occurrence=datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
                schedule=self.item.schedules[0],
                reminder_label="还有 15 分钟开播",
            )

        self.assertEqual(calls, [("dark:1", None, self.item.schedules[0], datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai")))])
        self.assertIn("第 3 集", [text for _, text in drawn])
        self.assertIn("北京时间", [text for _, text in drawn])
        self.assertIn("日本时间 · 次日", [text for _, text in drawn])
        self.assertEqual(next(x for (x, _), text in drawn if text == "还有 15 分钟开播"), 64)
        self.assertEqual(next(x for (x, _), text in drawn if text == "暗色玻璃番组"), 380)

    def test_table_uses_fixed_columns_and_passes_each_row_date_to_episode_contract(self):
        module, calls = self._episode_module()
        first_at = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        second_at = datetime(2026, 11, 12, 20, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        rows = [
            Airing(self.item, self.item.schedules[0], first_at),
            Airing(self.item, self.item.schedules[0], second_at),
        ]
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((xy, str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {module.__name__: module}), patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_airings_image("今日订阅番组", rows, Path(directory) / "daily.png")

        self.assertEqual(
            calls,
            [
                ("dark:1", first_at.date(), self.item.schedules[0], first_at),
                ("dark:1", second_at.date(), self.item.schedules[0], second_at),
            ],
        )
        values = [text for _, text in drawn]
        self.assertGreaterEqual(values.count("第 3 集"), 2)
        self.assertIn("北京时间", values)
        self.assertIn("日本时间", values)
        title_x = next(x for (x, _), text in drawn if text == "暗色玻璃番组")
        timezone_x = next(x for (x, _), text in drawn if text == "北京时间")
        self.assertGreaterEqual(timezone_x, title_x)

    def test_weekly_table_keeps_empty_weekdays_and_movie_rows_are_date_only(self):
        module, calls = self._episode_module()
        movie = AnimeItem(key="movie:1", title="Movie", title_cn="剧场版", item_type="movie", release_date="2026-11-13")
        row = Airing(movie, None, datetime(2026, 11, 13, tzinfo=ZoneInfo("Asia/Shanghai")))
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append(str(text))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {module.__name__: module}), patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_weekly_image("本周订阅番组", [row], Path(directory) / "movies.png")

        self.assertEqual(
            calls,
            [("movie:1", datetime(2026, 11, 13).date(), None, row.at)]
        )
        self.assertEqual(sum(value.startswith("周") for value in drawn), 7)
        self.assertIn("仅按日期提醒", drawn)
        self.assertNotIn("北京时间", drawn)
        self.assertNotIn("日本时间", drawn)

    def test_notice_time_band_keeps_beijing_above_japan_when_display_timezone_is_tokyo(self):
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((xy, str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        occurrence = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_notice(
                self.item,
                "reminder",
                Path(directory) / "tokyo.png",
                timezone="Asia/Tokyo",
                occurrence=occurrence,
            )

        labels = [text for _, text in drawn if text in {"北京时间", "日本时间", "日本时间 · 次日"}]
        self.assertEqual(labels, ["北京时间", "日本时间 · 次日"])

    def test_daily_table_draws_group_date_only_once_in_header(self):
        row_at = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        row = Airing(self.item, self.item.schedules[0], row_at)
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((xy, str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_airings_image("今日订阅番组", [row], Path(directory) / "daily-date.png")

        self.assertEqual(sum("2026.11.11" in text for _, text in drawn), 1)

    def test_movie_table_separates_date_and_date_only_reminder_rows(self):
        movie = AnimeItem(key="movie:1", title="Movie", title_cn="剧场版", item_type="movie", release_date="2026-11-13")
        row = Airing(movie, None, datetime(2026, 11, 13, tzinfo=ZoneInfo("Asia/Shanghai")))
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((xy, str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_weekly_image("本周订阅番组", [row], Path(directory) / "movie-spacing.png")

        label_y = {text: xy[1] for xy, text in drawn if text in {"上映日期", "提醒方式"}}
        value_y = {text: xy[1] for xy, text in drawn if text in {"2026-11-13", "仅按日期提醒"}}
        self.assertLess(label_y["上映日期"], value_y["2026-11-13"])
        self.assertLess(value_y["2026-11-13"], label_y["提醒方式"])
        self.assertGreaterEqual(label_y["提醒方式"], value_y["2026-11-13"] + 39)

    def test_notice_maps_schedule_occurrence_to_catalog_episode(self):
        schedule = Schedule(
            weekday=2,
            hour=21,
            minute=25,
            raw_time="21:25",
            source="fixture",
            start_date="2026-10-06",
            timezone="Asia/Tokyo",
        )
        item = AnimeItem(
            key="episode:1",
            title="Episode Anime",
            title_cn="有真实集数的番组",
            item_type="tv",
            schedules=[schedule],
            episodes=[Episode(1), Episode(2), Episode(3)],
        )
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append(str(text))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_notice(
                item,
                "reminder",
                Path(directory) / "episode.png",
                occurrence=datetime(2026, 10, 13, 12, 25, tzinfo=ZoneInfo("UTC")),
                schedule=schedule,
            )

        self.assertIn("第 2 集", drawn)


if __name__ == "__main__":
    unittest.main()
