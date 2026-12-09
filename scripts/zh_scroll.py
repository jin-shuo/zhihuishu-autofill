"""真实滚轮滚动：把整道题钉进一屏，之后不再碰滚动。

为什么不用键盘 PageDown：键盘翻页是平滑滚动动画，自动化里"连发动作 + 截图"会抓到动画
中间态，坐标全错。Win32 的鼠标滚轮事件是离散的、无动画，落位干净。

用法：
    python zh_scroll.py --window Edge --ticks 3          # 向下滚 3 格（每格 120）
    python zh_scroll.py --window Edge --home --ticks 3   # 先 Home 回顶再滚
    python zh_scroll.py --probe                          # 只报窗口位置，不滚

依赖：Windows + Python 3.9+，只用 ctypes，无需安装任何包。
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import sys
import time

user32 = ctypes.windll.user32
try:
    user32.SetProcessDPIAware()
except Exception:  # pragma: no cover - 老系统没有这个函数
    pass

MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
VK_HOME = 0x24
SW_RESTORE = 9


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint), ("flags", ctypes.c_uint),
                ("showCmd", ctypes.c_uint), ("ptMinPosition", POINT),
                ("ptMaxPosition", POINT), ("rcNormalPosition", RECT)]


def _norm(s: str) -> str:
    """去掉零宽字符与不换行空格——Edge 标题里夹着 U+200B，直接匹配会失败。"""
    for ch in ("\u200b", "\u200c", "\u200d", "\ufeff", "\xa0"):
        s = s.replace(ch, "")
    return s.strip().lower()


def list_windows(min_size: int = 300) -> list[dict]:
    out: list[dict] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if not title.strip():
            return True
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if user32.IsIconic(hwnd):
            # 最小化窗口的 GetWindowRect 返回 (-32000,-32000,...)，尺寸不到 200 像素，
            # 会被尺寸过滤整个丢掉——现象是「浏览器明明开着，脚本却报找不到窗口」。
            # 改用窗口还原后的位置来判断尺寸。
            plc = WINDOWPLACEMENT()
            plc.length = ctypes.sizeof(WINDOWPLACEMENT)
            if user32.GetWindowPlacement(hwnd, ctypes.byref(plc)):
                nr = plc.rcNormalPosition
                w, h = nr.right - nr.left, nr.bottom - nr.top
        if w < min_size or h < min_size:
            return True
        out.append({"hwnd": hwnd, "title": title,
                    "rect": (r.left, r.top, r.right, r.bottom), "w": w, "h": h})
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def find_window(keyword: str = "Edge", min_size: int = 300) -> int | None:
    kw = _norm(keyword)
    cands = [w for w in list_windows(min_size) if kw in _norm(w["title"])]
    if not cands:
        return None
    cands.sort(key=lambda w: -(w["w"] * w["h"]))
    return cands[0]["hwnd"]


def activate(hwnd: int) -> bool:
    """强制置前。Windows 有前台锁定，AttachThreadInput 比裸调用可靠得多。"""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.25)
    if user32.GetForegroundWindow() == hwnd:
        return True

    fg = user32.GetForegroundWindow()
    tid_fg = user32.GetWindowThreadProcessId(fg, None)
    tid_self = ctypes.windll.kernel32.GetCurrentThreadId()
    attached = False
    if tid_fg and tid_fg != tid_self:
        attached = bool(user32.AttachThreadInput(tid_fg, tid_self, True))
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if attached:
        user32.AttachThreadInput(tid_fg, tid_self, False)
    time.sleep(0.25)
    return user32.GetForegroundWindow() == hwnd


def wheel(ticks: int, direction: str = "down", pause: float = 0.12) -> None:
    """在光标处发滚轮事件。ticks 为格数，一格 120。"""
    delta = -120 if direction == "down" else 120
    for _ in range(abs(ticks)):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
        time.sleep(pause)


def press_home() -> None:
    user32.keybd_event(VK_HOME, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(VK_HOME, 0, KEYEVENTF_KEYUP, 0)


def main() -> int:
    ap = argparse.ArgumentParser(description="真实滚轮滚动，把整题钉进一屏")
    ap.add_argument("--window", default="Edge", help="窗口标题关键词，默认 Edge")
    ap.add_argument("--ticks", type=int, default=3, help="滚轮格数，一格 120px，默认 3")
    ap.add_argument("--direction", choices=["down", "up"], default="down")
    ap.add_argument("--home", action="store_true", help="先按 Home 回顶部再滚")
    ap.add_argument("--probe", action="store_true", help="只报窗口位置，不滚动")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划动作")
    args = ap.parse_args()

    hwnd = find_window(args.window)
    if not hwnd:
        print(f"[x] 没找到标题含「{args.window}」的窗口，先确认浏览器开着")
        others = [w["title"] for w in list_windows(300)][:10]
        if others:
            print("[i] 当前可见窗口：" + " | ".join(others))
        return 2

    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    if user32.IsIconic(hwnd):
        # 最小化时 GetWindowRect 是 (-32000,...) 这种占位值，报出来会让人以为算错了
        plc = WINDOWPLACEMENT()
        plc.length = ctypes.sizeof(WINDOWPLACEMENT)
        if user32.GetWindowPlacement(hwnd, ctypes.byref(plc)):
            r = plc.rcNormalPosition
        print("[i] 窗口处于最小化状态，下面是还原后的位置")
    print(f"[i] 窗口矩形 left={r.left} top={r.top} right={r.right} bottom={r.bottom}")

    if args.probe:
        print("[i] --probe 只报告，不动作")
        return 0

    if not activate(hwnd):
        print("[!] 置前没成功，可能被别的窗口锁住；仍会尝试滚动")
    # 最小化窗口在置前时会还原，矩形会变，所以重新取一次
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    if r.right <= r.left or r.bottom <= r.top:
        print("[x] 窗口矩形取不到，可能还是最小化状态")
        return 2
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    plan = f"光标({cx},{cy}) -> "
    plan += "Home -> " if args.home else ""
    plan += f"滚轮 {args.direction} {args.ticks} 格"
    if args.dry_run:
        print("[i] 计划：" + plan)
        return 0

    user32.SetCursorPos(cx, cy)
    time.sleep(0.12)

    if args.home:
        press_home()
        time.sleep(0.35)
    wheel(args.ticks, args.direction)
    time.sleep(0.3)

    print("[✓] 已执行：" + plan)
    print("[i] 现在截一张图读坐标，之后整章不要再发任何滚动动作")
    return 0


if __name__ == "__main__":
    sys.exit(main())
