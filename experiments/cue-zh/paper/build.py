"""Render local manuscript HTML using ReportLab, Liberation Serif and Lato."""

import io
import re
import subprocess
from pathlib import Path

from lxml import etree, html
from reportlab.lib.colors import HexColor as C
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

P = Path(__file__).resolve().parent
for family, name in [("LS", "Liberation Serif"), ("LT", "Lato"), ("DV", "DejaVu Sans")]:
    for suff, style in [
        ("", "Regular"),
        ("B", "Bold"),
        ("I", "Italic"),
        ("BI", "Bold Italic"),
    ]:
        fname = subprocess.check_output(
            ["fc-match", "-f", "%{file}", name + ":style=" + style]
        ).decode()
        fm.registerFont(TTFont(family + suff, fname))
    fm.registerFontFamily(
        family,
        normal=family,
        bold=family + "B",
        italic=family + "I",
        boldItalic=family + "BI",
    )
fm.registerFont(UnicodeCIDFont("STSong-Light"))
ink, teal, sub, rule, accent = map(
    C, ["#192b3b", "#006e69", "#465d70", "#bfd1d5", "#ad4c24"]
)
W, H = A4
X = 49
w = W - 2 * X


def inner(e):
    txt = (e.text or "") + "".join(
        etree.tostring(z, encoding="unicode", method="html") for z in e
    )
    txt = re.sub(
        '<span class="ch">(.*?)</span>', r'<font name="STSong-Light">\1</font>', txt
    )
    txt = (
        txt.replace("<code>", '<font name="DV" size="9">')
        .replace("</code>", "</font>")
        .replace("<br>", "<br/>")
    )
    txt = re.sub("([₀-₉ᵢₖ∈ρ→])", r'<font name="DV">\1</font>', txt)
    return txt.replace("<a href=", '<a color="#006e69" href=')


def line(y, c=rule):
    pdf.setStrokeColor(c)
    pdf.setLineWidth(0.65)
    pdf.line(X, y, W - X, y)


def text(x, y, t, font="LT", size=10, c=ink, align="left"):
    pdf.setFont(font, size)
    pdf.setFillColor(c)
    {
        "left": pdf.drawString,
        "right": pdf.drawRightString,
        "center": pdf.drawCentredString,
    }[align](x, y, t)


def para(
    t, font="LS", size=11.4, color=ink, lead=1.29, pre=0, post=6, pad=0, bg=False, al=0
):
    global y
    y -= pre * scale
    p = Paragraph(
        t,
        ParagraphStyle(
            "body",
            fontName=font,
            fontSize=size * scale,
            leading=size * scale * lead,
            textColor=color,
            alignment=al,
            splitLongWords=False,
        ),
    )
    _, h = p.wrap(w - 2 * pad, H)
    if bg:
        pdf.setFillColor(C("#edf5f4"))
        pdf.rect(X, y - h - 2 * pad, w, h + 2 * pad, stroke=0, fill=1)
        pdf.setFillColor(teal)
        pdf.rect(X, y - h - 2 * pad, 2.4, h + 2 * pad, stroke=0, fill=1)
    p.drawOn(pdf, X + pad, y - h - pad)
    y -= h + pad * 2 + post * scale


def table(e):
    global y
    rows = e.xpath(".//tr")
    left = e.get("class") == "left"
    n = len(rows[0])
    widths = {
        2: [0.6, 0.4],
        3: [0.265, 0.363, 0.372],
        4: [0.433, 0.175, 0.215, 0.177],
        5: [0.38, 0.145, 0.15, 0.163, 0.162],
        6: [0.327, 0.102, 0.167, 0.155, 0.113, 0.136],
    }[n]
    if n == 3 and "Reader" in rows[0].text_content():
        widths = [0.55, 0.225, 0.225]
    y -= 4
    line(y, teal)
    for i, r in enumerate(rows):
        x = X
        style = []
        for j, c in enumerate(r):
            s = c.text_content()
            ch = bool(re.search("[一-龥]", s))
            f = (
                "STSong-Light"
                if ch
                else "LTB"
                if not i or r.get("class") == "hi" or c.get("class")
                else "LT"
            )
            if "→" in s:
                f = "DV"
            size = (9.25 if not i else 9.7) * scale
            mw = w * widths[j] - 8
            size = min(size, mw / max(0.01, fm.stringWidth(s, f, 1)))
            style.append(
                (
                    s,
                    f,
                    size,
                    teal
                    if not i or c.get("class") == "ok"
                    else accent
                    if c.get("class") == "no"
                    else ink,
                )
            )
        ht = 18.5 * scale
        if not i or r.get("class") == "hi":
            pdf.setFillColor(C("#e6f1f1") if not i else C("#eef6f6"))
            pdf.rect(X, y - ht, w, ht, stroke=0, fill=1)
        for j, (s, f, size, color) in enumerate(style):
            a = left or j == 0
            text(
                x + 4 if a else x + w * widths[j] - 4,
                y - ht * 0.5 - size * 0.34,
                s,
                f,
                size,
                color,
                "left" if a else "right",
            )
            x += w * widths[j]
        y -= ht
        line(y)
    y -= 6


def graphic(e):
    global y
    with pdf_scope():
        pdf.translate(X, y)
        pdf.scale(w / 640, w / 640)
        for a in e[0]:
            g = a.get
            if a.tag == "path":
                m = re.findall(r"[0-9.]+", g("d"))
                x, b, v = map(float, m)
                pdf.setStrokeColor(C(g("stroke")))
                pdf.setLineWidth(float(g("stroke-width", 1)))
                pdf.line(x, -b, x if "V" in g("d") else v, -v if "V" in g("d") else -b)
            elif a.tag == "circle":
                pdf.setFillColor(C(g("fill")))
                pdf.circle(
                    float(g("cx")), -float(g("cy")), float(g("r")), fill=1, stroke=0
                )
            else:
                text(
                    float(g("x")),
                    -float(g("y")),
                    a.text,
                    "LT",
                    12,
                    C(g("fill", "#192b3b")),
                    {"middle": "center", "end": "right", None: "left"}[
                        g("text-anchor")
                    ],
                )
    y -= w / 640 * 184 + 5


from contextlib import contextmanager


@contextmanager
def pdf_scope():
    pdf.saveState()
    yield
    pdf.restoreState()


def render(e):
    global y
    c = e.get("class")
    t = inner(e)
    if e.tag == "table":
        table(e)
    elif e.get("id") == "family":
        graphic(e)
    elif c == "example" or c == "refs":
        for z in e:
            if c == "refs":
                para(inner(z), size=10.35, lead=1.2, post=5)
            else:
                render(z)
    elif c == "cap":
        para(t, "LT", 9.3, sub, post=8)
    elif c == "ch":
        para(t, "STSong-Light", 10.6, lead=1.5)
    elif c == "abstract":
        para(t, size=11.1, bg=True, pad=11, post=7)
    elif c == "author":
        para(t, "LT", 10, sub, post=16)
    elif c == "tag":
        para(t, "LTB", 9.7, teal, pre=4)
    elif e.tag == "h1":
        para(t, "LTB", 24.5, ink, 1.1, post=10)
    elif e.tag == "h2":
        para(t, "LTB", 19.6, ink, 1.13, post=13)
    elif e.tag == "h3":
        para(t, "LTB", 12.1, teal, 1.15, pre=8, post=5)
    elif e.tag == "div" and "center" in e.get("style", ""):
        para(t, "LSI", 13, al=1, pre=6, post=11)
    elif e.tag == "div":
        para(t, "LT", 14.8, teal, post=12)
    else:
        para(t)


def page(s):
    global y
    for part, yy in [("header", H - 38), ("footer", 30)]:
        a, b = s.find(part)
        color = teal if part == "header" else sub
        text(X, yy, a.text.upper(), "LTB", 8.7, color)
        text(W - X, yy, b.text.upper(), "LTB", 8.7, color, "right")
        line(
            yy - 9 if part == "header" else yy + 15, color if part == "header" else rule
        )
    y = H - 64
    for e in s.find("main"):
        render(e)


pages = html.fromstring(
    (P / "manuscript.html").read_bytes(), parser=html.HTMLParser(encoding="utf-8")
).xpath("//section")
scales = []
for i, s in enumerate(pages):
    for k in range(110, 83, -1):
        scale = k / 100
        pdf = Canvas(io.BytesIO(), pagesize=A4)
        page(s)
        if y >= 58:
            break
    assert y >= 58
    scales.append(scale)
pdf = Canvas(str(P / "CUE-ZH.pdf"), pagesize=A4, invariant=1)
pdf.setTitle("CUE-ZH | When does a familiar phrase earn its place?")
pdf.setAuthor("Anonymous research draft")
for i, (s, scale) in enumerate(zip(pages, scales)):
    page(s)
    print(i + 1, scale, round(y))
    pdf.showPage()
pdf.save()
