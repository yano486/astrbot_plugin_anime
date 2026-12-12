"""Serve the production management page and API against an isolated local store."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from astrbot_plugin_anime.core.models import AnimeItem, Schedule, Subscription, Target
from astrbot_plugin_anime.core.store import JsonStore
from astrbot_plugin_anime.web.api import AnimeWebAPI
from astrbot_plugin_anime.web.server import create_remote_web_app


async def main():
    with tempfile.TemporaryDirectory(prefix="anime-hierarchy-") as directory:
        store = JsonStore(Path(directory) / "state.json")
        now = datetime.now(timezone.utc)
        season = f"{now.year}-{(now.month - 1) // 3 * 3 + 1:02d}"
        store.set_items([
            AnimeItem("tv:1", "短标题", item_type="tv", region="jp", season=season,
                      sources=["bangumi"], schedules=[Schedule(4, 20, 30, "20:30", "yuc")]),
            AnimeItem("tv:2", "这是一个用于检查真实页面目录和作品列表的很长动画标题", item_type="tv",
                      region="jp", season=season, sources=["bangumi"]),
        ])
        store.upsert_target(Target("group:local-test", display_name="本地验证会话", whitelisted=True, subscribed=True))
        store.set_subscription(Subscription("group:local-test", "tv:1"))
        store.state["source_status"] = {
            "bangumi": {"status": "ok", "count": 293, "fetched_at": now.isoformat()},
            "bgmlist": {"status": "empty", "count": 0},
            "yuc": {"status": "error", "count": 0, "error": 'HTTP 503 <img src=x onerror="alert(1)">'},
        }
        store.state["movie_source_status"] = {
            "bangumi": {"status": "error", "count": 147, "error": "2026-11 月份请求超时"},
        }
        store.save()

        class Plugin:
            remote_webui_enabled = True
            remote_webui_password_enabled = False
            remote_webui_url = "http://127.0.0.1/"

            def current_season(self):
                return season

        plugin = Plugin()
        plugin.store = store
        plugin.web_api = AnimeWebAPI(plugin)
        controls = web.Application()

        async def control(request):
            values = await request.json()
            for key in ("source_status", "movie_source_status", "updated_at", "movie_catalog_updated_at"):
                if key in values:
                    store.state[key] = values[key]
            if values.get("reload_store"):
                store.load()
            store.save()
            return web.json_response({"saved": True})

        async def state(_request):
            return web.json_response(JsonStore(store.path).state)

        controls.router.add_post("/control", control)
        controls.router.add_get("/state", state)
        async with TestServer(create_remote_web_app(plugin, password="")) as site, TestServer(controls) as controller:
            print(json.dumps({"site": str(site.make_url("/")), "control": str(controller.make_url("/"))}), flush=True)
            await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
