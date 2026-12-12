from __future__ import annotations

from zoneinfo import ZoneInfo

from ..core.time_utils import BJ, JST, schedule_time_in_timezone
from .card_canvas import CardCanvas, episode_label, font, text_height
from .swimlane import render_swimlane


CARD_STYLES = {"info", "poster", "compact"}
WEEKDAYS = "一二三四五六日"
TITLE_SIZE = 50
ORIGINAL_SIZE = 28
EPISODE_SIZE = 24
TAGS_SIZE = 26
TIME_LABEL_SIZE = 24
TIME_VALUE_SIZE = 46


def validate_style(style: str):
    if style not in CARD_STYLES:
        raise ValueError("card_style must be info, poster, or compact")


def item_title(item):
    return item.title_cn or item.title


def item_tags(item):
    types = {"tv": "TV", "web": "WEB", "ova": "OVA", "movie": "剧场版", "unknown": "动画"}
    type_label = types.get(item.item_type, "动画")
    seen = {type_label.casefold()}
    genres = []
    for genre in item.genres:
        value = str(genre).strip()
        if not value or value.casefold() in seen:
            continue
        seen.add(value.casefold())
        genres.append(value)
        if len(genres) == 3:
            break
    return " · ".join([type_label, *genres])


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
            ("北京时间", f"{beijing:%H:%M}"),
            (secondary_label, f"{japan:%H:%M}"),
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
    if len(rows) == 2:
        row_height = height // len(rows)
        canvas.draw.line((x + 22, top + row_height, x + width - 22, top + row_height), fill=canvas.colors["line"])
        for index, (label, value) in enumerate(rows):
            row_top = top + index * row_height
            value_width = int(font(TIME_VALUE_SIZE, True).getlength(value)) + 1
            value_x = x + width - 24 - value_width
            label_x = x + 24
            label_width = value_x - label_x - 16
            label_y = row_top + (row_height - TIME_LABEL_SIZE - 9) // 2
            value_y = row_top + (row_height - TIME_VALUE_SIZE - 9) // 2
            canvas.text(
                label_x,
                label_y,
                label,
                TIME_LABEL_SIZE,
                "muted",
                True,
                width=label_width,
            )
            canvas.text(
                value_x,
                value_y,
                value,
                TIME_VALUE_SIZE,
                "accent" if index == 0 else "ink",
                True,
                width=value_width,
            )
        return

    label, value = rows[0]
    canvas.text(x + 24, top + 16, label, 19, "muted", True, width=width - 48)
    if value:
        canvas.text(x + 22, top + 47, value, 30, "accent", True, width=width - 44)


def render_notice(item, mode, output, timezone="Asia/Shanghai", *, card_style="info", card_theme="dark", covers=None, occurrence=None, schedule=None, reminder_label=None):
    validate_style(card_style)
    if mode not in {"reminder", "update"}:
        raise ValueError("mode must be reminder or update")
    covers = covers or {}
    if schedule is None and occurrence is not None and item.schedules:
        schedule = item.schedules[0]
    label = reminder_label or ("动画开播提醒" if mode == "reminder" else "动画更新")
    zone = ZoneInfo(timezone)
    episode = _episode_text(item, schedule, occurrence)
    time_rows = _time_rows(item, occurrence, zone)
    date_label = None
    if occurrence:
        local_occurrence = occurrence.astimezone(zone)
        date_label = f"{local_occurrence:%Y.%m.%d} · 周{WEEKDAYS[local_occurrence.isoweekday() - 1]}"
    elif item.release_date:
        date_label = item.release_date[:10].replace("-", ".")
    date_width = int(font(27).getlength(date_label)) + 1 if date_label else 0
    heading_center_y = 66
    date_top = 46
    header_bottom = heading_center_y + 16
    if date_label:
        header_bottom = max(header_bottom, date_top + text_height(date_label, date_width, 27))
    content_top = header_bottom + 28
    base_width, cover_width, cover_height, text_x = {
        "info": (760, 276, 390, 380),
        "poster": (880, 320, 430, 428),
        "compact": (680, 220, 330, 300),
    }[card_style]
    card_width = base_width
    original = item.title if item.title != item_title(item) else ""
    tags = item_tags(item)
    natural_width = max(
        font(size, bold).getlength(line)
        for text, size, bold in (
            (item_title(item), TITLE_SIZE, True),
            (original, ORIGINAL_SIZE, False),
            (episode, EPISODE_SIZE, True),
            (tags, TAGS_SIZE, False),
            *[(label, TIME_LABEL_SIZE, True) for label, _ in time_rows],
            *[(value, TIME_VALUE_SIZE, True) for _, value in time_rows],
        )
        for line in str(text).split("\n")
    )
    time_band_width = 0
    if len(time_rows) == 2:
        widest_row = max(
            font(TIME_LABEL_SIZE, True).getlength(label) + font(TIME_VALUE_SIZE, True).getlength(value)
            for label, value in time_rows
        )
        # The label column has another 16px gap after the left/right insets.
        # Keep extra room for renderer/font metric differences so four-character
        # timezone labels remain on one line beside weekday-bearing times.
        time_band_width = int(widest_row + 80)
    card_width = min(1200, max(base_width, int(text_x + natural_width + 128), text_x + time_band_width + 64))
    right = card_width - 64
    text_width = right - text_x
    title_height = text_height(item_title(item), text_width, TITLE_SIZE, True)
    original_height = text_height(original, text_width, ORIGINAL_SIZE) if original else 0
    episode_height = text_height(episode, text_width, EPISODE_SIZE, True) if episode else 0
    tags_height = text_height(tags, text_width, TAGS_SIZE)
    time_height = 104 if len(time_rows) == 1 else 164
    text_bottom = content_top + title_height
    if original:
        text_bottom += 7 + original_height
    if episode:
        text_bottom += 9 + episode_height
    text_bottom += 12 + tags_height
    time_top = text_bottom + 28
    body_bottom = max(time_top + time_height, content_top + cover_height)
    footer = "按排期提醒 · 临时改期以官方信息为准"
    footer_y = body_bottom + 28
    footer_height = text_height(footer, right - 128, 23)
    height = footer_y + 23 + footer_height + 36
    cover_y = content_top + (body_bottom - content_top - cover_height) // 2
    canvas = CardCanvas(card_width, height, card_theme)
    canvas.panel((24, 24, card_width - 24, height - 24), radius=34)
    canvas.notice_heading(64, heading_center_y, label, mode)
    if date_label:
        canvas.text(right - date_width, date_top, date_label, 27, "muted", width=date_width)
    canvas.cover(covers.get(item.key), (64, cover_y, cover_width, cover_height))
    cursor = content_top
    cursor = canvas.text(text_x, cursor, item_title(item), TITLE_SIZE, "ink", True, width=text_width)
    if original:
        cursor = canvas.text(text_x, cursor + 7, original, ORIGINAL_SIZE, "muted", width=text_width)
    if episode:
        cursor = canvas.text(text_x, cursor + 9, episode, EPISODE_SIZE, "accent", True, width=text_width)
    cursor = canvas.text(text_x, cursor + 12, tags, TAGS_SIZE, "muted", width=text_width)
    _draw_time_band(canvas, text_x, time_top, text_width, time_rows, height=time_height)
    canvas.draw.line((64, footer_y, right, footer_y), fill=canvas.colors["line"])
    canvas.text(64, footer_y + 23, footer, 23, "muted", width=right - 128)
    return canvas.save(output)
