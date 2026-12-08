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
TITLE_WIDTH = TIME_X - TITLE_X - 28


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
    japan_label = f"日本时间 · {shift}" if shift else "日本时间"
    japan_value = f"{japan:%H:%M}"
    return (("北京时间", beijing.strftime("%H:%M")), (japan_label, japan_value))


def _episode(row, airing_date):
    return episode_label(row.item, airing_date, schedule=row.schedule, airing_at=row.at)


def _type_label(item) -> str:
    return {"tv": "TV", "web": "WEB", "movie": "剧场版", "ova": "OVA"}.get(item.item_type, "动画")


def _row_detail(row) -> str:
    original = row.item.title if row.item.title != (row.item.title_cn or row.item.title) else ""
    return " · ".join(value for value in (_type_label(row.item), original) if value)


def _right_text(canvas, y, text, size, color="ink", bold=False):
    text_width = int(font(size, bold).getlength(str(text)))
    canvas.text(TIME_VALUE_RIGHT - text_width, y, text, size, color, bold, width=text_width + 1)


def _row_height(row, episode):
    if row.schedule is None:
        title_height = text_height(row.item.title_cn or row.item.title, TITLE_WIDTH, 38, True)
        detail = _row_detail(row)
        detail_height = text_height(detail, TITLE_WIDTH, 26) if detail else 0
        episode_height = text_height(episode, TITLE_WIDTH, 24, True) if episode else 0
        return max(190, title_height + episode_height + detail_height + 52)
    title_height = text_height(row.item.title_cn or row.item.title, TITLE_WIDTH, 38, True)
    detail = _row_detail(row)
    detail_height = text_height(detail, TITLE_WIDTH, 26) if detail else 0
    episode_height = text_height(episode, TITLE_WIDTH, 24, True) if episode else 0
    return max(174, title_height + episode_height + detail_height + 52)


def _draw_row(canvas, row, top, height, covers, zone, episode):
    cover_height = 136
    canvas.cover(covers.get(row.item.key), (TABLE_MARGIN, top + (height - cover_height) // 2, 96, cover_height))

    title = row.item.title_cn or row.item.title
    detail = _row_detail(row)
    content_height = text_height(title, TITLE_WIDTH, 38, True)
    content_height += text_height(episode, TITLE_WIDTH, 24, True) if episode else 0
    content_height += text_height(detail, TITLE_WIDTH, 26) if detail else 0
    content_height += 10 if episode and detail else 0
    cursor = top + max(20, (height - content_height) // 2)
    cursor = canvas.text(TITLE_X, cursor, title, 38, "ink", True, width=TITLE_WIDTH)
    if episode:
        cursor = canvas.text(TITLE_X, cursor + 2, episode, 24, "accent", True, width=TITLE_WIDTH)
    if detail:
        canvas.text(TITLE_X, cursor + (10 if episode else 2), detail, 26, "muted", width=TITLE_WIDTH)

    time_parts = _time_parts(row)
    if row.schedule is None:
        time_top = top + (height - 150) // 2
        for index, (label, value) in enumerate(time_parts):
            offset = index * 78
            canvas.text(TIME_X, time_top + offset, label, 24, "muted", True, width=TIME_VALUE_RIGHT - TIME_X)
            _right_text(canvas, time_top + offset + 36, value, 28, "ink", True)
        return
    if len(time_parts) == 1:
        label, value = time_parts[0]
        row_y = top + (height - 56) // 2
        canvas.text(TIME_X, row_y, label, 25, "muted", True, width=TIME_VALUE_RIGHT - TIME_X)
        _right_text(canvas, row_y + 36, value, 30, "ink", True)
        return

    time_top = top + (height - 132) // 2
    for index, (label, value) in enumerate(time_parts):
        row_top = time_top + index * 70
        canvas.text(TIME_X, row_top, label, 24, "muted", True, width=TIME_VALUE_RIGHT - TIME_X)
        _right_text(canvas, row_top + 30, value, 34 if index == 0 else 28, "accent" if index == 0 else "ink", True)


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

    caption = "北京时间 / 日本时间" if rows else "暂无排期"
    if grouped:
        first, last = min(grouped), max(grouped)
        caption = first.strftime("%Y.%m.%d")
        if first != last:
            caption += " — " + last.strftime("%m.%d")
        caption += " · 北京时间 / 日本时间"
    _, divider_y = header_layout(title, caption, TABLE_WIDTH)
    content_top = divider_y + 24

    plan = []
    cursor = content_top
    for day, entries in grouped.items():
        group_top = cursor
        cursor += 62
        rows_for_day = []
        for row in entries:
            episode = _episode(row, _date(row, zone))
            height = _row_height(row, episode)
            rows_for_day.append((row, cursor, height, episode))
            cursor += height
        if not entries:
            cursor += 72
        plan.append((day, entries, group_top, rows_for_day))
        cursor += 20
    if not plan:
        cursor += 120
    footer_y = cursor + 12
    height = footer_y + 88

    canvas = CardCanvas(TABLE_WIDTH, height, theme)
    canvas.panel((24, 24, TABLE_WIDTH - 24, height - 24), radius=28)
    canvas.header(title, caption, len(rows))
    for day, entries, group_top, day_rows in plan:
        if weekly:
            day_label = "周" + WEEKDAYS[day.isoweekday() - 1]
            canvas.text(TABLE_MARGIN, group_top + 15, day_label, 30, "accent", True, width=150)
            canvas.text(TABLE_MARGIN, group_top + 51, day.strftime("%m.%d"), 20, "muted", width=150)
        elif entries:
            canvas.text(TABLE_MARGIN, group_top + 20, f"{len(entries)} 部", 18, "muted", width=100)
        if not entries:
            canvas.text(TITLE_X, group_top + 22, "暂无订阅排期", 26, "muted", width=TITLE_WIDTH)
            continue
        for row, row_top, row_height, episode in day_rows:
            _draw_row(canvas, row, row_top, row_height, covers, zone, episode)
            canvas.draw.line((TITLE_X, row_top + row_height - 1, TIME_VALUE_RIGHT, row_top + row_height - 1), fill=canvas.colors["line"])
    if not plan:
        canvas.text(TABLE_MARGIN, content_top + 30, "这段时间没有已知订阅排期。", 30, "muted", width=TABLE_RIGHT - TABLE_MARGIN)
    canvas.footer(footer_y)
    return canvas.save(output)
