#!/bin/sh
# 提交前检查：静态检查和漏译检查、常规测试、24 小时模拟三部分并行，任一失败即失败
cd "$(dirname "$0")/.." || exit 1
uv sync -q || exit 1
SLOW=test_day_with_200_friends_stays_in_budget
{ uv run --no-sync ruff check . && uv run --no-sync python scripts/check_i18n.py; } & a=$!
uv run --no-sync pytest -q -p no:cacheprovider -k "not $SLOW" & b=$!
uv run --no-sync pytest -q -p no:cacheprovider -k "$SLOW" & c=$!
rc=0
for pid in $a $b $c; do wait "$pid" || rc=1; done
exit $rc
