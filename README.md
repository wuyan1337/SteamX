# SteamX

自部署的 Steam 公开动态记录工具：记录目标和好友什么时候玩了什么。开发中，已有采集、命令行和网页。

## 安装

需要一台装了 [Docker](https://docs.docker.com/engine/install/) 的 Linux 服务器或电脑：

```bash
git clone <仓库地址> steamx && cd steamx && ./install.sh
```

装完会显示网址和随机密码。登录后按页面提示换密码、填 Steam API Key、添加要看的人。更新、远程访问、备份等见 [部署教程](docs/部署教程.md)。

## 开发

需要 [uv](https://docs.astral.sh/uv/) 和 Node.js：

```bash
uv sync && (cd frontend && npm ci && npm run build)
uv run steamx serve                    # 采集 + 网页，http://127.0.0.1:8890，数据在 data/
uv run python scripts/demo.py          # 用虚构数据看界面，不访问 Steam
./scripts/check.sh                     # 检查和测试
```

只读取公开数据，不绕过隐私设置。请遵守 [Steam Web API 条款](https://steamcommunity.com/dev/apiterms)和当地法律：条款对获取他人数据有限制，监控他人有合规风险，Key 也可能被停用。本项目与 Valve 无关。

代码采用 MIT 许可证，第三方来源见 THIRD_PARTY_NOTICES.md。
