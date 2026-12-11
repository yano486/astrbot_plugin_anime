from __future__ import annotations

import asyncio
import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from astrbot_plugin_anime.core.episodes import episode_for_airing, episode_label
from astrbot_plugin_anime.core.merge import merge_records
from astrbot_plugin_anime.core.models import AnimeItem, Episode, Schedule, SourceRecord
from astrbot_plugin_anime.core.time_utils import BJ, next_schedule_occurrence
from astrbot_plugin_anime.sources.bangumi import parse_bangumi_episodes


class EpisodeTests(unittest.TestCase):
    def test_bangumi_episode_payload_keeps_number_airdate_and_status(self) -> None:
        episodes = parse_bangumi_episodes({
            "data": [
                {"sort": 1, "name": "第一话", "airdate": "2026-10-03", "status": "Air"},
                {"sort": 2, "name": "第二话", "airdate": "2026-10-10", "status": "Today"},
                {"sort": 3, "name": "第三话", "airdate": "", "status": "NA"},
            ]
        })
        self.assertEqual([(episode.number, episode.airdate, episode.status) for episode in episodes], [
            (1, "2026-10-03", "Air"),
            (2, "2026-10-10", "Today"),
            (3, "", "NA"),
        ])

    def test_episode_label_does_not_use_bgm_airdate_without_plugin_airing(self) -> None:
        item = AnimeItem(
            key="bangumi:1",
            title="Test",
            item_type="tv",
            episode_count=12,
            episodes=[
                Episode(number=1, airdate="2026-10-03", status="Air"),
                Episode(number=2, airdate="2026-10-10", status="Today"),
            ],
        )
        self.assertEqual(episode_label(item, date(2026, 10, 10)), "")
        self.assertEqual(episode_label(item, date(2026, 10, 11)), "")

    def test_merge_preserves_bangumi_episode_schedule_and_does_not_create_one(self) -> None:
        item = merge_records([
            SourceRecord(
                source="bangumi", title="Test", bangumi_id=1, item_type="tv",
                episode_count=12,
                episodes=[Episode(number=2, airdate="2026-10-10", status="Today")],
            ),
            SourceRecord(source="yuc", title="Test", bangumi_id=1, item_type="tv"),
        ])[0]
        self.assertEqual(item.episodes[0].number, 2)
        self.assertEqual(episode_label(item, date(2026, 10, 11)), "")

    def test_bgm_airdate_never_becomes_the_primary_schedule(self) -> None:
        item = merge_records([
            SourceRecord(
                source="bangumi",
                title="Test",
                bangumi_id=1,
                item_type="tv",
                episodes=[Episode(number=2, airdate="2026-10-10", status="Today")],
            ),
            SourceRecord(
                source="yuc",
                title="Test",
                bangumi_id=1,
                item_type="tv",
                schedules=[Schedule(2, 21, 25, "21:25", "yuc", start_date="2026-10-06")],
            ),
        ])[0]

        self.assertEqual(item.schedules[0].source, "yuc")
        self.assertEqual((item.schedules[0].weekday, item.schedules[0].hour, item.schedules[0].minute), (2, 21, 25))
        self.assertEqual(
            next_schedule_occurrence(datetime(2026, 10, 5, 12, tzinfo=BJ), item.schedules[0]),
            datetime(2026, 10, 6, 20, 25, tzinfo=ZoneInfo("Asia/Shanghai")),
        )

    def test_episode_label_uses_plugin_schedule_when_bgm_airdate_disagrees(self) -> None:
        item = AnimeItem(
            key="bangumi:2",
            title="Test",
            item_type="tv",
            episodes=[
                Episode(number=1, airdate="2026-10-20", status="Air"),
                Episode(number=2, airdate="2026-10-27", status="NA"),
            ],
        )
        schedule = Schedule(2, 21, 25, "21:25", "yuc", start_date="2026-10-06")
        airing = datetime(2026, 10, 13, 12, 25, tzinfo=ZoneInfo("UTC"))

        self.assertEqual(episode_for_airing(item, schedule, airing).number, 2)

    def test_episode_label_includes_a_confirmed_total_and_omits_an_unreliable_total(self) -> None:
        item = AnimeItem(
            key="bangumi:3",
            title="Test",
            item_type="tv",
            episode_count=13,
            episodes=[Episode(number=11)],
        )
        schedule = Schedule(2, 21, 25, "21:25", "yuc", start_date="2026-10-06")
        airing = datetime(2026, 12, 15, 12, 25, tzinfo=ZoneInfo("UTC"))

        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 / 13 集")

        item.episode_count = None
        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 集")

        item.episode_count = 10
        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 集")

    def test_episode_number_comes_from_plugin_schedule_even_without_bangumi_chapters(self) -> None:
        schedule = Schedule(2, 21, 25, "21:25", "yuc", start_date="2026-10-06")
        airing = datetime(2026, 12, 15, 12, 25, tzinfo=ZoneInfo("UTC"))
        item = AnimeItem(
            key="bangumi:4",
            title="Test",
            item_type="tv",
            episode_count=13,
        )

        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 / 13 集")

        item.episode_count = None
        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 集")

    def test_merge_discards_conflicting_episode_totals(self) -> None:
        item = merge_records([
            SourceRecord(source="acgsecrets", title="Test", bangumi_id=3, item_type="tv", episode_count=13),
            SourceRecord(source="youranimes", title="Test", bangumi_id=3, item_type="tv", episode_count=12),
        ])[0]

        self.assertIsNone(item.episode_count)

    def test_bangumi_chapter_count_survives_conflicting_schedule_source_counts(self) -> None:
        schedule = Schedule(2, 21, 25, "21:25", "yuc", start_date="2026-10-06")
        item = merge_records([
            SourceRecord(
                source="bangumi",
                title="Test",
                bangumi_id=101,
                item_type="tv",
                episode_count=13,
                episodes=[Episode(number) for number in range(1, 14)],
            ),
            SourceRecord(
                source="acgsecrets",
                title="Test",
                bangumi_id=101,
                item_type="tv",
                episode_count=12,
            ),
            SourceRecord(
                source="yuc",
                title="Test",
                bangumi_id=101,
                item_type="tv",
                schedules=[schedule],
            ),
        ])[0]
        airing = datetime(2026, 12, 15, 12, 25, tzinfo=ZoneInfo("UTC"))

        self.assertEqual(item.episode_count, 13)
        self.assertEqual(episode_label(item, schedule=schedule, airing_at=airing), "第 11 / 13 集")

    def test_bangumi_chapter_list_provides_episode_count_to_source_record(self) -> None:
        from astrbot_plugin_anime.sources.bangumi import BangumiAdapter

        class FixtureBangumiAdapter(BangumiAdapter):
            async def fetch_episodes(self, subject_id: int) -> list[Episode]:
                if subject_id != 101:
                    raise AssertionError(f"unexpected subject id: {subject_id}")
                return [Episode(number=1), Episode(number=2), Episode(number=11), Episode(number=13)]

        record = SourceRecord(
            source="bangumi",
            title="Test",
            bangumi_id=101,
            item_type="tv",
        )
        asyncio.run(FixtureBangumiAdapter()._attach_episodes([record]))

        self.assertEqual([episode.number for episode in record.episodes], [1, 2, 11, 13])
        self.assertEqual(record.episode_count, 13)

    def test_bangumi_episode_fetch_does_not_return_a_partial_chapter_list_as_complete(self) -> None:
        from urllib.parse import parse_qs, urlsplit

        from astrbot_plugin_anime.sources.bangumi import BangumiAdapter

        class Response:
            def __init__(self, status: int, payload: dict):
                self.status = status
                self.payload = payload

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def json(self):
                return self.payload

        class Session:
            def get(self, url, **_kwargs):
                offset = int(parse_qs(urlsplit(url).query)["offset"][0])
                if offset == 0:
                    return Response(200, {"data": [{"sort": 1}], "total": 101})
                return Response(503, {})

        adapter = BangumiAdapter(Session())

        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            asyncio.run(adapter.fetch_episodes(101))


if __name__ == "__main__":
    unittest.main()
