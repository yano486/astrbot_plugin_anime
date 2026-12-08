from __future__ import annotations

from zoneinfo import ZoneInfo

from ..core.time_utils import BJ, JST, schedule_time_in_timezone
from .card_canvas import CardCanvas, episode_label, font, text_height
from .swimlane import render_swimlane


CARD_STYLES = {"info", "poster", "compact"}
WEEKDAYS = "一二三四五六日"


def validate_style(style: str):
    if style not in CARD_STYLES:
        raise ValueError("card_style must be info, poster, or compact")


def item_title(item):
    return item.title_cn or item.title


def item_tags(item):
    types = {"tv": "TV", "web": "WEB", "ova": "OVA", "movie": "剧场版", "unknown": "动画"}
    return " · ".join([types.get(item.item_type, "动画"), *item.genres[:3]])


def _episode_text(item, schedule=None, occurrence=None):
    return episode_label(item, schedule=schedule, airing_at=occurrence)


def render_table(title, rows, output, timezone="Asia/Shanghai", *, card_style="info", card_theme="dark", covers=None, weekly=False):
    validate_style(card_style)
    return render_swimlane(
        title,
        rows,
        output,
        timezone,
        theme=card_theme,
        covers=covers,
        weekly=weekly,
        card_style=card_style,
    )


def _time_rows(item, occurrence, zone):
    if item.item_type in {"movie", "ova"}:
        return [("上映日期", item.release_date[:10] or "日期待定")]
    if occurrence:
        beijing = occurrence.astimezone(BJ)
        japan = occurrence.astimezone(JST)
        shift = "次日" if japan.date() > beijing.date() else "前日" if japan.date() < beijing.date() else ""
        secondary_label = f"日本时间 · {shift}" if shift else "日本时间"
        return [
            ("北京时间", f"{beijing:%m.%d} 周{WEEKDAYS[beijing.isoweekday() - 1]} {beijing:%H:%M}"),
            (secondary_label, f"{japan:%m.%d %H:%M}"),
        ]
    if item.schedules:
        schedule = item.schedules[0]
        beijing_day, beijing_hour, beijing_minute = schedule_time_in_timezone(schedule, BJ.key)
        japan_day, japan_hour, japan_minute = schedule_time_in_timezone(schedule, JST.key)
        return [
            ("北京时间", f"周{WEEKDAYS[beijing_day - 1]} {beijing_hour:02}:{beijing_minute:02}"),
            ("日本时间", f"周{WEEKDAYS[japan_day - 1]} {japan_hour:02}:{japan_minute:02}"),
        ]
    return [("时间待定", "")]


def _draw_time_band(canvas, x, top, width, rows, *, height):
    canvas.panel((x, top, x + width, top + height), "soft", 22)
    cursor = top + 18
    for index, (label, value) in enumerate(rows):
        canvas.text(x + 24, cursor, label, 19, "muted", True, width=width - 48)
        if value:
            canvas.text(
                x + 22,
                cursor + 28,
                value,
                28 if index else 30,
                "ink" if index else "accent",
                True,
                width=width - 44,
            )
        cursor += 73


def render_notice(item, mode, output, timezone="Asia/Shanghai", *, card_style="info", card_theme="dark", covers=None, occurrence=None, schedule=None, reminder_label=None):
    validate_style(card_style)
    if mode not in {"reminder", "update"}:
        raise ValueError("mode must be reminder or update")
    covers = covers or {}
    label = reminder_label or ("动画开播提醒" if mode == "reminder" else "动画更新卡片")
    zone = ZoneInfo(timezone)
    episode = _episode_text(item, schedule, occurrence)
    time_rows = _time_rows(item, occurrence, zone)
    base_width, cover_width, cover_height, text_x = {
        "info": (760, 276, 390, 380),
        "poster": (880, 320, 430, 428),
        "compact": (680, 220, 330, 300),
    }[card_style]
    card_width = base_width
    text_width = card_width - text_x - 64
    original = item.title if item.title != item_title(item) else ""
    title_height = text_height(item_title(item), text_width, 42, True)
    original_height = text_height(original, text_width, 22) if original else 0
    episode_height = text_height(episode, text_width, 24, True) if episode else 0
    tags = item_tags(item)
    natural_width = max(
        font(size, bold).getlength(line)
        for text, size, bold in (
            (item_title(item), 42, True),
            (original, 22, False),
            (episode, 24, True),
            (tags, 20, False),
            *[(label, 19, True) for label, _ in time_rows],
            *[(value, 30, True) for _, value in time_rows],
        )
        for line in str(text).split("\n")
    )
    card_width = min(1200, max(base_width, int(text_x + natural_width + 128)))
    right = card_width - 64
    text_width = right - text_x
    tags_height = text_height(tags, text_width, 20)
    time_height = 104 if len(time_rows) == 1 else 174
    content_top = 158
    time_top = content_top + title_height + original_height + episode_height + tags_height + 58
    body_bottom = max(time_top + time_height, 154 + cover_height)
    footer = "按排期提醒 · 临时改期以官方信息为准"
    footer_height = text_height(footer, right - 128, 16)
    height = body_bottom + footer_height + 94
    cover_y = 154 + (body_bottom - 154 - cover_height) // 2
    canvas = CardCanvas(card_width, height, card_theme)
    canvas.panel((24, 24, card_width - 24, height - 24), radius=28)
    canvas.badge(64, 60, label, 22)
    if occurrence:
        canvas.text(right - 180, 70, occurrence.astimezone(zone).strftime("%Y.%m.%d"), 20, "muted", width=180)
    elif item.release_date:
        canvas.text(right - 180, 70, item.release_date[:10].replace("-", "."), 20, "muted", width=180)
    canvas.cover(covers.get(item.key), (64, cover_y, cover_width, cover_height))
    cursor = content_top
    cursor = canvas.text(text_x, cursor, item_title(item), 42, "ink", True, width=text_width)
    if original:
        cursor = canvas.text(text_x, cursor + 7, original, 22, "muted", width=text_width)
    if episode:
        cursor = canvas.text(text_x, cursor + 9, episode, 24, "accent", True, width=text_width)
    cursor = canvas.text(text_x, cursor + 12, tags, 20, "muted", width=text_width)
    _draw_time_band(canvas, text_x, time_top, text_width, time_rows, height=time_height)
    footer_y = body_bottom + 28
    canvas.draw.line((64, footer_y, right, footer_y), fill=canvas.colors["line"])
    canvas.text(64, footer_y + 22, footer, 16, "muted", width=right - 128)
    return canvas.save(output)
