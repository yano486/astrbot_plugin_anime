from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
import tempfile
import unittest

from astrbot_plugin_anime.sources.bangumi import BangumiAdapter
from astrbot_plugin_anime.sources.base import SourceResult
from astrbot_plugin_anime.core.models import AnimeItem, SourceRecord
from astrbot_plugin_anime.core.store import JsonStore
from astrbot_plugin_anime.services.refresh import RefreshService


class FakeBangumiAdapter(BangumiAdapter):
    def __init__(self, results=None):
        super().__init__()
        self.months = []
        self.results = results or {}

    async def fetch_month(self, year, month, season=None):
        self.months.append((year, month))
        if (year, month) in self.results:
            return self.results[(year, month)]
        records = [SourceRecord(source="bangumi", title="Film", item_type="movie", release_date=f"{year}-{month:02d}-01")]
        return SourceResult("bangumi", records)


class BangumiMovieCatalogTests(unittest.TestCase):
    def test_catalog_fetches_current_year_and_next_year_only_in_december(self):
        adapter = FakeBangumiAdapter()
        result = asyncio.run(adapter.fetch_movies(date(2026, 11, 4)))
        self.assertEqual(adapter.months, [(2026, month) for month in range(1, 13)])
        self.assertEqual(len(result.records), 12)

        adapter = FakeBangumiAdapter()
        asyncio.run(adapter.fetch_movies(date(2026, 12, 1)))
        self.assertEqual(len(adapter.months), 24)
        self.assertEqual(adapter.months[-12:], [(2027, month) for month in range(1, 13)])

    def test_empty_future_month_does_not_mark_available_movies_as_partial(self):
        adapter = FakeBangumiAdapter({(2027, 12): SourceResult("bangumi", status="empty")})
        result = asyncio.run(adapter.fetch_movies(date(2026, 12, 12)))
        self.assertEqual(len(result.records), 23)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.error, "")

    def test_all_empty_months_are_no_data_without_an_error(self):
        adapter = FakeBangumiAdapter({(2026, month): SourceResult("bangumi", status="empty") for month in range(1, 13)})
        result = asyncio.run(adapter.fetch_movies(date(2026, 11, 4)))
        self.assertEqual(result.records, [])
        self.assertEqual(result.status, "empty")
        self.assertEqual(result.error, "")

    def test_months_without_movie_or_ova_records_are_no_data(self):
        adapter = FakeBangumiAdapter({
            (2026, month): SourceResult("bangumi", [SourceRecord("bangumi", "TV series", item_type="tv")])
            for month in range(1, 13)
        })
        result = asyncio.run(adapter.fetch_movies(date(2026, 11, 4)))
        self.assertEqual(result.status, "empty")
        self.assertEqual(result.error, "")

    def test_only_failed_requests_appear_in_chinese_partial_details(self):
        adapter = FakeBangumiAdapter({
            (2027, 11): SourceResult("bangumi", status="error", error="HTTP 503"),
            (2027, 12): SourceResult("bangumi", status="empty"),
        })
        result = asyncio.run(adapter.fetch_movies(date(2026, 12, 12)))
        self.assertEqual(len(result.records), 22)
        self.assertEqual(result.status, "ok")
        self.assertIn("部分月份获取失败", result.error)
        self.assertIn("2027-11", result.error)
        self.assertIn("HTTP 503", result.error)
        self.assertNotIn("2027-12", result.error)

    def test_failed_requests_without_movies_are_errors_with_a_reason(self):
        for reason in ("TimeoutError: request timeout", ""):
            with self.subTest(reason=reason):
                results = {(2026, month): SourceResult("bangumi", status="empty") for month in range(1, 13)}
                results[(2026, 11)] = SourceResult("bangumi", status="error", error=reason)
                result = asyncio.run(FakeBangumiAdapter(results).fetch_movies(date(2026, 11, 4)))
                self.assertEqual(result.status, "error")
                self.assertIn("部分月份获取失败", result.error)
                self.assertIn("2026-11", result.error)
                self.assertIn(reason or "未返回具体原因", result.error)

    def test_empty_or_failed_refresh_preserves_saved_movie_catalog(self):
        for status in ("empty", "error"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                store = JsonStore(Path(directory) / "state.json")
                store.set_movie_items([AnimeItem("movie:existing", "Saved film", item_type="movie")])
                store.state["movie_catalog_updated_at"] = "2026-11-01T00:00:00+00:00"
                store.save()
                results = {(2026, month): SourceResult("bangumi", status="empty") for month in range(1, 13)}
                results[(2026, 11)] = SourceResult("bangumi", status=status, error="HTTP 503" if status == "error" else "")
                service = RefreshService(None, store)
                service.bangumi = FakeBangumiAdapter(results)
                asyncio.run(service.refresh_movies(date(2026, 11, 4)))
                saved = JsonStore(store.path)
                self.assertEqual([item.key for item in saved.get_movie_items()], ["movie:existing"])
                self.assertEqual(saved.state["movie_catalog_updated_at"], "2026-11-01T00:00:00+00:00")
                self.assertEqual(saved.state["movie_source_status"]["bangumi"]["status"], status)

    def test_optional_api_token_is_sent_as_bearer_authorization(self):
        token = "unit" + "_test"
        self.assertEqual(BangumiAdapter(api_token=token)._headers()["Authorization"], "Bearer " + token)
        self.assertNotIn("Authorization", BangumiAdapter()._headers())


if __name__ == "__main__":
    unittest.main()
