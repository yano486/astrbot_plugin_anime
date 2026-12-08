# Glass+ 界面与暗色番组卡片接入计划

**目标：** 将已确认的 Glass+ 管理页和暗色玻璃卡片接入插件，展示可靠的逐集排期信息，验证后推送至 GitHub `ui-blueprint-workbench`。

**设计依据：** 本地选稿 `anime-ui-refresh/fusion/DESIGN.md`、`cards-round-2/GLASS-REFINEMENT.md` 和 `PENDING-IMPLEMENTATION.md`。这些是确认稿参考，不能把离线数据接口或示例投递成功带入生产。

**架构：** 保留现有 AstrBot/独立 WebUI 接口和原生 JS 控件；管理页仅重排真实节点并应用确认样式。Pillow 渲染使用确认的蓝灰与浅青色；逐集信息沿来源、模型、存储传递，在单部通知和每日/每周番组表共同消费。

**约束：**
- 不覆盖旧稿，不提交 main，不连接或修改生产机器人。
- 北京时间在上，日本时间在下；显示时区配置继续决定日期分组和自动表发送时刻；日本跨日保留“次日”。
- 集数编号来自 Bangumi 章节列表；Bangumi 章节日期只作辅助字段，不参与提醒时间、日期分组或当前集数判断。当前集数只在插件自身的可靠排期能够映射到章节编号时显示。
- 剧场版/OVA 只显示日期，不生成虚构时刻或集数。订阅、白名单、消息模板、设置和封面缓存行为保留。
- 不新增运行依赖；版本、静态资源缓存参数同步更新。

## 实施步骤

- [x] 接入真实逐集数据：Bangumi 章节列表进入刷新、合并和存储路径；章节日期不参与提醒和当前集数判断。
- [x] 接入确认管理页：保留字段、控件 ID、事件与接口，完成页面切换、目标隔离、保存重读和失败保留验证。
- [x] 接入暗色卡片：单部通知使用两列固定封面比例、浅青色标签和双时区时间带；番组表使用固定单列布局并保留空星期与日期提醒。
- [x] 联调并自检：Python 全部回归、Node 管理与登录测试、JS 语法和差异检查通过；浏览器布局检查因当前环境缺少 `playwright` 未运行。
- [ ] 完成代码审查，提交并推送 `HEAD:refs/heads/ui-blueprint-workbench`，再核对远端 SHA。

## 验证命令

在插件根目录：`$env:PYTHONPATH = '..'; python -m unittest discover -s tests -v`。

管理页：`node --test tests/test_login.mjs tests/test_management.mjs`。

浏览器：`node tests/test_catalog_layout.cjs`，通过现有 Playwright 环境运行，产物保存到本地任务目录。
