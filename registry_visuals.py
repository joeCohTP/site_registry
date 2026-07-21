"""
registry_visuals.py
==================
Plotly map + deterministic insight charts for the Site Registry app.

Map: US choropleth backdrop (state lines + state fills as a light topographic
base) with site pins colored by active/inactive, sized by a KPI, and rich
hover tooltips (health KPIs). City labels via text pins.

Insight charts (no LLM): weather trend, events map, transaction trend, demand
(predicted vs actual). All from the daily observed frame + events frame.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# palette
C_ACTIVE = "#1565C0"      # blue (active)
C_INACTIVE = "#90CAF9"    # light blue (inactive)
C_DARK = "#1E3A5F"
C_MED = "#2E5090"
C_LIGHT = "#4A90E2"
C_ACCENT = "#7FB3E6"
C_WARN = "#E07A3F"
C_RED = "#E24A4A"
BLUES = [C_DARK, C_MED, C_LIGHT, C_ACCENT, "#A9CCE3"]


def _go():
    import plotly.graph_objects as go
    return go


def _px():
    import plotly.express as px
    return px


# ---------------------------------------------------------------------------
# MAP
# ---------------------------------------------------------------------------
# Segment → glyph. City/place names come from the tile basemap itself, so we
# never draw our own labels on the points.
SEGMENT_GLYPH = {"Hospitality": "🏨", "Commercial": "🅿️",
                 "Healthcare": "🏥", "Unassigned": "📍"}
# Basemap styles that ship real tiles + baked-in place labels, no token needed.
BASEMAP_STYLE = "carto-voyager"          # terrain-ish, labeled roads + cities
BASEMAP_STYLE_ALT = "carto-positron"     # cleaner light fallback

# Satellite basemap: Esri World Imagery raster tiles wrapped as a MapLibre style.
# Works token-free with the newer Plotly `map` (MapLibre) trace family. The
# older `mapbox` family can't consume this raster style dict, so for that path
# we fall back to Plotly's built-in "satellite" style.
SATELLITE_STYLE = {
    "version": 8,
    "sources": {
        "esri-imagery": {
            "type": "raster",
            "tiles": [
                "https://server.arcgisonline.com/ArcGIS/rest/services/"
                "World_Imagery/MapServer/tile/{z}/{y}/{x}"
            ],
            "tileSize": 256,
            "attribution": "Esri, Maxar, Earthstar Geographics",
        },
        "esri-labels": {
            "type": "raster",
            "tiles": [
                "https://server.arcgisonline.com/ArcGIS/rest/services/"
                "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
            ],
            "tileSize": 256,
        },
    },
    "layers": [
        {"id": "imagery", "type": "raster", "source": "esri-imagery"},
        {"id": "labels", "type": "raster", "source": "esri-labels"},
    ],
}


def _satellite_style(layout_key):
    """Return a style value that yields satellite imagery for the active map API."""
    if layout_key == "map":            # MapLibre — accepts a full style dict
        return SATELLITE_STYLE
    return "satellite"                  # older mapbox family built-in raster style


def _map_api():
    """Return (Scatter, Choropleth, layout_key) matching the installed Plotly.

    Plotly >=5.24 uses Scattermap/Choroplethmap + layout key 'map' (MapLibre).
    Older Plotly uses Scattermapbox/Choroplethmapbox + layout key 'mapbox'.
    The Carto styles work token-free on both.
    """
    import plotly.graph_objects as go
    if hasattr(go, "Scattermap"):
        return go.Scattermap, getattr(go, "Choroplethmap", None), "map"
    return go.Scattermapbox, getattr(go, "Choroplethmapbox", None), "mapbox"


def registry_map(reg, size_kpi="KPI_REVENUE", title=None,
                 choropleth_metric=None, states_geojson=None):
    """Tiled topographic map (MapLibre) with segment-glyph site markers.

    - Basemap: Carto tiles with terrain + built-in city/place labels (no token).
    - Optional state choropleth layer, only when choropleth_metric is set (the
      UI toggle passes it; default None = no fill, just the tile backdrop).
    - Markers: one emoji per segment (🅿️ / ✈️ / 🏨), ringed green (active) or
      grey (inactive), sized by size_kpi, with rich health-KPI hover.

    choropleth_metric: None | "count" | "KPI_REVENUE" | "active_pct"
    states_geojson: optional US-states GeoJSON dict; if None the choropleth
                    layer is skipped even when a metric is requested.
    """
    go = _go()
    Scatter, Choro, layout_key = _map_api()
    df = reg.dropna(subset=["LATITUDE", "LONGITUDE"]).copy()

    fig = go.Figure()

    # ---- optional state choropleth (off unless a metric + geojson given) ----
    if (choropleth_metric and choropleth_metric != "none"
            and states_geojson is not None and Choro is not None):
        state_vals = _state_metric(reg, choropleth_metric)
        if not state_vals.empty:
            fig.add_trace(Choro(
                geojson=states_geojson,
                locations=state_vals["STATE"],
                z=state_vals["VALUE"],
                featureidkey="properties.STATE_ABBR",
                colorscale="Blues", marker_opacity=0.45, marker_line_width=0.6,
                marker_line_color="#6B7580",
                colorbar=dict(title=_metric_label(choropleth_metric), x=0.99,
                              thickness=12, len=0.6),
                hovertemplate="%{location}: %{z}<extra></extra>",
                name="",
            ))

    # ---- site markers: emoji glyph per segment, ringed by active status ----
    if not df.empty:
        kpi = pd.to_numeric(df.get(size_kpi), errors="coerce")
        maxk = kpi.max() if kpi.notna().any() and kpi.max() and kpi.max() > 0 else None

        for active, ring, label in ((True, C_ACTIVE, "Active"),
                                    (False, C_INACTIVE, "Inactive")):
            sub = df[df["ACTIVE"] == active]
            if sub.empty:
                continue
            k = pd.to_numeric(sub.get(size_kpi), errors="coerce").fillna(0)
            sizes = (18 + 30 * (k / maxk)) if maxk else pd.Series(24, index=sub.index)
            glyphs = sub["SEGMENT"].map(SEGMENT_GLYPH).fillna("📍")
            csrc = sub.get("COORD_SOURCE", pd.Series(["exact"] * len(sub), index=sub.index))
            precision = csrc.map({"exact": "exact GPS", "city": "≈ city center (imputed)",
                                  "state": "≈ state center (imputed)", "none": "no location"}).fillna("exact GPS")
            custom = np.stack([
                _clean_txt(sub["SITE"]),
                _clean_txt(sub["SITE_NAME"].fillna("—")),
                _clean_txt(sub["CITY"].fillna("—").astype(str) + ", " + sub["STATE"].fillna("").astype(str)),
                _clean_txt(sub["SEGMENT"]),
                _fmt(sub.get("KPI_REVENUE"), "$"),
                _fmt(sub.get("KPI_TRANSACTIONS")),
                _fmt(sub.get("KPI_OCCUPANCY"), suffix="%"),
                _fmt(sub.get("KPI_AVG_RATE"), "$"),
                _fmt(sub.get("DAYS_ACTIVE"), suffix=" days"),
                precision.astype(str),
            ], axis=-1)

            # imputed markers get a lower opacity so they read as approximate
            exact_share = float((csrc == "exact").mean()) if len(csrc) else 1.0
            ring_opacity = 0.9 if exact_share > 0.5 else 0.55

            # halo ring (active/inactive color) drawn under the glyph
            fig.add_trace(Scatter(
                lon=sub["LONGITUDE"], lat=sub["LATITUDE"], mode="markers",
                name=label,
                marker=dict(size=list(sizes + 6), color=ring, opacity=ring_opacity),
                hoverinfo="skip", showlegend=True,
            ))
            # emoji glyph on top
            glyph_size = float((sizes * 0.7).clip(11, 26).mean())
            fig.add_trace(Scatter(
                lon=sub["LONGITUDE"], lat=sub["LATITUDE"], mode="text",
                text=list(glyphs), textfont=dict(size=glyph_size),
                customdata=custom, showlegend=False,
                hovertemplate=(
                    "<b>%{customdata[1]}</b> (%{customdata[0]})<br>"
                    "%{customdata[3]} · %{customdata[2]}<br>"
                    "💵 Revenue: %{customdata[4]}<br>"
                    "🚗 Transactions: %{customdata[5]}<br>"
                    "📊 Occupancy: %{customdata[6]}<br>"
                    "🏷️ Avg rate: %{customdata[7]}<br>"
                    "⏱️ Active: %{customdata[8]}<br>"
                    "📍 Location: %{customdata[9]}<extra></extra>"),
            ))

    # ---- basemap + framing ----
    center, zoom = _center_zoom(df)
    fig.update_layout(
        **{layout_key: dict(style=_satellite_style(layout_key), center=center, zoom=zoom)},
        height=600, margin=dict(l=0, r=0, t=40 if title else 6, b=0),
        title=title,
        legend=dict(orientation="h", y=0.99, x=0.01, bgcolor="rgba(255,255,255,0.8)"),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def _center_zoom(df):
    if df is None or df.empty:
        return dict(lat=39.5, lon=-98.35), 3.2   # continental US
    lat, lon = df["LATITUDE"], df["LONGITUDE"]
    center = dict(lat=float(lat.mean()), lon=float(lon.mean()))
    span = max(float(lat.max() - lat.min()), float(lon.max() - lon.min()), 0.5)
    zoom = 3.0 if span > 30 else 4.0 if span > 12 else 5.0 if span > 5 else 6.5 if span > 1.5 else 8.0
    return center, zoom


def _state_metric(reg, metric):
    g = reg.dropna(subset=["STATE"]).copy()
    g["STATE"] = g["STATE"].astype(str).str.upper().str.strip()
    if g.empty:
        return pd.DataFrame(columns=["STATE", "VALUE"])
    if metric == "count":
        out = g.groupby("STATE").size().reset_index(name="VALUE")
    elif metric == "active_pct":
        out = g.groupby("STATE")["ACTIVE"].mean().mul(100).round(1).reset_index(name="VALUE")
    else:  # a KPI column, e.g. KPI_REVENUE
        col = metric if metric in g.columns else "KPI_REVENUE"
        out = g.groupby("STATE")[col].sum(min_count=1).reset_index(name="VALUE")
    return out.dropna(subset=["VALUE"])


def _metric_label(metric):
    return {"count": "Sites", "active_pct": "% Active",
            "KPI_REVENUE": "Revenue"}.get(metric, metric)


_STATES_GEOJSON = None


def load_states_geojson():
    """US-states GeoJSON with a STATE_ABBR property (cached). Returns None if the
    file isn't bundled and it can't be fetched — the choropleth then just skips."""
    global _STATES_GEOJSON
    if _STATES_GEOJSON is not None:
        return _STATES_GEOJSON
    import json
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    local = os.path.join(here, "us_states.geojson")
    try:
        if os.path.exists(local):
            with open(local) as fh:
                _STATES_GEOJSON = json.load(fh)
                return _STATES_GEOJSON
    except Exception:
        pass
    return None  # no fill available; caller skips the choropleth layer


def _clean_txt(series):
    """Strip characters that break Plotly's JSON serialization in the browser.

    Backslashes (and control chars) in a site name produce 'Bad Unicode escape
    in JSON'. Replace backslashes with '/', drop other control characters, and
    collapse doubled quotes. Returns a numpy array of safe strings.
    """
    import re
    s = series.astype(str)
    s = s.str.replace("\\", "/", regex=False)
    s = s.str.replace('"', "'", regex=False)
    s = s.map(lambda x: re.sub(r"[\x00-\x1f\x7f]", " ", x))
    return s.to_numpy()


def _fmt(series, prefix="", suffix=""):
    if series is None:
        return np.array(["—"] * 0)
    s = pd.to_numeric(series, errors="coerce")
    out = []
    for v in s:
        if pd.isna(v):
            out.append("—")
        elif prefix == "$":
            out.append(f"${v:,.0f}")
        elif suffix == "%":
            out.append(f"{v:.0f}%")
        else:
            out.append(f"{v:,.0f}{suffix}")
    return np.array(out)


# ---------------------------------------------------------------------------
# INSIGHT CHARTS (deterministic)
# ---------------------------------------------------------------------------
def _style(fig, title=None, height=380):
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color=C_DARK),
                   x=0.02, xanchor="left", y=0.98, yanchor="top") if title else None,
        height=height,
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(family="Helvetica, Arial", size=11, color=C_DARK),
        # top margin clears the title; bottom margin leaves room for the
        # horizontal legend + x tick labels. automargin handles the rest.
        margin=dict(l=55, r=25, t=52 if title else 20, b=70),
        legend=dict(orientation="h", yanchor="top", y=-0.16, xanchor="left",
                    x=0, font=dict(size=9), bgcolor="rgba(0,0,0,0)"),
    )
    fig.update_xaxes(gridcolor="#ECECEC", zeroline=False, automargin=True,
                     tickfont=dict(size=9), title_font=dict(size=10))
    fig.update_yaxes(gridcolor="#ECECEC", zeroline=False, automargin=True,
                     tickfont=dict(size=9), title_font=dict(size=10))
    return fig


def chart_transaction_trend(daily):
    """Monthly transactions + revenue dual trend."""
    go = _go()
    d = daily.copy()
    d.columns = [c.upper() for c in d.columns]
    d["THE_DATE"] = pd.to_datetime(d["THE_DATE"], errors="coerce")
    d["YM"] = d["THE_DATE"].dt.to_period("M").dt.to_timestamp()
    g = d.groupby("YM").agg(TX=("TOTAL_TRANSACTIONS", "sum"),
                            REV=("TOTAL_REVENUE", "sum")).reset_index()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=g["YM"], y=g["TX"], name="Transactions",
                         marker_color=C_LIGHT, yaxis="y"))
    fig.add_trace(go.Scatter(x=g["YM"], y=g["REV"], name="Revenue",
                             line=dict(color=C_DARK, width=2.5), yaxis="y2"))
    fig.update_layout(
        yaxis=dict(title="Transactions"),
        yaxis2=dict(title="Revenue ($)", overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0, font=dict(size=9)))
    return _style(fig, "Monthly Transactions & Revenue")


def chart_weather_trend(daily):
    """Monthly avg temperature with comfort band + precipitation bars."""
    go = _go()
    d = daily.copy()
    d.columns = [c.upper() for c in d.columns]
    d["THE_DATE"] = pd.to_datetime(d["THE_DATE"], errors="coerce")
    d["YM"] = d["THE_DATE"].dt.to_period("M").dt.to_timestamp()
    g = d.groupby("YM").agg(TEMP=("AVG_TEMPERATURE", "mean"),
                            PRECIP=("PRECIPITATION", "mean")).reset_index()
    fig = go.Figure()
    fig.add_hrect(y0=65, y1=80, fillcolor="rgba(127,179,230,0.18)", line_width=0)
    fig.add_trace(go.Bar(x=g["YM"], y=g["PRECIP"], name="Precip",
                         marker_color=C_ACCENT, yaxis="y2", opacity=0.5))
    fig.add_trace(go.Scatter(x=g["YM"], y=g["TEMP"], name="Avg Temp (°F)",
                             line=dict(color=C_WARN, width=2.5)))
    fig.update_layout(
        yaxis=dict(title="°F"),
        yaxis2=dict(title="Precip", overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0, font=dict(size=9)))
    return _style(fig, "Weather: Temperature & Precipitation")


def chart_demand(daily):
    """Predicted vs actual demand (monthly)."""
    go = _go()
    d = daily.copy()
    d.columns = [c.upper() for c in d.columns]
    if "PREDICTED_DEMAND" not in d.columns:
        return None
    d["THE_DATE"] = pd.to_datetime(d["THE_DATE"], errors="coerce")
    d["YM"] = d["THE_DATE"].dt.to_period("M").dt.to_timestamp()
    g = d.groupby("YM").agg(ACT=("TOTAL_TRANSACTIONS", "sum"),
                            PRED=("PREDICTED_DEMAND", "sum")).reset_index()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=g["YM"], y=g["ACT"], name="Actual",
                             line=dict(color=C_DARK, width=2.5)))
    fig.add_trace(go.Scatter(x=g["YM"], y=g["PRED"], name="Predicted",
                             line=dict(color=C_LIGHT, width=2, dash="dash")))
    fig.update_layout(legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0, font=dict(size=9)))
    return _style(fig, "Demand: Predicted vs Actual")


def chart_category_split(daily):
    """Revenue by REVENUE_CATEGORY."""
    go = _go()
    d = daily.copy()
    d.columns = [c.upper() for c in d.columns]
    if "REVENUE_CATEGORY" not in d.columns:
        return None
    g = d.groupby("REVENUE_CATEGORY")["TOTAL_REVENUE"].sum().sort_values()
    fig = go.Figure(go.Bar(x=g.values, y=g.index, orientation="h",
                           marker_color=C_MED))
    return _style(fig, "Revenue by Category")


EVENT_GLYPH = {"concerts": "🎵", "sports": "🏟️", "conferences": "🎤",
               "festivals": "🎪", "community": "🎉"}


def events_map(events, site_lat=None, site_lon=None):
    """Tiled map of nearby events as category glyphs, sized by attendance,
    with the site marked by a red star. Place names come from the basemap."""
    go = _go()
    if events is None or len(events) == 0:
        return None
    e = events.copy()
    e.columns = [c.upper() for c in e.columns]
    if "LATITUDE" not in e.columns or "LONGITUDE" not in e.columns:
        return None
    e = e.dropna(subset=["LATITUDE", "LONGITUDE"])
    if e.empty:
        return None

    fig = go.Figure()
    Scatter, _Choro, layout_key = _map_api()
    att = pd.to_numeric(e.get("EVENT_PREDICTED_ATTENDANCE"), errors="coerce").fillna(100)
    maxa = att.max() if att.max() and att.max() > 0 else 1
    cats = e.get("EVENT_CATEGORY", pd.Series(["event"] * len(e))).astype(str).str.lower()

    for cat in sorted(cats.unique()):
        sub = e[cats == cat]
        s_att = pd.to_numeric(sub.get("EVENT_PREDICTED_ATTENDANCE"), errors="coerce").fillna(100)
        sizes = (13 + 16 * (s_att / maxa)).clip(12, 30)
        glyph = EVENT_GLYPH.get(cat, "📍")
        fig.add_trace(Scatter(
            lon=sub["LONGITUDE"], lat=sub["LATITUDE"], mode="text",
            text=[glyph] * len(sub), textfont=dict(size=float(sizes.mean())),
            name=str(cat).title(),
            customdata=np.stack([sub.get("EVENT_CATEGORY", pd.Series([cat]*len(sub))).astype(str),
                                 _fmt(s_att)], axis=-1),
            hovertemplate="<b>%{customdata[0]}</b><br>Attendance: %{customdata[1]}<extra></extra>",
        ))
    if site_lat and site_lon and pd.notna(site_lat) and pd.notna(site_lon):
        fig.add_trace(Scatter(
            lon=[site_lon], lat=[site_lat], mode="markers", name="Site",
            marker=dict(size=20, color=C_WARN),
            hovertemplate="Site<extra></extra>"))
        center = dict(lat=float(site_lat), lon=float(site_lon))
    else:
        center = dict(lat=float(e["LATITUDE"].mean()), lon=float(e["LONGITUDE"].mean()))

    fig.update_layout(
        **{layout_key: dict(style=_satellite_style(layout_key), center=center, zoom=9)},
        height=480, margin=dict(l=0, r=0, t=40, b=0), title="Nearby Events",
        legend=dict(orientation="h", y=0.99, x=0.01, bgcolor="rgba(255,255,255,0.8)"),
        paper_bgcolor="rgba(0,0,0,0)")
    return fig


# ===========================================================================
# TEMPLATE-PARITY INTERACTIVE CHARTS (mirror the report PDF on-screen)
# ===========================================================================
def _prep_daily(daily):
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


def placeholder_chart(title, need):
    """Interactive 'chart unavailable' panel matching the PDF placeholders."""
    go = _go()
    fig = go.Figure()
    fig.add_annotation(text="<b>Chart unavailable</b>", x=0.5, y=0.58, xref="paper",
                       yref="paper", showarrow=False, font=dict(size=15, color="#9AA5B1"))
    fig.add_annotation(text=need, x=0.5, y=0.42, xref="paper", yref="paper",
                       showarrow=False, font=dict(size=11, color="#9AA5B1"))
    fig.update_xaxes(visible=False); fig.update_yaxes(visible=False)
    return _style(fig, title=title, height=300)


MONTHS_ABBR_L = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DOW_ABBR_L = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def chart_duration_pie(daily):
    # daily feed has no per-ticket duration; honest placeholder
    return placeholder_chart("Parking Duration Distribution",
                             "Requires per-ticket duration data not in current feed")


def chart_revenue_per_customer(daily):
    return placeholder_chart("Revenue per Customer Distribution",
                             "Requires per-customer spend data not in current feed")


def chart_revenue_by_hour(daily):
    return placeholder_chart("Revenue by Hour",
                             "Requires hourly transaction data (feed is daily)")


def chart_segment_mix(daily):
    """Customer/revenue segment mix from REVENUE_CATEGORY (real if present)."""
    go = _go()
    d = _prep_daily(daily)
    if "REVENUE_CATEGORY" not in d.columns or not d["REVENUE_CATEGORY"].notna().any():
        return placeholder_chart("Customer Segment Mix",
                                 "Requires customer-segment data not in current feed")
    g = d.groupby("REVENUE_CATEGORY")["TOTAL_REVENUE"].sum().sort_values()
    total = g.sum()
    pct = (100 * g / total) if total else g
    fig = go.Figure(go.Bar(x=pct.values, y=[str(x) for x in g.index], orientation="h",
                           marker_color=C_MED,
                           text=[f"{v:.0f}%" for v in pct.values], textposition="outside"))
    fig.update_xaxes(title="% of revenue")
    return _style(fig, "Revenue Category Mix")


def chart_revenue_by_dow(daily):
    """Revenue by day of week, peak highlighted (template site pages)."""
    go = _go()
    d = _prep_daily(daily)
    dow = d.groupby("DOW")["TOTAL_REVENUE"].sum().reindex(range(7)).fillna(0)
    peak = int(dow.idxmax()) if dow.max() else 0
    colors = [C_DARK if i == peak else C_LIGHT for i in range(7)]
    fig = go.Figure(go.Bar(x=DOW_ABBR_L, y=dow.values, marker_color=colors))
    return _style(fig, "Revenue by Day of Week (peak highlighted)")


def chart_precip_by_month(daily):
    """Monthly precipitation, wettest months highlighted (template weather page)."""
    go = _go()
    d = _prep_daily(daily)
    if "PRECIPITATION" not in d.columns or not d["PRECIPITATION"].notna().any():
        return placeholder_chart("Monthly Precipitation",
                                 "Requires precipitation data not in current feed")
    pm = d.groupby("MONTH")["PRECIPITATION"].mean().reindex(range(1, 13)).fillna(0)
    mx = pm.max()
    colors = [C_RED if v >= 0.7 * mx and mx > 0 else C_LIGHT for v in pm.values]
    fig = go.Figure(go.Bar(x=MONTHS_ABBR_L, y=pm.values, marker_color=colors))
    fig.update_yaxes(title="Avg precipitation")
    return _style(fig, "Monthly Precipitation (wettest highlighted)")


def chart_temp_demand_seasonality(daily):
    """Template's signature weather chart: monthly temp + demand index overlay."""
    go = _go()
    d = _prep_daily(daily)
    dem = d.groupby("MONTH")["TOTAL_TRANSACTIONS"].sum().reindex(range(1, 13)).fillna(0)
    dem_idx = 100 * dem / dem.max() if dem.max() else dem
    has_temp = "AVG_TEMPERATURE" in d.columns and d["AVG_TEMPERATURE"].notna().any()
    fig = go.Figure()
    if has_temp:
        tm = d.groupby("MONTH")["AVG_TEMPERATURE"].mean().reindex(range(1, 13))
        fig.add_trace(go.Scatter(x=MONTHS_ABBR_L, y=tm.values, name="Avg Temp (°F)",
                                 line=dict(color=C_WARN, width=2.5), yaxis="y"))
    fig.add_trace(go.Scatter(x=MONTHS_ABBR_L, y=dem_idx.values, name="Demand Index",
                             line=dict(color="#3FA34D", width=2, dash="dash"), yaxis="y2"))
    peak_m = int(dem_idx.idxmax()) if dem_idx.max() else 1
    fig.add_vrect(x0=max(0, peak_m - 2), x1=min(11, peak_m), fillcolor=C_ACCENT,
                  opacity=0.15, line_width=0)
    fig.update_layout(
        yaxis=dict(title="°F" if has_temp else ""),
        yaxis2=dict(title="Demand Index (0-100)", overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h", yanchor="top", y=-0.18, xanchor="left", x=0, font=dict(size=9)))
    return _style(fig, "Temperature & Demand Seasonality")


def chart_events_by_category(events):
    go = _go()
    if events is None or len(events) == 0:
        return placeholder_chart("Events by Category", "No events found for this site")
    e = events.copy(); e.columns = [c.upper() for c in e.columns]
    if "EVENT_CATEGORY" not in e.columns:
        return placeholder_chart("Events by Category", "No event-category data")
    g = e["EVENT_CATEGORY"].astype(str).str.title().value_counts().sort_values()
    fig = go.Figure(go.Bar(x=g.values, y=g.index, orientation="h", marker_color=C_MED))
    fig.update_xaxes(title="# events")
    return _style(fig, "Events by Category")


def chart_events_by_month(events):
    go = _go()
    if events is None or len(events) == 0:
        return placeholder_chart("Events by Month", "No events found for this site")
    e = events.copy(); e.columns = [c.upper() for c in e.columns]
    dcol = "EVENT_START_LOCAL" if "EVENT_START_LOCAL" in e.columns else None
    if dcol is None:
        return placeholder_chart("Events by Month", "No event-date data")
    months = pd.to_datetime(e[dcol], errors="coerce").dt.month
    mc = months.value_counts().reindex(range(1, 13)).fillna(0)
    fig = go.Figure(go.Bar(x=MONTHS_ABBR_L, y=mc.values, marker_color=C_LIGHT))
    return _style(fig, "Events by Month")
