"""
Hospitality (Non-Commercial) reporting data layer.

Saved from the uploaded hospitality data layer. Imports resolve through the
registry's helpers.connection shim. Only the site registry adapter
(hospitality_site_registry) is added at the bottom for the Site Registry app.
"""

import datetime as dt
import os
import warnings

import numpy as np
import pandas as pd
import streamlit as st
from helpers.connection import read_the_query
from scipy import stats

warnings.filterwarnings("ignore")

eastern_fixed = dt.timezone(dt.timedelta(hours=-5))
cache_time = 3600 * 2

PILOT_TABLE = "TP_DP.dbo.NON_eCOMM_DP_PRICE_THRESHOLD"
TXN_TABLE = "TP_DP.dbo.ENHANCED_REVENUE_ML_REVISED"
PREDICTED_PRICE_TABLE = "TP_DP.dbo.NON_eComm_PREDICTED_PRICE_DELIVERED"
GEO_TABLE = "TP_EDW.dbo.MNF_SITE_GEO"
EVENTS_TABLE = "TP_EDW.dbo.EVENT_INFO_PREDICTHQ_EVENTS"
FORECAST_TABLE = os.getenv("FORECAST_TABLE", "TP_DP.dbo.VEHICLE_FORECAST")

_DB_SCHEMA_PREFIXES = ("TP_DP.dbo", "TP_EDW.dbo", "dbo", "")
_RESOLVED_TABLES = {}
_UNRESOLVED_TABLES = {}


class TableNotFoundError(RuntimeError):
    pass


def _table_candidates(configured):
    base = configured.split(".")[-1]
    cands = [configured]
    for prefix in _DB_SCHEMA_PREFIXES:
        cands.append(f"{prefix}.{base}" if prefix else base)
    seen, out = set(), []
    for c in cands:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _looks_like_missing_object(err_text):
    t = err_text.lower()
    return "42s02" in t or "invalid object name" in t or "does not exist" in t


def resolve_table(configured, probe_col="SITE"):
    if configured in _RESOLVED_TABLES:
        return _RESOLVED_TABLES[configured]
    if configured in _UNRESOLVED_TABLES:
        raise TableNotFoundError(_UNRESOLVED_TABLES[configured])
    errors, raw = [], []
    for cand in _table_candidates(configured):
        try:
            read_the_query(f"SELECT {probe_col} FROM {cand} WHERE 1 = 0")
            _RESOLVED_TABLES[configured] = cand
            return cand
        except Exception as e:  # noqa: BLE001
            raw.append(str(e))
            errors.append(f"  - {cand}: {str(e).splitlines()[-1][:180]}")
    msg = f"Table '{configured.split('.')[-1]}' not found. Tried:\n" + "\n".join(errors)
    if raw and all(_looks_like_missing_object(e) for e in raw):
        _UNRESOLVED_TABLES[configured] = msg
    raise TableNotFoundError(msg)


def resolve_table_or_none(configured, probe_col="SITE"):
    try:
        return resolve_table(configured, probe_col=probe_col)
    except TableNotFoundError:
        return None


def get_eastern_now():
    import pytz
    return dt.datetime.now(pytz.timezone("US/Eastern"))


def _sites_clause(sites):
    if isinstance(sites, str):
        return f"('{sites}')"
    sites = [str(s) for s in list(sites)]
    if len(sites) == 1:
        return f"('{sites[0]}')"
    return f"{tuple(sites)}"


@st.cache_data(ttl=cache_time)
def get_pilot_names():
    queries = [
        f"SELECT DISTINCT SITE FROM {PILOT_TABLE} WHERE STATUS = 1",
        f"SELECT DISTINCT SITE FROM {PILOT_TABLE}",
    ]
    last_err = None
    for q in queries:
        try:
            pilot_data = read_the_query(q)
            return tuple(sorted(set(str(s) for s in pilot_data["SITE"].dropna().unique())))
        except Exception as e:
            last_err = e
    raise last_err


@st.cache_data(ttl=cache_time)
def get_geo_data(sites):
    geo_query = f"""
    SELECT SITE, SITE_NAME, STREET_ADDRESS, CITY, STATE, ZIP,
        CAST(LATITUDE AS FLOAT) AS LATITUDE, CAST(LONGITUDE AS FLOAT) AS LONGITUDE,
        TIME_ZONE, CLEANSED_ADDRESS
    FROM {GEO_TABLE}
    WHERE SITE IN {_sites_clause(sites)}
    """
    return read_the_query(geo_query)


@st.cache_data(ttl=cache_time)
def query_observed_outcomes(start_date=dt.datetime(2025, 1, 1), end_date=None, sites=None):
    if end_date is None:
        end_date = get_eastern_now().date()
    if sites is None:
        sites = get_pilot_names()
    observed_query = f"""
        SELECT SITE AS TP_SITE_ID, CAST(DATE AS DATE) AS THE_DATE, DAY_NAME,
            HOLIDAY_DESCRPTION, REVENUE_CATEGORY,
            SUM(REVENUE) AS TOTAL_REVENUE, SUM(VEHICLE_COUNT) AS TOTAL_TRANSACTIONS,
            AVG(PER_UNIT_PRICE) AS HOURLY_RATE, AVG(OCCUPIED_ROOMS) AS OCCUPIED_ROOMS,
            AVG(ROOM_OCCUPANCY_PERCENTAGE) AS ROOM_OCCUPANCY_PERCENTAGE,
            AVG(VEHICLE_OCCUPANCY_PERCENTAGE) AS VEHICLE_OCCUPANCY_PERCENTAGE,
            AVG(AVG_TEMPERATURE) AS AVG_TEMPERATURE, AVG(PRECIPITATION) AS PRECIPITATION,
            SUM(VEHICLE_COUNT) AS TotalHoursParked
        FROM {TXN_TABLE}
        WHERE TP_SITE_ID IN {_sites_clause(sites)}
        AND CAST(DATE AS DATE) >= '{start_date}' AND CAST(DATE AS DATE) <= '{end_date}'
        GROUP BY SITE, CAST(DATE AS DATE), DAY_NAME, HOLIDAY_DESCRPTION, REVENUE_CATEGORY
        ORDER BY TP_SITE_ID, THE_DATE
    """
    observed = read_the_query(observed_query)
    observed = observed.rename(
        columns={c: "TotalHoursParked" for c in observed.columns if str(c).upper() == "TOTALHOURSPARKED"})
    return observed


@st.cache_data(ttl=cache_time)
def query_predicted_outcomes(start_date="2025-01-01", end_date=None, sites=None):
    if end_date is None:
        end_date = get_eastern_now().date()
    if sites is None:
        sites = get_pilot_names()
    predicted_query = f"""
        SELECT SITE, CAST(DATE AS DATE) AS DATE, REVENUE_CATEGORY, TIER_RATE
        FROM {PREDICTED_PRICE_TABLE}
        UNPIVOT (TIER_RATE FOR REVENUE_CATEGORY IN
            (SELF_DAILY, VALET_DAILY, SELF_OVERNIGHT, VALET_OVERNIGHT))
        WHERE CAST(DATE AS DATE) >= '{start_date}' AND CAST(DATE AS DATE) <= '{end_date}'
        AND SITE IN {_sites_clause(sites)} AND DATE != '0436-01-01'
    """
    return read_the_query(predicted_query)


# ---------------------------------------------------------------------------
# Site registry adapter (added for the Site Registry app)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=cache_time)
def hospitality_site_registry():
    from registry_common import build_daily_segment_registry
    return build_daily_segment_registry(
        segment="Hospitality",
        pilot_table=resolve_table_or_none(PILOT_TABLE),
        geo_table=resolve_table_or_none(GEO_TABLE),
        observed_fn=query_observed_outcomes,
        get_pilot_names_fn=get_pilot_names,
        get_geo_fn=get_geo_data,
    )
