"""
registry_common.py
=================
Builds a UNIFIED site-registry frame per segment, so the table + map + report
code is identical across Commercial / E-commerce / Hospitality.

Unified registry schema (one row per site):
    SITE, SEGMENT, SITE_NAME, CITY, STATE, ZIP, LATITUDE, LONGITUDE,
    ACTIVE (bool), STATUS_RAW, DATA_START_DATE (nullable),
    DAYS_ACTIVE (nullable int),
    KPI_REVENUE, KPI_TRANSACTIONS, KPI_OCCUPANCY, KPI_AVG_RATE,
    KPI_TOTAL_EVENTS, KPI_AVG_TEMP     (any may be NaN if unavailable)

Commercial is built from the comprehensive registry SQL (registry_commercial.sql)
which already joins pricing + geo + POI + weather + events. E-commerce and
Hospitality are built by build_daily_segment_registry() from their daily
observed-outcome layers + MNF_SITE_GEO.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

cache_time = 3600 * 2


def read_the_query(*args, **kwargs):
    """Lazy passthrough so importing this module doesn't require the DB driver."""
    from connect import read_the_query as _r
    return _r(*args, **kwargs)

UNIFIED_COLS = [
    "SITE", "SEGMENT", "SITE_NAME", "CITY", "STATE", "ZIP",
    "LATITUDE", "LONGITUDE", "ACTIVE", "STATUS_RAW", "DATA_START_DATE",
    "DAYS_ACTIVE", "KPI_REVENUE", "KPI_TRANSACTIONS", "KPI_OCCUPANCY",
    "KPI_AVG_RATE", "KPI_TOTAL_EVENTS", "KPI_AVG_TEMP",
]

# The four business segments (from master_non_financial.BUSINESS_SEGMENT).
# NULL/blank is surfaced as "Unassigned".
SEGMENTS = ["Hospitality", "Commercial", "Healthcare", "Unassigned"]

MASTER_TABLE = "TP_EDW.dbo.MASTER_NON_FINANCIAL"
GEO_TABLE_FQ = "TP_EDW.dbo.MNF_SITE_GEO"

_COMMERCIAL_SQL = Path(__file__).resolve().parent / "registry_commercial.sql"


def _norm_segment(v):
    """Map raw BUSINESS_SEGMENT to one of SEGMENTS; NULL/blank/unknown -> Unassigned."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "Unassigned"
    s = str(v).strip()
    if not s or s.lower() in ("null", "nan", "none", ""):
        return "Unassigned"
    low = s.lower()
    if low.startswith("hospitalit"):
        return "Hospitality"
    if low.startswith("commercial"):
        return "Commercial"
    if low.startswith("healthcare") or low.startswith("health"):
        return "Healthcare"
    return "Unassigned"


@st.cache_data(ttl=cache_time)
def master_registry():
    """THE single source of truth: one row per SITE from master_non_financial,
    classified by BUSINESS_SEGMENT, joined to MNF_SITE_GEO for coordinates, with
    KPIs merged in from whichever pipelines have that site's data.

    Deduped to one distinct row per SITE (latest master load wins).
    """
    # --- master: site catalog + true segment + status ---
    master_sql = f"""
        SELECT SITE, SITE_NAME, CITY, STATE, ZIP, BUSINESS_SEGMENT, STATUS,
               STREET_ADDRESS, FIRST_WORKED_DATE
        FROM {MASTER_TABLE}
    """
    m = read_the_query(master_sql)
    if m is None or len(m) == 0:
        return _empty_registry()
    m = m.copy()
    m.columns = [c.upper() for c in m.columns]
    m["SITE"] = m["SITE"].astype(str).str.strip()

    # dedupe: one row per SITE. Prefer rows with a non-null segment, then the
    # most recent first-worked date, so the surviving row is the best-populated.
    m["_SEG_RANK"] = m["BUSINESS_SEGMENT"].notna().astype(int)
    if "FIRST_WORKED_DATE" in m.columns:
        m["_FWD"] = pd.to_datetime(m["FIRST_WORKED_DATE"], errors="coerce")
    else:
        m["_FWD"] = pd.NaT
    m = (m.sort_values(["_SEG_RANK", "_FWD"], ascending=[False, False])
           .drop_duplicates(subset=["SITE"], keep="first"))

    # --- geo: coordinates, deduped to one row per SITE ---
    try:
        geo = read_the_query(
            f"SELECT SITE, SITE_NAME, CITY, STATE, ZIP, "
            f"CAST(LATITUDE AS FLOAT) AS LATITUDE, CAST(LONGITUDE AS FLOAT) AS LONGITUDE "
            f"FROM {GEO_TABLE_FQ}")
        geo = geo.copy()
        geo.columns = [c.upper() for c in geo.columns]
        geo["SITE"] = geo["SITE"].astype(str).str.strip()
        geo = geo.drop_duplicates(subset=["SITE"], keep="first")
    except Exception:
        geo = pd.DataFrame(columns=["SITE", "LATITUDE", "LONGITUDE"])

    reg = m.merge(geo[["SITE", "LATITUDE", "LONGITUDE"]], on="SITE", how="left")

    # --- KPIs from all pipelines, by SITE (classification independent) ---
    kpis = _all_pipeline_kpis(tuple(reg["SITE"].tolist()))
    reg = reg.merge(kpis, on="SITE", how="left")

    out = pd.DataFrame({
        "SITE": reg["SITE"],
        "SEGMENT": reg["BUSINESS_SEGMENT"].map(_norm_segment),
        "SITE_NAME": reg.get("SITE_NAME"),
        "CITY": reg.get("CITY"), "STATE": reg.get("STATE"), "ZIP": reg.get("ZIP"),
        "LATITUDE": pd.to_numeric(reg.get("LATITUDE"), errors="coerce"),
        "LONGITUDE": pd.to_numeric(reg.get("LONGITUDE"), errors="coerce"),
        "ACTIVE": _coerce_active(reg.get("STATUS", pd.Series([None] * len(reg)))),
        "STATUS_RAW": reg.get("STATUS"),
        "DATA_START_DATE": pd.to_datetime(reg.get("FIRST_WORKED_DATE"), errors="coerce"),
        "KPI_REVENUE": pd.to_numeric(reg.get("KPI_REVENUE"), errors="coerce"),
        "KPI_TRANSACTIONS": pd.to_numeric(reg.get("KPI_TRANSACTIONS"), errors="coerce"),
        "KPI_OCCUPANCY": pd.to_numeric(reg.get("KPI_OCCUPANCY"), errors="coerce"),
        "KPI_AVG_RATE": pd.to_numeric(reg.get("KPI_AVG_RATE"), errors="coerce"),
        "KPI_TOTAL_EVENTS": np.nan,
        "KPI_AVG_TEMP": pd.to_numeric(reg.get("KPI_AVG_TEMP"), errors="coerce"),
    })
    out["DAYS_ACTIVE"] = out["DATA_START_DATE"].map(_days_active)
    # final safety dedupe
    out = out.drop_duplicates(subset=["SITE"], keep="first").reset_index(drop=True)
    # impute missing coordinates: city center, then state center
    try:
        from geo_fallback import impute_coords
        out = impute_coords(out)
    except Exception:
        out["COORD_SOURCE"] = "exact"
    return out[UNIFIED_COLS + (["COORD_SOURCE"] if "COORD_SOURCE" in out.columns else [])]


def _all_pipeline_kpis(sites):
    """Merge YTD KPIs from every pipeline that has data for these sites, by SITE.
    A site's KPIs come from wherever its transactions live; classification is
    handled separately by BUSINESS_SEGMENT, so pipelines never set the segment."""
    frames = []
    # ecommerce
    try:
        from segment_ecommerce import query_observed_outcomes as ecom_obs
        frames.append(_daily_kpis(ecom_obs, sites))
    except Exception:
        pass
    # hospitality
    try:
        from segment_hospitality import query_observed_outcomes as hosp_obs
        frames.append(_daily_kpis(hosp_obs, sites))
    except Exception:
        pass
    frames = [f for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=["SITE", "KPI_REVENUE", "KPI_TRANSACTIONS",
                                     "KPI_OCCUPANCY", "KPI_AVG_RATE", "KPI_AVG_TEMP"])
    allk = pd.concat(frames, ignore_index=True)
    allk["SITE"] = allk["SITE"].astype(str).str.strip()
    # a site could appear in more than one feed; sum revenue/txns, average rates
    agg = allk.groupby("SITE").agg(
        KPI_REVENUE=("KPI_REVENUE", "sum"),
        KPI_TRANSACTIONS=("KPI_TRANSACTIONS", "sum"),
        KPI_OCCUPANCY=("KPI_OCCUPANCY", "mean"),
        KPI_AVG_RATE=("KPI_AVG_RATE", "mean"),
        KPI_AVG_TEMP=("KPI_AVG_TEMP", "mean"),
    ).reset_index()
    return agg


def _empty_registry():
    return pd.DataFrame(columns=UNIFIED_COLS)


def _coerce_active(series):
    """Map assorted STATUS encodings to a boolean ACTIVE flag."""
    def one(v):
        if pd.isna(v):
            return False
        s = str(v).strip().lower()
        return s in ("1", "1.0", "true", "active", "yes", "y", "live", "enabled",
                     "open", "a")
    return series.map(one)


def _days_active(start):
    if pd.isna(start):
        return np.nan
    try:
        d = pd.to_datetime(start).date()
        return (dt.date.today() - d).days
    except Exception:
        return np.nan


# ---------------------------------------------------------------------------
# COMMERCIAL — from the comprehensive registry SQL
# ---------------------------------------------------------------------------
@st.cache_data(ttl=cache_time)
def commercial_site_registry():
    """Run registry_commercial.sql and collapse POI rows to one row per site.

    The SQL returns one row per site x POI (JOIN to MNF_SITE_POI), so we
    aggregate to site level, keeping the first geo/pricing/weather/events values
    (constant within a site) and counting POIs.
    """
    sql = _COMMERCIAL_SQL.read_text()
    # NB: The registry SQL excludes sites already in COMM_SITE_REGISTRY. For the
    # dashboard we want ALL commercial sites, so strip the trailing NOT EXISTS.
    # We remove from the last 'WHERE NOT EXISTS' onward (it's the final clause).
    marker = sql.upper().rfind("WHERE NOT EXISTS")
    if marker != -1:
        sql = sql[:marker]
    raw = read_the_query(sql)
    if raw is None or len(raw) == 0:
        return _empty_registry()

    raw = raw.copy()
    raw.columns = [c.upper() for c in raw.columns]

    def first(s):
        s = s.dropna()
        return s.iloc[0] if len(s) else np.nan

    grouped = raw.groupby("SITE", as_index=False).agg(
        SITE_NAME=("SITE_NAME", first),
        CITY=("CITY", first),
        STATE=("STATE", first),
        ZIP=("ZIP", first),
        LATITUDE=("LATITUDE", first),
        LONGITUDE=("LONGITUDE", first),
        STATUS_RAW=("STATUS", first),
        DATA_START_DATE=("DATA_START_DATE", first),
        KPI_TRANSACTIONS=("TRANSACTION_COUNT", first),
        KPI_AVG_RATE=("AVG_PER_HOUR", first),
        KPI_TOTAL_EVENTS=("TOTAL_EVENTS", first),
        KPI_AVG_TEMP=("AVG_TEMP", first),
        POI_COUNT=("BUSINESS_NAME", "nunique"),
    )

    reg = pd.DataFrame({
        "SITE": grouped["SITE"].astype(str),
        "SEGMENT": "Commercial",
        "SITE_NAME": grouped["SITE_NAME"],
        "CITY": grouped["CITY"],
        "STATE": grouped["STATE"],
        "ZIP": grouped["ZIP"],
        "LATITUDE": pd.to_numeric(grouped["LATITUDE"], errors="coerce"),
        "LONGITUDE": pd.to_numeric(grouped["LONGITUDE"], errors="coerce"),
        "ACTIVE": _coerce_active(grouped["STATUS_RAW"]),
        "STATUS_RAW": grouped["STATUS_RAW"],
        "DATA_START_DATE": pd.to_datetime(grouped["DATA_START_DATE"], errors="coerce"),
        "KPI_REVENUE": np.nan,  # registry SQL has counts/rates, not summed revenue
        "KPI_TRANSACTIONS": pd.to_numeric(grouped["KPI_TRANSACTIONS"], errors="coerce"),
        "KPI_OCCUPANCY": np.nan,
        "KPI_AVG_RATE": pd.to_numeric(grouped["KPI_AVG_RATE"], errors="coerce"),
        "KPI_TOTAL_EVENTS": pd.to_numeric(grouped["KPI_TOTAL_EVENTS"], errors="coerce"),
        "KPI_AVG_TEMP": pd.to_numeric(grouped["KPI_AVG_TEMP"], errors="coerce"),
    })
    reg["DAYS_ACTIVE"] = reg["DATA_START_DATE"].map(_days_active)
    return reg[UNIFIED_COLS]


# ---------------------------------------------------------------------------
# GENERIC DAILY SEGMENT (ecom / hospitality)
# ---------------------------------------------------------------------------
def build_daily_segment_registry(*, segment, pilot_table, geo_table,
                                 observed_fn, get_pilot_names_fn, get_geo_fn):
    """Assemble a unified registry for a daily-grain segment.

    - site list + active status from the pilot/threshold table
    - geo from MNF_SITE_GEO
    - KPIs (YTD revenue, transactions, occupancy, avg rate) from observed_fn
    Any piece that fails degrades to NaN rather than erroring the whole app.
    """
    # --- site list + status ---
    status_df = _load_status(pilot_table)
    if status_df is None or status_df.empty:
        try:
            sites = list(get_pilot_names_fn())
            status_df = pd.DataFrame({"SITE": [str(s) for s in sites], "STATUS_RAW": 1})
        except Exception:
            return _empty_registry()
    status_df["SITE"] = status_df["SITE"].astype(str)
    sites = tuple(status_df["SITE"].unique())
    if not sites:
        return _empty_registry()

    # --- geo ---
    try:
        geo = get_geo_fn(sites)
        geo = geo.copy()
        geo.columns = [c.upper() for c in geo.columns]
        geo["SITE"] = geo["SITE"].astype(str)
    except Exception:
        geo = pd.DataFrame(columns=["SITE", "SITE_NAME", "CITY", "STATE", "ZIP",
                                    "LATITUDE", "LONGITUDE"])

    # --- KPIs from observed outcomes (year to date) ---
    kpis = _daily_kpis(observed_fn, sites)

    reg = status_df.merge(geo, on="SITE", how="left").merge(kpis, on="SITE", how="left")
    reg.columns = [c.upper() for c in reg.columns]

    out = pd.DataFrame({
        "SITE": reg["SITE"].astype(str),
        "SEGMENT": segment,
        "SITE_NAME": reg.get("SITE_NAME"),
        "CITY": reg.get("CITY"),
        "STATE": reg.get("STATE"),
        "ZIP": reg.get("ZIP"),
        "LATITUDE": pd.to_numeric(reg.get("LATITUDE"), errors="coerce"),
        "LONGITUDE": pd.to_numeric(reg.get("LONGITUDE"), errors="coerce"),
        "ACTIVE": _coerce_active(reg.get("STATUS_RAW", pd.Series([1] * len(reg)))),
        "STATUS_RAW": reg.get("STATUS_RAW"),
        "DATA_START_DATE": pd.NaT,
        "DAYS_ACTIVE": np.nan,
        "KPI_REVENUE": pd.to_numeric(reg.get("KPI_REVENUE"), errors="coerce"),
        "KPI_TRANSACTIONS": pd.to_numeric(reg.get("KPI_TRANSACTIONS"), errors="coerce"),
        "KPI_OCCUPANCY": pd.to_numeric(reg.get("KPI_OCCUPANCY"), errors="coerce"),
        "KPI_AVG_RATE": pd.to_numeric(reg.get("KPI_AVG_RATE"), errors="coerce"),
        "KPI_TOTAL_EVENTS": np.nan,
        "KPI_AVG_TEMP": pd.to_numeric(reg.get("KPI_AVG_TEMP"), errors="coerce"),
    })
    return out[UNIFIED_COLS]


def _load_status(pilot_table):
    """Return SITE + STATUS_RAW from a threshold table if it resolves."""
    if not pilot_table:
        return None
    for q in (f"SELECT SITE, STATUS FROM {pilot_table}",
              f"SELECT DISTINCT SITE FROM {pilot_table}"):
        try:
            df = read_the_query(q)
            df.columns = [c.upper() for c in df.columns]
            if "STATUS" in df.columns:
                return df.rename(columns={"STATUS": "STATUS_RAW"})[["SITE", "STATUS_RAW"]]
            df["STATUS_RAW"] = 1
            return df[["SITE", "STATUS_RAW"]]
        except Exception:
            continue
    return None


def _daily_kpis(observed_fn, sites):
    """YTD KPI rollup from a segment's observed-outcomes function."""
    cols = ["SITE", "KPI_REVENUE", "KPI_TRANSACTIONS", "KPI_OCCUPANCY",
            "KPI_AVG_RATE", "KPI_AVG_TEMP"]
    try:
        start = dt.date(dt.date.today().year, 1, 1)
        obs = observed_fn(start_date=start, sites=sites)
    except Exception:
        return pd.DataFrame(columns=cols)
    if obs is None or len(obs) == 0:
        return pd.DataFrame(columns=cols)
    obs = obs.copy()
    obs.columns = [c.upper() for c in obs.columns]
    site_col = "TP_SITE_ID" if "TP_SITE_ID" in obs.columns else "SITE"
    for c in ("TOTAL_REVENUE", "TOTAL_TRANSACTIONS", "OCCUPANCY_PERCENTAGE",
              "HOURLY_RATE", "AVG_TEMPERATURE"):
        if c in obs.columns:
            obs[c] = pd.to_numeric(obs[c], errors="coerce")
    # Build the aggregation only from columns that actually exist, so a segment
    # missing (say) occupancy or temperature degrades that KPI to NaN instead of
    # raising. Never reference a placeholder column.
    kpi_map = {
        "KPI_REVENUE": ("TOTAL_REVENUE", "sum"),
        "KPI_TRANSACTIONS": ("TOTAL_TRANSACTIONS", "sum"),
        "KPI_OCCUPANCY": ("OCCUPANCY_PERCENTAGE", "mean"),
        "KPI_AVG_RATE": ("HOURLY_RATE", "mean"),
        "KPI_AVG_TEMP": ("AVG_TEMPERATURE", "mean"),
    }
    agg_kwargs = {out: (src, how) for out, (src, how) in kpi_map.items()
                  if src in obs.columns}
    if not agg_kwargs:
        # nothing to aggregate; return just the site list with empty KPIs
        out = pd.DataFrame({"SITE": obs[site_col].astype(str).unique()})
        for c in cols[1:]:
            out[c] = np.nan
        return out
    agg = obs.groupby(site_col).agg(**agg_kwargs).reset_index().rename(
        columns={site_col: "SITE"})
    # add any KPI columns that couldn't be computed, as NaN
    for c in cols[1:]:
        if c not in agg.columns:
            agg[c] = np.nan
    agg["SITE"] = agg["SITE"].astype(str)
    return agg


# ---------------------------------------------------------------------------
# Public: unified multi-segment registry
# ---------------------------------------------------------------------------
def get_registry(segment=None):
    """Return the master registry, optionally filtered to one business segment.

    segment: one of SEGMENTS ("Hospitality"/"Commercial"/"Healthcare"/
    "Unassigned"), a list of those, or None/"All" for everything. Segment comes
    from master_non_financial.BUSINESS_SEGMENT — NOT from which pipeline a site's
    data lives in — so segments never mix, and every site appears once.

    Set REGISTRY_SAMPLE=1 to use bundled sample data instead of the DB.
    """
    import os
    if os.getenv("REGISTRY_SAMPLE") == "1":
        import _sample_for_test as s
        import pandas as _pd
        wanted = ([segment] if isinstance(segment, str)
                  else list(segment) if segment else list(SEGMENTS))
        return _pd.concat([s.sample_registry(seg, n=8) for seg in wanted],
                          ignore_index=True)

    reg = master_registry()
    if segment is None or segment == "All" or segment == []:
        return reg
    wanted = [segment] if isinstance(segment, str) else list(segment)
    return reg[reg["SEGMENT"].isin(wanted)].reset_index(drop=True)


def get_all_segments_registry():
    """Full master registry (all segments, one row per site)."""
    import os
    if os.getenv("REGISTRY_SAMPLE") == "1":
        import _sample_for_test as s
        import pandas as _pd
        return _pd.concat([s.sample_registry(seg, n=8) for seg in SEGMENTS],
                          ignore_index=True)
    return master_registry()
