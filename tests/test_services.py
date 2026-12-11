from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from astrbot_plugin_anime.core.models import AnimeItem, Episode, SourceRecord, Schedule
from astrbot_plugin_anime.services.refresh import RefreshService
from astrbot_plugin_anime.sources.base import SourceResult
from astrbot_plugin_anime.core.store import JsonStore


class FakeAdapter:
    def __init__(self, result):
        self.result = result

    async def fetch(self, season):
        return self.result


class RefreshTests(unittest.TestCase):
    def test_simultaneous_refreshes_for_the_same_season_share_one_source_fetch(self) -> None:
        class SlowAdapter:
            name = "slow"

            def __init__(self):
                self.calls = 0
                self.started = asyncio.Event()
                self.release = asyncio.Event()

            async def fetch(self, season):
                self.calls += 1
                self.started.set()
                await self.release.wait()
                return SourceResult(self.name, [])

        async def run():
            with tempfile.TemporaryDirectory() as directory:
                adapter = SlowAdapter()
                service = RefreshService(None, JsonStore(Path(directory) / "state.json"), [adapter])
                first = asyncio.create_task(service.refresh("2026-10"))
                await adapter.started.wait()
                second = asyncio.create_task(service.refresh("2026-10"))
                await asyncio.sleep(0)
                adapter.release.set()
                return await asyncio.gather(first, second), adapter.calls

        results, calls = asyncio.run(run())
        self.assertEqual(calls, 1)
        self.assertEqual(results[0]["sources"], results[1]["sources"])

    def test_default_adapters_pause_acgsecrets_and_youranimes(self) -> None:
        service = RefreshService(None, JsonStore(Path("unused.json")))
        self.assertEqual({adapter.name for adapter in service.adapters}, {"bangumi", "bgmlist", "yuc"})

    def test_keeps_last_source_schedule_when_that_source_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(Path(directory) / "state.json")
            store.set_items([
                AnimeItem(
                    key="bangumi:1", title="Test", title_cn="測試", season="2026-10",
                    sources=["youranimes"],
                    schedules=[Schedule(weekday=2, hour=21, minute=25, raw_time="21:25", source="youranimes", start_date="2026-10-06")],
                    data_status="ok",
                )
            ])
            store.state["season"] = "2026-10"
            service = RefreshService(None, store, [FakeAdapter(SourceResult("youranimes", status="error", error="timeout"))])
            result = asyncio.run(service.refresh("2026-10"))
            self.assertEqual(len(result["items"]), 0)
            self.assertEqual(len(store.get_items()), 1)
            self.assertEqual(store.state["source_status"]["youranimes"]["status"], "error")

    def test_failed_source_schedule_is_retained_but_unified_to_earliest_time(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(Path(directory) / "state.json")
            store.set_items([AnimeItem(
                key="bangumi:2", title="Test", season="2026-10", sources=["yuc"],
                schedules=[Schedule(1, 1, 40, "01:40", "yuc")], data_status="ok",
            )])
            current = SourceRecord(
                source="bangumi", title="Test", bangumi_id=2, region="jp",
                schedules=[Schedule(1, 1, 30, "01:30", "bangumi")],
            )
            service = RefreshService(None, store, [
                FakeAdapter(SourceResult("bangumi", [current])),
                FakeAdapter(SourceResult("yuc", status="error", error="temporary")),
            ])
            asyncio.run(service.refresh("2026-10"))
            item = store.get_items()[0]
            self.assertEqual(len(item.schedules), 1)
            self.assertEqual((item.schedules[0].hour, item.schedules[0].minute), (1, 30))
            self.assertIn("01:40", item.schedule_note)

    def test_failed_source_preserves_episode_total_with_retained_chapters(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(Path(directory) / "state.json")
            start_date = "2026-10-06"
            old_schedule = Schedule(2, 21, 25, "21:25", "bangumi", start_date=start_date)
            store.set_items([AnimeItem(
                key="bangumi:88",
                title="Test",
                season="2026-10",
                item_type="tv",
                sources=["bangumi", "yuc"],
                schedules=[old_schedule],
                episode_count=13,
                episodes=[Episode(number) for number in range(1, 14)],
                data_status="ok",
            )])
            store.state["season"] = "2026-10"
            refreshed_record = SourceRecord(
                source="bangumi",
                title="Test",
                bangumi_id=88,
                item_type="tv",
                schedules=[old_schedule],
            )
            adapters = [
                FakeAdapter(SourceResult("bangumi", [refreshed_record], status="error", error="temporary")),
                FakeAdapter(SourceResult("bgmlist", status="empty")),
                FakeAdapter(SourceResult("yuc", status="empty")),
            ]

            asyncio.run(RefreshService(None, store, adapters).refresh("2026-10"))

            refreshed = store.get_items()[0]
            self.assertEqual([episode.number for episode in refreshed.episodes], list(range(1, 14)))
            self.assertEqual(refreshed.episode_count, 13)

    def test_refresh_applies_saved_single_source_preference(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(Path(directory) / "state.json")
            store.set_preferences({"schedule_source": "yuc", "display_timezone": "Asia/Shanghai"})
            records = [
                SourceRecord(source="yuc", title="Test", bangumi_id=77, region="jp",
                             schedules=[Schedule(1, 22, 0, "22:00", "yuc")]),
                SourceRecord(source="bgmlist", title="Test", bangumi_id=77, region="jp",
                             schedules=[Schedule(1, 21, 0, "21:00", "bgmlist")]),
            ]
            adapters = [FakeAdapter(SourceResult(source, [record])) for source, record in (("yuc", records[0]), ("bgmlist", records[1]))]
            asyncio.run(RefreshService(None, store, adapters).refresh("2026-10"))

            item = store.get_items()[0]
            self.assertEqual(item.schedules[0].source, "yuc")
            self.assertEqual((item.schedules[0].hour, item.schedules[0].minute), (22, 0))


if __name__ == "__main__":
    unittest.main()
