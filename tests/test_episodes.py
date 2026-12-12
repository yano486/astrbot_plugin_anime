from __future__ import annotations

import asyncio
import unittest
from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from astrbot_plugin_anime.core.episodes import episode_for_airing, episode_label
from astrbot_plugin_anime.core.merge import merge_records
from astrbot_plugin_anime.core.models import AnimeItem, Episode, Schedule, SourceRecord
from astrbot_plugin_anime.core.time_utils import BJ, next_schedule_occurrence
from astrbot_plugin_anime.sources.bangumi import BangumiAdapter, parse_bangumi_episodes, parse_bangumi_payload


class EpisodeTests(unittest.TestCase):
    def test_special_and_fractional_chapters_are_not_regular_episodes(self):
        episodes = parse_bangumi_episodes({"data": [
            {"sort": 1, "type": 0}, {"sort": 2.5, "type": 0},
            {"sort": 99, "type": 1}, {"sort": "2", "type": 0},
        ]})
        self.assertEqual([episode.number for episode in episodes], [1, 2])

    def test_explicit_subject_total_survives_an_incomplete_chapter_list(self):
        record = parse_bangumi_payload({"data": [{"id": 101, "type": 2, "platform": "TV", "name": "Test", "eps": 13, "total_episodes": 2}]})[0]
        record.episodes = [Episode(1), Episode(2)]
        item = merge_records([record])[0]
        self.assertEqual(item.episode_count, 13)
        self.assertTrue(item.episode_count_confirmed)
        self.assertTrue(AnimeItem.from_dict(item.to_dict()).episode_count_confirmed)

    def test_database_chapter_count_does_not_confirm_an_end_when_regular_total_is_unknown(self):
        record = parse_bangumi_payload({"data": [{"id": 101, "type": 2, "platform": "TV", "name": "Test", "total_episodes": 2, "eps": 0}]})[0]
        self.assertFalse(record.episode_count_confirmed)
        self.assertIsNone(record.episode_count)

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


class EpisodeCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp import ClientSession, web
        from aiohttp.test_utils import TestServer

        self.chapters = [{"sort": 1, "type": 0}]
        self.status = 200
        self.requests = 0
        self.declared_total = None
        self.page_payloads = None

        async def episodes(request):
            self.assertEqual(request.query["subject_id"], "101")
            self.requests += 1
            if self.page_payloads is not None:
                offset = int(request.query["offset"])
                return web.json_response(self.page_payloads[0 if offset == 0 else 1])
            return web.json_response({"data": self.chapters, "total": len(self.chapters) if self.declared_total is None else self.declared_total}, status=self.status)

        app = web.Application()
        app.router.add_get("/episodes", episodes)
        self.server = TestServer(app)
        await self.server.start_server()
        self.session = ClientSession()
        self.adapter = BangumiAdapter(self.session)
        self.adapter.episodes_url = str(self.server.make_url("/episodes"))

    async def asyncTearDown(self):
        await self.session.close()
        await self.server.close()

    async def test_expired_chapter_cache_fetches_new_chapters(self):
        with patch("astrbot_plugin_anime.sources.bangumi.monotonic", return_value=1000, create=True):
            self.assertEqual(len(await self.adapter.fetch_episodes(101)), 1)
        self.chapters = [{"sort": number, "type": 0} for number in range(1, 14)]
        with patch("astrbot_plugin_anime.sources.bangumi.monotonic", return_value=1001, create=True):
            self.assertEqual(len(await self.adapter.fetch_episodes(101)), 1)
        with patch("astrbot_plugin_anime.sources.bangumi.monotonic", return_value=1000 + 86400, create=True):
            self.assertEqual(len(await self.adapter.fetch_episodes(101)), 13)
        self.assertEqual(self.requests, 2)

    async def test_empty_chapter_result_is_retried_when_source_adds_chapters(self):
        self.chapters = []
        self.assertEqual(await self.adapter.fetch_episodes(101), [])
        self.chapters = [{"sort": 1, "type": 0}]
        self.assertEqual(len(await self.adapter.fetch_episodes(101)), 1)
        self.assertEqual(self.requests, 2)

    async def test_failed_request_is_retried_after_source_recovers(self):
        self.status = 503
        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            await self.adapter.fetch_episodes(101)
        self.status = 200
        self.assertEqual(len(await self.adapter.fetch_episodes(101)), 1)
        self.assertEqual(self.requests, 2)

    async def test_premature_empty_page_reports_failure_and_does_not_cache_partial_data(self):
        self.declared_total = 13
        self.chapters = []
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            await self.adapter.fetch_episodes(101)
        self.chapters = [{"sort": number, "type": 0} for number in range(1, 14)]
        self.assertEqual(len(await self.adapter.fetch_episodes(101)), 13)
        self.assertEqual(self.requests, 2)

    async def test_later_page_cannot_erase_the_declared_total_and_cache_partial_chapters(self):
        chapters = [{"sort": number, "type": 0} for number in range(1, 114)]
        for tail in ({}, {"total": None}, {"total": 0}, {"total": 100}):
            with self.subTest(tail=tail):
                self.requests = 0
                self.adapter._episode_cache.clear()
                self.page_payloads = [{"data": chapters[:100], "total": 113}, {"data": [], **tail}]
                with self.assertRaisesRegex(RuntimeError, "incomplete: 100/113"):
                    await self.adapter.fetch_episodes(101)
                self.assertNotIn(101, self.adapter._episode_cache)
                self.page_payloads[1] = {"data": chapters[100:], "total": 113}
                self.assertEqual(len(await self.adapter.fetch_episodes(101)), 113)
                self.assertEqual(self.requests, 4)


if __name__ == "__main__":
    unittest.main()
