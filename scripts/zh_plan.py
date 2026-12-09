"""由「该勾哪几行 + 按钮位置」生成 cua_execute 的动作 JSON。

手工拼坐标最容易犯的错是 y 写错一行——少点一个选项，或者把按钮 y 用在错误的选项数上。
这个脚本只做一件事：把行号换成 y，拼成动作序列，避免手算。

用法：
    # 该勾第 1、3、5 行（从 0 数），按钮在 y=455
    python zh_plan.py --rows 175,223,273,323,373 --picks 0,2,4 --button-y 455

    # 只算一列 y，不生成动作
    python zh_plan.py --calibrate --first-y 183 --pitch 50 --count 5

输出是一段 JSON 数组，直接作为 cua_execute 的 actions 传入。
"""

from __future__ import annotations

import argparse
import json
import sys


def calibrate(first_y: int, pitch: int, count: int) -> list[int]:
    return [first_y + i * pitch for i in range(count)]


def build(rows: list[int], picks: list[int], button_y: int,
          x: int = 390, button_x: int = 671, screenshot: bool = True) -> list[dict]:
    actions: list[dict] = []
    for i in picks:
        actions.append({"type": "click", "x": str(x), "y": str(rows[i])})
    actions.append({"type": "click", "x": str(button_x), "y": str(button_y)})
    if screenshot:
        actions.append({"type": "screenshot", "format": "jpeg", "quality": "82"})
    return actions


def main() -> int:
    ap = argparse.ArgumentParser(description="生成智慧树答题的点击动作序列")
    ap.add_argument("--rows", help="选项各行 y，逗号分隔，如 175,223,273")
    ap.add_argument("--picks", help="要勾的行号（从 0 数），逗号分隔，如 0,2,4")
    ap.add_argument("--button-y", type=int, help="「下一题」/「保存」的 y")
    ap.add_argument("--x", type=int, default=390, help="选项点击 x，默认 390（整行文字区）")
    ap.add_argument("--button-x", type=int, default=671, help="按钮 x，默认 671")
    ap.add_argument("--no-shot", action="store_true", help="不加末尾截图")
    ap.add_argument("--calibrate", action="store_true", help="只按首行 y 和行距推一列 y")
    ap.add_argument("--first-y", type=int, default=183)
    ap.add_argument("--pitch", type=int, default=50)
    ap.add_argument("--count", type=int, default=5)
    args = ap.parse_args()

    if args.calibrate:
        ys = calibrate(args.first_y, args.pitch, args.count)
        print("行 y：" + ", ".join(str(y) for y in ys))
        print(json.dumps(ys))
        return 0

    if not (args.rows and args.picks and args.button_y is not None):
        ap.print_help()
        print("\n[x] 需要 --rows / --picks / --button-y 三个参数")
        return 2

    rows = [int(v) for v in args.rows.split(",") if v.strip()]
    picks = [int(v) for v in args.picks.split(",") if v.strip()]

    bad = [p for p in picks if p < 0 or p >= len(rows)]
    if bad:
        print(f"[x] picks 越界：{bad}，但只有 {len(rows)} 行（行号从 0 数）")
        return 2
    if len(set(picks)) != len(picks):
        print(f"[!] picks 有重复：{picks}，重复点击等于点一次又取消一次，确认一下")

    actions = build(rows, picks, args.button_y, args.x, args.button_x, not args.no_shot)

    print(f"[i] 勾选 {len(picks)} 行：{[rows[p] for p in picks]}")
    print(f"[i] 按钮 y={args.button_y}，共 {len(actions)} 个动作")
    print(json.dumps(actions, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
