# SteamX

[English](README.en.md)

记录 Steam 目标和好友什么时候玩了什么、玩了多久、可能和谁一起玩。装在自己的服务器上，用网页查看，只有你能登录。

![动态](docs/images/feed.png)

- **动态和时间线**：上下线、游戏、CS2 战绩、游戏库和愿望单增减、主页装扮、成就、徽章、好友和群组增减、留言、截图、作品、指南、评测、资料和封禁变化。
- **CS2 比赛和队友（可选）**：填自己的 Leetify Key 后，显示最近约 100 场的比分、段位、K/D/A、ADR，以及常同队的人。数据来自 Leetify，只临时缓存，不存库。
- **隐身也能看出来**：对方显示离线但游戏时长在涨时，推断大概什么时候玩了多久，并标明是推断。
- **和谁玩**：按同房间、同服务器、开始结束时间判断，分成“很可能”“可能”“线索”。
- **好友的完整资料**：打开好友页面时才读他的等级、成就、CS2、愿望单、截图、群组等，半小时内不重复读。
- **好友关系图**：看好友之间谁认识谁，也能给人加备注和标签。
- **统计**：7、30、90 天的每日时长、游戏排行、和好友对比。
- **其他网站**：一键打开 CSRep、CSStats、Leetify、FACEIT Finder 等网站上的资料。
- 可以看多个目标，一次显示一个；中英文，浅色深色，手机可用；每天自动备份。

| 统计 | 关系图 |
|---|---|
| ![统计](docs/images/stats.png) | ![关系图](docs/images/graph.png) |

截图里都是虚构数据。

## 安装

### Linux

先装好 [Docker](https://docs.docker.com/engine/install/)，然后运行：

```bash
git clone https://github.com/wuyan1337/SteamX.git steamx
cd steamx
./install.sh
```

装完会显示网址和随机密码。更新：`git pull && ./install.sh`。

### Windows

先装好 [Git](https://git-scm.com/download/win) 和 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，打开 Docker Desktop 等它启动完，再在 PowerShell 里逐行运行：

```powershell
git clone https://github.com/wuyan1337/SteamX.git steamx
cd steamx
docker compose up -d --build --wait
docker compose exec steamx cat /data/initial_password.txt
```

最后一行显示的是初始密码，网址是 http://127.0.0.1:8890 。更新时在 `steamx` 目录里运行：

```powershell
git pull
docker compose up -d --build --wait
```

电脑关机、睡眠或退出 Docker Desktop 时不会记录。想一直记录，就关掉自动睡眠，并在 Docker Desktop 设置里打开开机启动。

### 装好之后

登录后按页面提示换密码、填 Steam API Key、添加要看的人。远程访问、备份、忘记密码等见 [部署教程](docs/部署教程.md)。

## 使用前请知道

- 只读取公开数据，不登录对方账号，不绕过隐私设置。对方没公开的内容会显示“未公开”，看不到。
- 装好之后才开始记录，看不到以前的在线情况。
- 请遵守 [Steam Web API 条款](https://steamcommunity.com/dev/apiterms)和当地法律。条款对获取他人数据有限制，监控他人有合规风险，Key 也可能被停用。请不要用来骚扰或跟踪别人。
- 本项目与 Valve 无关。

## 开发

需要 [uv](https://docs.astral.sh/uv/) 和 Node.js。不用 Docker 直接运行只支持 Linux，Windows 请在 [WSL](https://learn.microsoft.com/windows/wsl/install) 里开发：

```bash
uv sync && (cd frontend && npm ci && npm run build)
uv run python scripts/demo.py          # 用虚构数据看界面，不访问 Steam
uv run steamx serve                    # 采集 + 网页，http://127.0.0.1:8890，数据在 data/
./scripts/check.sh                     # 检查和测试
```

代码采用 [MIT 许可证](LICENSE)，第三方来源见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
