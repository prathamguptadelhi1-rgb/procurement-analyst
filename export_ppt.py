"""The slides: a summary, the work list, then one slide per question. Each title is the finding, not the topic."""
from io import BytesIO

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from . import findings
from .analyse import actions
from .screen import action_id, latest_talks
from .numbers import inr

INK, MUTED, RED, GREY, PALE, PAGE = "22272D", "5D656E", "B4232A", "9AA2AA", "E3E6E9", "F3F4F6"
SHADES = ["2B3138", "3F474F", "545D66", "6A737D", "808993", "969EA7", "ABB2B9", "C0C6CB"]
W, H, M = 13.333, 7.5, 0.6


def _rgb(h):
    return RGBColor.from_string(h)


def _text(slide, x, y, w, h, paras, size=14, color=INK, bold=False, align=None, anchor=None, gap=6):
    tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if anchor:
        tf.vertical_anchor = anchor
    for i, t in enumerate([paras] if isinstance(paras, str) else paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = t
        p.font.size, p.font.bold, p.font.name, p.font.color.rgb = Pt(size), bold, "Calibri", _rgb(color)
        p.space_after = Pt(gap)
        if align:
            p.alignment = align
    return tf


def _rect(slide, x, y, w, h, color):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = _rgb(color)
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def _short(t, n):
    t = str(t)
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _slide(prs, title, footer):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = _rgb(PAGE)
    _text(s, M, 0.45, W - 2 * M, 1.0, title, 24, bold=True, anchor=MSO_ANCHOR.TOP)
    _text(s, M, H - 0.42, W - 2 * M, 0.25, footer, 10, MUTED)
    return s


def _bars(slide, labels, series, colors, fmt, title, stacked=False, top=1.65, height=4.9, width=5.9):
    cd = CategoryChartData()
    cd.categories = [_short(x, 30) for x in labels]
    for name, vals in series:
        cd.add_series(name, [float(v) for v in vals])
    _text(slide, M, top - 0.02, width, 0.3, title, 12, MUTED)
    ch = slide.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED if stacked else XL_CHART_TYPE.BAR_CLUSTERED, Inches(M - 0.1), Inches(top + 0.25),
                                Inches(width), Inches(height - 0.25), cd).chart
    ch.font.size, ch.font.name, ch.font.color.rgb = Pt(11), "Calibri", _rgb(INK)
    ch.has_title = False
    ch.has_legend = stacked
    if stacked:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    ch.category_axis.reverse_order = True
    ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ch.category_axis.format.line.color.rgb = _rgb(GREY)
    ch.category_axis.has_major_gridlines = False
    ch.value_axis.visible = False
    ch.value_axis.has_major_gridlines = False
    ch.value_axis.minimum_scale = 0
    plot = ch.plots[0]
    plot.gap_width = 45
    if stacked:
        plot.overlap = 100
    else:
        plot.has_data_labels = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = fmt, False
        plot.data_labels.font.size = Pt(11)
    for ser, c in zip(plot.series, colors):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = _rgb(c)
        ser.invert_if_negative = False


def _table(slide, heads, rows, widths, top=1.7):
    x, w = 6.85, W - M - 6.85
    if not rows:
        return top
    shape = slide.shapes.add_table(len(rows) + 1, len(heads), Inches(x), Inches(top), Inches(w), Inches(0.31 * (len(rows) + 1)))
    t = shape.table
    shape._element.graphic.graphicData.tbl.tblPr.set("bandRow", "0")
    for j, cw in enumerate(widths):
        t.columns[j].width = Inches(w * cw / sum(widths))
    for i, row in enumerate([heads] + rows):
        t.rows[i].height = Inches(0.31)
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.margin_left = c.margin_right = Inches(0.06)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.fill.solid()
            c.fill.fore_color.rgb = _rgb(INK if i == 0 else PAGE if i % 2 else PALE)
            p = c.text_frame.paragraphs[0]
            p.text = str(v)
            p.font.size, p.font.name, p.font.bold = Pt(11), "Calibri", i == 0
            p.font.color.rgb = _rgb("FFFFFF" if i == 0 else INK)
            p.alignment = PP_ALIGN.LEFT if j == 0 or (isinstance(rows[0][j], str) and rows[0][j][:1] not in "₹-0123456789") else PP_ALIGN.RIGHT
    return top + 0.31 * (len(rows) + 1)


def _notes(slide, lines, top):
    _text(slide, 6.85, top + 0.25, W - M - 6.85, H - top - 0.9, lines, 13, INK, gap=5)


def _strip(slide, r, y, h):
    """Every rupee of spend, cut by category to scale, with the imported part in red underneath."""
    c = r.categories[r.categories["value"] > 0]
    big = c[c["share"] >= 4].head(8)
    rest = c.drop(big.index)
    blocks = [(x.category, x.value, x.Import) for x in big.itertuples()]
    if len(rest):
        blocks.append((f"{len(rest)} smaller", rest["value"].sum(), rest["Import"].sum()))
    total, x, full = sum(b[1] for b in blocks), M, W - 2 * M
    for i, (name, v, imp) in enumerate(blocks):
        w = full * v / total
        b = _rect(slide, x, y, w - 0.03, h, SHADES[min(i, len(SHADES) - 1)])
        if w > 1.0:
            tf = b.text_frame
            tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.BOTTOM
            tf.margin_left = tf.margin_right = Inches(0.08)
            for k, t in enumerate((_short(name, int(w * 14)), inr(v, 1))):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                p.text, p.alignment = t, PP_ALIGN.LEFT
                p.font.size, p.font.name, p.font.color.rgb = Pt(12), "Calibri", _rgb("FFFFFF" if i < 5 else INK)
        if imp > 0:
            _rect(slide, x, y + h + 0.05, max((w - 0.03) * min(imp / v, 1), 0.01), 0.14, RED)
        x += w


def build_presentation(r, title, done=frozenset(), talks=()):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = title
    div, unit = (1e7, "₹ crore") if r.spend >= 1e8 else (1e5, "₹ lakh")

    s = _slide(prs, "", title)
    _text(s, M, 0.7, W - 2 * M, 0.4, title, 16, MUTED)
    _text(s, M, 1.15, W - 2 * M - 1.5, 1.5, findings.headline(r), 34, bold=True)
    _strip(s, r, 3.05, 1.35)
    _text(s, M, 4.75, W - 2 * M, 0.3, "Each block is a category, drawn to scale. Red marks the part bought abroad.", 12, MUTED)
    one = int((r.leads["vendors"] == 1).sum())
    facts = [(f"{r.import_pct:.0f}%", "of spend bought abroad"), (inr(r.gap, 1), "paid above your own price for the same item, on an order no bigger"),
             (str(one), "category with a single vendor" if one == 1 else "categories with a single vendor")]
    for i, (n, t) in enumerate(facts):
        x = M + i * (W - 2 * M) / 3
        _text(s, x, 5.45, 3.8, 0.5, n, 26, bold=True)
        _text(s, x, 6.0, 3.6, 0.6, t, 14, MUTED)

    ours = latest_talks(r.lines, talks)
    jobs = [a for a in actions(r) if action_id(a) not in done and not (a["kind"] == "price" and a["name"] in ours)][:7]
    if jobs:
        s = _slide(prs, "What to do first", title)
        for i, a in enumerate(jobs):
            do, why, what = findings.action(a, r)
            y = 1.3 + i * 0.79
            _text(s, M, y, 9.4, 0.7, [_short(do, 95)], 15, bold=True, gap=1)
            _text(s, M, y + 0.31, 9.4, 0.4, _short(why, 175), 12, MUTED)
            _text(s, W - M - 2.6, y, 2.6, 0.35, inr(a["worth"], 1), 16, bold=True, align=PP_ALIGN.RIGHT)
            _text(s, W - M - 2.6, y + 0.31, 2.6, 0.3, what, 11, MUTED, align=PP_ALIGN.RIGHT)

    top = r.categories[r.categories["value"] > 0].head(10)
    f = findings.categories(r)
    s = _slide(prs, f[0], title)
    _bars(s, top["category"], [("Spend", top["value"] / div)], [INK], "#,##0.0", f"Spend by category, {unit}")
    end = _table(s, ["Category", "Spend", "Share", "Running"], [[_short(x.category, 28), inr(x.value), f"{x.share:.1f}%", f"{x.running:.1f}%"]
                                                                for x in top.itertuples()], [3, 1.4, 0.9, 1])
    _notes(s, f[1:], end)

    f = findings.imports(r)
    s = _slide(prs, f[0], title)
    imp = r.categories.sort_values("Import", ascending=False)
    imp = imp[(imp["value"] > 0) & (imp["Import"] > 0)].head(10)
    if len(imp):
        _bars(s, imp["category"], [(n, imp[k] / div) for k, n in (("Domestic", "India"), ("Import", "Abroad"), ("Unknown", "Country unknown"))],
              [INK, RED, GREY], "#,##0.0", f"Categories with the most imports, {unit}", stacked=True)
    end = _table(s, ["Country", "Spend", "Share of all"], [[_short(x.country, 30), inr(x.value), f"{x.share:.1f}%"]
                                                           for x in r.countries.head(8).itertuples()], [3, 1.5, 1.2])
    _notes(s, f[1:], end)

    f = findings.prices(r)
    s = _slide(prs, f[0], title)
    gap = r.items[r.items["gap"] > 0].head(8)
    if len(gap):
        d2, u2 = (1e7, "₹ crore") if gap["gap"].iloc[0] >= 1e8 else (1e5, "₹ lakh")
        _bars(s, gap["label"], [("Gap", gap["gap"] / d2)], [INK], "#,##0.0", f"Paid above your own price, {u2}")
        end = _table(s, ["Item", "Average", "Cheapest from", "Its price", "Gap"],
                     [[_short(x.label, 24), findings.price(x.avg), _short(x.worst_best_vendor, 20), findings.price(x.worst_best), inr(x.gap)]
                      for x in gap.itertuples()], [2.2, 1, 2, 1, 1.1])
        _notes(s, f[1:] + findings.changes(r) * bool(r.change_names[0]), end)

    f = findings.vendors(r)
    s = _slide(prs, f[0] if f else "Vendors", title)
    lead = r.leads.head(10)
    if len(lead):
        _bars(s, lead["category"], [("Share", lead["share"] / 100)], [INK], "0%", "Largest vendor's share of each category")
        end = _table(s, ["Category", "Largest vendor", "Share", "Vendors"],
                     [[_short(x.category, 24), _short(x.vendor, 24), f"{x.share:.0f}%", str(x.vendors)] for x in lead.itertuples()], [2.2, 2.4, 0.8, 0.9])
        _notes(s, f[1:], end)

    f = findings.types(r)
    s = _slide(prs, "What kind of material the money buys", title)
    t = r.types[r.types["value"] > 0]
    _bars(s, t["type"], [("Spend", t["value"] / div)], [INK], "#,##0.0", f"Spend by material type, {unit}")
    end = _table(s, ["Type", "Spend", "Share", "Vendors"], [[x.type, inr(x.value), f"{x.share:.1f}%", str(x.vendors)] for x in t.itertuples()], [2, 1.5, 1, 1])
    _notes(s, f, end)

    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()
