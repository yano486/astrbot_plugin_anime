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
from astrbot_plugin_anime.rendering.card_canvas import CardCanvas, font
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
            drawn.append((tuple(value / 4 for value in xy), str(text)))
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
        self.assertEqual(next(x for (x, _), text in drawn if text == "还有 15 分钟开播"), 104)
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
            drawn.append((tuple(value / 4 for value in xy), str(text)))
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
        self.assertNotIn("A  动画订阅", values)
        self.assertIn("2 部", values)
        self.assertNotIn("1 部", values)
        self.assertFalse(any("北京时间 / 日本时间" in value for value in values))
        title_x = next(x for (x, _), text in drawn if text == "暗色玻璃番组")
        timezone_x = next(x for (x, _), text in drawn if text == "北京时间")
        self.assertGreaterEqual(timezone_x, title_x)
        beijing_y = next(y for (_, y), text in drawn if text == "北京时间")
        beijing_time_y = next(y for (_, y), text in drawn if text == "23:30")
        japan_y = next(y for (_, y), text in drawn if text == "日本时间")
        japan_time_y = next(y for (_, y), text in drawn if text == "次日 00:30")
        self.assertLessEqual(abs(beijing_y - beijing_time_y), 12)
        self.assertLessEqual(abs(japan_y - japan_time_y), 12)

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
        self.assertEqual(
            [value for value in drawn if value.startswith("周")],
            [f"周{day}  11.{date:02}" for day, date in zip("一二三四五六日", range(9, 16))],
        )
        self.assertIn("仅按日期提醒", drawn)
        self.assertNotIn("北京时间", drawn)
        self.assertNotIn("日本时间", drawn)

    def test_weekly_empty_state_starts_after_the_weekday_date_label(self):
        movie = AnimeItem(key="movie:1", title="Movie", title_cn="剧场版", item_type="movie", release_date="2026-11-13")
        row = Airing(movie, None, datetime(2026, 11, 13, tzinfo=ZoneInfo("Asia/Shanghai")))
        drawn = []
        real_text = CardCanvas.text

        def draw_text(canvas, x, y, text, size, color="ink", bold=False, width=None):
            drawn.append(((x, y), str(text), size, bold))
            return real_text(canvas, x, y, text, size, color, bold, width)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "text", draw_text):
            render_weekly_image("本周订阅番组", [row], Path(directory) / "empty-state.png")

        day_x, day_label = next((xy[0], text) for xy, text, _, _ in drawn if text == "周一  11.09")
        status_x, _ = next((xy[0], text) for xy, text, _, _ in drawn if text == "暂无订阅排期")
        day_bold = next(bold for _, text, _, bold in drawn if text == day_label)
        self.assertFalse(day_bold)
        self.assertGreaterEqual(status_x, day_x + font(26).getlength(day_label) + 24)

    def test_notice_time_band_keeps_beijing_above_japan_when_display_timezone_is_tokyo(self):
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((tuple(value / 4 for value in xy), str(text)))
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

    def test_notice_time_band_stacks_beijing_above_japan(self):
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((tuple(value / 4 for value in xy), str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        occurrence = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_notice(
                self.item,
                "reminder",
                Path(directory) / "stacked-time-rows.png",
                occurrence=occurrence,
            )

        positions = {
            text: xy
            for xy, text in drawn
            if text in {"北京时间", "23:30", "日本时间 · 次日", "00:30"}
        }
        self.assertLess(positions["北京时间"][1], positions["日本时间 · 次日"][1])
        self.assertLess(positions["23:30"][1], positions["00:30"][1])

    def test_daily_table_draws_group_date_only_once_in_header(self):
        row_at = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        row = Airing(self.item, self.item.schedules[0], row_at)
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((tuple(value / 4 for value in xy), str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_airings_image("今日订阅番组", [row], Path(directory) / "daily-date.png")

        self.assertEqual(sum("2026.11.11" in text for _, text in drawn), 1)

    def test_movie_table_aligns_date_only_labels_with_values(self):
        movie = AnimeItem(key="movie:1", title="Movie", title_cn="剧场版", item_type="movie", release_date="2026-11-13")
        row = Airing(movie, None, datetime(2026, 11, 13, tzinfo=ZoneInfo("Asia/Shanghai")))
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            drawn.append((tuple(value / 4 for value in xy), str(text)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_weekly_image("本周订阅番组", [row], Path(directory) / "movie-spacing.png")

        y_positions = {text: xy[1] for xy, text in drawn}
        self.assertEqual(y_positions["上映日期"], y_positions["2026-11-13"])
        self.assertEqual(y_positions["提醒方式"], y_positions["仅按日期提醒"])

    def test_table_time_labels_do_not_overlap_their_values(self):
        movie = AnimeItem(key="movie:1", title="Movie", title_cn="剧场版", item_type="movie", release_date="2026-11-13")
        at = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        rows = [
            Airing(self.item, self.item.schedules[0], at),
            Airing(movie, None, at),
        ]
        drawn = []
        real_text = ImageDraw.ImageDraw.text

        def draw_text(draw, xy, text, *args, **kwargs):
            bbox = draw.textbbox(xy, text, font=kwargs["font"], anchor=kwargs.get("anchor"))
            drawn.append((str(text), tuple(value / 4 for value in bbox)))
            return real_text(draw, xy, text, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch.object(ImageDraw.ImageDraw, "text", draw_text):
            render_airings_image("订阅番组", rows, Path(directory) / "time-labels.png")

        for label, value in (
            ("北京时间", "23:30"),
            ("日本时间", "次日 00:30"),
            ("上映日期", "2026-11-13"),
            ("提醒方式", "仅按日期提醒"),
        ):
            with self.subTest(label=label):
                label_box = next(box for text, box in drawn if text == label)
                value_box = next(box for text, box in drawn if text == value)
                self.assertGreaterEqual(value_box[0] - label_box[2], 12)

    def test_table_matches_confirmed_regular_weight_and_time_hierarchy(self):
        at = datetime(2026, 11, 11, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        row = Airing(self.item, self.item.schedules[0], at)
        drawn = []
        real_text = CardCanvas.text

        def draw_text(canvas, x, y, text, size, color="ink", bold=False, width=None):
            drawn.append((str(text), x, y, size, color, bold))
            return real_text(canvas, x, y, text, size, color, bold, width)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "text", draw_text):
            render_airings_image("今日订阅番组", [row], Path(directory) / "type-hierarchy.png")

        styles = {text: (size, color, bold, x, y) for text, x, y, size, color, bold in drawn}
        self.assertEqual(styles["暗色玻璃番组"][2], False)
        self.assertEqual(styles["暗色玻璃番组"][0], 38)
        self.assertEqual(styles["TV · Dark Anime Original"][:3], (28, "muted", False))
        self.assertEqual(styles["北京时间"][:3], (26, "muted", False))
        self.assertEqual(styles["23:30"][:3], (42, "accent", False))
        self.assertEqual(styles["日本时间"][:3], (26, "muted", False))
        self.assertEqual(styles["次日 00:30"][:3], (28, "muted", False))
        self.assertEqual(styles["北京时间"][3], 756)
        self.assertGreater(styles["23:30"][3], 756)
        self.assertEqual(styles["北京时间"][4] - styles["23:30"][4], 12)
        self.assertEqual(styles["日本时间"][4] - styles["次日 00:30"][4], 1)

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
            episode_count=3,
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

        self.assertIn("第 2 / 3 集", drawn)


if __name__ == "__main__":
    unittest.main()
