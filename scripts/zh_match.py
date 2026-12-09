"""选项文字归一化匹配：把「答案文字」映射成「该勾第几行」。

智慧树的选项顺序是随机排列的，只能按文字比。但直接比字符串经常失败——
全角括号、顿号、多余空格、"正确/对"这种同义说法都会卡住。这个脚本先把文字归一化，
再按「完全相同 → 互相包含 → 近似度」三级降级匹配，最后给出该勾的行号和字母。

用法：
    python zh_match.py --spec question.json
    echo '{...}' | python zh_match.py

question.json：
    {
      "stem": "题干（可选，只用于回显）",
      "options": ["A. 选项一", "B. 选项二", "C. 选项三"],
      "answers": ["选项二", "选项三"]
    }

输出（JSON）：
    {"stem": "...", "options": [...], "picks": [1,2], "letters": ["B","C"],
     "unmatched": [], "how": ["prefix","prefix"]}

退出码：0 全部命中；1 有答案匹配不上（看到 UNMATCHED 就停下核题库，别猜）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher

# 判断题的常见同义说法
TRUE_WORDS = {"对", "正确", "√", "是", "t", "true", "yes", "y"}
FALSE_WORDS = {"错", "错误", "×", "否", "f", "false", "no", "n"}

# 归一化时去掉的字符：空白、常见标点、括号
_DROP = re.compile(r"[\s\u3000。，、；：？！“”‘’（）【】《》…—·,.．;:?!\"'()\[\]<>/\\|_\-+*#　]")
# 选项前缀："A." "A、" "A)" "（A）"
_PREFIX = re.compile(r"^\s*[（(]?[A-Za-z][)）]?\s*[.．、,，:：)）]\s*")


def strip_prefix(s: str) -> str:
    return _PREFIX.sub("", s.strip(), count=1)


def normalize(s: str) -> str:
    """全角转半角 → 去前缀 → 去空白标点 → 小写。"""
    s = unicodedata.normalize("NFKC", str(s))
    s = strip_prefix(s)
    s = _DROP.sub("", s)
    return s.lower()


def canon_bool(s: str) -> str | None:
    """把判断题的各种写法收敛成 对 / 错。"""
    n = normalize(s)
    if n in TRUE_WORDS:
        return "对"
    if n in FALSE_WORDS:
        return "错"
    return None


def best_candidate(target: str, options: list[str]) -> tuple[int, float]:
    # 初值必须是 -1，不能用 0.0：完全不像的两句话相似度正好是 0，
    # 用 0 当初始值会让"最接近"永远返回 None，报错时看不出该往哪改。
    best_i, best_r = -1, -1.0
    for i, o in enumerate(options):
        r = SequenceMatcher(None, target, o).ratio()
        if r > best_r:
            best_i, best_r = i, r
    return best_i, best_r


def match_one(answer: str, options: list[str]) -> tuple[int, str]:
    """返回 (行号, 匹配方式)；行号 -1 表示没命中。"""
    a_raw = answer
    a = normalize(a_raw)
    if not a:
        return -1, "empty"

    # 判断题先收敛
    a_bool = canon_bool(a_raw)
    if a_bool:
        for i, o in enumerate(options):
            if canon_bool(o) == a_bool:
                return i, "bool"

    normed = [normalize(o) for o in options]

    # 1) 完全相同
    for i, o in enumerate(normed):
        if o == a:
            return i, "exact"

    # 2) 互相包含（答案比选项短，或反过来）
    for i, o in enumerate(normed):
        if o and (a in o or o in a):
            return i, "contains"

    # 3) 近似度兜底，阈值压高，宁可不中也不乱中
    i, ratio = best_candidate(a, normed)
    if i >= 0 and ratio >= 0.86:
        return i, f"fuzzy:{ratio:.2f}"

    return -1, "unmatched"


def run(spec: dict) -> dict:
    options = [str(o) for o in spec.get("options", [])]
    answers = [str(a) for a in spec.get("answers", [])]
    picks: list[int] = []
    how: list[str] = []
    unmatched: list[dict] = []

    for a in answers:
        idx, way = match_one(a, options)
        if idx >= 0:
            if idx not in picks:
                picks.append(idx)
                how.append(way)
        else:
            cand_i, ratio = best_candidate(normalize(a), [normalize(o) for o in options])
            unmatched.append({
                "answer": a,
                "closest": options[cand_i] if cand_i >= 0 else None,
                "ratio": round(ratio, 3),
            })

    picks.sort()
    letters = [chr(ord("A") + i) for i in picks]
    return {
        "stem": spec.get("stem", ""),
        "options": options,
        "picks": picks,
        "letters": letters,
        "unmatched": unmatched,
        "how": how,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="选项文字归一化匹配")
    ap.add_argument("--spec", help="题目 JSON 文件；不给则从 stdin 读")
    ap.add_argument("--quiet", action="store_true", help="只输出 JSON")
    args = ap.parse_args()

    raw = open(args.spec, encoding="utf-8").read() if args.spec else sys.stdin.read()
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[x] JSON 解析失败：{e}")
        return 2

    r = run(spec)

    if not args.quiet:
        print(f"题干：{r['stem'] or '(未提供)'}")
        for i, o in enumerate(r["options"]):
            mark = "●" if i in r["picks"] else "○"
            # 选项原文常自带 "A. " 前缀，显示时去掉，否则会出现 "A. A. xxx"
            print(f"  {mark} {chr(ord('A') + i)}. {strip_prefix(o)}")
        print(f"→ 勾选行：{r['picks']}  字母：{r['letters']}  匹配方式：{r['how']}")
        if r["unmatched"]:
            print(f"[x] {len(r['unmatched'])} 条答案在选项里找不到，停下核题库：")
            for u in r["unmatched"]:
                print(f"    - 「{u['answer']}」  最接近：{u['closest']}  相似度 {u['ratio']}")

    print(json.dumps(r, ensure_ascii=False))
    return 1 if r["unmatched"] else 0


if __name__ == "__main__":
    sys.exit(main())
