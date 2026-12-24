"""检查界面文案都有英文翻译。加 --list 列出缺少的。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CJK = re.compile(r"[\u4e00-\u9fff]")
en = json.loads((ROOT / "frontend/src/locales/en.json").read_text())
used, bare = set(), []
for path in (ROOT / "frontend/src").rglob("*"):
    if path.suffix not in (".vue", ".js"):
        continue
    text = re.sub(r"<!--.*?-->|/\*.*?\*/|(?<!:)//[^\n]*", "", path.read_text(), flags=re.DOTALL)
    used |= {s for s in re.findall(r"'((?:[^'\\\n]|\\.)*)'", text) if CJK.search(s)}
    left = re.sub(r"'(?:[^'\\\n]|\\.)*'", "", text)
    bare += [f"{path.relative_to(ROOT)}: {line.strip()[:100]}" for line in left.splitlines() if CJK.search(line)]
for path in [*(ROOT / "backend/steamx/web").glob("*.py"), ROOT / "backend/steamx/steam/leetify.py"]:  # 接口直接返回给用户的固定提示
    used |= {s for s in re.findall(r'(?:HTTPException\(\d+, |Leetify\w+\(|"detail": )"([^"]+)"', path.read_text()) if CJK.search(s)}
missing = sorted(used - en.keys())
if "--list" in sys.argv:
    print("\n".join(missing))
elif missing or bare or en.keys() - used:
    print("缺英文：", missing, "\n没走 t()：", bare, "\n多余的翻译：", sorted(en.keys() - used))
    sys.exit(1)
else:
    print(f"界面文案 {len(used)} 条，英文齐全")
