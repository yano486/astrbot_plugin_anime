from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..core.time_utils import BJ, JST
from .card_canvas import CardCanvas, episode_label, font, header_layout, text_height


WEEKDAYS = "一二三四五六日"
TABLE_WIDTH = 1100
TABLE_MARGIN = 64
TABLE_RIGHT = TABLE_WIDTH - TABLE_MARGIN
TITLE_X = 196
TIME_X = 756
TIME_VALUE_RIGHT = TABLE_RIGHT
TITLE_WIDTH = 520
TITLE_SIZE = 38
EPISODE_SIZE = 24
DETAIL_SIZE = 28


def _date(row, zone):
    if row.schedule is None and row.item.release_date:
        try:
            return date.fromisoformat(row.item.release_date[:10])
        except ValueError:
            pass
    return row.at.astimezone(zone).date()


def _time_parts(row):
    """Return the fixed Beijing/Japan order used by every timed table row."""
    if row.schedule is None:
        return (
            ("上映日期", row.item.release_date[:10] or "日期待定"),
            ("提醒方式", "仅按日期提醒"),
        )

    beijing = row.at.astimezone(BJ)
    japan = row.at.astimezone(JST)
    shift = "次日" if japan.date() > beijing.date() else "前日" if japan.date() < beijing.date() else ""
    japan_value = f"{shift} {japan:%H:%M}" if shift else f"{japan:%H:%M}"
    return (("北京时间", beijing.strftime("%H:%M")), ("日本时间", japan_value))


def _episode(row, airing_date):
    return episode_label(row.item, airing_date, schedule=row.schedule, airing_at=row.at)


def _type_label(item) -> str:
    return {"tv": "TV", "web": "WEB", "movie": "剧场版", "ova": "OVA"}.get(item.item_type, "动画")


def _row_detail(row) -> str:
    original = row.item.title if row.item.title != (row.item.title_cn or row.item.title) else ""
    return " · ".join(value for value in (_type_label(row.item), original) if value)


def _right_text(canvas, y, text, size, color="ink", bold=False, minimum_x=TIME_X):
    text_width = int(font(size, bold).getlength(str(text)))
    x = max(TIME_VALUE_RIGHT - text_width, minimum_x)
    canvas.text(x, y, text, size, color, bold, width=text_width + 1)


def _row_content_height(row, episode):
    title = row.item.title_cn or row.item.title
    detail = _row_detail(row)
    height = text_height(title, TITLE_WIDTH, TITLE_SIZE)
    if episode:
        height += 2 + text_height(episode, TITLE_WIDTH, EPISODE_SIZE, True)
    if detail:
        height += (10 if episode else 2) + text_height(detail, TITLE_WIDTH, DETAIL_SIZE)
    return height


def _row_height(row, episode):
    minimum_height = 190 if row.schedule is None else 174
    return max(minimum_height, _row_content_height(row, episode) + 52)


def _draw_row(canvas, row, top, height, covers, zone, episode):
    cover_height = 136
    canvas.cover(covers.get(row.item.key), (TABLE_MARGIN, top + (height - cover_height) // 2, 96, cover_height))

    title = row.item.title_cn or row.item.title
    detail = _row_detail(row)
    content_height = _row_content_height(row, episode)
    cursor = top + max(20, (height - content_height) // 2)
    cursor = canvas.text(TITLE_X, cursor, title, TITLE_SIZE, "ink", width=TITLE_WIDTH)
    if episode:
        cursor = canvas.text(TITLE_X, cursor + 2, episode, EPISODE_SIZE, "accent", True, width=TITLE_WIDTH)
    if detail:
        canvas.text(TITLE_X, cursor + (10 if episode else 2), detail, DETAIL_SIZE, "muted", width=TITLE_WIDTH)

    time_parts = _time_parts(row)
    if row.schedule is not None:
        time_top = top + (height - 104) // 2
        placements = ((12, 0, 42, "accent"), (74, 73, 28, "muted"))
        for (label, value), (label_offset, value_offset, value_size, value_color) in zip(time_parts, placements):
            canvas.text(TIME_X, time_top + label_offset, label, 26, "muted", width=150)
            min_value_x = TIME_X + int(font(26).getlength(label)) + 16
            _right_text(canvas, time_top + value_offset, value, value_size, value_color, minimum_x=min_value_x)
        return

    date_row_gap = 46
    time_top = top + (height - date_row_gap * len(time_parts)) // 2
    for index, (label, value) in enumerate(time_parts):
        row_y = time_top + index * date_row_gap
        label_size = 22
        canvas.text(TIME_X, row_y, label, label_size, "muted", width=150)
        min_value_x = TIME_X + int(font(label_size).getlength(label)) + 16
        _right_text(canvas, row_y, value, 22, "ink", minimum_x=min_value_x)


def render_swimlane(title, rows, output, timezone, *, theme="dark", covers=None, weekly=False, card_style="info"):
    """Render a single-column glass table with fixed cover/title/time columns."""
    zone = ZoneInfo(timezone)
    covers = covers or {}
    grouped = {}
    for row in sorted(rows, key=lambda row: (row.at, row.item.title_cn or row.item.title)):
        grouped.setdefault(_date(row, zone), []).append(row)
    if weekly:
        monday = min(grouped) if grouped else datetime.now(zone).date()
        monday -= timedelta(days=monday.isoweekday() - 1)
        grouped = {monday + timedelta(days=index): grouped.get(monday + timedelta(days=index), []) for index in range(7)}

    caption = "暂无排期"
    if grouped:
        first, last = min(grouped), max(grouped)
        caption = first.strftime("%Y.%m.%d")
        if first != last:
            caption += " — " + last.strftime("%m.%d")
        else:
            caption += " · 周" + WEEKDAYS[first.isoweekday() - 1]
    _, divider_y = header_layout(title, caption, TABLE_WIDTH)
    content_top = divider_y + 16

    plan = []
    cursor = content_top
    for day, entries in grouped.items():
        group_top = cursor
        if weekly:
            cursor += 56
        rows_for_day = []
        for row in entries:
            episode = _episode(row, _date(row, zone))
            height = _row_height(row, episode)
            rows_for_day.append((row, cursor, height, episode))
            cursor += height
        if not entries:
            cursor = group_top + 76
        plan.append((day, entries, group_top, rows_for_day))
        cursor += 12
    if not plan:
        cursor += 120
    footer_y = cursor + 12
    height = footer_y + 88

    canvas = CardCanvas(TABLE_WIDTH, height, theme)
    canvas.panel((24, 24, TABLE_WIDTH - 24, height - 24), radius=28)
    canvas.header(title, caption, len(rows))
    for day, entries, group_top, day_rows in plan:
        empty_label_x = TITLE_X
        if weekly:
            day_label = "周" + WEEKDAYS[day.isoweekday() - 1]
            day_label += "  " + day.strftime("%m.%d")
            canvas.text(TABLE_MARGIN, group_top + 10, day_label, 26, "accent", width=210)
            if not entries:
                empty_label_x = int(TABLE_MARGIN + font(26).getlength(day_label) + 24)
        if not entries:
            canvas.text(empty_label_x, group_top + 10, "暂无订阅排期", 22, "muted", width=TABLE_RIGHT - empty_label_x)
            continue
        for row, row_top, row_height, episode in day_rows:
            _draw_row(canvas, row, row_top, row_height, covers, zone, episode)
            canvas.draw.line((TITLE_X, row_top + row_height - 1, TIME_VALUE_RIGHT, row_top + row_height - 1), fill=canvas.colors["line"])
    if not plan:
        canvas.text(TABLE_MARGIN, content_top + 30, "这段时间没有已知订阅排期。", 30, "muted", width=TABLE_RIGHT - TABLE_MARGIN)
    canvas.footer(footer_y)
    return canvas.save(output)
