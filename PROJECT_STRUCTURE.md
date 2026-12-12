# 项目结构

本项目是 AstrBot 插件。根目录保留插件识别、安装和加载所需的文件，各部分代码按职责放在子目录中。

```text
astrbot_plugin_anime/
  main.py              插件入口、命令注册与消息发送
  __init__.py          插件公开入口，按需加载主类
  metadata.yaml        名称、简介、版本、作者和命令说明
  _conf_schema.json    AstrBot 插件配置项
  requirements.txt     Python 依赖
  .astrbot-plugin/     插件语言包和页面说明
  core/                数据模型、存储、时间换算、来源合并与日志
  rendering/           消息模板、文字格式、提醒卡片与番组表绘制
  services/            番组刷新、封面缓存、提醒与每日/每周推送调度
  web/                 AstrBot 内嵌接口、独立 WebUI 服务与页面资源服务
  sources/             Bangumi、bgmlist 和 YUC 数据解析
  views/               管理页与登录页
    management/        管理页 HTML、样式、交互逻辑、控件和 API 适配层
  tests/               Python、Node.js 回归测试及管理页布局检查
  docs/                设计与实现记录，供维护时参考
```

## 修改位置

- 命令入口在 `main.py`，默认回复和帮助文本在 `rendering/templates.py`。中英文入口共用原有业务处理，主命令不会重复执行已注册的子命令。
- 提醒文字的格式在 `rendering/formatters.py`。
- 单部动画卡片在 `rendering/card_layouts.py`，每日/每周番组表在 `rendering/swimlane.py`，共用绘图方法和通知图标标头在 `rendering/card_canvas.py`；标头按消息类型区分更新与开播提醒，封面缓存位于 `services/covers.py`。
- 订阅状态检查在 `core/subscriptions.py`，未订阅、未选作品等提示在 `rendering/templates.py`。
- 管理页设置的存储与校验分别在 `core/store.py`、`web/api.py`。
- 管理页页面结构和设置分组导航在 `views/management/index.html`，整体与页面样式在 `style.css`，业务数据加载、来源状态浮层、消息模板分组及页面切换在 `app.js`；可访问下拉框和日期控件在 `controls.js`，AstrBot 内嵌页 API 适配在 `bridge.js`。
- 独立 WebUI 的页面、静态资源、登录会话和 API 路由服务在 `web/server.py`；业务 API 路由与处理在 `web/api.py`。
- 各来源的请求和解析在 `sources/`，Bangumi 剧场版按月区分空数据与请求失败；刷新与旧数据保留逻辑在 `services/refresh.py`。来源错误的中文说明与原始详情在 `views/management/app.js`。
- Bangumi 章节缓存和逐作品失败信息在 `sources/bangumi.py`、`sources/base.py`，刷新时仅为失败作品保留旧章节；目录请求失败另行保留来源排期。
- 集数映射和已确认总集数的排期边界在 `core/episodes.py`，数据字段在 `core/models.py`；提醒调度和每日/每周表共用此边界，不使用 Bangumi 章节日期推算播出时间。
- 每日、每周番组表的定时发送在 `services/table_scheduler.py`。

## 测试

在插件根目录执行 Python 测试：

```sh
PYTHONPATH=.. python -m unittest discover -s tests -v
```

Windows PowerShell 中先设置 `$env:PYTHONPATH = ".."`，再运行同一条 Python 命令。

管理页和登录逻辑测试：

```sh
node --test tests/test_login.mjs tests/test_management.mjs
```

管理页结构与响应式布局检查位于 `tests/management_layout_checks.cjs`，浏览器测试入口为 `tests/test_catalog_layout.cjs`。

安装了 Playwright 时，还可以运行真实浏览器布局与交互检查：

```sh
node tests/test_catalog_layout.cjs
node tests/test_navigation_hierarchy.cjs
```

通过 `ANIME_BROWSER_EXECUTABLE` 指定已有的 Chromium 浏览器，通过 `ANIME_LAYOUT_OUTPUT` 设置截图和测量结果的保存位置。

`test_navigation_hierarchy.cjs` 使用 `management_hierarchy_host.py` 启动隔离的真实 WebAPI 与临时 JsonStore，检查来源状态、五类设置、22 个模板、保存读回、失败时草稿保留和窄屏目录。通过 `ANIME_TEST_PYTHON` 可指定已安装 aiohttp 的 Python；测试不会连接线上服务或发送群消息。
