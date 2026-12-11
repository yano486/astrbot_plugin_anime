from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from astrbot_plugin_anime.core.models import AnimeItem, Episode, Schedule
from astrbot_plugin_anime.rendering.card_canvas import CardCanvas, font, lines
from astrbot_plugin_anime.rendering.card_layouts import item_tags, render_notice


class NoticeLayoutTests(unittest.TestCase):
    def test_badge_uses_balanced_padding_and_regular_24px_type(self):
        canvas = CardCanvas(300, 160, "dark")
        rectangles = []
        text_styles = []
        font_styles = []
        real_rectangle = canvas.draw.rounded_rectangle

        class SizedFont:
            def __init__(self, size, bold):
                self.size = size
                self.bold = bold

            def getlength(self, text):
                return len(text) * 10

        def fake_font(size, bold=False):
            font_styles.append((size, bold))
            return SizedFont(size, bold)

        def draw_rectangle(box, *args, **kwargs):
            rectangles.append((box, kwargs.get("radius")))
            return real_rectangle(box, *args, **kwargs)

        def draw_text(draw, xy, text, font=None, *args, **kwargs):
            text_styles.append((text, font.size, font.bold))

        with (
            patch("astrbot_plugin_anime.rendering.card_canvas.font", side_effect=fake_font),
            patch.object(canvas.draw, "rounded_rectangle", side_effect=draw_rectangle),
            patch.object(ImageDraw.ImageDraw, "text", draw_text),
        ):
            canvas.badge(20, 30, "开播提醒", 24)

        self.assertEqual(rectangles, [((4, 20, 76, 64), 22)])
        self.assertEqual(text_styles, [("开播提醒", 24, False)])
        self.assertEqual(font_styles, [(24, False), (24, False)])

    def test_update_notice_uses_the_short_label_and_compact_badge(self):
        item = AnimeItem(key="update", title="Update", title_cn="更新测试", item_type="tv")
        calls = []
        real_badge = CardCanvas.badge

        def capture_badge(canvas, x, y, text, size=22):
            calls.append((text, size))
            return real_badge(canvas, x, y, text, size)

        with tempfile.TemporaryDirectory() as directory, patch.object(CardCanvas, "badge", capture_badge):
            render_notice(item, "update", Path(directory) / "update.png")

        self.assertEqual(calls, [("动画更新", 24)])

    def test_item_tags_deduplicate_the_type_without_losing_later_genres(self):
        item = AnimeItem(
            key="tags",
            title="Tags",
            item_type="tv",
            genres=["TV", "后宫", "TV", "小说改"],
        )

        self.assertEqual(item_tags(item), "TV · 后宫 · 小说改")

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
                        sizes.append(image.size)
                with self.subTest(style=style):
                    self.assertLess(sizes[0][0], sizes[1][0])
                    self.assertLess(sizes[0][1], sizes[1][1])
                    self.assertLessEqual(sizes[1][0], 1200)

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
                        self.assertLessEqual(end, canvas.image.height - 28)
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
