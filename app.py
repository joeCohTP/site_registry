"""
Site Registry — main Streamlit app
=================================
Flow:
  1. Segment filter (Commercial / E-commerce / Hospitality)
  2. Filterable registry table of all sites in the segment (type, active, KPIs)
  3. US map: state lines + city labels, pins color-coded active/inactive, sized
     by a KPI, health-KPI hover tooltips. Pick sites here for the report.
  4. Insights generator (deterministic): weather, events map, transaction trend,
     demand — for quick viewing, no LLM.
  5. Report generator: LLM narrative + PDF export for the selected sites.

Run:  streamlit run app.py
Data is live (DB) only — see connect.py (is_dev = "SNOW").
"""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st

import registry_common as rc
import registry_visuals as rv
import registry_data as rd
import registry_narrative as rn

import os as _os
_LOGO = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "towne_logo.png")
st.set_page_config(page_title="Site Registry",
                   page_icon=_LOGO if _os.path.exists(_LOGO) else "🗺️",
                   layout="wide")

SEGMENTS = ["Hospitality", "Commercial", "Healthcare", "Unassigned"]

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
if _os.path.exists(_LOGO):
    _c1, _c2 = st.columns([1, 12])
    with _c1:
        st.image(_LOGO, width=56)
    with _c2:
        st.title("Site Registry")
else:
    st.title("🗺️ Site Registry")

# Segment toggle by BUSINESS_SEGMENT (from master_non_financial). Multi-select,
# with an implicit "all" when nothing is picked.
seg_choice = st.multiselect(
    "Business segment", SEGMENTS, default=["Hospitality"],
    help="Filter sites by their business segment. Leave empty to show all "
         "segments. 'Unassigned' = sites with no BUSINESS_SEGMENT in the master.")
seg_filter = seg_choice if seg_choice else None
seg_label = ", ".join(seg_choice) if seg_choice else "All segments"

# ---- load registry (single source of truth; deduped, correctly segmented) ----
try:
    reg = rc.get_registry(seg_filter)
except Exception as exc:
    st.error("Could not load the site registry from the database.")
    st.exception(exc)
    st.stop()

if reg is None or len(reg) == 0:
    st.warning(f"No sites found for: {seg_label}.")
    st.stop()

# ===========================================================================
# 1) FILTERABLE REGISTRY TABLE
# ===========================================================================
st.subheader(f"{seg_label} — {len(reg)} sites")

fc1, fc2, fc3, fc4 = st.columns([1, 1, 1, 2])
with fc1:
    status_f = st.selectbox("Status", ["All", "Active", "Inactive"])
with fc2:
    states = ["All"] + sorted((str(s) for s in reg["STATE"].dropna().unique()),
                              key=lambda x: x.upper())
    state_f = st.selectbox("State", states)
with fc3:
    cities = ["All"] + sorted((str(c) for c in reg["CITY"].dropna().unique()),
                              key=lambda x: x.upper())
    city_f = st.selectbox("City", cities)
with fc4:
    search = st.text_input("Search site / name", "")

view = reg.copy()
if status_f == "Active":
    view = view[view["ACTIVE"]]
elif status_f == "Inactive":
    view = view[~view["ACTIVE"]]
if state_f != "All":
    view = view[view["STATE"] == state_f]
if city_f != "All":
    view = view[view["CITY"] == city_f]
if search.strip():
    s = search.strip().lower()
    view = view[view["SITE"].astype(str).str.lower().str.contains(s) |
                view["SITE_NAME"].fillna("").astype(str).str.lower().str.contains(s)]

# KPI ribbon
k1, k2, k3, k4 = st.columns(4)
k1.metric("Sites shown", f"{len(view):,}")
k2.metric("Active", f"{int(view['ACTIVE'].sum()):,}")
rev = pd.to_numeric(view["KPI_REVENUE"], errors="coerce")
k3.metric("Total revenue (YTD)", f"${rev.sum():,.0f}" if rev.notna().any() else "—")
tx = pd.to_numeric(view["KPI_TRANSACTIONS"], errors="coerce")
k4.metric("Total transactions", f"{tx.sum():,.0f}" if tx.notna().any() else "—")

table_cols = ["SITE", "SITE_NAME", "SEGMENT", "CITY", "STATE", "ACTIVE",
              "DAYS_ACTIVE", "KPI_REVENUE", "KPI_TRANSACTIONS", "KPI_OCCUPANCY",
              "KPI_AVG_RATE"]
# sort highest revenue first so the biggest sites lead
_vs = view.copy()
_vs["_rev"] = pd.to_numeric(_vs["KPI_REVENUE"], errors="coerce").fillna(-1)
_vs["_tx"] = pd.to_numeric(_vs["KPI_TRANSACTIONS"], errors="coerce").fillna(-1)
_vs = _vs.sort_values(["_rev", "_tx", "SITE_NAME"],
                      ascending=[False, False, True]).drop(columns=["_rev", "_tx"])
st.dataframe(
    _vs[[c for c in table_cols if c in _vs.columns]],
    use_container_width=True, hide_index=True, height=430,
    column_config={
        "SITE": st.column_config.TextColumn("Site", width="small"),
        "SITE_NAME": st.column_config.TextColumn("Name", width="large"),
        "SEGMENT": st.column_config.TextColumn("Segment", width="small"),
        "CITY": st.column_config.TextColumn("City", width="medium"),
        "STATE": st.column_config.TextColumn("State", width="small"),
        "ACTIVE": st.column_config.CheckboxColumn("Active", width="small"),
        "DAYS_ACTIVE": st.column_config.NumberColumn("Days active", format="%d", width="small"),
        "KPI_REVENUE": st.column_config.NumberColumn("Revenue YTD", format="$%d", width="medium"),
        "KPI_TRANSACTIONS": st.column_config.NumberColumn("Transactions", format="%d", width="medium"),
        "KPI_OCCUPANCY": st.column_config.NumberColumn("Occupancy", format="%.0f%%", width="small"),
        "KPI_AVG_RATE": st.column_config.NumberColumn("Avg rate", format="$%.2f", width="small"),
    })

# ===========================================================================
# 2) MAP
# ===========================================================================
st.subheader("Map")
mc1, mc2, mc3 = st.columns([1, 1, 2])
with mc1:
    size_kpi = st.selectbox("Size markers by",
                            ["KPI_REVENUE", "KPI_TRANSACTIONS", "KPI_OCCUPANCY"],
                            format_func=lambda x: {"KPI_REVENUE": "Revenue",
                                                   "KPI_TRANSACTIONS": "Transactions",
                                                   "KPI_OCCUPANCY": "Occupancy"}[x])
with mc2:
    fill_choice = st.selectbox(
        "State fill (choropleth)",
        ["None", "count", "KPI_REVENUE", "active_pct"],
        format_func=lambda x: {"None": "None (tiles only)", "count": "Site count",
                               "KPI_REVENUE": "Revenue", "active_pct": "% Active"}[x])
with mc3:
    segs_present = sorted(view["SEGMENT"].dropna().unique())
    glyph_key = "  ".join(f"{rv.SEGMENT_GLYPH.get(s, '📍')} {s}" for s in segs_present)
    st.caption(f"Markers: {glyph_key}  ·  "
               "🔵 = active, light blue = inactive. City/place names are on the map "
               "backdrop. Hover a marker for health KPIs.")

geocoded = int(view["LATITUDE"].notna().sum())
if geocoded == 0:
    st.info("No geocoded sites in the current filter (missing lat/long).")
else:
    choro = None if fill_choice == "None" else fill_choice
    gj = rv.load_states_geojson() if choro else None
    st.plotly_chart(
        rv.registry_map(view, size_kpi=size_kpi,
                        choropleth_metric=choro, states_geojson=gj),
        use_container_width=True)

# ===========================================================================
# 3) SITE SELECTION FOR REPORT
# ===========================================================================
st.subheader("Generate report")
_opt = view.copy()
_opt["_rev"] = pd.to_numeric(_opt["KPI_REVENUE"], errors="coerce").fillna(-1)
_opt = _opt.sort_values(["_rev", "SITE_NAME"], ascending=[False, True])
site_opts = _opt["SITE"].astype(str).tolist()
labels = {str(r.SITE): (f"{r.SITE} — {r.SITE_NAME}" if pd.notna(r.SITE_NAME) else str(r.SITE))
          for r in reg.itertuples()}
selected = st.multiselect("Select sites for the report (ordered by revenue)", site_opts,
                          default=site_opts[: min(3, len(site_opts))],
                          format_func=lambda s: labels.get(s, s))

opt1, opt3 = st.columns([1, 2])
with opt1:
    do_insights = st.button("📊 Generate insights", use_container_width=True,
                            disabled=not selected)
with opt3:
    do_report = st.button("📥 Generate report + PDF", type="primary",
                          use_container_width=True, disabled=not selected)

# ---- insights (fully deterministic — no LLM, no API key) ----
if do_insights:
    st.session_state["ri_sites"] = selected
    st.session_state["ri_show"] = True

if st.session_state.get("ri_show"):
    for site in st.session_state.get("ri_sites", []):
        match = reg[reg["SITE"].astype(str) == str(site)]
        if match.empty:
            match = view[view["SITE"].astype(str) == str(site)]
        if match.empty:
            st.info(f"Site {site} is no longer in the current view — adjust filters to include it.")
            continue
        row = match.iloc[0]
        with st.expander(f"Insights — {labels.get(site, site)}", expanded=True):
            daily = rd.site_daily(row.get("SEGMENT"), site)
            events = rd.site_events(row.get("SEGMENT"), site)
            nar = rn.generate_narrative(row.to_dict(), daily)

            # ---- written analysis (rule-based, no LLM) ----
            st.markdown(f"**Market Positioning** — {nar['market_positioning']}")
            if nar.get("customer_profile"):
                st.markdown(f"**Customer Profile** — {nar['customer_profile']}")
            if nar.get("highlights"):
                st.caption("  ·  ".join(nar["highlights"]))

            if daily is None or len(daily) == 0:
                st.info("No daily transaction data available for this site — "
                        "charts below cannot be generated.")
            else:
                sk = str(site)  # key prefix for unique element ids
                # ===== TRANSACTION ANALYTICS =====
                st.markdown("#### 🚗 Transaction Analytics")
                t1, t2 = st.columns(2)
                t1.plotly_chart(rv.chart_duration_pie(daily), use_container_width=True, key=f"dur_{sk}")
                t2.plotly_chart(rv.chart_revenue_per_customer(daily), use_container_width=True, key=f"rpc_{sk}")
                t3, t4 = st.columns(2)
                t3.plotly_chart(rv.chart_revenue_by_hour(daily), use_container_width=True, key=f"rbh_{sk}")
                t4.plotly_chart(rv.chart_segment_mix(daily), use_container_width=True, key=f"seg_{sk}")
                t5, t6 = st.columns(2)
                t5.plotly_chart(rv.chart_transaction_trend(daily), use_container_width=True, key=f"txn_{sk}")
                t6.plotly_chart(rv.chart_revenue_by_dow(daily), use_container_width=True, key=f"dow_{sk}")
                dm = rv.chart_demand(daily)
                if dm is not None:
                    st.plotly_chart(dm, use_container_width=True, key=f"dem_{sk}")

                # ===== WEATHER ANALYTICS =====
                st.markdown("#### 🌤️ Weather Analytics")
                w1, w2 = st.columns(2)
                w1.plotly_chart(rv.chart_temp_demand_seasonality(daily), use_container_width=True, key=f"tds_{sk}")
                w2.plotly_chart(rv.chart_precip_by_month(daily), use_container_width=True, key=f"pre_{sk}")
                st.plotly_chart(rv.chart_weather_trend(daily), use_container_width=True, key=f"wtr_{sk}")

            # ===== EVENTS ANALYTICS =====
            st.markdown("#### 🎪 Events Analytics")
            if events is None or len(events) == 0:
                st.info("No nearby-event data available for this site.")
            else:
                ek = str(site)
                e1, e2 = st.columns(2)
                e1.plotly_chart(rv.chart_events_by_category(events), use_container_width=True, key=f"evc_{ek}")
                e2.plotly_chart(rv.chart_events_by_month(events), use_container_width=True, key=f"evm_{ek}")
                em = rv.events_map(events, site_lat=row.get("LATITUDE"),
                                   site_lon=row.get("LONGITUDE"))
                if em is not None:
                    st.plotly_chart(em, use_container_width=True, key=f"evmap_{ek}")

            # ===== INSIGHTS + ACTIONS =====
            st.markdown("#### 📋 Insights & Recommendations")
            ic1, ic2 = st.columns(2)
            with ic1:
                st.markdown("**Key Insights**")
                for item in nar["insights"]:
                    st.markdown(f"- **{item['header']}:** {item['text']}")
            with ic2:
                st.markdown("**Recommended Actions**")
                for a in nar["recommended_actions"]:
                    st.markdown(f"- {a}")

# ---- full report + PDF ----
if do_report:
    with st.spinner("Building report…"):
        site_rows, daily_by, events_by, narratives = [], {}, {}, {}
        prog = st.progress(0.0)
        for i, site in enumerate(selected):
            match = reg[reg["SITE"].astype(str) == str(site)]
            if match.empty:
                match = view[view["SITE"].astype(str) == str(site)]
            if match.empty:
                continue
            row = match.iloc[0].to_dict()
            site_rows.append(row)
            daily = rd.site_daily(row.get("SEGMENT"), site)
            daily_by[str(site)] = daily
            events_by[str(site)] = rd.site_events(row.get("SEGMENT"), site)
            narratives[str(site)] = rn.generate_narrative(row, daily)
            prog.progress((i + 1) / len(selected))
        prog.empty()
        if not site_rows:
            st.warning("None of the selected sites are in the current view.")
            st.stop()

        import registry_pdf as rp
        report_label = seg_choice[0] if len(seg_choice) == 1 else "Multi-Segment"
        path = rp.build_report(site_rows, daily_by, events_by, narratives, report_label)
        with open(path, "rb") as fh:
            st.session_state["ri_pdf"] = fh.read()
            st.session_state["ri_pdf_name"] = os.path.basename(path)

if st.session_state.get("ri_pdf"):
    st.download_button("⬇️ Download PDF", data=st.session_state["ri_pdf"],
                       file_name=st.session_state["ri_pdf_name"],
                       mime="application/pdf", type="primary")
