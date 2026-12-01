"""Claude のプランの使用量と、無料 API（cheap-llm）の使用量を見せるデスクトップの小窓。

- Claude：~/.claude/usage_widget/plan.json（Claude Code のステータスラインから bridge.mjs が書く）
- 無料 API：cheap-llm-mcp の usage.jsonl（場所は config.json の cheap_llm_usage。空なら、となりのフォルダの cheap-llm-mcp）
- 20% / 40% / 60% / 80% / 95% を超えたら Windows の通知を出す（同じ区切りは、リセットまで1回だけ）

起動：start.vbs をダブルクリック
ふつうの窓と同じ動き。右上のボタン：「固定」＝いつも手前、「裏へ」＝1回だけいちばん裏へ、「－」＝最小化。
窓はドラッグで動かせる。右クリックでも同じ操作ができる。
"""
from __future__ import annotations

import ctypes
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

HOME = Path.home()
DIR = HOME / ".claude" / "usage_widget"
PLAN = DIR / "plan.json"
STATE = DIR / "widget_state.json"
CONFIG = Path(__file__).with_name("config.json")
DEFAULT_USAGE = Path(__file__).resolve().parent.parent / "cheap-llm-mcp" / "usage.jsonl"

DEFAULT_CONFIG = {
    "thresholds": [20, 40, 60, 80, 95],
    # 無料枠の上限。per_day＝1日の回数、per_minute＝1分あたりの回数。
    # Groq は返事に本当の上限と残りが付くので、それを優先する。Gemini・NVIDIA は教えてくれないので目安
    "limits": {
        "groq": {"per_day": 1000},
        "gemini": {"per_day": 1000, "per_minute": 15},
        "nvidia": {"per_minute": 40},
    },
    "refresh_seconds": 30,
    "cheap_llm_usage": "",  # cheap-llm-mcp の usage.jsonl の場所（空ならとなりのフォルダ）
}

# 色
BG = QColor(18, 20, 28, 238)
EDGE = QColor(255, 255, 255, 30)
INK = QColor(236, 239, 245)
INK2 = QColor(146, 154, 172)
TRACK = QColor(255, 255, 255, 24)
OK = QColor(64, 214, 178)
MID = QColor(255, 190, 80)
HIGH = QColor(255, 92, 92)
API_COLORS = {"groq": QColor(255, 125, 70), "gemini": QColor(110, 160, 255), "nvidia": QColor(120, 200, 90)}
API_NAMES = {"groq": "Groq", "gemini": "Gemini", "nvidia": "NVIDIA"}
FONT = "Yu Gothic UI"

# Windows の窓の重なり順をいじる（いちばん裏に置く）
user32 = ctypes.windll.user32
HWND_BOTTOM = 1
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010  # 大きさ・位置を変えず、選択状態にもしない


def fg_is_desktop() -> bool:
    """いま前に出ているのがデスクトップ（「デスクトップを表示」のあと）か"""
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(user32.GetForegroundWindow(), buf, 64)
    return buf.value in ("Progman", "WorkerW")


def level_color(p: float) -> QColor:
    return OK if p < 60 else MID if p < 80 else HIGH


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def human_left(sec: float) -> str:
    if sec <= 0:
        return "リセット済み"
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    if h >= 24:
        return f"あと{h // 24}日{h % 24}時間"
    return f"あと{h}時間{m}分" if h else f"あと{m}分"


def read_plan():
    d = load_json(PLAN, None)
    if not d:
        return None
    rl = d.get("rate_limits") or {}
    out = {"updated": datetime.fromisoformat(d["t"].replace("Z", "+00:00")).timestamp()}
    for key in ("five_hour", "seven_day"):
        x = rl.get(key) or {}
        if x.get("used_percentage") is not None:
            out[key] = {"pct": float(x["used_percentage"]), "resets_at": float(x.get("resets_at") or 0)}
    return out


def read_api(cfg):
    """API ごとに、今日（日本時間）の回数・直近1分の回数・上限・残り（わかるものだけ）"""
    USAGE = Path(cfg.get("cheap_llm_usage") or DEFAULT_USAGE)
    now = time.time()
    today = datetime.now().date()
    stats = {}
    for k in API_NAMES:
        lim = cfg["limits"].get(k, {})
        stats[k] = {"today": 0, "fail": 0, "minute": 0, "per_day": lim.get("per_day"), "per_minute": lim.get("per_minute"), "remaining": None}
    if USAGE.exists():
        for line in USAGE.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                r = json.loads(line)
                t = datetime.fromisoformat(r["t"].replace("Z", "+00:00")).astimezone()
            except Exception:
                continue
            s = stats.get(r.get("provider"))
            if s is None:
                continue
            if t.date() == today:
                s["today"] += 1
                if r.get("ok") is False:
                    s["fail"] += 1
            if now - t.timestamp() < 60:
                s["minute"] += 1
            lim = r.get("limits")
            if lim and lim.get("limit_requests"):
                s["per_day"] = lim["limit_requests"]
                s["remaining"] = lim["remaining_requests"]
    for s in stats.values():
        if s["per_day"]:
            # 1日の上限があるものは、1日の割合で見る（残りがわかればそれを使う）
            used = s["per_day"] - s["remaining"] if s["remaining"] is not None else s["today"]
            s["mode"], s["used"], s["limit"] = "day", used, s["per_day"]
        elif s["per_minute"]:
            # 1分あたりの上限しかないもの（NVIDIA）は、直近1分の割合で見る
            s["mode"], s["used"], s["limit"] = "minute", s["minute"], s["per_minute"]
        else:
            s["mode"], s["used"], s["limit"] = "none", s["today"], None
        s["pct"] = 100 * s["used"] / s["limit"] if s["limit"] else 0
    return stats


def make_icon(color: QColor) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(18, 20, 28))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    p.setBrush(color)
    for i, h in enumerate((22, 36, 48)):
        p.drawRoundedRect(QRectF(12 + i * 15, 54 - h, 10, h), 3, 3)
    p.end()
    return QIcon(pm)


class Widget(QWidget):
    W = 248
    PAD = 14

    def __init__(self):
        super().__init__()
        self.cfg = {**DEFAULT_CONFIG, **load_json(CONFIG, {})}
        self.state = load_json(STATE, {"notified": {}, "pos": None})
        # 前の版の設定（layer / on_top）は使わない。最初はふつうの窓
        self.state.setdefault("pinned", False)
        for k in ("layer", "on_top"):
            self.state.pop(k, None)
        self.plan = None
        self.api = {}
        self.drag: QPoint | None = None
        self.buttons: dict[str, QRectF] = {}
        self.hover: str | None = None
        self.setWindowTitle("使用量")
        self.setWindowIcon(make_icon(OK))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.apply_flags()
        self.H = self.calc_height()
        self.resize(self.W, self.H)
        if self.state.get("pos"):
            self.move(*self.state["pos"])
        else:
            g = QApplication.primaryScreen().availableGeometry()
            self.move(g.right() - self.W - 20, g.bottom() - self.H - 20)

        self.tray = QSystemTrayIcon(make_icon(OK), self)
        self.tray.setToolTip("使用量")
        self.tray.activated.connect(lambda *_: self.show_again())
        self.tray.setContextMenu(self.build_menu())
        self.tray.show()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(self.cfg["refresh_seconds"] * 1000)
        self.refresh()

    def calc_height(self):
        return 36 + 18 + 2 * 34 + 14 + 22 + 3 * 32 + 6

    # ---- 窓の操作（ふつうの窓と同じ動き） ----
    # タスクバーにボタンが出る・Alt+Tab で選べる・クリックで前に出る・ほかの窓の後ろに隠れる・「－」で最小化
    # 「固定」を押している間だけ、いつも手前。「裏へ」は押したときに1回だけ、いちばん裏へ送る
    def apply_flags(self):
        f = Qt.Window | Qt.FramelessWindowHint
        if self.state.get("pinned"):
            f |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(f)

    def allow_minimize(self):
        # 枠のない窓でも、タスクバーのボタンで最小化・元に戻すができるようにする
        GWL_STYLE, WS_MINIMIZEBOX, WS_SYSMENU = -16, 0x00020000, 0x00080000
        h = int(self.winId())
        user32.SetWindowLongW(h, GWL_STYLE, user32.GetWindowLongW(h, GWL_STYLE) | WS_MINIMIZEBOX | WS_SYSMENU)

    def set_pinned(self, on):
        self.state["pinned"] = on
        self.save_state()
        self.apply_flags()
        self.show()
        self.allow_minimize()
        self.tray.setContextMenu(self.build_menu())

    def send_back(self):
        """いちばん裏へ1回だけ送る（クリックすればまた前に出る）"""
        if self.state.get("pinned"):
            self.set_pinned(False)
        user32.SetWindowPos(int(self.winId()), HWND_BOTTOM, 0, 0, 0, 0, SWP_FLAGS)

    def show_again(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def build_menu(self):
        m = QMenu()
        pin = QAction("いつも手前に固定", m, checkable=True, checked=bool(self.state.get("pinned")))
        pin.triggered.connect(self.set_pinned)
        items = [("前に出す", self.show_again), ("更新", self.refresh), None, ("いちばん裏へ送る", self.send_back), ("最小化", self.showMinimized)]
        for it in items:
            if it is None:
                m.addAction(pin)
                continue
            a = QAction(it[0], m)
            a.triggered.connect(it[1])
            m.addAction(a)
        m.addSeparator()
        q = QAction("終了", m)
        q.triggered.connect(QApplication.quit)
        m.addAction(q)
        return m

    def contextMenuEvent(self, e):
        self.build_menu().exec(e.globalPos())

    def hit(self, pos):
        return next((k for k, r in self.buttons.items() if r.contains(QPointF(pos))), None)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        b = self.hit(e.position())
        if b == "pin":
            self.set_pinned(not self.state.get("pinned"))
        elif b == "back":
            self.send_back()
        elif b == "min":
            self.showMinimized()
        else:
            self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)
        else:
            h = self.hit(e.position())
            if h != self.hover:
                self.hover = h
                self.setCursor(Qt.PointingHandCursor if h else Qt.ArrowCursor)
                self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag is not None:
            self.drag = None
            self.state["pos"] = [self.x(), self.y()]
            self.save_state()

    def save_state(self):
        DIR.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")

    # ---- データと通知 ----
    def refresh(self):
        self.plan = read_plan()
        self.api = read_api(self.cfg)
        self.notify()
        worst = max([v["pct"] for k, v in (self.plan or {}).items() if k != "updated"] + [0])
        self.tray.setIcon(make_icon(level_color(worst)))
        self.update()

    def notify(self):
        checks = []
        if self.plan:
            for key, label in (("five_hour", "Claude 5時間"), ("seven_day", "Claude 1週間")):
                if key in self.plan:
                    v = self.plan[key]
                    checks.append((f"{key}:{int(v['resets_at'])}", label, v["pct"], human_left(v["resets_at"] - time.time()) + "でリセット"))
        day = datetime.now().strftime("%Y-%m-%d")
        for k, v in self.api.items():
            # 1分あたりの上限は、すぐ戻るので通知しない
            if v["mode"] == "day":
                checks.append((f"{k}:{day}", f"{API_NAMES[k]}（今日）", v["pct"], f"{v['used']} / {v['limit']} 回"))
        notified = self.state.setdefault("notified", {})
        changed = False
        for wid, label, pct, detail in checks:
            done = set(notified.get(wid, []))
            crossed = [t for t in self.cfg["thresholds"] if pct >= t and t not in done]
            if crossed:
                top = max(crossed)  # 一度に何段も超えたときは、いちばん上だけ知らせる
                icon = QSystemTrayIcon.Warning if top >= 80 else QSystemTrayIcon.Information
                self.tray.showMessage(f"{label} が {top}% を超えました", f"いま {pct:.0f}%・{detail}", icon, 8000)
                notified[wid] = sorted(done | set(crossed))
                changed = True
        if len(notified) > 40:
            for k in list(notified)[:-40]:
                notified.pop(k)
        if changed:
            self.save_state()

    # ---- 描く ----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, P = self.W, self.PAD
        path = QPainterPath()
        path.addRoundedRect(QRectF(0.5, 0.5, W - 1, self.H - 1), 14, 14)
        p.fillPath(path, BG)
        p.setPen(QPen(EDGE, 1))
        p.drawPath(path)

        # 見出しとボタン
        y = 24
        self.text(p, P, y, "Claude", 10, INK, bold=True)
        bx = W - P - 20
        self.button(p, "min", QRectF(bx, y - 14, 20, 18), "－")
        bx -= 4 + 34
        self.button(p, "back", QRectF(bx, y - 14, 34, 18), "裏へ")
        bx -= 4 + 34
        self.button(p, "pin", QRectF(bx, y - 14, 34, 18), "固定", active=bool(self.state.get("pinned")))
        if self.plan and self.plan.get("updated"):
            ago = time.time() - self.plan["updated"]
            s = "今" if ago < 60 else f"{int(ago // 60)}分前" if ago < 3600 else f"{int(ago // 3600)}時間前"
            self.text(p, P + 58, y, f"更新 {s}", 8, INK2 if ago < 1800 else MID)

        y = 54
        if not self.plan or ("five_hour" not in self.plan and "seven_day" not in self.plan):
            self.text(p, P, y, "まだ数字がありません。\nClaude Code を開くと届きます。", 9, INK2)
            y += 2 * 34
        else:
            for key, label in (("five_hour", "5時間"), ("seven_day", "1週間")):
                v = self.plan.get(key)
                if v:
                    self.bar_row(p, y, label, f"{v['pct']:.0f}%", human_left(v["resets_at"] - time.time()), v["pct"], level_color(v["pct"]), ticks=True)
                y += 34

        p.setPen(QPen(EDGE, 1))
        p.drawLine(P, y - 8, W - P, y - 8)

        y += 14
        self.text(p, P, y, "無料 API", 10, INK, bold=True)
        total = sum(v["today"] for v in self.api.values())
        fails = sum(v["fail"] for v in self.api.values())
        self.text(p, W - P, y, f"今日 {total}回" + (f"・失敗 {fails}" if fails else ""), 8, INK2, align=Qt.AlignRight)
        y += 26
        for k in API_NAMES:
            v = self.api.get(k)
            if not v:
                continue
            if v["mode"] == "day":
                right = f"{v['used']}/{v['limit']}" + ("" if v["remaining"] is not None else " 目安")
                sub = f"1日・残り {v['remaining']}" if v["remaining"] is not None else "1日"
            elif v["mode"] == "minute":
                right = f"{v['used']}/{v['limit']}"
                sub = f"1分・今日 {v['today']}回"
            else:
                right, sub = f"{v['today']}回", "今日"
            col = level_color(v["pct"]) if v["pct"] >= 60 else API_COLORS[k]
            self.bar_row(p, y, API_NAMES[k], right, sub, v["pct"], col, dot=API_COLORS[k])
            y += 32

    def text(self, p, x, y, s, size, color, bold=False, align=Qt.AlignLeft):
        f = QFont(FONT, size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(color)
        for j, line in enumerate(s.split("\n")):
            w = p.fontMetrics().horizontalAdvance(line)
            xx = x - w if align == Qt.AlignRight else x - w / 2 if align == Qt.AlignHCenter else x
            p.drawText(QPointF(xx, y + j * (size + 7)), line)

    def button(self, p, key, r: QRectF, label, active=False):
        self.buttons[key] = r
        bg = QColor(255, 255, 255, 46 if self.hover == key else 22)
        if active:
            bg = QColor(OK.red(), OK.green(), OK.blue(), 70 if self.hover == key else 46)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 9, 9)
        self.text(p, r.center().x(), r.center().y() + 4, label, 8, INK, align=Qt.AlignHCenter)

    def bar_row(self, p, y, label, right, sub, pct, color, ticks=False, dot=None):
        W, P = self.W, self.PAD
        x0 = P
        if dot is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(dot)
            p.drawEllipse(QPointF(P + 3, y - 4), 3, 3)
            x0 = P + 12
        self.text(p, x0, y, label, 9, INK)
        lw = QFont(FONT, 9)
        p.setFont(lw)
        sx = x0 + p.fontMetrics().horizontalAdvance(label) + 6
        self.text(p, sx, y, sub, 8, INK2)
        self.text(p, W - P, y, right, 10 if ticks else 9, INK, bold=ticks, align=Qt.AlignRight)
        bx, bw, by, bh = P, W - 2 * P, y + 7, 5
        p.setPen(Qt.NoPen)
        p.setBrush(TRACK)
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 2.5, 2.5)
        if pct > 0:
            p.setBrush(color)
            p.drawRoundedRect(QRectF(bx, by, max(bw * min(pct, 100) / 100, bh), bh), 2.5, 2.5)
        if ticks:
            # 通知の区切りの目盛り
            p.setBrush(QColor(255, 255, 255, 90))
            for t in self.cfg["thresholds"]:
                p.drawRect(QRectF(bx + bw * t / 100 - 0.5, by - 2, 1, bh + 4))


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    w = Widget()
    w.show()
    w.allow_minimize()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
