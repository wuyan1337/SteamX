#!/bin/sh
# 安装或更新 SteamX：构建并启动容器，最后显示网址和初始密码。可以重复运行，数据会保留。
set -eu
cd "$(dirname "$0")"

if ! docker compose version >/dev/null 2>&1; then
    echo "需要先安装 Docker（带 Compose）：https://docs.docker.com/engine/install/" >&2
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    echo "连不上 Docker。请确认它已启动，或在命令前加 sudo 再试。" >&2
    exit 1
fi

echo "正在构建并启动，第一次需要几分钟……"
if ! docker compose up -d --build --wait --wait-timeout 90; then
    echo "启动失败，最近的日志：" >&2
    docker compose logs --tail 20 >&2
    echo "如果提示端口被占用，换一个再试：echo STEAMX_PORT=8899 >> .env && ./install.sh" >&2
    exit 1
fi

port=$(docker compose port steamx 8890 | sed 's/.*://')
password=$(docker compose exec -T steamx cat /data/initial_password.txt 2>/dev/null || true)
echo
echo "SteamX 已启动：http://127.0.0.1:$port"
if [ -n "$password" ]; then
    echo "初始密码：$password"
else
    echo "密码：你自己设置的那个。忘了就运行 docker compose exec steamx steamx reset-password"
fi
if [ -n "${SSH_CONNECTION:-}" ]; then
    # shellcheck disable=SC2086
    set -- $SSH_CONNECTION
    echo
    echo "这是远程服务器，请先在你自己的电脑上运行下面这行并保持窗口开着，再打开上面的网址："
    echo "  ssh -p $4 -L $port:127.0.0.1:$port $(id -un)@$3"
fi
