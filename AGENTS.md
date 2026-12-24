# 开发约定

- 检查：`./scripts/check.sh`。提交信息用简短英文，如 `feat: paginate achievements`，不写长句和中文。不建 GitHub Actions。每步完成后更新 `进度.md` 并本地提交；远端是公开仓库 `wuyan1337/SteamX`，用该账号的 noreply 身份提交；不提交真实账号资料、Key 和服务器信息。开放公网前先问用户。
- 请求失败、资料未公开、程序没在跑都是“未知”，不能记成离线、删除或时长归零。“消失”要连续两次成功读取才成立。
- Key 只放请求头，不进 URL、日志、Git。
- 官方 API 遇 429 整体暂停。社区页面单并发、间隔至少 5 秒，遇 429 或验证页就停。不绕过防护。
- 仓库公开：代码、测试、文档、提交信息里不写真实账号的任何信息（名字、SteamID、游玩时间、案例），测试和截图只用虚构数据。
- 不推断住址、时区、作息、真实身份；只保存监控名单内部的好友连线。
- 数据库迁移只追加，不改已提交的条目。
- 新采集项：在 `steam/api.py` 加接口 → `collector/engine.py` 加任务和间隔 → 用 `tests/test_engine.py` 的假 Steam 覆盖私密、失败、变化三种情况 → 重新看一天的请求量。
- 界面文案一律 `t('中文')`，英文在 `frontend/src/locales/en.json`，检查脚本会查漏译。开发步骤见 `.claude/skills/steamx-dev/SKILL.md`。
