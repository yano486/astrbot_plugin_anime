from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .models import AnimeItem, Episode, Schedule


def _first_scheduled_airing(schedule: Schedule) -> datetime | None:
    """Return the first airing from the plugin's schedule metadata."""
    if not schedule.start_date:
        return None
    try:
        start = date.fromisoformat(schedule.start_date[:10])
        timezone = ZoneInfo(schedule.timezone or "Asia/Tokyo")
    except (ValueError, KeyError):
        return None
    day_offset, minutes = divmod(schedule.hour * 60 + schedule.minute, 24 * 60)
    return datetime.combine(
        start + timedelta(days=day_offset),
        time(minutes // 60, minutes % 60),
        timezone,
    )


def episode_for_airing(
    item: AnimeItem,
    schedule: Schedule | None,
    airing_at: datetime | None,
) -> Episode | None:
    """Resolve an episode by plugin schedule ordinal, never by BGM airdate."""
    if schedule is None or airing_at is None or item.item_type in {"movie", "ova"}:
        return None
    first = _first_scheduled_airing(schedule)
    if first is None or airing_at.tzinfo is None:
        return None
    interval = max(1, int(schedule.interval_days or 7))
    elapsed_days = (airing_at.astimezone(first.tzinfo).date() - first.date()).days
    if elapsed_days < 0 or elapsed_days % interval:
        return None
    occurrence = elapsed_days // interval + 1
    return next((episode for episode in item.episodes if episode.number == occurrence), None)


def episode_label(
    item: AnimeItem,
    airing_date: date | None = None,
    *,
    schedule: Schedule | None = None,
    airing_at: datetime | None = None,
) -> str:
    # BGM's airdate is catalogue metadata and may be stale or incorrect.  A
    # label is therefore safe only when the plugin has a real airing slot to
    # map to the catalogue ordinal.
    if schedule is None or airing_at is None:
        return ""
    episode = episode_for_airing(item, schedule, airing_at)
    if episode is None or episode.number <= 0:
        return ""
    total = item.episode_count
    if isinstance(total, int) and total >= episode.number > 0:
        return f"第 {episode.number} / {total} 集"
    return f"第 {episode.number} 集"
