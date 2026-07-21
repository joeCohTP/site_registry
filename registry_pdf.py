"""
registry_pdf.py  —  full-template multi-site report
===================================================
Rebuilt to match the Key West template structure:

  Page 1  : Title page
  Page 2  : Executive Summary table (all selected sites)
  Page 3  : Weather & Seasonality (narrative + temp/demand + precip charts)
  Page 4  : Location, Competition & Clusters (placeholder panels where data absent)
  Then per site:
    - Site narrative page (customer mix, positioning, customer insights, actions)
    - Real-Data Trends chart page (monthly txn/rev, weather, demand, day-of-week)
    - Template Panels chart page (duration / revenue-dist / hourly / segment mix;
      unavailable panels clearly marked)

Charts that need data the pipelines don't have render an explicit
"Requires ... not in current feed" panel instead of fabricated numbers.
Grey pages, white charts, professional blues. No LLM.
"""

from __future__ import annotations

import datetime as _dt
import os as _os
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph,
                                Spacer, Table, TableStyle, Image, PageBreak, KeepInFrame)

import report_charts as rcharts

C_DARK = colors.HexColor("#1E3A5F")
C_MED = colors.HexColor("#2E5090")
C_LIGHT = colors.HexColor("#4A90E2")
C_PAGE = colors.HexColor("#F5F5F5")
C_TXT = colors.HexColor("#444444")
MARGIN = 0.55 * inch


def _styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontName="Helvetica-Bold",
                                fontSize=30, textColor=C_DARK, alignment=1, leading=34),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=13, textColor=C_MED,
                              alignment=1, leading=18),
        "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=15,
                             textColor=C_DARK, spaceAfter=6, spaceBefore=4),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11,
                             textColor=C_MED, spaceAfter=3, spaceBefore=8),
        "body": ParagraphStyle("b", fontSize=9, textColor=C_TXT, leading=12.5, spaceAfter=4),
        "small": ParagraphStyle("sm", fontSize=8, textColor=C_TXT, leading=10.5),
        "ins_h": ParagraphStyle("ih", fontName="Helvetica-Bold", fontSize=8.5,
                                textColor=C_DARK, leading=11, spaceBefore=2),
        "cap": ParagraphStyle("cap", fontName="Helvetica-Oblique", fontSize=7.5,
                              textColor=colors.HexColor("#888888"), alignment=1),
    }


def _grey_bg(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(C_PAGE)
    canvas.rect(0, 0, letter[0], letter[1], fill=1, stroke=0)
    canvas.setFillColor(colors.HexColor("#999999"))
    canvas.setFont("Helvetica", 7)
    canvas.drawRightString(letter[0] - MARGIN, 0.32 * inch, f"Site Registry  ·  page {doc.page}")
    canvas.restoreState()


def _bar(text, S, color=C_DARK):
    t = Table([[Paragraph(text, ParagraphStyle("hb", fontName="Helvetica-Bold",
              fontSize=14, textColor=colors.white))]], colWidths=[letter[0] - 2 * MARGIN])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


def _fig_img(fig, width):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    img = Image(buf, width=width)
    img._restrictSize(width, 8.9 * inch)
    return img


def _loc(row):
    return ", ".join([str(x) for x in (row.get("CITY"), row.get("STATE"))
                      if x and str(x) != "nan"]) or "—"


# ===========================================================================
def build_report(site_rows, daily_by_site, events_by_site, narratives,
                 segment, out_path=None):
    if out_path is None:
        today = _dt.date.today().strftime("%Y_%m_%d")
        out_path = f"{segment.lower().replace('-', '')}_site_report_{today}.pdf"

    S = _styles()
    doc = BaseDocTemplate(out_path, pagesize=letter, leftMargin=MARGIN,
                          rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN)
    frame = Frame(MARGIN, MARGIN, letter[0] - 2 * MARGIN, letter[1] - 2 * MARGIN, id="m")
    doc.addPageTemplates([PageTemplate(id="g", frames=[frame], onPage=_grey_bg)])
    w = letter[0] - 2 * MARGIN
    story = []

    # ---------- Title ----------
    _logo = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "towne_logo.png")
    story += [Spacer(1, 1.9 * inch)]
    if _os.path.exists(_logo):
        logo_img = Image(_logo, width=0.9 * inch, height=0.9 * inch)
        logo_img.hAlign = "CENTER"
        story += [logo_img, Spacer(1, 0.25 * inch)]
    story += [Paragraph(f"{segment.upper()} PARKING SITES", S["title"]),
              Spacer(1, 0.18 * inch),
              Paragraph("Comprehensive Customer Analysis &amp; Strategic Insights", S["sub"]),
              Spacer(1, 0.1 * inch),
              Paragraph(f"{len(site_rows)} sites  ·  {_dt.date.today():%B %Y}", S["sub"]),
              PageBreak()]

    # ---------- Executive Summary ----------
    story.append(_bar("EXECUTIVE SUMMARY", S))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"This analysis examines customer behavior, revenue patterns, and "
        f"opportunities across {len(site_rows)} {segment.lower()} parking "
        f"locations. Each site is profiled from its own transaction, weather, "
        f"and demand data.", S["body"]))
    story.append(Spacer(1, 6))
    data = [["Site", "Name / Location", "Active", "Revenue YTD", "Transactions",
             "Priority Action"]]
    for r in site_rows:
        nar = narratives.get(str(r.get("SITE")), {})
        act = (nar.get("recommended_actions") or ["Review"])[0]
        act_short = (act[:42] + "…") if len(act) > 43 else act
        rev = r.get("KPI_REVENUE"); tx = r.get("KPI_TRANSACTIONS")
        name = str(r.get("SITE_NAME") or _loc(r))[:24]
        data.append([str(r.get("SITE")), name, "Yes" if r.get("ACTIVE") else "No",
                     f"${rev:,.0f}" if pd.notna(rev) else "—",
                     f"{tx:,.0f}" if pd.notna(tx) else "—", act_short])
    tbl = Table(data, colWidths=[0.6*inch, 1.7*inch, 0.5*inch, 1.0*inch, 1.0*inch, 2.6*inch],
                repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), C_DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF3F9")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D5DEE8")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
    story.append(tbl)
    story.append(PageBreak())

    # ---------- Weather & Seasonality ----------
    story.append(_bar("WEATHER &amp; SEASONALITY IMPACT", S))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "Seasonal weather drives demand. The left chart overlays average monthly "
        "temperature with a demand index (monthly transactions scaled 0-100) so "
        "peak-demand months are visible; the right chart shows monthly "
        "precipitation, with the wettest months highlighted. Both are computed "
        "from the selected sites' own data.", S["body"]))
    story.append(Spacer(1, 8))
    combined_daily = _combine_daily(daily_by_site)
    if combined_daily is not None and len(combined_daily):
        story.append(_fig_img(rcharts.weather_seasonality_fig(combined_daily), w))
        story.append(Paragraph("Figure: Temperature &amp; demand seasonality (left) and "
                               "monthly precipitation (right), across selected sites.", S["cap"]))
    else:
        story.append(Paragraph("Weather &amp; seasonality charts require daily "
                               "temperature/precipitation data, which is not available "
                               "for the selected sites.", S["body"]))
    story.append(PageBreak())

    # ---------- Location, Competition & Clusters ----------
    story.append(_bar("LOCATION, COMPETITION &amp; CLUSTERS", S))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "The template profiles points-of-interest influence, walking distance to "
        "key destinations, competitive intensity, and site clustering. These "
        "require POI scores, walk-time, competitor-density, and site-similarity "
        "inputs that are not present in the current data feeds; the panels below "
        "are placeholders indicating exactly what to wire in.", S["body"]))
    story.append(Spacer(1, 8))
    story.append(_fig_img(rcharts.poi_walking_competition_fig(), w))
    story.append(PageBreak())

    # ---------- Per-site ----------
    for r in site_rows:
        site = str(r.get("SITE"))
        nar = narratives.get(site, {})
        story += _site_narrative_page(r, nar, S, w, segment)
        story.append(PageBreak())
        daily = daily_by_site.get(site)
        if daily is not None and len(daily):
            story.append(_bar(f"Site {site} — Real-Data Trends", S))
            story.append(Spacer(1, 6))
            story.append(_fig_img(rcharts.site_realtrends_fig(daily, segment), w))
            story.append(PageBreak())
            story.append(_bar(f"Site {site} — Transaction &amp; Revenue Analysis", S))
            story.append(Spacer(1, 6))
            story.append(_fig_img(rcharts.site_quad_fig(daily, segment), w))
            story.append(PageBreak())
        else:
            story.append(_bar(f"Site {site} — Charts", S))
            story.append(Spacer(1, 8))
            story.append(Paragraph("No daily transaction data available for this site, "
                                   "so charts cannot be generated.", S["body"]))
            story.append(PageBreak())

    if story and isinstance(story[-1], PageBreak):
        story.pop()
    doc.build(story)
    return out_path


def _combine_daily(daily_by_site):
    frames = [d for d in daily_by_site.values() if d is not None and len(d)]
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def _site_narrative_page(r, nar, S, w, segment):
    site = str(r.get("SITE"))
    head = f"SITE {site} — {r.get('SITE_NAME') or _loc(r)}"
    ov = [_bar(head, S), Spacer(1, 8)]

    # KPI grid
    kpis = [("Revenue (YTD)", r.get("KPI_REVENUE"), "$"),
            ("Transactions", r.get("KPI_TRANSACTIONS"), ""),
            ("Occupancy", r.get("KPI_OCCUPANCY"), "%"),
            ("Avg Rate", r.get("KPI_AVG_RATE"), "$")]
    cells = []
    for label, val, pfx in kpis:
        if pd.isna(val):
            sval = "—"
        elif pfx == "$":
            sval = f"${val:,.0f}"
        elif pfx == "%":
            sval = f"{val:.0f}%"
        else:
            sval = f"{val:,.0f}"
        cells.append(Paragraph(f"<b>{label}</b><br/>{sval}", S["small"]))
    kt = Table([cells], colWidths=[w/4]*4)
    kt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D5DEE8")),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 6)]))
    ov += [kt, Spacer(1, 8)]

    if nar.get("market_positioning"):
        ov.append(Paragraph("Market Positioning", S["h2"]))
        ov.append(Paragraph(nar["market_positioning"], S["body"]))
    if nar.get("customer_profile"):
        ov.append(Paragraph("Customer Profile", S["h2"]))
        ov.append(Paragraph(nar["customer_profile"], S["body"]))
    if nar.get("insights"):
        ov.append(Paragraph("Customer Insights", S["h2"]))
        for ins in nar["insights"][:8]:
            ov.append(Paragraph(ins.get("header", ""), S["ins_h"]))
            ov.append(Paragraph(ins.get("text", ""), S["small"]))
    if nar.get("recommended_actions"):
        ov.append(Paragraph("Recommendations", S["h2"]))
        for a in nar["recommended_actions"]:
            ov.append(Paragraph(f"•  {a}", S["small"]))
    return [KeepInFrame(w, letter[1] - 2 * MARGIN, ov, mode="shrink")]
