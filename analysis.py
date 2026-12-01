"""無料 API（cheap-llm）の記録 usage.jsonl をグラフで見る窓。小窓の「グラフ」ボタンで開く。

出すもの（期間は 今日／7日／30日）
- モデルごとの平均の時間と成功率（横棒）
- 1回ごとの時間（成功は点、失敗は三角）
- 日ごとの回数（API ごとの積み上げ）
- 道具ごとの回数（ask・fetch・image・file）
- 失敗の理由（多い順）
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCharts import (
    QAbstractBarSeries, QBarCategoryAxis, QBarSet, QChart, QChartView, QDateTimeAxis, QHorizontalBarSeries, QScatterSeries,
    QStackedBarSeries, QBarSeries, QValueAxis,
)
from PySide6.QtCore import QDateTime, QMargins, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QButtonGroup, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

TEXT = {
    "ja": {
        "title": "無料 API の分析", "today": "今日", "d7": "7日", "d30": "30日",
        "speed": "モデルごとの平均の時間（秒）", "each": "1回ごとの時間（秒）", "daily": "日ごとの回数", "tools": "道具ごとの回数",
        "fails": "失敗の理由", "reason": "理由", "count": "回数", "ok": "成功", "ng": "失敗",
        "summary": "{} 回・成功 {:.0f}%・平均 {}", "no_ms": "時間の記録はまだありません（2026-12-01 から記録）", "none": "記録がありません",
        "rate": "{:.0f}%・{}回",
    },
    "en": {
        "title": "Free API analysis", "today": "Today", "d7": "7 days", "d30": "30 days",
        "speed": "Average time by model (s)", "each": "Time per call (s)", "daily": "Calls per day", "tools": "Calls per tool",
        "fails": "Failure reasons", "reason": "Reason", "count": "Count", "ok": "ok", "ng": "failed",
        "summary": "{} calls · {:.0f}% ok · avg {}", "no_ms": "No timing data yet", "none": "No records",
        "rate": "{:.0f}%·{}",
    },
}
PROVIDER_COLOR = {"groq": "#ff7d46", "gemini": "#6ea0ff", "nvidia": "#78c85a"}
TOOL_NAMES = {"ask": "ask", "fetch": "fetch", "image": "image", "file": "file", "": "未記録"}


def short(model: str) -> str:
    return model.split("/")[-1]


def load(path: Path, days: int | None):
    """期間の中の記録。days が None なら今日だけ"""
    if not path.exists():
        return []
    now = datetime.now().astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) if days is None else now - timedelta(days=days)
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            r = json.loads(line)
            r["_t"] = datetime.fromisoformat(r["t"].replace("Z", "+00:00")).astimezone()
        except Exception:
            continue
        if r["_t"] >= start:
            out.append(r)
    return out


def reason(r) -> str:
    if r.get("err"):
        e = r["err"]
        if "時間切れ" in e:
            return "時間切れ"
        if r.get("status"):
            return f"{r['status']}（{r.get('provider', '')}）"
        return e[:40]
    return f"{r.get('status', '?')}（{r.get('provider', '')}）"


class AnalysisWindow(QWidget):
    closed = Signal()  # 閉じたことを小窓に知らせる（ボタンの色を戻すため）

    def closeEvent(self, e):
        super().closeEvent(e)
        self.closed.emit()

    def __init__(self, usage_path: Path, lang: str = "ja", dark: bool = True):
        super().__init__()
        self.path, self.lang, self.dark = usage_path, lang, dark
        self.T = TEXT.get(lang, TEXT["ja"])
        self.setWindowTitle(self.T["title"])
        self.resize(820, 860)
        self.days: int | None = 7

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.summary = QLabel()
        top.addWidget(self.summary, 1)
        group = QButtonGroup(self)
        for key, days in (("today", None), ("d7", 7), ("d30", 30)):
            b = QPushButton(self.T[key])
            b.setCheckable(True)
            b.setChecked(days == self.days)
            b.clicked.connect(lambda _=False, d=days: self.set_days(d))
            group.addButton(b)
            top.addWidget(b)
        root.addLayout(top)

        # 並び：モデルごと（横いっぱい、名前が長いため）／1回ごと・日ごと／道具ごと・失敗の理由
        grid = QGridLayout()
        self.views = [QChartView() for _ in range(4)]
        for v in self.views:
            v.setRenderHint(QPainter.Antialiasing)
            v.setMinimumHeight(230)
        grid.addWidget(self.views[0], 0, 0, 1, 2)
        grid.addWidget(self.views[1], 1, 0)
        grid.addWidget(self.views[2], 1, 1)
        grid.addWidget(self.views[3], 2, 0)
        box = QVBoxLayout()
        box.addWidget(QLabel(self.T["fails"]))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([self.T["reason"], self.T["count"]])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        box.addWidget(self.table)
        grid.addLayout(box, 2, 1)
        root.addLayout(grid, 1)
        self.refresh()

    def set_days(self, d):
        self.days = d
        self.refresh()

    # ---- グラフの共通 ----
    def chart(self, title):
        c = QChart()
        c.setTitle(title)
        c.setTheme(QChart.ChartThemeDark if self.dark else QChart.ChartThemeLight)
        f = QFont("Yu Gothic UI", 9)
        c.setTitleFont(QFont("Yu Gothic UI", 10, QFont.Bold))
        c.legend().setFont(f)
        c.setMargins(QMargins(4, 4, 4, 4))
        c.setAnimationOptions(QChart.NoAnimation)
        return c

    def font_axes(self, *axes):
        for a in axes:
            a.setLabelsFont(QFont("Yu Gothic UI", 8))

    def refresh(self):
        rs = load(self.path, self.days)
        ok = [r for r in rs if r.get("ok")]
        timed = [r for r in ok if r.get("ms") is not None]
        avg = f"{sum(r['ms'] for r in timed) / len(timed) / 1000:.1f}s" if timed else "—"
        self.summary.setText(self.T["summary"].format(len(rs), 100 * len(ok) / len(rs) if rs else 0, avg) if rs else self.T["none"])
        self.views[0].setChart(self.chart_speed(rs))
        self.views[1].setChart(self.chart_each(rs))
        self.views[2].setChart(self.chart_daily(rs))
        self.views[3].setChart(self.chart_tools(rs))
        fails = Counter(reason(r) for r in rs if r.get("ok") is False)
        self.table.setRowCount(len(fails))
        for i, (k, n) in enumerate(fails.most_common()):
            self.table.setItem(i, 0, QTableWidgetItem(k))
            it = QTableWidgetItem(str(n))
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 1, it)

    # モデルごとの平均の時間。名前の横に成功率と回数
    def chart_speed(self, rs):
        c = self.chart(self.T["speed"])
        by = defaultdict(list)
        for r in rs:
            by[(r.get("provider", ""), r.get("model", ""))].append(r)
        rows = []
        for (p, m), xs in by.items():
            ms = [x["ms"] for x in xs if x.get("ok") and x.get("ms") is not None]
            okr = 100 * sum(1 for x in xs if x.get("ok")) / len(xs)
            # 名前は短く。成功率と回数はかっこの中に
            rows.append((f"{short(m)}（{self.T['rate'].format(okr, len(xs))}）", round(sum(ms) / len(ms) / 1000, 1) if ms else 0, p))
        rows.sort(key=lambda x: x[1])
        if not rows:
            return c
        s = QBarSet("")
        s.setColor(QColor("#6ea0ff"))
        for _, v, _p in rows:
            s.append(v)
        series = QHorizontalBarSeries()
        series.append(s)
        series.setLabelsVisible(True)
        series.setLabelsPosition(QAbstractBarSeries.LabelsOutsideEnd)
        c.addSeries(series)
        ay = QBarCategoryAxis()
        ay.append([x[0] for x in rows])
        ax = QValueAxis()
        ax.setLabelFormat("%.0f")
        ax.setMin(0)
        ax.setMax(max(5, max(x[1] for x in rows) * 1.35))
        self.font_axes(ax, ay)
        c.addAxis(ay, Qt.AlignLeft)
        c.addAxis(ax, Qt.AlignBottom)
        series.attachAxis(ay)
        series.attachAxis(ax)
        c.legend().hide()
        return c

    # 1回ごとの時間。成功は点、失敗は三角
    def chart_each(self, rs):
        c = self.chart(self.T["each"])
        timed = [r for r in rs if r.get("ms") is not None]
        if not timed:
            c.setTitle(self.T["each"] + "\n" + self.T["no_ms"])
            return c
        ax = QDateTimeAxis()
        # 20時間の中に収まるなら時刻だけ、何日かにまたがるなら日付と時刻
        span = max(r["_t"] for r in timed) - min(r["_t"] for r in timed)
        ax.setFormat("HH:mm" if span < timedelta(hours=20) else "MM/dd HH:mm")
        ax.setTickCount(5)
        ay = QValueAxis()
        ay.setLabelFormat("%.0f")
        ay.setMin(0)
        ay.setMax(max(5, max(r["ms"] for r in timed) / 1000 * 1.1))
        self.font_axes(ax, ay)
        c.addAxis(ax, Qt.AlignBottom)
        c.addAxis(ay, Qt.AlignLeft)
        def add(name, color, xs, size, shape=None):
            if not xs:
                return
            sr = QScatterSeries()
            sr.setName(name)
            sr.setColor(QColor(color))
            sr.setBorderColor(QColor(color))
            sr.setMarkerSize(size)
            if shape is not None:
                sr.setMarkerShape(shape)
            for r in xs:
                sr.append(r["_t"].timestamp() * 1000, r["ms"] / 1000)
            c.addSeries(sr)
            sr.attachAxis(ax)
            sr.attachAxis(ay)

        for p in ("groq", "gemini", "nvidia"):
            add(p, PROVIDER_COLOR[p], [r for r in timed if r.get("provider") == p and r.get("ok")], 7)
        # 失敗は、どの API でも赤い三角
        add(self.T["ng"], "#ff5c5c", [r for r in timed if not r.get("ok")], 11, QScatterSeries.MarkerShapeTriangle)
        times = [r["_t"].timestamp() for r in timed]
        ax.setRange(QDateTime.fromSecsSinceEpoch(int(min(times)) - 300), QDateTime.fromSecsSinceEpoch(int(max(times)) + 300))
        c.legend().setAlignment(Qt.AlignBottom)
        return c

    # 日ごとの回数（API ごとの積み上げ）
    def chart_daily(self, rs):
        c = self.chart(self.T["daily"])
        if not rs:
            return c
        days = sorted({r["_t"].strftime("%m/%d") for r in rs})
        series = QStackedBarSeries()
        for p in ("groq", "gemini", "nvidia"):
            s = QBarSet(p)
            s.setColor(QColor(PROVIDER_COLOR[p]))
            cnt = Counter(r["_t"].strftime("%m/%d") for r in rs if r.get("provider") == p)
            for d in days:
                s.append(cnt.get(d, 0))
            series.append(s)
        c.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append(days)
        ay = QValueAxis()
        ay.setLabelFormat("%.0f")
        self.font_axes(ax, ay)
        c.addAxis(ax, Qt.AlignBottom)
        c.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
        c.legend().setAlignment(Qt.AlignBottom)
        return c

    # 道具ごとの回数
    def chart_tools(self, rs):
        c = self.chart(self.T["tools"])
        cnt = Counter(r.get("tool", "") for r in rs)
        if not cnt:
            return c
        keys = [k for k, _ in cnt.most_common()]
        s = QBarSet("")
        s.setColor(QColor("#40d6b2"))
        for k in keys:
            s.append(cnt[k])
        series = QBarSeries()
        series.append(s)
        series.setLabelsVisible(True)
        series.setLabelsPosition(QAbstractBarSeries.LabelsOutsideEnd)
        c.addSeries(series)
        ax = QBarCategoryAxis()
        ax.append([TOOL_NAMES.get(k, k) for k in keys])
        ay = QValueAxis()
        ay.setLabelFormat("%.0f")
        ay.setMin(0)
        ay.setMax(max(cnt.values()) * 1.25)
        self.font_axes(ax, ay)
        c.addAxis(ax, Qt.AlignBottom)
        c.addAxis(ay, Qt.AlignLeft)
        series.attachAxis(ax)
        series.attachAxis(ay)
        c.legend().hide()
        return c


if __name__ == "__main__":
    # 試すとき：.venv\Scripts\python.exe analysis.py [画像に書き出すファイル名]
    import sys
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    w = AnalysisWindow(Path(__file__).resolve().parent.parent / "cheap-llm-mcp" / "usage.jsonl")
    if len(sys.argv) > 1:
        w.setAttribute(Qt.WA_DontShowOnScreen)  # 画面には出さずに、画像にだけ書き出す
    w.show()
    if len(sys.argv) > 1:
        app.processEvents()
        w.grab().save(sys.argv[1])
        sys.exit(0)
    sys.exit(app.exec())
