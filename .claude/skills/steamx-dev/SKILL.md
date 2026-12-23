---
name: steamx-dev
description: 开发 SteamX 时使用：加采集项、外部来源、页面或文案，跑检查，看界面效果，发布到本机实例。
---

# SteamX 开发

先读 `AGENTS.md`（红线）和 `docs/接口实测.md`（Steam 接口的真实表现）。

## 常用命令
- 检查：`./scripts/check.sh`
- 看界面：`(cd frontend && npm run build) && uv run python scripts/demo.py`，端口 8891，密码 `demo-password`，数据虚构
- 缺哪些英文：`python3 scripts/check_i18n.py --list`
- 部署或更新：`./install.sh`

## 加一个采集项
1. 官方接口写在 `backend/steamx/steam/api.py`，社区页面写在 `steam/community.py`。看不懂的页面必须抛 `CommunityError`，不能返回空列表。
2. 在 `collector/engine.py` 的 `API_JOBS` 或 `COMMUNITY_JOBS` 加任务，在 `config.py` 加 `target_<任务>` 间隔。旧目标会自动补上新任务。
3. 列表类内容用 `_sync_items`：首次只作基线，连续两次完整读取都没有才算消失。
4. 在 `frontend/src/lib/events.js` 的 `describe` 加文案。
5. 测试覆盖：正常、未公开、请求失败、变化。再看一天的请求量是否超出额度。

## 加一个外部来源
写在 `backend/steamx/providers.py`。先查条款：能否缓存、多久、是否要署名。没有公开接口的网站只在 `ExternalInfo.vue` 放链接。

## 界面
- 所有文案写 `t('中文')`，英文放 `frontend/src/locales/en.json`。
- 正文至少 14px，辅助文字至少 13px。列表用单一表格。状态不能只靠颜色区分。
- 改完用演示数据截图看：桌面浅色、深色、手机宽 390，不能横向溢出。
- 推断出来的内容要写明是推断，未知就写未知。
