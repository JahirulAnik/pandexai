"""A dashboard as slides or as a document. The charts are real ones: whoever gets the file can click them and
change them in PowerPoint and Word. Each stands with a sentence that says what it shows."""
import io
import os
from datetime import date

from pivoter import in_words
from views import title_of, view_of
from wording import card_line, finding, written

INK, INK_2, LINE, REST = "1F2B2A", "5B6967", "D9DFDD", "B4BFBC"
SERIES = ("257DE0", "F47230", "00A586", "E09A00", "E0699A", "008A17")
MOST_CARDS, LINES_ON_A_SLIDE, SLIDES_FOR_A_TABLE, COLUMNS_ON_A_SLIDE = 8, 13, 3, 9
WIDE, HIGH = 13.333, 7.5
CHART_XML = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Report:
    """Everything a report says, whatever kind of file it becomes: [{"title", "visual", "view", "says"}] for
    each page of the dashboard."""

    def __init__(self, plan, source, today=None):
        self.title, self.source, self.today = plan.title, source, today or date.today()
        self.accent = readable(plan.color or "#0c7a74")
        self.logo = plan.logo if plan.logo and os.path.splitext(plan.logo)[1].lower() in (".png", ".jpg", ".jpeg", ".gif") else None
        self.pages = [{"name": name, "parts": []} for name in plan.pages or [None]]
        for visual in plan.parsed:
            view = view_of(visual, plan.table, plan.dates)
            self.pages[visual.get("page", 0)]["parts"].append({"title": title_of(visual), "visual": visual, "view": view, "says": finding(visual, view)})
        self.rows = plan.table.rows_of_main() if hasattr(plan.table, "belongs") else len(plan.table)

    @property
    def about(self):
        import pandas as pd

        return f"{self.source}, {in_words(pd.Period(self.today, 'D'), 'day')}"

    def cards(self, page):
        return [p for p in page["parts"] if p["view"]["kind"] == "card"]

    def others(self, page):
        return [p for p in page["parts"] if p["view"]["kind"] != "card"]

    def lines(self):
        """The key figures as text, for a mail."""
        return [card_line(card["title"], card["view"]) for page in self.pages for card in self.cards(page)]


def readable(color):
    """A company's yellow can't be seen on white. It is made darker until it can."""
    channels = [int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    while _light(channels) > 0.3:
        channels = [c * 0.94 for c in channels]
    return "".join(f"{round(c):02X}" for c in channels)


def _light(channels):
    r, g, b = ((c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4) for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# ---------------------------------------------------------------- the charts, for both programs


def number_format(view, values, short=False):
    """How PowerPoint and Word write the numbers of a chart."""
    if view.get("unit") == "%":
        return "0%" if short and max(map(abs, values), default=0) >= 0.1 else "0.0%"
    most = max(map(abs, values), default=0)
    plain = '#,##0.0,,"M"' if short and most >= 5e6 else '#,##0,"K"' if short and most >= 5e4 else "#,##0" if most >= 100 or all(float(v).is_integer() for v in values) else "#,##0.00"
    return f'{plain}" {view["unit"]}"' if view.get("unit") else plain


def chart_of(visual, view, accent):
    """What kind of chart it becomes: (type, data, how it is drawn), or None if it is a table or a note."""
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.enum.chart import XL_CHART_TYPE as T

    kind, wish = view["kind"], visual["type"]
    if kind == "scatter":
        data = XyChartData()
        dots = data.add_series(view["heads"][1])
        for _name, x, y in view["points"][:200]:
            dots.add_data_point(x, y)
        return T.XY_SCATTER, data, {"dots": view["points"][:200], "values": [p[2] for p in view["points"]]}
    if kind == "spread":
        data = CategoryChartData()
        data.categories = [written(b[0]) for b in view["bins"]]
        data.add_series("Rows", [b[2] for b in view["bins"]])
        return T.COLUMN_CLUSTERED, data, {"colors": [accent], "gap": 6, "values": [b[2] for b in view["bins"]]}
    if kind not in ("time", "groups"):
        return None
    data, names, series = CategoryChartData(), view["names"], view["series"]
    if wish == "waterfall":
        return _steps(view, accent)
    _name_the_categories(data, view)
    for s in series:
        data.add_series(s["name"], s["values"])
    split, values = bool(view.get("split")), [v for s in series for v in s["values"] if v is not None]
    colors, slot = [], 0
    for s in series:
        role = s.get("role")
        if role in ("before", "rest"):
            colors.append(REST)
        elif role in ("forecast", "low", "high"):
            colors.append(accent if role == "forecast" else REST)
        else:
            colors.append(SERIES[slot % len(SERIES)] if split else accent)
            slot += 1
    look = {"colors": colors, "roles": [s.get("role") for s in series], "values": values, "legend": split or len(series) > 1}
    if kind == "time":
        if wish == "share":
            return T.COLUMN_STACKED_100, data, {**look, "gap": 45}
        if split and wish in ("columns", "area"):
            return (T.COLUMN_STACKED if wish == "columns" else T.AREA_STACKED), data, {**look, "gap": 45}
        return (T.COLUMN_CLUSTERED if wish == "columns" else T.LINE), data, {**look, "gap": 45}
    if wish in ("donut", "share"):
        # The biggest part first, but each one in the color that it also has in the dashboard.
        colors = [REST if n == "Other" else SERIES[i % len(SERIES)] for i, n in enumerate(names)]
        order = sorted(range(len(names)), key=lambda i: (names[i] == "Other", -(series[0]["values"][i] or 0)))
        data = CategoryChartData()
        data.categories = [names[i] for i in order]
        data.add_series(series[0]["name"], [series[0]["values"][i] for i in order])
        return T.DOUGHNUT, data, {**look, "colors": [colors[i] for i in order], "legend": True}
    if split:
        return T.BAR_STACKED, data, {**look, "gap": 45}
    if wish == "columns":
        return T.COLUMN_CLUSTERED, data, {**look, "gap": 45, "labels": len(names) <= 12 and len(series) == 1}
    return T.BAR_CLUSTERED, data, {**look, "gap": 40, "labels": len(series) == 1}


def _name_the_categories(data, view):
    """Months stand below their year, which is written only once."""
    short = view.get("short")
    if not short or short[0][0] is None or len(short) > 120:
        data.categories = view["names"]
        return
    years = {}
    for year, name in short:
        if year not in years:
            years[year] = data.add_category(year)
        years[year].add_sub_category(name)


def _steps(view, accent):
    """A waterfall: columns that stand on an invisible one."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE as T

    data, values, level = CategoryChartData(), [v or 0 for v in view["series"][0]["values"]], 0
    base, more, less = [], [], []
    for value in values:
        base.append(min(level, level + value))
        more.append(max(value, 0))
        less.append(max(-value, 0))
        level += value
    data.categories = [*(" ".join(filter(None, reversed(s))) for s in view["short"]), "All"] if view.get("short") else [*view["names"], "All"]
    for name, column in (("Until then", [*base, 0]), ("More", [*more, 0]), ("Less", [*less, 0]), ("All", [*[0] * len(values), level])):
        data.add_series(name, column)
    return T.COLUMN_STACKED, data, {"colors": [None, accent, "C4502B", INK_2], "gap": 30, "values": [*values, level]}


def draw(chart, kind, look, view, size):
    """Colors, lines and letters, the same in every file. size is the one of the letters."""
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE as T
    from pptx.enum.chart import (
        XL_LABEL_POSITION,
        XL_LEGEND_POSITION,
        XL_MARKER_STYLE,
        XL_TICK_LABEL_POSITION,
        XL_TICK_MARK,
    )
    from pptx.enum.dml import MSO_LINE
    from pptx.util import Pt

    def rgb(code):
        return RGBColor.from_string(code)

    chart.has_title, chart.font.size, chart.font.color.rgb, chart.font.name = False, Pt(size), rgb(INK_2), "Calibri"
    chart.has_legend = bool(look.get("legend"))
    if chart.has_legend:
        chart.legend.position, chart.legend.include_in_layout = (XL_LEGEND_POSITION.RIGHT if kind == T.DOUGHNUT else XL_LEGEND_POSITION.TOP), False
        chart.legend.font.size = Pt(size)
    plot = chart.plots[0]
    if kind == T.DOUGHNUT:
        for i, color in enumerate(look["colors"]):
            fill = plot.series[0].points[i].format.fill
            fill.solid()
            fill.fore_color.rgb = rgb(color)
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.show_percentage, labels.show_value, labels.number_format, labels.number_format_is_linked = True, False, "0%", False
        labels.font.size, labels.font.bold, labels.font.color.rgb = Pt(size), True, rgb("FFFFFF")
        return
    across, up = chart.category_axis, chart.value_axis
    values, is_bar = look["values"], kind in (T.BAR_CLUSTERED, T.BAR_STACKED)
    up.has_major_gridlines, up.major_tick_mark, across.major_tick_mark = not look.get("labels"), XL_TICK_MARK.NONE, XL_TICK_MARK.NONE
    if up.has_major_gridlines:
        up.major_gridlines.format.line.color.rgb, up.major_gridlines.format.line.width = rgb(LINE), Pt(0.75)
    up.format.line.fill.background()
    across.format.line.color.rgb = rgb(REST)
    across.has_major_gridlines = False
    across.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    across.tick_labels.font.size = up.tick_labels.font.size = Pt(size)
    up.tick_labels.number_format, up.tick_labels.number_format_is_linked = "0%" if kind == T.COLUMN_STACKED_100 else number_format(view, values, True), False
    if look.get("labels"):
        up.visible = False
    if kind == T.XY_SCATTER:
        dots = plot.series[0]
        dots.format.line.fill.background()
        dots.marker.style, dots.marker.size = XL_MARKER_STYLE.CIRCLE, 8
        dots.marker.format.fill.solid()
        dots.marker.format.fill.fore_color.rgb = rgb(look["accent"])
        dots.marker.format.line.color.rgb = rgb("FFFFFF")
        across.has_title = up.has_title = True
        across.axis_title.text_frame.text, up.axis_title.text_frame.text = view["heads"]
        across.has_major_gridlines = False
        across.tick_labels.number_format, across.tick_labels.number_format_is_linked = number_format({"unit": view["units"][0]}, [p[1] for p in look["dots"]], True), False
        up.tick_labels.number_format, up.tick_labels.number_format_is_linked = number_format({"unit": view["units"][1]}, values, True), False
        for title in (across.axis_title, up.axis_title):
            title.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
            title.text_frame.paragraphs[0].runs[0].font.bold = False
        for i, name in _names_with_room(look["dots"]):
            label = dots.points[i].data_label
            label.text_frame.text, label.position = name, XL_LABEL_POSITION.ABOVE
            label.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
        return
    if look.get("gap") is not None and kind not in (T.LINE, T.AREA_STACKED):
        plot.gap_width = look["gap"]
        plot.overlap = 100 if kind in (T.COLUMN_STACKED, T.BAR_STACKED, T.COLUMN_STACKED_100) else 0
    for i, series in enumerate(plot.series):
        color, role = look["colors"][i], (look.get("roles") or [None] * 9)[i] if i < len(look.get("roles") or [None] * 9) else None
        if kind == T.LINE:
            line = series.format.line
            line.color.rgb, line.width, series.smooth, series.marker.style = rgb(color), Pt(2.5 if role is None or role == "forecast" else 1.5), False, XL_MARKER_STYLE.NONE
            if role in ("forecast", "low", "high"):
                line.dash_style = MSO_LINE.DASH if role == "forecast" else MSO_LINE.ROUND_DOT
        elif color is None:
            series.format.fill.background()
        else:
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = rgb(color)
    if look.get("labels"):
        plot.has_data_labels = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = number_format(view, values), False
        plot.data_labels.position, plot.data_labels.font.size, plot.data_labels.font.color.rgb = XL_LABEL_POSITION.OUTSIDE_END, Pt(size), rgb(INK)
    if is_bar:  # the first one on top, and the numbers below all of them
        across.tick_labels.font.color.rgb, across.reverse_order, up.tick_label_position = rgb(INK), True, XL_TICK_LABEL_POSITION.HIGH


def _names_with_room(dots, most=6):
    """The dots that stand out, as long as their names don't cover each other."""
    wide, high = (max(abs(d[i]) for d in dots) or 1 for i in (1, 2))
    taken = []
    for i, (name, x, y) in enumerate(dots[:12]):
        if len(taken) < most and all(abs(x - a) / wide > 0.07 or abs(y - b) / high > 0.07 for a, b in taken):
            taken.append((x, y))
            yield i, name


# ---------------------------------------------------------------- PowerPoint


def write_slides(report, path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(WIDE), Inches(HIGH)
    _give_theme(deck.slide_master.part, report.accent)
    deck.core_properties.title, deck.core_properties.author = report.title, ""
    titled = deck.slide_layouts[5]

    def rgb(code):
        return RGBColor.from_string(code)

    def words(shape, text, size, color=INK, bold=False):
        frame = shape.text_frame
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.word_wrap, frame.margin_left, frame.margin_right, frame.margin_top, frame.margin_bottom = True, 0, 0, 0, 0
        frame.text = text
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, rgb(color)
        return frame

    def box(slide, x, y, w, h):
        return slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))

    def begin(title, says="", size=26):
        slide = deck.slides.add_slide(titled)
        head = slide.shapes.title
        head.left, head.top, head.width, head.height = Inches(0.7), Inches(0.5), Inches(WIDE - 1.4), Inches(0.62)
        frame = words(head, title, size, bold=True)
        frame.vertical_anchor = MSO_ANCHOR.TOP
        _to_the_left(frame)
        if says:
            words(box(slide, 0.7, 1.16, WIDE - 1.4, 0.7), says, 16, INK_2)
        foot = box(slide, 0.7, HIGH - 0.48, WIDE - 2.4, 0.3)
        words(foot, f"{report.title}, {report.about}", 10, INK_2)
        _number_the_slide(box(slide, WIDE - 1.5, HIGH - 0.48, 0.8, 0.3))
        return slide

    first = deck.slides.add_slide(titled)
    band = first.shapes.add_shape(1, 0, 0, Inches(0.42), deck.slide_height)
    band.fill.solid()
    band.fill.fore_color.rgb = rgb(report.accent)
    band.line.fill.background()
    head = first.shapes.title
    head.left, head.top, head.width, head.height = Inches(1.2), Inches(2.55), Inches(10.6), Inches(1.6)
    frame = words(head, report.title, 48, bold=True)
    frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    _to_the_left(frame)
    words(box(first, 1.2, 4.35, 10.6, 0.5), report.about, 18, INK_2)
    if report.logo:
        picture = first.shapes.add_picture(report.logo, Inches(1.2), Inches(0.8))
        scale = min(Inches(3) / picture.width, Inches(1.1) / picture.height)
        picture.width, picture.height = round(picture.width * scale), round(picture.height * scale)

    for index, page in enumerate(report.pages):
        if page["name"] and index:
            slide = deck.slides.add_slide(titled)
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = rgb(report.accent)
            head = slide.shapes.title
            head.left, head.top, head.width, head.height = Inches(0.9), Inches(2.9), Inches(11.4), Inches(1.4)
            _to_the_left(words(head, page["name"], 40, "FFFFFF", True))
        cards = report.cards(page)
        for start in range(0, len(cards), MOST_CARDS):
            some = cards[start:start + MOST_CARDS]
            slide, columns = begin("At a glance"), min(4, max(2, len(some) if len(some) < 5 else (len(some) + 1) // 2))
            wide, high = (WIDE - 1.4 - 0.3 * (columns - 1)) / columns, 2.25
            for i, card in enumerate(some):
                x, y = 0.7 + (i % columns) * (wide + 0.3), 1.75 + (i // columns) * (high + 0.35)
                line = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(wide), Inches(0.05))
                line.fill.solid()
                line.fill.fore_color.rgb = rgb(report.accent)
                line.line.fill.background()
                line.shadow.inherit = False
                value = written(card["view"]["value"], card["view"].get("unit"))
                words(box(slide, x, y + 0.2, wide, 0.35), card["title"], 15, INK_2)
                words(box(slide, x, y + 0.56, wide, 0.75), value, 38 if len(value) < 11 else 28, bold=True)
                words(box(slide, x, y + 1.36, wide, 0.8), card["says"], 13, INK_2)
        for part in report.others(page):
            _slide_of(report, part, begin, words, box, rgb)
    deck.save(path)


def _slide_of(report, part, begin, words, box, rgb):
    from pptx.util import Inches

    visual, view, top = part["visual"], part["view"], 1.95 if part["says"] else 1.4
    if view["kind"] == "text":
        words(box(begin("Note"), 0.7, 1.5, 9.5, 4.8), view["words"], 22)
        return
    made = chart_of(visual, view, report.accent)
    if made is None:
        return _table_slides(part, begin, rgb)
    if not (view.get("names") or view.get("points") or view.get("bins")):
        words(box(begin(part["title"]), 0.7, 1.5, 9.5, 1), "There are no numbers for this.", 18, INK_2)
        return
    kind, data, look = made
    slide = begin(part["title"], part["says"])
    frame = slide.shapes.add_chart(kind, Inches(0.6), Inches(top), Inches(WIDE - 1.2), Inches(HIGH - top - 0.65), data)
    draw(frame.chart, kind, {**look, "accent": report.accent}, view, 13)
    frame._element.nvGraphicFramePr.cNvPr.set("descr", f"{part['title']}. {part['says']}".strip())
    slide.notes_slide.notes_text_frame.text = f"{visual['text']}\nFrom {report.about}, {report.rows:,} rows." + _hidden(view)


def _hidden(view):
    return f"\n{view['hidden']:,} more aren't shown." if view.get("hidden") else ""


def _table_slides(part, begin, rgb):
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    view, says = part["view"], part["says"]
    head, columns = view["head"][:COLUMNS_ON_A_SLIDE], min(len(view["head"]), COLUMNS_ON_A_SLIDE)
    lines = [(row, view["groups"][i] if view.get("groups") else False, view["levels"][i] if view.get("levels") else 0) for i, row in enumerate(view["rows"])] + ([(view["total"], True, 0)] if view.get("total") else [])
    slides = [lines[i:i + LINES_ON_A_SLIDE] for i in range(0, len(lines), LINES_ON_A_SLIDE)] or [[]]
    for number, some in enumerate(slides[:SLIDES_FOR_A_TABLE]):
        slide = begin(part["title"] + (f" ({number + 1})" if len(slides) > 1 else ""), says if not number else "")
        top = 1.95 if says and not number else 1.4
        table = slide.shapes.add_table(len(some) + 1, columns, Inches(0.7), Inches(top), Inches(WIDE - 1.4), Inches(0.34 * (len(some) + 1))).table
        table.horz_banding = False
        first = min(4.2, (WIDE - 1.4) * 0.34) if columns > 2 else (WIDE - 1.4) / 2
        for c in range(columns):
            table.columns[c].width = Inches(first if not c else (WIDE - 1.4 - first) / max(columns - 1, 1))
        for r, (row, strong, level) in enumerate([(head, True, 0), *some]):
            table.rows[r].height = Inches(0.34)
            for c in range(columns):
                cell, value = table.cell(r, c), row[c] if c < len(row) else None
                text = str(value) if r == 0 or c == 0 else "" if value is None else written(value, view["units"][c - 1])
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.margin_left = Inches(0.05 + 0.22 * level) if not c else Inches(0.05)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.background()
                cell.text = text
                paragraph = cell.text_frame.paragraphs[0]
                paragraph.alignment = PP_ALIGN.RIGHT if c else PP_ALIGN.LEFT
                for run in paragraph.runs:
                    run.font.size, run.font.bold, run.font.color.rgb = Pt(12), strong, rgb(INK_2 if r == 0 else INK)
                _line_below(cell, REST if r == 0 else LINE)
                shade = _shade(view, value) if r and c and view.get("heat") else None
                if shade:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = rgb(shade)
        rest = len(lines) - LINES_ON_A_SLIDE * SLIDES_FOR_A_TABLE
        notes = [part["visual"]["text"], f"{rest:,} more lines aren't shown." if rest > 0 and number == SLIDES_FOR_A_TABLE - 1 else "", f"{len(view['head']) - columns} more columns aren't shown." if len(view["head"]) > columns else ""]
        slide.notes_slide.notes_text_frame.text = "\n".join(filter(None, notes)) + _hidden(view)


def _shade(view, value):
    """The more there is, the darker a field of a heatmap."""
    known = [v for row in view["rows"] for v in row[1:] if v is not None]
    if value is None or not known or max(known) <= min(0, *known):
        return None
    share = 0.05 + 0.45 * (value - min(0, *known)) / (max(known) - min(0, *known))
    return "".join(f"{round(255 + (int(SERIES[2][i:i + 2], 16) - 255) * share):02X}" for i in (0, 2, 4))


def _line_below(cell, color):
    from lxml import etree

    space = "http://schemas.openxmlformats.org/drawingml/2006/main"
    properties = cell._tc.get_or_add_tcPr()
    for side in ("lnL", "lnR", "lnT", "lnB"):
        line = etree.SubElement(properties, f"{{{space}}}{side}", w="9525" if side == "lnB" else "0")
        if side == "lnB":
            etree.SubElement(etree.SubElement(line, f"{{{space}}}solidFill"), f"{{{space}}}srgbClr", val=color)
        else:
            etree.SubElement(line, f"{{{space}}}noFill")
    # The lines have to stand before what fills the cell.
    for fill in [e for e in properties if e.tag.endswith(("noFill", "solidFill"))]:
        properties.append(fill)


def _to_the_left(frame):
    from pptx.enum.text import PP_ALIGN

    for paragraph in frame.paragraphs:
        paragraph.alignment = PP_ALIGN.LEFT


def _number_the_slide(box):
    from lxml import etree

    space = "http://schemas.openxmlformats.org/drawingml/2006/main"
    box.text_frame.margin_top = box.text_frame.margin_right = 0
    paragraph = box.text_frame.paragraphs[0]._p
    etree.SubElement(paragraph, f"{{{space}}}pPr", algn="r")
    field = etree.SubElement(paragraph, f"{{{space}}}fld", id="{7B3F5A60-1C0E-4C55-9B1D-0D7C3B1A2E11}", type="slidenum")
    look = etree.SubElement(field, f"{{{space}}}rPr", lang="en-US", sz="1000")
    etree.SubElement(etree.SubElement(look, f"{{{space}}}solidFill"), f"{{{space}}}srgbClr", val=INK_2)
    etree.SubElement(field, f"{{{space}}}t").text = ""


def _give_theme(part, accent):
    """The colors that PowerPoint and Word offer for whatever is added later."""
    import re

    theme = next((r.target_part for r in part.rels.values() if r.reltype.endswith("/theme")), None)
    if theme is not None and hasattr(theme, "_blob"):
        text = theme._blob.decode("utf-8")
        for i, color in enumerate((accent, *SERIES[1:]), start=1):
            text = re.sub(rf"(<a:accent{i}>).*?(</a:accent{i}>)", rf'\g<1><a:srgbClr val="{color}"/>\g<2>', text, flags=re.DOTALL)
        theme._blob = text.encode("utf-8")


# ---------------------------------------------------------------- Word


def write_document(report, path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.3)
    section.top_margin, section.bottom_margin = Cm(2.2), Cm(2)
    _give_theme(document.part, report.accent)
    document.core_properties.title, document.core_properties.author, document.core_properties.comments = report.title, "", ""
    for name, size, color, before, after in (("Normal", 10.5, INK, 0, 6), ("Title", 28, INK, 0, 2), ("Heading 1", 18, report.accent, 20, 6), ("Heading 2", 13, INK, 16, 2)):
        style = document.styles[name]
        style.font.size, style.font.color.rgb, style.font.name, style.font.bold = Pt(size), RGBColor.from_string(color), "Calibri", name != "Normal"
        _one_font(style)
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(after)
    _no_border(document.styles["Title"])
    if report.logo:
        document.add_picture(report.logo, height=Cm(1.6))
    document.add_paragraph(report.title, "Title")
    about = document.add_paragraph()
    run = about.add_run(report.about)
    run.font.color.rgb, run.font.size = RGBColor.from_string(INK_2), Pt(11)
    about.paragraph_format.space_after = Pt(14)

    number = 0
    for index, page in enumerate(report.pages):
        if page["name"] and len(report.pages) > 1:
            document.add_heading(page["name"], 1).paragraph_format.page_break_before = bool(index)
        cards = report.cards(page)
        if cards:
            _card_table(document, cards, report.accent)
        for part in report.others(page):
            view = part["view"]
            if view["kind"] == "text":
                document.add_paragraph(view["words"])
                continue
            document.add_heading(part["title"], 2)
            if part["says"]:
                says = document.add_paragraph(part["says"])
                says.paragraph_format.keep_with_next = True
            made = chart_of(part["visual"], view, report.accent) if view.get("names") or view.get("points") or view.get("bins") else None
            if made:
                number += 1
                holder = document.add_paragraph()
                holder.alignment = WD_ALIGN_PARAGRAPH.LEFT
                _chart_into(document, holder.add_run(), number, made, view, report.accent, f"{part['title']}. {part['says']}")
            elif view["kind"] == "grid":
                _table_into(document, view)
            else:
                document.add_paragraph("There are no numbers for this.")
    _foot(section, f"{report.title}, {report.about}")
    document.save(path)


def _one_font(style):
    from docx.oxml.ns import qn

    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for name in list(fonts.attrib):
        if name.endswith("Theme"):
            del fonts.attrib[name]
    for name in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(name), "Calibri")


def _no_border(style):
    from docx.oxml.ns import qn

    for border in style.element.iter(qn("w:pBdr")):
        border.getparent().remove(border)
        break


def _card_table(document, cards, accent):
    from docx.shared import Pt, RGBColor

    columns = min(4, max(2, len(cards) if len(cards) < 5 else 4 if len(cards) > 6 else 3))
    table = document.add_table(rows=(len(cards) + columns - 1) // columns, cols=columns)
    for i, card in enumerate(cards):
        cell = table.cell(i // columns, i % columns)
        cell.text = ""
        value = written(card["view"]["value"], card["view"].get("unit"))
        for n, (text, size, color, bold) in enumerate(((card["title"], 9.5, INK_2, False), (value, 19 if len(value) < 11 else 15, INK, True), (card["says"], 8.5, INK_2, False))):
            paragraph = cell.paragraphs[0] if not n else cell.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(1 if n < 2 else 10)
            run = paragraph.add_run(text)
            run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, RGBColor.from_string(color)
        _cell_line(cell, "top", accent, 18)
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def _cell_line(cell, side, color, width):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    properties = cell._tc.get_or_add_tcPr()
    borders = properties.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        properties.append(borders)
    line = OxmlElement(f"w:{side}")
    for name, value in (("val", "single"), ("sz", str(width)), ("space", "0"), ("color", color)):
        line.set(qn(f"w:{name}"), value)
    borders.append(line)


def _cell_shade(cell, color):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shade = OxmlElement("w:shd")
    for name, value in (("val", "clear"), ("color", "auto"), ("fill", color)):
        shade.set(qn(f"w:{name}"), value)
    cell._tc.get_or_add_tcPr().append(shade)


def _repeat_on_every_page(row):
    from docx.oxml import OxmlElement

    row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def _table_into(document, view, most=40):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    columns, rows = min(len(view["head"]), 8), view["rows"][:most]
    lines = [(view["head"], True, 0), *((row, view["groups"][i] if view.get("groups") else False, view["levels"][i] if view.get("levels") else 0) for i, row in enumerate(rows)), *([(view["total"], True, 0)] if view.get("total") else [])]
    table = document.add_table(rows=len(lines), cols=columns)
    table.autofit = True
    for r, (row, strong, level) in enumerate(lines):
        for c, cell in enumerate(table.rows[r].cells):
            value = row[c] if c < len(row) else None
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(1)
            paragraph.paragraph_format.keep_with_next = len(lines) <= 20 and r < len(lines) - 1
            paragraph.paragraph_format.left_indent = Pt(10 * level) if not c and level else None
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT if c else WD_ALIGN_PARAGRAPH.LEFT
            run = paragraph.add_run(str(value) if r == 0 or c == 0 else "" if value is None else written(value, view["units"][c - 1]))
            run.font.size, run.font.bold, run.font.color.rgb = Pt(9.5), strong, RGBColor.from_string(INK_2 if r == 0 else INK)
            if r and c and view.get("heat") and (shade := _shade(view, value)):
                _cell_shade(cell, shade)
            _cell_line(cell, "bottom", REST if r == 0 else LINE, 6)
    _repeat_on_every_page(table.rows[0])
    left = len(view["rows"]) - len(rows) + view.get("hidden", 0)
    note = document.add_paragraph(" ".join(filter(None, [f"{left:,} more lines aren't shown." if left else "", f"{len(view['head']) - columns} more columns aren't shown." if len(view["head"]) > columns else ""])))
    for run in note.runs:
        run.font.size, run.font.color.rgb = Pt(8.5), RGBColor.from_string(INK_2)


def _chart_into(document, run, number, made, view, accent, words):
    """Word has the same charts as PowerPoint, with their numbers in a little workbook of their own."""
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml as parse_word
    from docx.shared import Cm
    from lxml import etree
    from pptx.chart.chart import Chart
    from pptx.chart.xmlwriter import ChartXmlWriter
    from pptx.oxml import parse_xml

    kind, data, look = made
    space = parse_xml(ChartXmlWriter(kind, data).xml.encode("utf-8"))
    draw(Chart(space, None), kind, {**look, "accent": accent}, view, 9)
    package, links = document.part.package, "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    part = Part(PackURI(f"/word/charts/chart{number}.xml"), CHART_XML, b"", package)
    book = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{number}.xlsx"), SHEET, data._workbook_writer.xlsx_blob, package)
    drawn = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    _without_frame(space, drawn)
    outside = etree.SubElement(space, f"{{{drawn}}}externalData")
    outside.set(f"{{{links}}}id", part.relate_to(book, f"{links}/package"))
    etree.SubElement(outside, f"{{{drawn}}}autoUpdate").set("val", "0")
    part._blob = etree.tostring(space, xml_declaration=True, encoding="UTF-8", standalone=True)
    names = len(view.get("names") or [])
    wide, high = Cm(16.4), Cm(min(15, max(6.5, 1.6 + names * 0.62)) if kind in (57, 58) else 7.4)
    described = words.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    run._r.append(parse_word(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{int(wide)}" cy="{int(high)}"/><wp:docPr id="{100 + number}" name="Chart {number}" descr="{described}"/><wp:cNvGraphicFramePr/>'
        f'<a:graphic><a:graphicData uri="{drawn}"><c:chart xmlns:c="{drawn}" xmlns:r="{links}" r:id="{document.part.relate_to(part, links + "/chart")}"/></a:graphicData></a:graphic></wp:inline></w:drawing>'))


def _without_frame(space, drawn):
    """Word puts a frame with round corners around a chart that doesn't say anything else."""
    from lxml import etree

    paint = "http://schemas.openxmlformats.org/drawingml/2006/main"
    corners = space.find(f"{{{drawn}}}roundedCorners")
    if corners is None:
        corners = etree.Element(f"{{{drawn}}}roundedCorners")
        first = space.find(f"{{{drawn}}}date1904")
        first.addnext(corners) if first is not None else space.insert(0, corners)
    corners.set("val", "0")
    look = etree.Element(f"{{{drawn}}}spPr")
    etree.SubElement(look, f"{{{paint}}}noFill")
    etree.SubElement(etree.SubElement(look, f"{{{paint}}}ln"), f"{{{paint}}}noFill")
    space.find(f"{{{drawn}}}chart").addnext(look)


def _foot(section, text):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    paragraph = section.footer.paragraphs[0]
    run = paragraph.add_run(f"{text}\t\t")
    page = paragraph.add_run()
    for kind, words in (("begin", None), (None, "PAGE"), ("end", None)):
        element = OxmlElement("w:fldChar" if kind else "w:instrText")
        if kind:
            element.set(qn("w:fldCharType"), kind)
        else:
            element.text = words
        page._r.append(element)
    for piece in (run, page):
        piece.font.size, piece.font.color.rgb = Pt(8.5), RGBColor.from_string(INK_2)


def as_bytes(write, report):
    held = io.BytesIO()
    write(report, held)
    return held.getvalue()
