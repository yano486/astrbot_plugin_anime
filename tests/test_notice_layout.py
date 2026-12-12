from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw

from astrbot_plugin_anime.core.models import AnimeItem, Episode, Schedule
from astrbot_plugin_anime.rendering.card_canvas import CardCanvas, font, lines
from astrbot_plugin_anime.rendering.card_layouts import item_tags, render_notice


class NoticeLayoutTests(unittest.TestCase):
    def test_notice_heading_centers_text_without_a_filled_badge(self):
        label = "动画开播提醒"
        real_text = ImageDraw.ImageDraw.text
        for theme in ("dark", "light"):
            icons = []
            for mode in ("update", "reminder"):
                canvas = CardCanvas(400, 180, theme)
                bounds = []

                def draw_text(draw, xy, text, *args, **kwargs):
                    bounds.append(
                        tuple(value / 4 for value in draw.textbbox(xy, text, font=kwargs["font"]))
                    )
                    return real_text(draw, xy, text, *args, **kwargs)

                with self.subTest(theme=theme, mode=mode), patch.object(ImageDraw.ImageDraw, "text", draw_text):
                    canvas.notice_heading(64, 90, label, mode)
                    self.assertEqual(len(bounds), 1)
                    self.assertAlmostEqual((bounds[0][1] + bounds[0][3]) / 2, 90, delta=1.5)
                    self.assertGreaterEqual(bounds[0][0], 104)
                    self.assertLess(bounds[0][2], canvas.width - 32)
                    self.assertEqual(canvas.image.getpixel((112 * 4, 66 * 4)), Image.new("RGB", (1, 1), canvas.colors["bg"]).getpixel((0, 0)))
                    icons.append(canvas.image.crop((64 * 4, 72 * 4, 92 * 4, 109 * 4)))
            self.assertIsNotNone(ImageChops.difference(*icons).getbbox())

    def test_notice_headings_use_the_message_mode_with_custom_reminder_labels(self):
        item = AnimeItem(key="update", title="Update", title_cn="更新测试", item_type="tv")
        calls = []
        real_heading = CardCanvas.notice_heading

        def capture_heading(canvas, x, center_y, text, mode, size=24):
            calls.append((text, mode))
            return real_heading(canvas, x, center_y, text, mode, size)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "notice_heading", capture_heading):
            render_notice(item, "update", Path(directory) / "update.png")
            render_notice(item, "reminder", Path(directory) / "reminder.png")
            render_notice(item, "reminder", Path(directory) / "lead.png", reminder_label="还有 15 分钟开播")

        self.assertEqual(calls, [("动画更新", "update"), ("动画开播提醒", "reminder"), ("还有 15 分钟开播", "reminder")])

    def test_item_tags_deduplicate_the_type_without_losing_later_genres(self):
        item = AnimeItem(
            key="tags",
            title="Tags",
            item_type="tv",
            genres=["TV", "后宫", "TV", "小说改"],
        )

        self.assertEqual(item_tags(item), "TV · 后宫 · 小说改")

    def test_text_wrapping_keeps_english_words_together_when_they_fit(self):
        text = "The Exiled Magician Begins"
        width = int(font(28).getlength("The quick")) + 1

        wrapped = lines(text, width, 28)

        self.assertEqual([word for line in wrapped for word in line.split()], text.split())
        self.assertTrue(all(font(28).getlength(line) <= width for line in wrapped))

    def test_short_notice_is_narrower_and_shorter_than_long_notice(self):
        short = AnimeItem(
            key="short", title="Short title", title_cn="学生会也有洞！", item_type="tv"
        )
        long = replace(
            short,
            key="long",
            title="Original title " * 22,
            title_cn="被流放的魔术师在第二人生遇见新的伙伴" * 5,
        )
        at = datetime(2026, 11, 17, 23, tzinfo=ZoneInfo("Asia/Shanghai"))
        with tempfile.TemporaryDirectory() as directory:
            for style in ("info", "poster", "compact"):
                sizes = []
                for item in (short, long):
                    path = render_notice(
                        item,
                        "reminder",
                        Path(directory) / f"{item.key}.png",
                        occurrence=at,
                        card_style=style,
                    )
                    with Image.open(path) as image:
                        sizes.append((image.width // 2, image.height // 2))
                with self.subTest(style=style):
                    self.assertLess(sizes[0][0], sizes[1][0])
                    self.assertLess(sizes[0][1], sizes[1][1])
                    self.assertLessEqual(sizes[1][0], 1200)

    def test_notice_layout_adapts_body_to_header_text_and_cover_style(self):
        item = AnimeItem(
            key="adaptive",
            title="Original title",
            title_cn="短标题",
            item_type="tv",
            genres=["喜剧", "日常", "日本"],
        )
        occurrence = datetime(2026, 12, 12, 14, 30, tzinfo=ZoneInfo("UTC"))
        real_text = CardCanvas.text
        real_panel = CardCanvas.panel
        real_cover = CardCanvas.cover
        real_heading = CardCanvas.notice_heading

        for style, expected_cover_height in (("info", 390), ("poster", 430), ("compact", 330)):
            drawn = []
            time_bands = []
            covers = []
            heading_centers = []

            def draw_text(canvas, x, y, text, size, color="ink", bold=False, width=None):
                end = real_text(canvas, x, y, text, size, color, bold, width)
                drawn.append((str(text), x, y, end))
                return end

            def draw_panel(canvas, box, fill="panel", radius=10):
                if fill == "soft" and box[0] >= 200:
                    time_bands.append(box)
                return real_panel(canvas, box, fill, radius)

            def draw_cover(canvas, path, box):
                covers.append(box)
                return real_cover(canvas, path, box)

            def draw_heading(canvas, x, center_y, text, mode, size=24):
                heading_centers.append(center_y)
                return real_heading(canvas, x, center_y, text, mode, size)

            with (
                self.subTest(style=style),
                tempfile.TemporaryDirectory() as directory,
                patch.object(CardCanvas, "text", draw_text),
                patch.object(CardCanvas, "panel", draw_panel),
                patch.object(CardCanvas, "cover", draw_cover),
                patch.object(CardCanvas, "notice_heading", draw_heading),
                patch("astrbot_plugin_anime.rendering.card_layouts.episode_label", return_value="第 11 / 12 集"),
            ):
                output = render_notice(
                    item,
                    "reminder",
                    Path(directory) / "adaptive.png",
                    card_style=style,
                    occurrence=occurrence,
                )
                with Image.open(output) as image:
                    image_height = image.height // 2

            title_y = next(y for text, _, y, _ in drawn if text == "短标题")
            tags_end = next(end for text, _, _, end in drawn if text == "TV · 喜剧 · 日常 · 日本")
            self.assertEqual(heading_centers, [66])
            self.assertEqual(title_y, 110)
            self.assertEqual(len(time_bands), 1)
            self.assertEqual(time_bands[0][1], tags_end + 28)
            self.assertEqual(len(covers), 1)
            self.assertEqual(covers[0][3], expected_cover_height)
            body_bottom = max(time_bands[0][3], 110 + expected_cover_height)
            expected_cover_top = 110 + (body_bottom - 110 - expected_cover_height) // 2
            self.assertEqual(covers[0][1], expected_cover_top)
            self.assertLessEqual(time_bands[0][3], body_bottom)
            self.assertLess(time_bands[0][3], image_height - 24)

    def test_wrapped_content_and_footer_never_overlap_or_leave_the_panel(self):
        item = AnimeItem(
            key="long",
            title="Original subtitle " * 36,
            title_cn="标题文字特别长的动画" * 9,
            item_type="tv",
            genres=["很长的分类标签" * 4, "漫画改"],
        )
        real_text = CardCanvas.text
        with tempfile.TemporaryDirectory() as directory:
            for style in ("info", "poster", "compact"):
                for theme in ("dark", "light"):
                    bounds = []

                    def draw_text(
                        canvas,
                        x,
                        y,
                        text,
                        size,
                        color="ink",
                        bold=False,
                        width=None,
                        bounds=bounds,
                    ):
                        end = real_text(canvas, x, y, text, size, color, bold, width)
                        bounds.append((text, y, end))
                        for line in lines(text, width, size, bold):
                            self.assertLessEqual(
                                x + font(size, bold).getlength(line), canvas.width - 48
                            )
                        self.assertLessEqual(end, canvas.height - 28)
                        return end

                    with (
                        self.subTest(style=style, theme=theme),
                        patch.object(CardCanvas, "text", draw_text),
                    ):
                        render_notice(
                            item,
                            "reminder",
                            Path(directory) / "card.png",
                            card_style=style,
                            card_theme=theme,
                        )
                    footer_top = bounds[-1][1]
                    self.assertLess(max(end for _, _, end in bounds[:-1]), footer_top)

    def test_time_band_starts_close_to_the_wrapped_text_at_the_final_card_width(self):
        item = AnimeItem(
            key="long-notice",
            title="目覚めたら最強装備と宇宙船持ちだったので、一戸建て目指して傭兵として自由に生きたい",
            title_cn="一觉醒来就有了最强装备跟太空船 决定以自家独栋建筑为目标当佣兵自由过活",
            item_type="tv",
            genres=["后宫", "小说改"],
        )
        drawn = []
        bands = []
        real_text = CardCanvas.text
        real_panel = CardCanvas.panel

        def draw_text(canvas, x, y, text, size, color="ink", bold=False, width=None):
            end = real_text(canvas, x, y, text, size, color, bold, width)
            drawn.append((str(text), y, end))
            return end

        def draw_panel(canvas, box, fill="panel", radius=10):
            if fill == "soft" and box[0] >= 300:
                bands.append(box)
            return real_panel(canvas, box, fill, radius)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "text", draw_text), patch.object(CardCanvas, "panel", draw_panel):
            render_notice(
                item,
                "reminder",
                Path(directory) / "long-notice.png",
                occurrence=datetime(2026, 12, 10, 19, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
            )

        tags_end = next(end for text, _, end in drawn if text == "TV · 后宫 · 小说改")
        self.assertEqual(len(bands), 1)
        self.assertGreaterEqual(bands[0][1], tags_end)
        self.assertLessEqual(bands[0][1] - tags_end, 60)

    def test_schedule_time_labels_fit_on_one_line_for_short_notice(self):
        item = AnimeItem(
            key="short-schedule",
            title="FX Senshi Kurumi",
            title_cn="FX战士久留美",
            item_type="tv",
            schedules=[Schedule(4, 19, 30, "19:30", "fixture")],
        )
        captured = []
        real_text = CardCanvas.text

        def draw_text(canvas, x, y, text, size, color="ink", bold=False, width=None):
            if text in {"北京时间", "日本时间"}:
                captured.append((text, width, lines(text, width, size, bold), font(size, bold).getlength(text)))
            return real_text(canvas, x, y, text, size, color, bold, width)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "text", draw_text):
            render_notice(item, "reminder", Path(directory) / "short-schedule.png")

        self.assertEqual({entry[0] for entry in captured}, {"北京时间", "日本时间"})
        for text, width, wrapped, measured_width in captured:
            with self.subTest(text=text):
                self.assertEqual(wrapped, [text])
                self.assertGreaterEqual(width - measured_width, 8)

    def test_notice_preview_uses_the_item_schedule_for_episode_label(self):
        schedule = Schedule(
            weekday=2,
            hour=21,
            minute=25,
            raw_time="21:25",
            source="fixture",
            start_date="2026-10-06",
        )
        item = AnimeItem(
            key="preview-episode",
            title="Preview Anime",
            title_cn="预览动画",
            item_type="tv",
            episode_count=13,
            episodes=[Episode(number) for number in range(1, 14)],
            schedules=[schedule],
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
                Path(directory) / "preview.png",
                occurrence=datetime(2026, 12, 15, 12, 25, tzinfo=ZoneInfo("UTC")),
            )

        self.assertIn("第 11 / 13 集", drawn)


if __name__ == "__main__":
    unittest.main()
