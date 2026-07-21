"""
_sample_for_test.py  (TEST ONLY — not used in the live app)
Generates unified-schema registry frames + daily outcome frames so the map,
charts, and PDF can be verified offline. The live app is DB-only.
"""
from __future__ import annotations
import datetime as dt
import numpy as np
import pandas as pd
from registry_common import UNIFIED_COLS

# (city, state, lat, lon)
CITIES = [
    ("Nashville", "TN", 36.16, -86.78), ("Memphis", "TN", 35.15, -90.05),
    ("Atlanta", "GA", 33.75, -84.39), ("Chicago", "IL", 41.88, -87.63),
    ("Denver", "CO", 39.74, -104.99), ("Austin", "TX", 30.27, -97.74),
    ("Miami", "FL", 25.76, -80.19), ("Seattle", "WA", 47.61, -122.33),
    ("Boston", "MA", 42.36, -71.06), ("Phoenix", "AZ", 33.45, -112.07),
    ("Portland", "OR", 45.52, -122.68), ("Boston", "MA", 42.36, -71.06),
]


def sample_registry(segment, n=12, seed=0):
    r = np.random.default_rng(hash(segment) % (2**32) + seed)
    rows = []
    for i in range(n):
        city, state, lat, lon = CITIES[i % len(CITIES)]
        lat += r.normal(0, 0.4); lon += r.normal(0, 0.4)
        active = bool(r.random() > 0.35)
        start = dt.date.today() - dt.timedelta(days=int(r.integers(30, 900))) if active else pd.NaT
        rows.append({
            "SITE": f"{segment[:2].upper()}{1000+i}",
            "SEGMENT": segment,
            "SITE_NAME": f"{city} {segment} Lot {i+1}",
            "CITY": city, "STATE": state, "ZIP": f"{r.integers(10000,99999)}",
            "LATITUDE": lat, "LONGITUDE": lon,
            "ACTIVE": active, "STATUS_RAW": 1 if active else 0,
            "DATA_START_DATE": pd.to_datetime(start) if active else pd.NaT,
            "DAYS_ACTIVE": (dt.date.today() - start).days if active else np.nan,
            "KPI_REVENUE": float(r.uniform(50_000, 900_000)),
            "KPI_TRANSACTIONS": int(r.integers(3_000, 90_000)),
            "KPI_OCCUPANCY": float(r.uniform(30, 95)),
            "KPI_AVG_RATE": float(r.uniform(8, 42)),
            "KPI_TOTAL_EVENTS": int(r.integers(0, 220)),
            "KPI_AVG_TEMP": float(r.uniform(45, 80)),
            "COORD_SOURCE": "exact",
        })
    return pd.DataFrame(rows)[UNIFIED_COLS + ["COORD_SOURCE"]]


def sample_daily(site, segment, seed=0):
    """Daily observed-style frame for one site (for insight charts/PDF)."""
    r = np.random.default_rng((hash(site) + seed) % (2**32))
    cats = (["SELF_DAILY", "VALET_DAILY", "SELF_OVERNIGHT"]
            if segment == "Hospitality" else ["Self", "Valet"]) \
        if segment != "Commercial" else ["Standard"]
    start = dt.date.today() - dt.timedelta(days=365)
    rows = []
    for d in range(365):
        day = start + dt.timedelta(days=d)
        seasonal = 1 + 0.3 * np.sin((day.timetuple().tm_yday - 80) / 365 * 2 * np.pi)
        temp = 60 + 20 * np.sin((day.timetuple().tm_yday - 100) / 365 * 2 * np.pi) + r.normal(0, 3)
        for cat in cats:
            base = r.uniform(40, 120) * seasonal * (1.4 if day.weekday() >= 5 else 1)
            txns = max(0, base + r.normal(0, 8))
            rate = r.uniform(10, 35)
            rows.append({
                "TP_SITE_ID": site, "THE_DATE": day, "REVENUE_CATEGORY": cat,
                "TOTAL_REVENUE": round(txns * rate, 2),
                "TOTAL_TRANSACTIONS": int(txns),
                "HOURLY_RATE": round(rate, 2),
                "OCCUPANCY_PERCENTAGE": min(100, txns / 1.5),
                "AVG_TEMPERATURE": round(temp, 1),
                "PRECIPITATION": round(max(0, r.uniform(-0.1, 0.3)), 3),
                "PREDICTED_DEMAND": int(txns * r.uniform(0.85, 1.15)),
            })
    return pd.DataFrame(rows)


def sample_events(site, seed=0):
    r = np.random.default_rng((hash(site) + seed) % (2**32))
    cats = ["concerts", "sports", "conferences", "festivals", "community"]
    n = int(r.integers(20, 120))
    rows = []
    for _ in range(n):
        d = dt.date.today() - dt.timedelta(days=int(r.integers(0, 365)))
        rows.append({
            "SITE": site, "EVENT_CATEGORY": r.choice(cats),
            "EVENT_PREDICTED_ATTENDANCE": int(max(50, r.gamma(2, 2000))),
            "EVENT_START_LOCAL": pd.Timestamp(d),
            "LATITUDE": 36 + r.normal(0, 0.05), "LONGITUDE": -86 + r.normal(0, 0.05),
        })
    return pd.DataFrame(rows)
