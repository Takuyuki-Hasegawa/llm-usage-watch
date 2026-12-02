"""無料 API（cheap-llm）の記録 usage.jsonl をグラフで見る窓。小窓の「グラフ」ボタンで開く。

いちばん大事な点数は「失敗も含めた、1回の答えにかかる時間」。
  ＝（成功した時間の合計 ＋ 失敗して待った時間の合計）÷ 成功した回数
cheap-llm は失敗すると次のモデルへ回すので、失敗で待った時間もそのまま待ち時間になるため。

出すもの（期間は 今日／7日／30日。時間を記録している回だけ）
- 1回の答えにかかる時間（成功した回の時間＋失敗で待った時間の積み上げ）
- 成功率
- 数字の表（成功率・成功の平均・失敗の平均・1回の答えにかかる時間・100回答えるのに）
色・角の丸み・字は、小窓で選んでいるテーマに合わせる。
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCharts import QBarCategoryAxis, QBarSet, QChart, QChartView, QHorizontalStackedBarSeries, QValueAxis
from PySide6.QtCore import QMargins, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

PROVIDER = {"groq": "Groq", "gemini": "Gemini", "nvidia": "NVIDIA", "cloudflare": "Cloudflare"}
TEXT = {
    "ja": {
        "title": "無料 API の分析", "today": "今日", "d7": "7日", "d30": "30日",
        "calls": "回数", "ok_rate": "成功率", "per_answer": "1回の答えに",
        "best": "いちばん待たないのは {}（1回の答えに {}）", "none": "時間の記録がまだありません",
        "c1": "1回の答えにかかる時間", "c1sub": "失敗して待った時間も入れて、成功1回あたりにならしたもの。短いほどよい",
        "seg_ok": "成功した回の時間", "seg_ng": "失敗で待った時間",
        "c2": "成功率", "c2sub": "何回に1回失敗するか",
        "table": "数字", "cols": ["モデル", "成功率", "成功の平均", "失敗の平均", "1回の答えに", "100回答えるのに"],
        "no_answer": "答えなし", "sec": "{:.1f}秒", "min": "約{:.0f}分", "count": "{}/{}回",
        "note": "時間を記録している回だけで計算（2026-12-01 から）。回数が少ないうちは、ぶれが大きい",
    },
    "en": {
        "title": "Free API analysis", "today": "Today", "d7": "7 days", "d30": "30 days",
        "calls": "Calls", "ok_rate": "Success", "per_answer": "Per answer",
        "best": "Least waiting: {} ({} per answer)", "none": "No timing data yet",
        "c1": "Time per answer", "c1sub": "Includes time wasted on failures, per successful answer. Shorter is better",
        "seg_ok": "Time of successful calls", "seg_ng": "Time wasted on failures",
        "c2": "Success rate", "c2sub": "How often a call fails",
        "table": "Numbers", "cols": ["Model", "Success", "Avg ok", "Avg fail", "Per answer", "100 answers"],
        "no_answer": "no answer", "sec": "{:.1f}s", "min": "~{:.0f} min", "count": "{}/{}",
        "note": "Only calls with timing data (since 2026-12-01). Small samples vary a lot",
    },
}


def name_of(provider: str, model: str) -> str:
    """会社の名前を先に。モデル名は短く"""
    m = model.split("/")[-1]
    for cut in ("gemini-", "-super-vl-120b-a12b"):
        m = m.replace(cut, "")
    return f"{PROVIDER.get(provider, provider)}（{m}）"


def load(path: Path, days: int | None):
    if not path.exists():
        return []
    now = datetime.now().astimezone()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) if days is None else now - timedelta(days=days)
    out = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            r = json.loads(line)
            t = datetime.fromisoformat(r["t"].replace("Z", "+00:00")).astimezone()
        except Exception:
            continue
        if t >= start and r.get("ms") is not None:  # 時間を記録している回だけ
            out.append(r)
    return out


def score(rs):
    """モデルごとの数字。per_answer は失敗も含めた1回の答えにかかる時間（秒）。答えが出ていなければ None"""
    by = defaultdict(list)
    for r in rs:
        by[(r.get("provider", ""), r.get("model", ""))].append(r)
    rows = []
    for (p, m), xs in by.items():
        ok = [x["ms"] / 1000 for x in xs if x.get("ok")]
        ng = [x["ms"] / 1000 for x in xs if not x.get("ok")]
        rows.append({
            "provider": p, "name": name_of(p, m), "n": len(xs), "ok": len(ok), "fail": len(ng),
            "rate": len(ok) / len(xs), "ok_avg": sum(ok) / len(ok) if ok else None, "ng_avg": sum(ng) / len(ng) if ng else None,
            "ok_part": sum(ok) / len(ok) if ok else 0, "ng_part": sum(ng) / len(ok) if ok else sum(ng),
            "per_answer": (sum(ok) + sum(ng)) / len(ok) if ok else None,
        })
    # 待たない順。答えが出ていないものはいちばん後ろ
    rows.sort(key=lambda r: (r["per_answer"] is None, r["per_answer"] or 0))
    return rows


class AnalysisWindow(QWidget):
    closed = Signal()  # 閉じたことを小窓に知らせる（ボタンの色を戻すため）

    def closeEvent(self, e):
        super().closeEvent(e)
        self.closed.emit()

    def __init__(self, usage_path: Path, lang: str = "ja", theme: dict | None = None):
        super().__init__()
        self.path = usage_path
        self.T = TEXT.get(lang, TEXT["ja"])
        self.th = theme
        self.days: int | None = 7
        self.setWindowTitle(self.T["title"])
        self.resize(760, 820)
        self.apply_theme()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        top = QHBoxLayout()
        self.headline = QLabel()
        self.headline.setObjectName("headline")
        self.headline.setWordWrap(True)
        top.addWidget(self.headline, 1)
        group = QButtonGroup(self)
        for key, days in (("today", None), ("d7", 7), ("d30", 30)):
            b = QPushButton(self.T[key])
            b.setCheckable(True)
            b.setChecked(days == self.days)
            b.clicked.connect(lambda _=False, d=days: self.set_days(d))
            group.addButton(b)
            top.addWidget(b)
        root.addLayout(top)

        # 大きな数字のカード（回数・成功率・いちばんよいモデルの1回の答えに）
        cards = QHBoxLayout()
        self.stats = []
        for key in ("calls", "ok_rate", "per_answer"):
            f, big = self.card()
            lab = QLabel(self.T[key])
            lab.setObjectName("sub")
            f.layout().addWidget(lab)
            f.layout().addWidget(big)
            self.stats.append(big)
            cards.addWidget(f)
        root.addLayout(cards)

        self.view1 = self.chart_card(root, self.T["c1"], self.T["c1sub"], 3)
        self.view2 = self.chart_card(root, self.T["c2"], self.T["c2sub"], 2)
        self.view2.setMinimumHeight(120)

        f = QFrame()
        f.setObjectName("card")
        lay = QVBoxLayout(f)
        t = QLabel(self.T["table"])
        t.setObjectName("cardtitle")
        lay.addWidget(t)
        self.table = QTableWidget(0, len(self.T["cols"]))
        self.table.setHorizontalHeaderLabels(self.T["cols"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        lay.addWidget(self.table)
        note = QLabel(self.T["note"])
        note.setObjectName("sub")
        lay.addWidget(note)
        root.addWidget(f, 0)
        self.refresh()

    # ---- 見た目（小窓のテーマと同じ色・角・字） ----
    def col(self, key, a=None) -> str:
        q = QColor(self.th[key]) if self.th else QColor("#888")
        if a is not None:
            q.setAlpha(a)
        return f"rgba({q.red()},{q.green()},{q.blue()},{q.alpha()})"

    def apply_theme(self):
        th = self.th or {"radius": 14, "font": "Yu Gothic UI"}
        r = th["radius"]
        font = th["font"]
        bg = self.col("bg", 255)
        self.setStyleSheet(f"""
            QWidget {{ background: {bg}; color: {self.col('ink')}; font-family: '{font}'; font-size: 10pt; }}
            QLabel#headline {{ font-size: 13pt; font-weight: bold; }}
            QLabel#sub {{ color: {self.col('ink2')}; font-size: 9pt; background: transparent; }}
            QLabel#cardtitle {{ font-size: 11pt; font-weight: bold; background: transparent; }}
            QLabel#big {{ font-size: 20pt; font-weight: bold; background: transparent; }}
            QFrame#card {{ background: {self.col('track')}; border: 1px solid {self.col('edge')}; border-radius: {r}px; }}
            QPushButton {{ background: {self.col('track')}; border: 1px solid {self.col('edge')}; border-radius: {min(r, 12)}px; padding: 4px 14px; }}
            QPushButton:checked {{ background: {self.col('ok', 110)}; font-weight: bold; }}
            QTableWidget {{ background: transparent; border: none; }}
            QHeaderView::section {{ background: transparent; color: {self.col('ink2')}; border: none; padding: 4px; font-size: 9pt; }}
        """)

    def card(self):
        f = QFrame()
        f.setObjectName("card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 10, 14, 10)
        big = QLabel("—")
        big.setObjectName("big")
        return f, big

    def chart_card(self, root, title, sub, stretch):
        f = QFrame()
        f.setObjectName("card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 10, 14, 6)
        t = QLabel(title)
        t.setObjectName("cardtitle")
        s = QLabel(sub)
        s.setObjectName("sub")
        lay.addWidget(t)
        lay.addWidget(s)
        v = QChartView()
        v.setRenderHint(QPainter.Antialiasing)
        v.setStyleSheet("background: transparent;")
        v.setMinimumHeight(150)
        lay.addWidget(v, 1)
        root.addWidget(f, stretch)
        return v

    def qc(self, key, a=None) -> QColor:
        q = QColor(self.th[key]) if self.th else QColor("#888")
        if a is not None:
            q.setAlpha(a)
        return q

    def base_chart(self):
        c = QChart()
        c.setBackgroundBrush(QBrush(Qt.transparent))
        c.setBackgroundPen(QPen(Qt.NoPen))
        c.setPlotAreaBackgroundVisible(False)
        c.setMargins(QMargins(0, 0, 0, 0))
        c.setAnimationOptions(QChart.NoAnimation)
        c.legend().setLabelColor(self.qc("ink2"))
        c.legend().setFont(QFont(self.th["font"] if self.th else "Yu Gothic UI", 9))
        return c

    def style_axes(self, *axes):
        font = QFont(self.th["font"] if self.th else "Yu Gothic UI", 9)
        for a in axes:
            a.setTruncateLabels(False)  # 名前を「…」で切らない
            a.setLabelsFont(font)
            a.setLabelsColor(self.qc("ink"))
            a.setGridLineColor(self.qc("track"))
            a.setLinePen(QPen(self.qc("edge")))

    def pcol(self, provider) -> QColor:
        return QColor(self.th["api"].get(provider, self.th["ok"])) if self.th else QColor("#6ea0ff")

    # ---- 中身 ----
    def set_days(self, d):
        self.days = d
        self.refresh()

    def fmt_s(self, v):
        return self.T["sec"].format(v) if v is not None else "—"

    def refresh(self):
        rs = load(self.path, self.days)
        rows = score(rs)
        T = self.T
        if not rows:
            self.headline.setText(T["none"])
            for s in self.stats:
                s.setText("—")
            self.view1.setChart(self.base_chart())
            self.view2.setChart(self.base_chart())
            self.table.setRowCount(0)
            return
        best = rows[0]
        self.headline.setText(T["best"].format(best["name"], self.fmt_s(best["per_answer"])))
        ok_all = sum(r["ok"] for r in rows)
        self.stats[0].setText(str(len(rs)))
        self.stats[1].setText(f"{100 * ok_all / len(rs):.0f}%")
        self.stats[2].setText(self.fmt_s(best["per_answer"]))
        self.view1.setChart(self.chart_time(rows))
        self.view2.setChart(self.chart_rate(rows))

        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            per = r["per_answer"]
            vals = [
                r["name"], f"{100 * r['rate']:.0f}%（{T['count'].format(r['ok'], r['n'])}）", self.fmt_s(r["ok_avg"]), self.fmt_s(r["ng_avg"]),
                self.fmt_s(per) if per is not None else T["no_answer"], T["min"].format(per * 100 / 60) if per is not None else "—",
            ]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if j == 4:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()
        # 表は全部の行が見える高さに（スクロールさせない）
        h = self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(len(rows))) + 6
        self.table.setFixedHeight(h)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)

    # 1回の答えにかかる時間＝成功した回の時間＋失敗で待った時間（積み上げ）
    def chart_time(self, rows):
        c = self.base_chart()
        rows = list(reversed(rows))  # 横棒は下から並ぶので、待たないものを上にするため逆に
        ok_set = QBarSet(self.T["seg_ok"])
        ng_set = QBarSet(self.T["seg_ng"])
        ok_set.setColor(self.qc("ok"))
        ok_set.setBorderColor(Qt.transparent)
        ng_set.setColor(self.qc("high"))
        ng_set.setBorderColor(Qt.transparent)
        for r in rows:
            ok_set.append(round(r["ok_part"], 1))
            ng_set.append(round(r["ng_part"], 1))
        series = QHorizontalStackedBarSeries()
        series.append(ok_set)
        series.append(ng_set)
        series.setBarWidth(0.6)
        c.addSeries(series)
        ay = QBarCategoryAxis()
        ay.append([f"{r['name']}  {self.fmt_s(r['per_answer']) if r['per_answer'] is not None else self.T['no_answer']}" for r in rows])
        ax = QValueAxis()
        ax.setMin(0)
        ax.setMax(max(5, max(r["ok_part"] + r["ng_part"] for r in rows) * 1.1))
        ax.setLabelFormat("%.0f")
        self.style_axes(ax, ay)
        ay.setGridLineVisible(False)
        c.addAxis(ay, Qt.AlignLeft)
        c.addAxis(ax, Qt.AlignBottom)
        series.attachAxis(ay)
        series.attachAxis(ax)
        c.legend().setAlignment(Qt.AlignBottom)
        return c

    # 成功率（会社の色）
    def chart_rate(self, rows):
        c = self.base_chart()
        rows = list(reversed(rows))
        series = QHorizontalStackedBarSeries()
        # 1本ずつ会社の色にするため、会社ごとに組を分けて積む（ほかの会社の分は0）
        for p in PROVIDER:
            s = QBarSet(PROVIDER[p])
            s.setColor(self.pcol(p))
            s.setBorderColor(Qt.transparent)
            for r in rows:
                s.append(round(100 * r["rate"]) if r["provider"] == p else 0)
            series.append(s)
        series.setBarWidth(0.6)
        c.addSeries(series)
        ay = QBarCategoryAxis()
        ay.append([f"{r['name']}  {100 * r['rate']:.0f}%" for r in rows])
        ax = QValueAxis()
        ax.setRange(0, 100)
        ax.setLabelFormat("%.0f%%")
        self.style_axes(ax, ay)
        ay.setGridLineVisible(False)
        c.addAxis(ay, Qt.AlignLeft)
        c.addAxis(ax, Qt.AlignBottom)
        series.attachAxis(ay)
        series.attachAxis(ax)
        c.legend().hide()
        return c


if __name__ == "__main__":
    # 試すとき：.venv\Scripts\python.exe analysis.py [画像に書き出すファイル名] [テーマ名]
    import sys

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    from widget import THEMES

    theme = THEMES.get(sys.argv[2] if len(sys.argv) > 2 else "midnight", THEMES["midnight"])
    w = AnalysisWindow(Path(__file__).resolve().parent.parent / "cheap-llm-mcp" / "usage.jsonl", "ja", theme)
    if len(sys.argv) > 1:
        w.setAttribute(Qt.WA_DontShowOnScreen)  # 画面には出さずに、画像にだけ書き出す
    w.show()
    if len(sys.argv) > 1:
        app.processEvents()
        w.grab().save(sys.argv[1])
        sys.exit(0)
    sys.exit(app.exec())
