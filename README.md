# SteamX

自部署的 Steam 公开动态记录工具：记录目标和好友什么时候玩了什么。开发中，目前只有采集核心和命令行，还没有网页。

```bash
cp .env.example .env && chmod 600 .env   # 填入 STEAM_API_KEY
uv sync
uv run steamx check <主页链接>   # 看这个账号能读到哪些公开数据
uv run steamx add <主页链接>     # 添加目标，好友会自动加入
(cd frontend && npm ci && npm run build)
uv run steamx serve              # 采集 + 网页，http://127.0.0.1:8890
uv run steamx run                # 只采集，不开网页
uv run steamx status
```

只读取公开数据，不绕过隐私设置。请遵守 [Steam Web API 条款](https://steamcommunity.com/dev/apiterms)和当地法律：条款对获取他人数据有限制，监控他人有合规风险，Key 也可能被停用。本项目与 Valve 无关。

代码采用 MIT 许可证，第三方来源见 THIRD_PARTY_NOTICES.md。

首次启动会生成登录密码，写在 `data/initial_password.txt`；在“设置”里改密码后该文件自动删除。网页默认只监听本机。
