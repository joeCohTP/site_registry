"""
registry_data.py
===============
Segment-aware fetchers used by the insights + report sections:
  - site_daily(segment, site)   -> daily observed frame (merged w/ predicted
                                    demand where available)
  - site_events(segment, site)  -> events frame (SITE, CATEGORY, ATTENDANCE,
                                    LAT, LON) for the events map
All are DB-backed (live-only). Missing optional tables degrade to what's
available rather than erroring.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

cache_time = 3600 * 2


def _seg_module(segment):
    if segment == "E-commerce":
        import segment_ecommerce as m
        return m
    if segment == "Hospitality":
        import segment_hospitality as m
        return m
    return None  # commercial handled separately


@st.cache_data(ttl=cache_time)
def site_daily(segment, site):
    """Daily observed frame for one site, from whichever pipeline has its data.

    `segment` is the site's BUSINESS_SEGMENT (Hospitality/Commercial/Healthcare/
    Unassigned) and is used only as a cache key + ordering hint — a site's data
    can live in any pipeline regardless of its business segment, so we try each
    source and return the first that has rows.
    """
    import os
    if os.getenv("REGISTRY_SAMPLE") == "1":
        import _sample_for_test as s
        return s.sample_daily(str(site), segment or "Commercial")
    site = str(site)
    start = dt.date(dt.date.today().year - 1, 1, 1)

    # 1) daily pipelines (ecommerce + hospitality), with predicted demand attached
    for modname in ("segment_ecommerce", "segment_hospitality"):
        try:
            m = __import__(modname)
            obs = m.query_observed_outcomes(start_date=start, sites=(site,))
            if obs is None or len(obs) == 0:
                continue
            obs = obs.copy()
            obs.columns = [c.upper() for c in obs.columns]
            try:
                fc_tbl = m.resolve_table_or_none(m.FORECAST_TABLE)
                if fc_tbl:
                    from connect import read_the_query
                    q = f"""SELECT SITE, CAST(DATE AS DATE) AS THE_DATE,
                            SUM(PREDICTED_VEHICLE_COUNT) AS PREDICTED_DEMAND
                            FROM {fc_tbl} WHERE SITE IN ('{site}')
                            AND CAST(DATE AS DATE) >= '{start}'
                            GROUP BY SITE, CAST(DATE AS DATE)"""
                    fc = read_the_query(q)
                    fc.columns = [c.upper() for c in fc.columns]
                    fc["THE_DATE"] = pd.to_datetime(fc["THE_DATE"]).dt.date
                    obs["THE_DATE"] = pd.to_datetime(obs["THE_DATE"]).dt.date
                    daily_pred = fc.groupby("THE_DATE")["PREDICTED_DEMAND"].sum().reset_index()
                    obs = obs.merge(daily_pred, on="THE_DATE", how="left")
            except Exception:
                pass
            return obs
        except Exception:
            continue

    # 2) commercial transactions view (best-effort; adjust table for your feed)
    try:
        from connect import read_the_query
        q = f"""
            SELECT CAST(START_DATE AS DATE) AS THE_DATE,
                   SUM(AVG_GROSS_REVENUE) AS TOTAL_REVENUE,
                   SUM(TRANSACTION_COUNT) AS TOTAL_TRANSACTIONS,
                   AVG(AVG_TEMPERATURE) AS AVG_TEMPERATURE,
                   AVG(PRECIPITATION) AS PRECIPITATION
            FROM TP_DP.dbo.VWSA_TRANSACTIONS_ML_INPUT
            WHERE SITE IN ('{site}') AND CAST(START_DATE AS DATE) >= '{start}'
            GROUP BY CAST(START_DATE AS DATE) ORDER BY THE_DATE
        """
        df = read_the_query(q)
        df.columns = [c.upper() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=cache_time)
def site_events(segment, site):
    """Events near one site for the events map."""
    import os
    if os.getenv("REGISTRY_SAMPLE") == "1":
        import _sample_for_test as s
        return s.sample_events(str(site))
    site = str(site)
    try:
        from connect import read_the_query
        events_tbl = "TP_EDW.DBO.EVENT_INFO_PREDICTHQ_EVENTS"
        q = f"""
            SELECT e.SITE, e.EVENT_CATEGORY, e.EVENT_PREDICTED_ATTENDANCE,
                   e.EVENT_START_LOCAL, e.LATITUDE, e.LONGITUDE
            FROM {events_tbl} e
            WHERE TO_VARCHAR(e.SITE) = '{site}' AND e.STATUS = 'active'
              AND e.EVENT_START_LOCAL >= '2024-01-01'
        """
        df = read_the_query(q)
        df.columns = [c.upper() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()
