"""
report_charts.py
===============
Matplotlib chart builders for the full-template PDF report. Two kinds:

  * REAL charts, computed from the daily data a segment actually has
    (monthly revenue/transactions, weather temp+seasonality, rainfall,
    demand predicted-vs-actual, revenue by category, day-of-week revenue).

  * PLACEHOLDER panels for template charts whose source data is NOT in the
    current pipelines (parking-duration pie, revenue-per-customer distribution,
    hourly revenue curve, customer-segment mix, POI influence, walking distance,
    competition intensity). These render a clearly labeled "data not available"
    panel instead of fabricated numbers.

All figures use the report's palette: dark/med/light blues on white panels.
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

C_DARK, C_MED, C_LIGHT, C_ACC, C_WARN = "#1E3A5F", "#2E5090", "#4A90E2", "#7FB3E6", "#E07A3F"
C_RED, C_GREEN, C_PURPLE, C_ORANGE = "#E24A4A", "#3FA34D", "#7E57C2", "#F5A623"
SEGMENT_PALETTE = [C_MED, C_LIGHT, C_ACC, C_GREEN, C_PURPLE, C_ORANGE, C_RED]
MONTHS_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DOW_ABBR = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _prep(daily):
    d = daily.copy()
    d.columns = [c.upper() for c in d.columns]
    d["THE_DATE"] = pd.to_datetime(d["THE_DATE"], errors="coerce")
    d = d.dropna(subset=["THE_DATE"])
    for c in ("TOTAL_REVENUE", "TOTAL_TRANSACTIONS", "AVG_TEMPERATURE",
              "PRECIPITATION", "PREDICTED_DEMAND", "OCCUPANCY_PERCENTAGE"):
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["MONTH"] = d["THE_DATE"].dt.month
    d["DOW"] = d["THE_DATE"].dt.weekday
    return d


def _ax(ax, title):
    ax.set_title(title, fontsize=9.5, fontweight="bold", color=C_DARK, pad=6)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#CCCCCC")
    ax.tick_params(labelsize=7.5, colors=C_DARK)
    ax.grid(axis="y", color="#ECECEC", linewidth=0.6)
    ax.set_axisbelow(True)


def _placeholder(ax, title, need):
    """A styled 'data not available' panel that still occupies the slot."""
    ax.set_title(title, fontsize=9.5, fontweight="bold", color=C_DARK, pad=6)
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_color("#D5DEE8"); sp.set_linestyle((0, (4, 3)))
    ax.set_facecolor("#FAFBFD")
    ax.text(0.5, 0.56, "Chart unavailable", ha="center", va="center",
            fontsize=10, fontweight="bold", color="#9AA5B1", transform=ax.transAxes)
    ax.text(0.5, 0.40, need, ha="center", va="center", fontsize=7.2,
            color="#9AA5B1", style="italic", wrap=True, transform=ax.transAxes)


# ===========================================================================
# WEATHER & SEASONALITY (report-level, template pages 6-8)
# ===========================================================================
def weather_seasonality_fig(daily, figsize=(9.2, 4.2)):
    """Two-panel: (L) monthly avg temp + a demand index proxy, (R) monthly precip.

    Demand index proxy = monthly transactions scaled 0-100 (stands in for the
    template's 'Tourism Index'), computed from real data.
    """
    d = _prep(daily)
    fig, (axL, axR) = plt.subplots(1, 2, figsize=figsize)
    fig.patch.set_facecolor("white")

    # LEFT: temperature + demand index
    has_temp = "AVG_TEMPERATURE" in d.columns and d["AVG_TEMPERATURE"].notna().any()
    tm = d.groupby("MONTH")["AVG_TEMPERATURE"].mean().reindex(range(1, 13)) if has_temp else None
    dem = d.groupby("MONTH")["TOTAL_TRANSACTIONS"].sum().reindex(range(1, 13)).fillna(0)
    dem_idx = 100 * dem / dem.max() if dem.max() else dem

    if has_temp:
        axL.plot(range(1, 13), tm.values, color=C_WARN, marker="o", markersize=3.5,
                 linewidth=2, label="Avg Temp (°F)")
        axL.set_ylabel("Temperature (°F)", fontsize=8, color=C_DARK)
    axL.set_xticks(range(1, 13)); axL.set_xticklabels(MONTHS_ABBR, fontsize=7)
    axT = axL.twinx()
    axT.plot(range(1, 13), dem_idx.values, color=C_GREEN, marker="s", markersize=3,
             linewidth=1.8, linestyle="--", label="Demand Index")
    axT.set_ylabel("Demand Index (0-100)", fontsize=8, color=C_DARK)
    axT.tick_params(labelsize=7)
    # shade the peak-demand quarter
    peak_m = int(dem_idx.idxmax()) if dem_idx.max() else 1
    axL.axvspan(max(1, peak_m - 1), min(12, peak_m + 1), color=C_ACC, alpha=0.15)
    _ax(axL, "Temperature & Demand Seasonality")
    lines = (axL.get_lines() if has_temp else []) + axT.get_lines()
    axL.legend(lines, [l.get_label() for l in lines], fontsize=6.5,
               loc="upper left", frameon=False)

    # RIGHT: precipitation
    if "PRECIPITATION" in d.columns and d["PRECIPITATION"].notna().any():
        pm = d.groupby("MONTH")["PRECIPITATION"].mean().reindex(range(1, 13)).fillna(0)
        mx = pm.max()
        colors = [C_RED if v >= 0.7 * mx and mx > 0 else C_LIGHT for v in pm.values]
        axR.bar(range(1, 13), pm.values, color=colors)
        axR.set_xticks(range(1, 13)); axR.set_xticklabels(MONTHS_ABBR, fontsize=7)
        axR.set_ylabel("Avg Precipitation", fontsize=8, color=C_DARK)
        _ax(axR, "Monthly Precipitation (wettest months highlighted)")
    else:
        _placeholder(axR, "Monthly Precipitation", "Requires precipitation data not in current feed")

    fig.tight_layout(pad=1.8)
    return fig


# ===========================================================================
# PER-SITE 4-PANEL (template per-site chart pages)
# ===========================================================================
def site_quad_fig(daily, segment, figsize=(9.2, 7.4)):
    """Template-style 2x2 for one site.

    Panel layout mirrors the template:
      TL: Parking Duration Distribution (pie)      -> placeholder unless duration data
      TR: Revenue Distribution (histogram)         -> placeholder unless per-customer spend
      BL: Revenue by Hour                          -> placeholder unless hourly data
      BR: Customer Segment Mix                     -> REVENUE_CATEGORY if present, else placeholder

    A second figure (site_realtrends_fig) carries the charts we CAN build from
    daily data, so no slot is fabricated.
    """
    d = _prep(daily)
    fig, axes = plt.subplots(2, 2, figsize=figsize)
    fig.patch.set_facecolor("white")

    _placeholder(axes[0, 0], "Parking Duration Distribution",
                 "Requires per-ticket duration data not in current feed")
    _placeholder(axes[0, 1], "Revenue per Customer Distribution",
                 "Requires per-customer spend data not in current feed")
    _placeholder(axes[1, 0], "Revenue by Hour",
                 "Requires hourly transaction data (feed is daily)")

    # BR: customer segment mix from REVENUE_CATEGORY (real if present)
    ax = axes[1, 1]
    if "REVENUE_CATEGORY" in d.columns and d["REVENUE_CATEGORY"].notna().any():
        g = d.groupby("REVENUE_CATEGORY")["TOTAL_REVENUE"].sum().sort_values()
        total = g.sum()
        pct = (100 * g / total) if total else g
        colors = [SEGMENT_PALETTE[i % len(SEGMENT_PALETTE)] for i in range(len(g))]
        ax.barh([str(x)[:18] for x in g.index], pct.values, color=colors)
        ax.set_xlabel("% of revenue", fontsize=7.5)
        ax.tick_params(axis="y", labelsize=6.5)
        _ax(ax, "Revenue Category Mix")
        ax.grid(axis="x", color="#ECECEC", linewidth=0.6)
    else:
        _placeholder(ax, "Customer Segment Mix",
                     "Requires customer-segment data not in current feed")

    fig.suptitle("Transaction & Revenue Analysis (template panels)",
                 fontsize=10.5, fontweight="bold", color=C_DARK, y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.96], pad=1.6)
    return fig


def site_realtrends_fig(daily, segment, figsize=(9.2, 7.4)):
    """The charts we CAN build from real daily data, template-styled 2x2:
      TL: Monthly Transactions (bars) & Revenue (line)
      TR: Weather — temperature (comfort band) & precip
      BL: Demand — predicted vs actual (or placeholder)
      BR: Revenue by Day of Week
    """
    d = _prep(daily)
    fig, axes = plt.subplots(2, 2, figsize=figsize)
    fig.patch.set_facecolor("white")

    # TL monthly txn + revenue
    ax = axes[0, 0]
    g = d.groupby(d["THE_DATE"].dt.to_period("M")).agg(
        TX=("TOTAL_TRANSACTIONS", "sum"), REV=("TOTAL_REVENUE", "sum")).reset_index()
    x = range(len(g))
    ax.bar(x, g["TX"], color=C_LIGHT, width=0.75)
    ax.set_xticks(list(x)[::max(1, len(g)//6)])
    ax.set_xticklabels([str(p) for p in g["THE_DATE"]][::max(1, len(g)//6)],
                       fontsize=6, rotation=30, ha="right")
    ax2 = ax.twinx()
    ax2.plot(x, g["REV"], color=C_DARK, linewidth=1.8)
    ax2.tick_params(labelsize=7); ax2.spines["top"].set_visible(False)
    _ax(ax, "Monthly Transactions (bars) & Revenue (line)")

    # TR weather
    ax = axes[0, 1]
    if "AVG_TEMPERATURE" in d.columns and d["AVG_TEMPERATURE"].notna().any():
        tm = d.groupby("MONTH")["AVG_TEMPERATURE"].mean().reindex(range(1, 13))
        ax.axhspan(65, 80, color=C_ACC, alpha=0.18)
        ax.plot(range(1, 13), tm.values, color=C_WARN, marker="o", markersize=3, linewidth=1.8)
        ax.set_xticks(range(1, 13)); ax.set_xticklabels(MONTHS_ABBR, fontsize=6.5)
        _ax(ax, "Avg Temperature (°F, comfort 65-80)")
    else:
        _placeholder(ax, "Weather", "Requires temperature data not in current feed")

    # BL demand pred vs actual
    ax = axes[1, 0]
    if "PREDICTED_DEMAND" in d.columns and d["PREDICTED_DEMAND"].notna().any():
        g2 = d.groupby(d["THE_DATE"].dt.to_period("M")).agg(
            A=("TOTAL_TRANSACTIONS", "sum"), P=("PREDICTED_DEMAND", "sum")).reset_index()
        xx = range(len(g2))
        ax.plot(xx, g2["A"], color=C_DARK, linewidth=1.8, label="Actual")
        ax.plot(xx, g2["P"], color=C_LIGHT, linewidth=1.6, linestyle="--", label="Predicted")
        ax.set_xticks(list(xx)[::max(1, len(g2)//6)])
        ax.set_xticklabels([str(p) for p in g2["THE_DATE"]][::max(1, len(g2)//6)],
                           fontsize=6, rotation=30, ha="right")
        ax.legend(fontsize=6.5, frameon=False)
        _ax(ax, "Demand: Predicted vs Actual")
    else:
        _placeholder(ax, "Demand: Predicted vs Actual",
                     "Requires forecast data not in current feed")

    # BR revenue by day of week
    ax = axes[1, 1]
    dow = d.groupby("DOW")["TOTAL_REVENUE"].sum().reindex(range(7)).fillna(0)
    peak = int(dow.idxmax()) if dow.max() else 0
    colors = [C_DARK if i == peak else C_LIGHT for i in range(7)]
    ax.bar(range(7), dow.values, color=colors)
    ax.set_xticks(range(7)); ax.set_xticklabels(DOW_ABBR, fontsize=7)
    _ax(ax, "Revenue by Day of Week (peak highlighted)")

    fig.suptitle("Real-Data Trends", fontsize=10.5, fontweight="bold", color=C_DARK, y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.96], pad=1.6)
    return fig


# ===========================================================================
# REPORT-LEVEL: POI / WALKING / COMPETITION (all placeholders for now)
# ===========================================================================
def poi_walking_competition_fig(figsize=(9.2, 7.4)):
    fig, axes = plt.subplots(2, 2, figsize=figsize)
    fig.patch.set_facecolor("white")
    _placeholder(axes[0, 0], "POI Influence by Site",
                 "Requires POI influence scores not in current feed")
    _placeholder(axes[0, 1], "Walking Distance to Destinations",
                 "Requires walking-distance data not in current feed")
    _placeholder(axes[1, 0], "Competition Intensity by Location",
                 "Requires competitor density data not in current feed")
    _placeholder(axes[1, 1], "Customer Overlap / Cluster Similarity",
                 "Requires site-similarity scores not in current feed")
    fig.suptitle("Location, Competition & Clusters", fontsize=10.5,
                 fontweight="bold", color=C_DARK, y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.96], pad=1.6)
    return fig
