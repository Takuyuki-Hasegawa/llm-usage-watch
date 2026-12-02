"""Claude のプランの使用量と、無料 API（cheap-llm）の使用量を見せるデスクトップの小窓。

- Claude：~/.claude/usage_widget/plan.json（Claude Code のステータスラインから bridge.mjs が書く）
- 無料 API：cheap-llm-mcp の usage.jsonl（場所は config.json の cheap_llm_usage。空なら、となりのフォルダの cheap-llm-mcp）
- 20% / 40% / 60% / 80% / 95% を超えたら Windows の通知を出す（同じ区切りは、リセットまで1回だけ）

起動：start.vbs をダブルクリック
ふつうの窓と同じ動き。右上のボタン：「固定」＝いつも手前、「裏へ」＝1回だけいちばん裏へ、「－」＝最小化。
右クリックで、言葉（日本語 / English）と、色のテーマを切り替えられる。
"""
from __future__ import annotations

import ctypes
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

HOME = Path.home()
DIR = HOME / ".claude" / "usage_widget"
PLAN = DIR / "plan.json"
STATE = DIR / "widget_state.json"
CONFIG = Path(__file__).with_name("config.json")
# cheap-llm-mcp の記録。config.json の cheap_llm_usage で変えられる（空なら、となりのフォルダの cheap-llm-mcp を見る）
DEFAULT_USAGE = Path(__file__).resolve().parent.parent / "cheap-llm-mcp" / "usage.jsonl"

DEFAULT_CONFIG = {
    "thresholds": [20, 40, 60, 80, 95],
    # 無料枠の上限。per_day＝1日の回数、per_minute＝1分あたりの回数。
    # Groq は返事に本当の上限と残りが付くので、それを優先する。Gemini・NVIDIA は教えてくれないので目安
    "limits": {
        "groq": {"per_day": 1000},
        "gemini": {"per_day": 1000, "per_minute": 15},
        "nvidia": {"per_minute": 40},
        # 画像を作る cheap_image_generate。無料枠は1日 1万 Neuron で、FLUX.1 schnell なら合計 250 ステップほど（1枚 6〜8 ステップ）
        "cloudflare": {"steps_per_day": 250},
    },
    "refresh_seconds": 30,
    "cheap_llm_usage": "",
}

API_NAMES = {"groq": "Groq", "gemini": "Gemini", "nvidia": "NVIDIA", "cloudflare": "Cloudflare"}


def c(hex_: str, a: int = 255) -> QColor:
    q = QColor(hex_)
    q.setAlpha(a)
    return q


# ---- 色のテーマ ----
# bg2 があると上から下へのグラデーション。radius は角の丸み、bar は棒の太さ、glow は棒の光
THEMES = {
    "midnight": {
        "name": {"ja": "ミッドナイト", "en": "Midnight"},
        "bg": c("#12141c", 238), "bg2": None, "edge": c("#ffffff", 30), "ink": c("#eceff5"), "ink2": c("#929aac"),
        "track": c("#ffffff", 24), "ok": c("#40d6b2"), "mid": c("#ffbe50"), "high": c("#ff5c5c"),
        "api": {"groq": c("#ff7d46"), "gemini": c("#6ea0ff"), "nvidia": c("#78c85a"), "cloudflare": c("#f6b04b")},
        "radius": 14, "bar": 5, "glow": False, "font": "Yu Gothic UI",
    },
    "light": {
        "name": {"ja": "ライト", "en": "Light"},
        "bg": c("#fbfbfd", 245), "bg2": None, "edge": c("#000000", 28), "ink": c("#1d2230"), "ink2": c("#6b7385"),
        "track": c("#000000", 18), "ok": c("#1f9d7a"), "mid": c("#d98a00"), "high": c("#d93a3a"),
        "api": {"groq": c("#e2602a"), "gemini": c("#3a6fd8"), "nvidia": c("#4f9a2f"), "cloudflare": c("#c98a12")},
        "radius": 14, "bar": 5, "glow": False, "font": "Yu Gothic UI",
    },
    "neon": {
        "name": {"ja": "ネオン", "en": "Neon"},
        "bg": c("#0a0614", 245), "bg2": c("#1a0b2e", 245), "edge": c("#ff2bd6", 90), "ink": c("#f5f0ff"), "ink2": c("#a990c9"),
        "track": c("#ffffff", 20), "ok": c("#00f0ff"), "mid": c("#ffe600"), "high": c("#ff2b6e"),
        "api": {"groq": c("#ff7a1a"), "gemini": c("#7d6bff"), "nvidia": c("#3dff8f"), "cloudflare": c("#ffd23d")},
        "radius": 6, "bar": 4, "glow": True, "font": "Yu Gothic UI",
    },
    "forest": {
        "name": {"ja": "フォレスト", "en": "Forest"},
        "bg": c("#13201a", 240), "bg2": c("#0d1712", 240), "edge": c("#a8d5ba", 40), "ink": c("#e8f2ea"), "ink2": c("#8fa99a"),
        "track": c("#ffffff", 22), "ok": c("#8fd694"), "mid": c("#e6c35c"), "high": c("#e8735a"),
        "api": {"groq": c("#e0915a"), "gemini": c("#7fb3d5"), "nvidia": c("#b5d96a"), "cloudflare": c("#e6c35c")},
        "radius": 18, "bar": 6, "glow": False, "font": "Yu Gothic UI",
    },
    "sakura": {
        "name": {"ja": "さくら", "en": "Sakura"},
        "bg": c("#fff5f7", 245), "bg2": c("#ffe9ef", 245), "edge": c("#d16a8a", 50), "ink": c("#4a2633"), "ink2": c("#9a6b7a"),
        "track": c("#d16a8a", 28), "ok": c("#e0679a"), "mid": c("#e39a3b"), "high": c("#c62f4f"),
        "api": {"groq": c("#ef8354"), "gemini": c("#8c7ae6"), "nvidia": c("#6fb37a"), "cloudflare": c("#d9a441")},
        "radius": 20, "bar": 6, "glow": False, "font": "Yu Gothic UI",
    },
    "terminal": {
        "name": {"ja": "ターミナル", "en": "Terminal"},
        "bg": c("#050805", 245), "bg2": None, "edge": c("#33ff66", 70), "ink": c("#b8ffc8"), "ink2": c("#4fa863"),
        "track": c("#33ff66", 26), "ok": c("#33ff66"), "mid": c("#e6ff33"), "high": c("#ff4f33"),
        "api": {"groq": c("#33ff66"), "gemini": c("#33ff66"), "nvidia": c("#33ff66"), "cloudflare": c("#33ff66")},
        "radius": 2, "bar": 4, "glow": True, "font": "Consolas",
    },
}

# ---- 言葉 ----
TEXT = {
    "ja": {
        "title": "使用量", "claude": "Claude", "updated": "更新 {}", "now": "今", "min_ago": "{}分前", "hour_ago": "{}時間前",
        "five": "5時間", "week": "1週間", "no_plan": "まだ数字がありません。\nClaude Code を開くと届きます。",
        "free_api": "無料 API", "today_total": "今日 {}回", "fails": "・失敗 {}",
        "day": "1日", "day_left": "1日・残り {}", "minute": "1分・今日 {}回", "today": "今日", "times": "{}回", "estimate": " 目安",
        "left": "あと{}", "d": "{}日{}時間", "hm": "{}時間{}分", "m": "{}分", "reset_done": "リセット済み",
        "pin": "固定", "back": "裏へ", "graph": "グラフ",
        "m_front": "前に出す", "m_refresh": "更新", "m_pin": "いつも手前に固定", "m_back": "いちばん裏へ送る", "m_min": "最小化",
        "m_lang": "言葉 / Language", "m_theme": "色のテーマ", "m_quit": "終了",
        "n_title": "{} が {}% を超えました", "n_body": "いま {:.0f}%・{}", "n_reset": "{}でリセット", "n_times": "{} / {} 回",
        "c5": "Claude 5時間", "c7": "Claude 1週間", "api_today": "{}（今日）", "steps": "画像 {}枚・ステップ",
    },
    "en": {
        "title": "Usage", "claude": "Claude", "updated": "· {}", "now": "now", "min_ago": "{}m ago", "hour_ago": "{}h ago",
        "five": "5-hour", "week": "Weekly", "no_plan": "No data yet.\nOpen Claude Code to receive it.",
        "free_api": "Free APIs", "today_total": "{} today", "fails": " · {} failed",
        "day": "daily", "day_left": "daily · {} left", "minute": "per min · {} today", "today": "today", "times": "{}", "estimate": " est.",
        "left": "{} left", "d": "{}d {}h", "hm": "{}h {}m", "m": "{}m", "reset_done": "reset",
        "pin": "Pin", "back": "Back", "graph": "Charts",
        "m_front": "Bring to front", "m_refresh": "Refresh", "m_pin": "Always on top", "m_back": "Send to back", "m_min": "Minimize",
        "m_lang": "言葉 / Language", "m_theme": "Theme", "m_quit": "Quit",
        "n_title": "{} passed {}%", "n_body": "Now {:.0f}% · {}", "n_reset": "resets in {}", "n_times": "{} / {} requests",
        "c5": "Claude 5-hour", "c7": "Claude weekly", "api_today": "{} (today)", "steps": "{} images · steps",
    },
}

# Windows の窓の重なり順をいじる（いちばん裏に送る・最小化を許す）
user32 = ctypes.windll.user32
HWND_BOTTOM = 1
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010  # 大きさ・位置を変えず、選択状態にもしない


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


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
    """API ごとに、今日（PC の時刻で）の回数・直近1分の回数・上限・残り（わかるものだけ）"""
    usage = Path(cfg.get("cheap_llm_usage") or DEFAULT_USAGE)
    now = time.time()
    today = datetime.now().date()
    stats = {}
    for k in API_NAMES:
        lim = cfg["limits"].get(k, {})
        stats[k] = {"today": 0, "fail": 0, "minute": 0, "per_day": lim.get("per_day"), "per_minute": lim.get("per_minute"), "remaining": None, "ms": [],
                    "steps_per_day": lim.get("steps_per_day"), "steps": 0}
    if usage.exists():
        for line in usage.read_text(encoding="utf-8", errors="ignore").splitlines():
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
                elif r.get("steps"):
                    s["steps"] += r["steps"]  # 画像を作ったとき（cheap_image_generate）
                    s["ms"].append(r.get("ms") or 0)
                elif r.get("ms") is not None:
                    # 成功したときにかかった時間（cheap-llm が ms を記録するようになってから）
                    s["ms"].append(r["ms"])
            if now - t.timestamp() < 60:
                s["minute"] += 1
            lim = r.get("limits")
            if lim and lim.get("limit_requests"):
                s["per_day"] = lim["limit_requests"]
                s["remaining"] = lim["remaining_requests"]
    for s in stats.values():
        if s["steps_per_day"]:
            s["mode"], s["used"], s["limit"] = "steps", s["steps"], s["steps_per_day"]
        elif s["per_day"]:
            used = s["per_day"] - s["remaining"] if s["remaining"] is not None else s["today"]
            s["mode"], s["used"], s["limit"] = "day", used, s["per_day"]
        elif s["per_minute"]:
            s["mode"], s["used"], s["limit"] = "minute", s["minute"], s["per_minute"]
        else:
            s["mode"], s["used"], s["limit"] = "none", s["today"], None
        s["pct"] = 100 * s["used"] / s["limit"] if s["limit"] else 0
        # 今日の平均の時間（秒）と、失敗した回数。小さい字で出す
        s["avg_s"] = sum(s["ms"]) / len(s["ms"]) / 1000 if s["ms"] else None
    return stats


def make_icon(th, color: QColor) -> QIcon:
    """タスクバー・通知領域のアイコン。使用量のいちばん多いものの色（緑・黄・赤）の丸を1つだけ"""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        m = size * 0.08
        p.drawEllipse(QRectF(m, m, size - 2 * m, size - 2 * m))
        p.end()
        icon.addPixmap(pm)
    return icon


class Widget(QWidget):
    W = 248
    PAD = 14

    def __init__(self):
        super().__init__()
        self.cfg = {**DEFAULT_CONFIG, **load_json(CONFIG, {})}
        self.cfg["limits"] = {**DEFAULT_CONFIG["limits"], **self.cfg.get("limits", {})}  # 新しく足した API の上限も使う
        self.state = load_json(STATE, {"notified": {}, "pos": None})
        self.state.setdefault("pinned", False)
        self.state.setdefault("lang", "ja")
        self.state.setdefault("theme", "midnight")
        for k in ("layer", "on_top"):  # 前の版の設定は使わない
            self.state.pop(k, None)
        self.plan = None
        self.api = {}
        self.drag: QPoint | None = None
        self.buttons: dict[str, QRectF] = {}
        self.hover: str | None = None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.apply_flags()
        self.H = 36 + 18 + 2 * 34 + 14 + 22 + len(API_NAMES) * 32 + 6
        self.resize(self.W, self.H)
        if self.state.get("pos"):
            self.move(*self.state["pos"])
        else:
            g = QApplication.primaryScreen().availableGeometry()
            self.move(g.right() - self.W - 20, g.bottom() - self.H - 20)

        self.tray = QSystemTrayIcon(self)
        self.tray.activated.connect(lambda *_: self.show_again())
        self.tray.show()
        self.apply_look()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(self.cfg["refresh_seconds"] * 1000)
        self.refresh()

    # ---- テーマと言葉 ----
    @property
    def th(self):
        return THEMES.get(self.state["theme"], THEMES["midnight"])

    def t(self, key, *a):
        s = TEXT.get(self.state["lang"], TEXT["ja"])[key]
        return s.format(*a) if a else s

    def level(self, p: float) -> QColor:
        th = self.th
        return th["ok"] if p < 60 else th["mid"] if p < 80 else th["high"]

    def human_left(self, sec: float) -> str:
        if sec <= 0:
            return self.t("reset_done")
        h, m = int(sec // 3600), int(sec % 3600 // 60)
        span = self.t("d", h // 24, h % 24) if h >= 24 else self.t("hm", h, m) if h else self.t("m", m)
        return self.t("left", span)

    def apply_look(self):
        self.setWindowTitle(self.t("title"))
        self.tray.setToolTip(self.t("title"))
        self.tray.setContextMenu(self.build_menu())
        self.update_icons()
        self.update()

    def update_icons(self):
        worst = max([v["pct"] for k, v in (self.plan or {}).items() if k != "updated"] + [0])
        icon = make_icon(self.th, self.level(worst))
        self.tray.setIcon(icon)
        self.setWindowIcon(icon)

    def set_lang(self, lang):
        self.state["lang"] = lang
        self.save_state()
        self.apply_look()

    def set_theme(self, key):
        self.state["theme"] = key
        self.save_state()
        self.apply_look()

    # ---- 窓の操作（ふつうの窓と同じ動き） ----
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
        self.state["pinned"] = bool(on)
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
        for label, fn in ((self.t("m_front"), self.show_again), (self.t("m_refresh"), self.refresh)):
            a = QAction(label, m)
            a.triggered.connect(fn)
            m.addAction(a)
        pin = QAction(self.t("m_pin"), m, checkable=True, checked=bool(self.state.get("pinned")))
        pin.triggered.connect(self.set_pinned)
        m.addAction(pin)
        for label, fn in ((self.t("m_back"), self.send_back), (self.t("m_min"), self.showMinimized)):
            a = QAction(label, m)
            a.triggered.connect(fn)
            m.addAction(a)
        m.addSeparator()
        lang = m.addMenu(self.t("m_lang"))
        g = QActionGroup(lang)
        for key, label in (("ja", "日本語"), ("en", "English")):
            a = QAction(label, lang, checkable=True, checked=self.state["lang"] == key)
            a.triggered.connect(lambda _=False, k=key: self.set_lang(k))
            g.addAction(a)
            lang.addAction(a)
        theme = m.addMenu(self.t("m_theme"))
        g2 = QActionGroup(theme)
        for key, th in THEMES.items():
            a = QAction(th["name"][self.state["lang"]], theme, checkable=True, checked=self.state["theme"] == key)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            g2.addAction(a)
            theme.addAction(a)
        m.addSeparator()
        q = QAction(self.t("m_quit"), m)
        q.triggered.connect(QApplication.quit)
        m.addAction(q)
        self._menu = m  # 消えないように持っておく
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
        elif b == "graph":
            self.toggle_analysis()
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

    def toggle_analysis(self):
        """無料 API のグラフの窓を、小窓のすぐ下（下に場所がなければ上）に開く。もう一度押すと閉じる"""
        from analysis import AnalysisWindow  # 使うときだけ読む（小窓の起動を遅くしない）

        win = getattr(self, "analysis", None)
        if win is not None and win.isVisible():
            win.close()
            return
        usage = Path(self.cfg.get("cheap_llm_usage") or DEFAULT_USAGE)
        self.analysis = win = AnalysisWindow(usage, self.state["lang"], self.th)  # 小窓と同じテーマで
        g = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        area = g.availableGeometry()
        w, h = win.width(), min(win.height(), area.height() - 40)
        win.resize(w, h)
        x = min(max(self.x() + self.W - w, area.left()), area.right() - w)
        y = self.y() + self.H + 8
        if y + h > area.bottom():
            y = max(area.top(), self.y() - h - 40)
        win.move(x, y)
        win.closed.connect(self.update)  # 窓の×で閉じたとき、ボタンの色を戻す
        win.show()
        self.update()

    def save_state(self):
        DIR.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")

    # ---- データと通知 ----
    def refresh(self):
        self.plan = read_plan()
        self.api = read_api(self.cfg)
        self.notify()
        self.update_icons()
        self.update()

    def notify(self):
        checks = []
        if self.plan:
            for key, label in (("five_hour", self.t("c5")), ("seven_day", self.t("c7"))):
                if key in self.plan:
                    v = self.plan[key]
                    checks.append((f"{key}:{int(v['resets_at'])}", label, v["pct"], self.t("n_reset", self.human_left(v["resets_at"] - time.time()))))
        day = datetime.now().strftime("%Y-%m-%d")
        for k, v in self.api.items():
            if v["mode"] == "day":  # 1分あたりの上限は、すぐ戻るので通知しない
                checks.append((f"{k}:{day}", self.t("api_today", API_NAMES[k]), v["pct"], self.t("n_times", v["used"], v["limit"])))
        notified = self.state.setdefault("notified", {})
        changed = False
        for wid, label, pct, detail in checks:
            done = set(notified.get(wid, []))
            crossed = [x for x in self.cfg["thresholds"] if pct >= x and x not in done]
            if crossed:
                top = max(crossed)  # 一度に何段も超えたときは、いちばん上だけ知らせる
                icon = QSystemTrayIcon.Warning if top >= 80 else QSystemTrayIcon.Information
                self.tray.showMessage(self.t("n_title", label, top), self.t("n_body", pct, detail), icon, 8000)
                notified[wid] = sorted(done | set(crossed))
                changed = True
        if len(notified) > 40:
            for k in list(notified)[:-40]:
                notified.pop(k)
        if changed:
            self.save_state()

    # ---- 描く ----
    def paintEvent(self, _):
        th = self.th
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, P = self.W, self.PAD
        path = QPainterPath()
        path.addRoundedRect(QRectF(0.5, 0.5, W - 1, self.H - 1), th["radius"], th["radius"])
        if th["bg2"] is not None:
            g = QLinearGradient(0, 0, 0, self.H)
            g.setColorAt(0, th["bg"])
            g.setColorAt(1, th["bg2"])
            p.fillPath(path, g)
        else:
            p.fillPath(path, th["bg"])
        p.setPen(QPen(th["edge"], 1))
        p.drawPath(path)

        # 見出しとボタン
        y = 24
        self.text(p, P, y, self.t("claude"), 10, th["ink"], bold=True)
        bx = W - P - 20
        self.button(p, "min", QRectF(bx, y - 14, 20, 18), "－")
        bw = 38 if self.state["lang"] == "en" else 34
        bx -= 4 + bw
        self.button(p, "back", QRectF(bx, y - 14, bw, 18), self.t("back"))
        bx -= 4 + bw
        self.button(p, "pin", QRectF(bx, y - 14, bw, 18), self.t("pin"), active=bool(self.state.get("pinned")))
        if self.plan and self.plan.get("updated"):
            ago = time.time() - self.plan["updated"]
            s = self.t("now") if ago < 60 else self.t("min_ago", int(ago // 60)) if ago < 3600 else self.t("hour_ago", int(ago // 3600))
            self.text(p, P + 58, y, self.t("updated", s), 8, th["ink2"] if ago < 1800 else th["mid"])

        y = 54
        if not self.plan or ("five_hour" not in self.plan and "seven_day" not in self.plan):
            self.text(p, P, y, self.t("no_plan"), 9, th["ink2"])
            y += 2 * 34
        else:
            for key, label in (("five_hour", self.t("five")), ("seven_day", self.t("week"))):
                v = self.plan.get(key)
                if v:
                    self.bar_row(p, y, label, f"{v['pct']:.0f}%", self.human_left(v["resets_at"] - time.time()), v["pct"], self.level(v["pct"]), ticks=True)
                y += 34

        p.setPen(QPen(th["edge"], 1))
        p.drawLine(P, y - 8, W - P, y - 8)

        y += 14
        self.text(p, P, y, self.t("free_api"), 10, th["ink"], bold=True)
        # グラフの窓を開くボタン
        f = QFont(th["font"], 10)
        f.setBold(True)
        p.setFont(f)
        gx = P + p.fontMetrics().horizontalAdvance(self.t("free_api")) + 8  # 見出しのすぐ右
        gw = 38 if self.state["lang"] == "ja" else 44
        win = getattr(self, "analysis", None)
        self.button(p, "graph", QRectF(gx, y - 14, gw, 18), self.t("graph"), active=bool(win and win.isVisible()))
        total = sum(v["today"] for v in self.api.values())
        fails = sum(v["fail"] for v in self.api.values())
        self.text(p, W - P, y, self.t("today_total", total) + (self.t("fails", fails) if fails else ""), 8, th["ink2"], align=Qt.AlignRight)
        y += 26
        for k in API_NAMES:
            v = self.api.get(k)
            if not v:
                continue
            if v["mode"] == "day":
                right = f"{v['used']}/{v['limit']}" + ("" if v["remaining"] is not None else self.t("estimate"))
                sub = self.t("day_left", v["remaining"]) if v["remaining"] is not None else self.t("day")
            elif v["mode"] == "minute":
                right, sub = f"{v['used']}/{v['limit']}", self.t("minute", v["today"])
            elif v["mode"] == "steps":
                right, sub = f"{v['used']}/{v['limit']}", self.t("steps", v["today"] - v["fail"])
            else:
                right, sub = self.t("times", v["today"]), self.t("today")
            if v.get("avg_s") is not None and v["mode"] != "steps":  # 画像の行は幅が足りないので出さない
                sub += f" · {v['avg_s']:.1f}s"
            if v["fail"] and v["mode"] != "steps":
                sub += f" · ×{v['fail']}"
            col = self.level(v["pct"]) if v["pct"] >= 60 else th["api"][k]
            self.bar_row(p, y, API_NAMES[k], right, sub, v["pct"], col, dot=th["api"][k])
            y += 32

    def text(self, p, x, y, s, size, color, bold=False, align=Qt.AlignLeft):
        f = QFont(self.th["font"], size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(color)
        for j, line in enumerate(s.split("\n")):
            w = p.fontMetrics().horizontalAdvance(line)
            xx = x - w if align == Qt.AlignRight else x - w / 2 if align == Qt.AlignHCenter else x
            p.drawText(QPointF(xx, y + j * (size + 7)), line)

    def button(self, p, key, r: QRectF, label, active=False):
        th = self.th
        self.buttons[key] = r
        base = QColor(th["ink"])
        base.setAlpha(46 if self.hover == key else 22)
        if active:
            base = QColor(th["ok"])
            base.setAlpha(80 if self.hover == key else 55)
        p.setPen(Qt.NoPen)
        p.setBrush(base)
        rad = min(9, th["radius"])
        p.drawRoundedRect(r, rad, rad)
        self.text(p, r.center().x(), r.center().y() + 4, label, 8, th["ink"], align=Qt.AlignHCenter)

    def bar_row(self, p, y, label, right, sub, pct, color, ticks=False, dot=None):
        th = self.th
        W, P = self.W, self.PAD
        x0 = P
        if dot is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(dot)
            p.drawEllipse(QPointF(P + 3, y - 4), 3, 3)
            x0 = P + 12
        self.text(p, x0, y, label, 9, th["ink"])
        p.setFont(QFont(th["font"], 9))
        sx = x0 + p.fontMetrics().horizontalAdvance(label) + 6
        self.text(p, sx, y, sub, 8, th["ink2"])
        self.text(p, W - P, y, right, 10 if ticks else 9, th["ink"], bold=ticks, align=Qt.AlignRight)
        bh = th["bar"]
        bx, bw, by = P, W - 2 * P, y + 7
        rad = min(bh / 2, th["radius"] / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(th["track"])
        p.drawRoundedRect(QRectF(bx, by, bw, bh), rad, rad)
        if pct > 0:
            fill = QRectF(bx, by, max(bw * min(pct, 100) / 100, bh), bh)
            if th["glow"]:
                # 光っているように、棒のまわりに薄い色を重ねる
                for i, a in ((3, 40), (2, 70)):
                    gc = QColor(color)
                    gc.setAlpha(a)
                    p.setBrush(gc)
                    p.drawRoundedRect(fill.adjusted(-i, -i, i, i), rad + i, rad + i)
            p.setBrush(color)
            p.drawRoundedRect(fill, rad, rad)
        if ticks:
            # 通知の区切りの目盛り
            tc = QColor(th["ink"])
            tc.setAlpha(90)
            p.setBrush(tc)
            for x in self.cfg["thresholds"]:
                p.drawRect(QRectF(bx + bw * x / 100 - 0.5, by - 2, 1, bh + 4))


def main():
    # タスクバーで「pythonw.exe」ではなく、このアプリとして扱わせる（Python のマークではなく自分のアイコンを出す）
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Takuyuki-Hasegawa.llm-usage-watch")
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("llm-usage-watch")
    app.setQuitOnLastWindowClosed(False)
    w = Widget()
    w.show()
    w.allow_minimize()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
