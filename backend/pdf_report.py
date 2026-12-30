"""Pure-Python Weekly PDF Wellness Report generator (PDF 1.4, zero dependencies).

Renders a crisp, multi-section, light-themed A4 wellness report with KPI tiles,
vector bar charts, mood patterns, top Shapley drivers, journal reflections,
goal progress, and next-week action recommendations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _esc_pdf(text: Any) -> str:
    """Escape text for PDF literal strings using safe WinAnsi/ASCII characters."""
    s = "" if text is None else str(text)
    # Normalize common unicode characters to clean ASCII equivalents for built-in Helvetica
    replacements = {
        "\u2013": "-",
        "\u2014": "-",
        "\u2192": "->",
        "\u2022": "-",
        "\u00b1": "+/-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2264": "<=",
        "\u2265": ">=",
        "\u00d7": "x",
        "\u0394": "d",
        "\u00b2": "2",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_text(text: str, max_chars: int = 86) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


class _PDFCanvas:
    """Minimal A4 PDF 1.4 vector canvas (595.28 x 841.89 pt)."""

    W = 595.28
    H = 841.89

    def __init__(self) -> None:
        self.pages: list[list[str]] = [[]]

    @property
    def cur(self) -> list[str]:
        return self.pages[-1]

    def new_page(self) -> None:
        self.pages.append([])

    def rect(self, x: float, y: float, w: float, h: float, fill: tuple[float, float, float] | None = None, stroke: tuple[float, float, float] | None = None, lw: float = 0.7) -> None:
        cmds = ["q"]
        if fill:
            cmds.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke:
            cmds.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {lw:.2f} w")
        cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re")
        if fill and stroke:
            cmds.append("B")
        elif fill:
            cmds.append("f")
        else:
            cmds.append("S")
        cmds.append("Q")
        self.cur.append(" ".join(cmds))

    def line(self, x1: float, y1: float, x2: float, y2: float, color: tuple[float, float, float] = (0.85, 0.90, 0.89), lw: float = 0.7) -> None:
        self.cur.append(
            f"q {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {lw:.2f} w "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def text(self, x: float, y: float, txt: Any, size: float = 10, font: str = "F1", color: tuple[float, float, float] = (0.08, 0.17, 0.16)) -> None:
        safe = _esc_pdf(txt)
        self.cur.append(
            f"BT /{font} {size:.1f} Tf {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm ({safe}) Tj ET"
        )

    def build_bytes(self) -> bytes:
        # Object layout:
        # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold, then page/content pairs
        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        add_obj(b"")  # placeholder 1: Catalog
        add_obj(b"")  # placeholder 2: Pages
        f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

        page_ids: list[int] = []
        for ops in self.pages:
            stream_data = "\n".join(ops).encode("latin-1", "replace")
            content_obj = (
                f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream"
            )
            content_id = add_obj(content_obj)
            page_obj = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.W:.2f} {self.H:.2f}] "
                f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            page_ids.append(add_obj(page_obj))

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def generate_weekly_pdf_report(report_data: dict[str, Any]) -> bytes:
    """Build a polished weekly wellness PDF report from real user data."""
    pdf = _PDFCanvas()
    c_ink = (0.07, 0.16, 0.15)
    c_soft = (0.31, 0.42, 0.40)
    c_muted = (0.49, 0.60, 0.58)
    c_teal = (0.05, 0.58, 0.53)
    c_indigo = (0.39, 0.40, 0.95)
    c_emerald = (0.06, 0.72, 0.51)
    c_coral = (0.88, 0.11, 0.28)
    c_border = (0.85, 0.90, 0.89)
    c_card = (0.96, 0.98, 0.98)

    # Header banner (soft airy pastel mint-sky!)
    pdf.rect(0, 742, 595.28, 100, fill=(0.93, 0.99, 0.98))
    pdf.rect(0, 740, 595.28, 3, fill=c_teal)
    pdf.text(42, 804, "MANSIK AI  |  WEEKLY WELLNESS REPORT", size=9.5, font="F2", color=c_teal)
    pdf.text(42, 778, report_data.get("user_name", "Wellness Member"), size=20, font="F2", color=c_ink)
    period = report_data.get("period_label", "Last 7 Days")
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf.text(42, 756, f"Report Window: {period}   |   Generated: {generated}", size=9.5, font="F1", color=c_soft)

    y = 716
    # KPI Row
    kpis = report_data.get("kpis", [])
    card_w = 122
    gap = 10
    for i, k in enumerate(kpis[:4]):
        cx = 42 + i * (card_w + gap)
        pdf.rect(cx, y - 54, card_w, 60, fill=c_card, stroke=c_border, lw=0.8)
        pdf.text(cx + 10, y - 10, k.get("label", ""), size=8, font="F2", color=c_muted)
        pdf.text(cx + 10, y - 32, k.get("value", "-"), size=16.5, font="F2", color=c_ink)
        pdf.text(cx + 10, y - 46, k.get("sub", ""), size=7.8, font="F1", color=c_teal)

    y -= 82

    # Section: Weekly Score & Mood Bars
    pdf.text(42, y, "1. WEEKLY MOOD & ENERGY SNAPSHOT", size=10, font="F2", color=c_teal)
    pdf.line(42, y - 5, 553, y - 5, color=c_border)
    y -= 20

    daily_series = report_data.get("daily_mood_series", [])
    chart_h = 84
    chart_x = 58
    chart_w = 480
    chart_y = y - chart_h
    pdf.rect(42, chart_y - 16, 511, chart_h + 28, fill=(0.985, 0.995, 0.994), stroke=c_border, lw=0.6)

    for gv in [1, 3, 5]:
        gy = chart_y + (gv / 5.0) * chart_h
        pdf.line(chart_x, gy, chart_x + chart_w, gy, color=(0.90, 0.93, 0.93), lw=0.5)
        pdf.text(46, gy - 3, str(gv), size=7, font="F1", color=c_muted)

    n = max(len(daily_series), 1)
    slot = chart_w / n
    for i, item in enumerate(daily_series):
        bx = chart_x + i * slot + slot * 0.22
        bw = max(10, slot * 0.26)
        m_val = float(item.get("mood") or 0)
        e_val = float(item.get("energy") or 0)
        if m_val > 0:
            mh = (m_val / 5.0) * chart_h
            pdf.rect(bx, chart_y, bw, mh, fill=c_teal)
        if e_val > 0:
            eh = (e_val / 5.0) * chart_h
            pdf.rect(bx + bw + 3, chart_y, bw, eh, fill=c_indigo)
        pdf.text(bx, chart_y - 11, item.get("label", ""), size=7.2, font="F1", color=c_soft)

    pdf.text(412, chart_y + chart_h + 4, "Teal: Mood (1-5)   Indigo: Energy (1-5)", size=7, font="F1", color=c_muted)
    y = chart_y - 38

    # Section: Personal Insights
    pdf.text(42, y, "2. PERSONALIZED INSIGHTS", size=10, font="F2", color=c_teal)
    pdf.line(42, y - 5, 553, y - 5, color=c_border)
    y -= 20

    insights = report_data.get("insights", [])
    if not insights:
        insights = [{"title": "Keep logging daily", "detail": "Add predictions, moods, and journals to unlock trend-based insights."}]
    for ins in insights[:4]:
        if y < 120:
            pdf.new_page()
            y = 785
        pdf.text(48, y, f"- {ins.get('title', '')}", size=9.5, font="F2", color=c_ink)
        y -= 12
        for line in _wrap_text(ins.get("detail", ""), 92)[:2]:
            pdf.text(56, y, line, size=8.6, font="F1", color=c_soft)
            y -= 11
        y -= 4

    y -= 8
    # Section: Top Shapley Feature Drivers from latest prediction
    pdf.text(42, y, "3. LATEST ML SCORE EXPLANATION (SHAPLEY IMPACTS)", size=10, font="F2", color=c_teal)
    pdf.line(42, y - 5, 553, y - 5, color=c_border)
    y -= 18

    contribs = report_data.get("contributions", [])
    if contribs:
        pdf.text(48, y, "Factor", size=8, font="F2", color=c_muted)
        pdf.text(215, y, "Your Value", size=8, font="F2", color=c_muted)
        pdf.text(320, y, "Avg Baseline", size=8, font="F2", color=c_muted)
        pdf.text(460, y, "SHAP Impact", size=8, font="F2", color=c_muted)
        y -= 13
        for c in contribs[:6]:
            impact = float(c.get("impact", 0.0))
            col = c_emerald if impact > 0.02 else (c_coral if impact < -0.02 else c_soft)
            pdf.text(48, y, str(c.get("label", ""))[:26], size=8.5, font="F1", color=c_ink)
            pdf.text(215, y, str(c.get("value", ""))[:18], size=8.5, font="F1", color=c_soft)
            pdf.text(320, y, str(c.get("baseline_value", ""))[:18], size=8.5, font="F1", color=c_soft)
            pdf.text(460, y, f"{impact:+.2f} pts", size=8.5, font="F2", color=col)
            y -= 13
    else:
        pdf.text(48, y, "No ML score assessment recorded yet.", size=8.8, font="F1", color=c_soft)
        y -= 14

    y -= 10
    # Section: Mood Patterns & Goals
    if y < 220:
        pdf.new_page()
        y = 785
    pdf.text(42, y, "4. MOOD PATTERNS & HABIT GOALS", size=10, font="F2", color=c_teal)
    pdf.line(42, y - 5, 553, y - 5, color=c_border)
    y -= 18

    patterns = report_data.get("mood_patterns", {})
    pdf.text(
        48,
        y,
        f"Best day of week: {patterns.get('best_day') or 'N/A'}   |   "
        f"Top emotion: {patterns.get('top_emotion') or 'N/A'}   |   "
        f"Journal streak: {report_data.get('journal_streak', 0)} day(s)",
        size=8.8,
        font="F1",
        color=c_ink,
    )
    y -= 16

    goals = report_data.get("goals", [])
    if goals:
        for g in goals[:5]:
            status = "DONE" if g.get("completed_today") else "OPEN"
            pdf.text(48, y, f"[{status}]  {g.get('title', '')[:50]}  ({g.get('category', '')})  -  Streak: {g.get('streak', 0)}d", size=8.5, font="F1", color=c_soft)
            y -= 13
    else:
        pdf.text(48, y, "No active wellness goals configured yet.", size=8.5, font="F1", color=c_soft)
        y -= 13

    y -= 10
    # Section: Next Week Action Plan
    if y < 140:
        pdf.new_page()
        y = 785
    pdf.text(42, y, "5. RECOMMENDED FOCUS FOR NEXT WEEK", size=10, font="F2", color=c_teal)
    pdf.line(42, y - 5, 553, y - 5, color=c_border)
    y -= 18

    recs = report_data.get("recommendations", [])
    if recs:
        for r in recs[:4]:
            gain = float(r.get("estimated_gain", 0))
            gain_str = f" (+{gain:.2f} pts est.)" if gain > 0 else ""
            pdf.text(48, y, f"- {r.get('title', '')}{gain_str}", size=9, font="F2", color=c_ink)
            y -= 11
            for line in _wrap_text(r.get("description", ""), 92)[:1]:
                pdf.text(56, y, line, size=8.2, font="F1", color=c_soft)
                y -= 11
            y -= 3
    else:
        pdf.text(48, y, "- Run a fresh score check and log 3+ moods next week to generate personalized targets.", size=8.8, font="F1", color=c_soft)

    # Footer disclaimer on every page
    for i, _ops in enumerate(pdf.pages):
        pdf.pages[i].append(
            f"q 0.85 0.90 0.89 RG 0.6 w 42 46 m 553 46 l S Q"
        )
        safe_footer = _esc_pdf(
            f"Mansik AI Wellness Report (Informational only - not a clinical diagnosis)   |   Page {i + 1} of {len(pdf.pages)}"
        )
        pdf.pages[i].append(
            f"BT /F1 7.6 Tf 0.49 0.60 0.58 rg 1 0 0 1 42 32 Tm ({safe_footer}) Tj ET"
        )

    return pdf.build_bytes()
