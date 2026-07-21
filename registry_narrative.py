"""
registry_narrative.py  (fully deterministic — no LLM required)
============================================================
Generates the report's written sections — market positioning, customer profile,
8 insights, and recommended actions — entirely in Python from the daily data +
registry row. No API key, no cost, no network.

Everything is rule-based over computed statistics: revenue level/trend/growth,
seasonality and peak/trough months, weekend vs weekday behavior, weather
sensitivity, demand-forecast accuracy, category mix, occupancy, and pricing.
The prose varies with the numbers, so different sites read differently and cite
their own real figures.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MONTHS = ["", "January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTHS_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
               "Sep", "Oct", "Nov", "Dec"]
DOW = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SEASON_OF_MONTH = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring",
                   5: "spring", 6: "summer", 7: "summer", 8: "summer",
                   9: "fall", 10: "fall", 11: "fall"}


def compute_stats(row, daily):
    s = {
        "site": str(row.get("SITE")), "segment": row.get("SEGMENT"),
        "site_name": _clean(row.get("SITE_NAME")),
        "city": _clean(row.get("CITY")), "state": _clean(row.get("STATE")),
        "active": bool(row.get("ACTIVE")), "days_active": _int(row.get("DAYS_ACTIVE")),
        "ytd_revenue": _num(row.get("KPI_REVENUE")),
        "ytd_transactions": _int(row.get("KPI_TRANSACTIONS")),
        "occupancy": _num(row.get("KPI_OCCUPANCY")), "avg_rate": _num(row.get("KPI_AVG_RATE")),
        "n_days": 0, "date_min": None, "date_max": None,
        "peak_month": None, "trough_month": None, "peak_month_share": None,
        "revenue_trend": None, "growth_pct": None,
        "avg_daily_rev": None, "avg_daily_txn": None, "rev_volatility": None,
        "weekend_share": None, "weekday_avg": None, "weekend_avg": None,
        "weekend_lift_pct": None, "busiest_dow": None, "quietest_dow": None,
        "avg_temp": None, "temp_min_month": None, "temp_max_month": None,
        "warm_share": None, "rain_days_pct": None, "weather_rev_corr": None,
        "top_categories": None, "category_concentration": None,
        "demand_mape_pct": None, "demand_bias": None, "demand_grade": None,
        "season_peak": None,
    }
    d = daily.copy() if daily is not None else pd.DataFrame()
    if len(d) == 0:
        return s
    d.columns = [c.upper() for c in d.columns]
    d["THE_DATE"] = pd.to_datetime(d["THE_DATE"], errors="coerce")
    d = d.dropna(subset=["THE_DATE"])
    if d.empty:
        return s
    for c in ("TOTAL_REVENUE", "TOTAL_TRANSACTIONS", "AVG_TEMPERATURE",
              "PRECIPITATION", "PREDICTED_DEMAND", "OCCUPANCY_PERCENTAGE"):
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["MONTH"] = d["THE_DATE"].dt.month
    d["DOW"] = d["THE_DATE"].dt.weekday

    has_temp = "AVG_TEMPERATURE" in d.columns
    has_precip = "PRECIPITATION" in d.columns
    agg = {"REV": ("TOTAL_REVENUE", "sum"), "TXN": ("TOTAL_TRANSACTIONS", "sum")}
    if has_temp:
        agg["TEMP"] = ("AVG_TEMPERATURE", "mean")
    if has_precip:
        agg["PRECIP"] = ("PRECIPITATION", "mean")
    daily_tot = d.groupby("THE_DATE").agg(**agg).reset_index()

    s["n_days"] = int(daily_tot["THE_DATE"].nunique())
    s["date_min"] = daily_tot["THE_DATE"].min().date().isoformat()
    s["date_max"] = daily_tot["THE_DATE"].max().date().isoformat()
    s["avg_daily_rev"] = _r(daily_tot["REV"].mean())
    s["avg_daily_txn"] = _r(daily_tot["TXN"].mean(), 0)
    if daily_tot["REV"].mean():
        s["rev_volatility"] = _r(daily_tot["REV"].std() / daily_tot["REV"].mean(), 2)

    by_month = d.groupby("MONTH")["TOTAL_TRANSACTIONS"].sum()
    if len(by_month):
        s["peak_month"] = int(by_month.idxmax()); s["trough_month"] = int(by_month.idxmin())
        s["peak_month_share"] = _r(100 * by_month.max() / by_month.sum(), 1)
        s["season_peak"] = SEASON_OF_MONTH.get(s["peak_month"])

    m = d.groupby(d["THE_DATE"].dt.to_period("M"))["TOTAL_REVENUE"].sum()
    if len(m) >= 2:
        first, last = m.iloc[0], m.iloc[-1]
        s["revenue_trend"] = ("growing" if last > first * 1.03
                              else "declining" if last < first * 0.97 else "stable")
        if first:
            s["growth_pct"] = _r(100 * (last - first) / first, 1)

    dow_rev = daily_tot.assign(DOW=daily_tot["THE_DATE"].dt.weekday)
    wk = dow_rev.groupby("DOW")["TXN"].mean()
    if len(wk):
        s["busiest_dow"] = DOW[int(wk.idxmax())]; s["quietest_dow"] = DOW[int(wk.idxmin())]
        weekday_avg = wk.reindex(range(0, 5)).mean(); weekend_avg = wk.reindex(range(5, 7)).mean()
        s["weekday_avg"] = _r(weekday_avg, 0); s["weekend_avg"] = _r(weekend_avg, 0)
        tot = dow_rev["TXN"].sum(); wknd = dow_rev[dow_rev["DOW"] >= 5]["TXN"].sum()
        s["weekend_share"] = _r(100 * wknd / tot, 1) if tot else None
        if weekday_avg:
            s["weekend_lift_pct"] = _r(100 * (weekend_avg - weekday_avg) / weekday_avg, 1)

    if has_temp and daily_tot["TEMP"].notna().any():
        s["avg_temp"] = _r(daily_tot["TEMP"].mean(), 1)
        tm = d.groupby("MONTH")["AVG_TEMPERATURE"].mean()
        if len(tm):
            s["temp_max_month"] = int(tm.idxmax()); s["temp_min_month"] = int(tm.idxmin())
        s["warm_share"] = _r(100 * (daily_tot["TEMP"] >= 65).mean(), 0)
        valid = daily_tot.dropna(subset=["TEMP", "REV"])
        if len(valid) > 10 and valid["TEMP"].std() and valid["REV"].std():
            s["weather_rev_corr"] = _r(np.corrcoef(valid["TEMP"], valid["REV"])[0, 1], 2)
    if has_precip and daily_tot["PRECIP"].notna().any():
        s["rain_days_pct"] = _r(100 * (daily_tot["PRECIP"] > 0.01).mean(), 0)

    if "REVENUE_CATEGORY" in d.columns:
        cats = d.groupby("REVENUE_CATEGORY")["TOTAL_REVENUE"].sum().sort_values(ascending=False)
        total = cats.sum()
        if total:
            s["top_categories"] = [(str(k), _r(v, 0), _r(100 * v / total, 1))
                                   for k, v in cats.head(4).items()]
            s["category_concentration"] = _r(100 * cats.iloc[0] / total, 1)

    if "PREDICTED_DEMAND" in d.columns:
        g = d.groupby("THE_DATE").agg(A=("TOTAL_TRANSACTIONS", "sum"), P=("PREDICTED_DEMAND", "sum"))
        mask = g["A"] > 0
        if mask.any():
            ape = (abs(g.loc[mask, "P"] - g.loc[mask, "A"]) / g.loc[mask, "A"])
            s["demand_mape_pct"] = _r(ape.mean() * 100, 1)
            s["demand_bias"] = _r((g.loc[mask, "P"] - g.loc[mask, "A"]).mean(), 0)
            mape = s["demand_mape_pct"]
            s["demand_grade"] = ("excellent" if mape < 10 else "good" if mape < 20
                                 else "fair" if mape < 35 else "poor")
    return s


def _positioning(s):
    loc = _loc(s); parts = []
    status = "an active" if s["active"] else "a not-yet-activated"
    parts.append(f"Site {s['site']}{(' (' + s['site_name'] + ')') if s['site_name'] else ''} "
                 f"is {status} {s['segment'].lower()} location in {loc}.")
    if s["ytd_revenue"] is not None:
        scale = ("a high-volume" if s["ytd_revenue"] > 500_000
                 else "a mid-volume" if s["ytd_revenue"] > 150_000 else "a smaller")
        rev_bit = f"It has generated ${s['ytd_revenue']:,.0f} year-to-date, making it {scale} site"
        if s["avg_daily_rev"]:
            rev_bit += f" averaging ${s['avg_daily_rev']:,.0f} per day"
        parts.append(rev_bit + ".")
    if s["revenue_trend"]:
        g = f" ({s['growth_pct']:+.1f}% from the first to most recent month)" if s["growth_pct"] is not None else ""
        parts.append(f"Revenue is {s['revenue_trend']}{g}, and demand is {_vol(s['rev_volatility'])}.")
    char = []
    if s["season_peak"]:
        char.append(f"peaks in {s['season_peak']}")
    if s["weekend_lift_pct"] is not None:
        if s["weekend_lift_pct"] > 15:
            char.append(f"skews heavily to weekends (+{s['weekend_lift_pct']:.0f}% vs weekdays)")
        elif s["weekend_lift_pct"] < -15:
            char.append(f"is weekday-driven ({s['weekend_lift_pct']:.0f}% weekend vs weekday)")
        else:
            char.append("runs steadily across the week")
    if char:
        parts.append("Demand " + " and ".join(char) + ".")
    return " ".join(parts)


def _customer_profile(s):
    bits = []
    if s["weekend_lift_pct"] is not None and s["weekend_lift_pct"] > 15:
        bits.append("The customer base leans toward leisure and event-driven visitors, concentrated on weekends")
    elif s["weekend_lift_pct"] is not None and s["weekend_lift_pct"] < -15:
        bits.append("The customer base is predominantly commuter and business traffic, concentrated on weekdays")
    else:
        bits.append("The site draws a balanced mix of weekday and weekend visitors")
    if s["busiest_dow"]:
        bits[-1] += f", with {s['busiest_dow']} the busiest day"
    bits[-1] += "."
    if s["top_categories"]:
        top = s["top_categories"][0]; conc = s["category_concentration"]
        if conc and conc > 60:
            bits.append(f"Revenue is concentrated in {top[0]} ({top[2]:.0f}% of the total), indicating a specialized product mix.")
        else:
            names = ", ".join(f"{c[0]} ({c[2]:.0f}%)" for c in s["top_categories"][:3])
            bits.append(f"The product mix is diversified across {names}.")
    if s["avg_rate"] is not None:
        tier = ("premium" if s["avg_rate"] > 30 else "mid-market" if s["avg_rate"] > 15 else "value")
        bits.append(f"At an average rate of ${s['avg_rate']:.2f}, the site sits in the {tier} pricing tier.")
    if s["occupancy"] is not None:
        u = ("near capacity" if s["occupancy"] > 85 else "well-utilized" if s["occupancy"] > 60
             else "moderately utilized" if s["occupancy"] > 35 else "under-utilized")
        tail = (", pointing to room for demand growth or price optimization" if s["occupancy"] < 60
                else ", with limited headroom before capacity constraints")
        bits.append(f"Average occupancy of {s['occupancy']:.0f}% suggests the site is {u}{tail}.")
    if s["weather_rev_corr"] is not None:
        c = s["weather_rev_corr"]
        if abs(c) >= 0.3:
            direction = "warmer" if c > 0 else "cooler"
            bits.append(f"Revenue is weather-sensitive (correlation {c:+.2f} with temperature), rising on {direction} days.")
        else:
            bits.append("Revenue shows little sensitivity to weather, indicating demand is driven more by schedule than conditions.")
    return " ".join(bits)


def _insights(s):
    ins = []
    def add(h, t): ins.append({"header": h, "text": t})
    if s["ytd_revenue"] is not None and s["ytd_transactions"]:
        add("Volume", f"${s['ytd_revenue']:,.0f} revenue on {s['ytd_transactions']:,} transactions year-to-date"
                      + (f" (avg ${s['avg_daily_rev']:,.0f}/day)." if s["avg_daily_rev"] else "."))
    if s["revenue_trend"]:
        g = f", {s['growth_pct']:+.1f}% first-to-last month" if s["growth_pct"] is not None else ""
        add("Revenue Trend", f"Revenue is {s['revenue_trend']}{g}.")
    if s["peak_month"] and s["trough_month"]:
        add("Seasonality", f"Demand peaks in {MONTHS[s['peak_month']]} ({s['peak_month_share']:.0f}% of annual volume) and bottoms in {MONTHS[s['trough_month']]}.")
    if s["weekend_lift_pct"] is not None:
        if s["weekend_lift_pct"] >= 0:
            add("Weekend Pattern", f"Weekends run {s['weekend_lift_pct']:.0f}% above weekdays ({s['weekend_avg']:,.0f} vs {s['weekday_avg']:,.0f} txns/day); {s['busiest_dow']} is busiest.")
        else:
            add("Weekday Pattern", f"Weekdays lead weekends by {abs(s['weekend_lift_pct']):.0f}% ({s['weekday_avg']:,.0f} vs {s['weekend_avg']:,.0f} txns/day); {s['busiest_dow']} is busiest.")
    if s["avg_temp"] is not None:
        wbit = f"Average temperature is {s['avg_temp']:.0f}°F"
        if s["warm_share"] is not None:
            wbit += f", warm (65°F+) on {s['warm_share']:.0f}% of days"
        if s["rain_days_pct"] is not None:
            wbit += f", with measurable rain on {s['rain_days_pct']:.0f}% of days"
        add("Weather", wbit + ".")
    if s["weather_rev_corr"] is not None and abs(s["weather_rev_corr"]) >= 0.25:
        add("Weather Sensitivity", f"Daily revenue correlates {s['weather_rev_corr']:+.2f} with temperature.")
    if s["occupancy"] is not None:
        add("Occupancy", f"Average occupancy is {s['occupancy']:.0f}%.")
    if s["avg_rate"] is not None:
        add("Pricing", f"Average rate is ${s['avg_rate']:.2f} per unit.")
    if s["top_categories"]:
        add("Category Mix", f"{s['top_categories'][0][0]} leads revenue at {s['top_categories'][0][2]:.0f}% of the total.")
    if s["demand_mape_pct"] is not None:
        bias = ("over-forecasting" if (s["demand_bias"] or 0) > 0 else "under-forecasting")
        add("Forecast Accuracy", f"Demand forecast MAPE is {s['demand_mape_pct']:.0f}% ({s['demand_grade']}), currently {bias} by {abs(s['demand_bias'] or 0):,.0f} txns/day on average.")
    if s["rev_volatility"] is not None:
        add("Volatility", f"Daily revenue volatility (CV) is {s['rev_volatility']:.2f}, {_vol(s['rev_volatility'])}.")
    if s["n_days"]:
        add("Data Coverage", f"{s['n_days']} days of data from {s['date_min']} to {s['date_max']}.")
    return ins[:8]


def _actions(s):
    acts = []
    if s["occupancy"] is not None and s["avg_rate"] is not None:
        if s["occupancy"] > 85:
            acts.append(f"Occupancy is high ({s['occupancy']:.0f}%) — test rate increases above the current ${s['avg_rate']:.2f} to capture willingness-to-pay.")
        elif s["occupancy"] < 40:
            acts.append(f"Occupancy is low ({s['occupancy']:.0f}%) — consider promotional pricing or partnerships to lift utilization before raising rates.")
    if s["weekend_lift_pct"] is not None and s["weekend_lift_pct"] > 20:
        acts.append(f"Weekend demand runs {s['weekend_lift_pct']:.0f}% above weekdays — apply weekend premium pricing and pursue event partnerships.")
    elif s["weekend_lift_pct"] is not None and s["weekend_lift_pct"] < -20:
        acts.append("Weekday-driven demand — target commuter/monthly products and corporate accounts, and consider weekend discounts to fill idle capacity.")
    if s["peak_month"] and s["trough_month"]:
        acts.append(f"Align staffing and dynamic pricing to the {MONTHS[s['peak_month']]} peak; run demand-generation campaigns in the {MONTHS[s['trough_month']]} trough.")
    if s["demand_grade"] in ("fair", "poor"):
        acts.append(f"Demand-forecast accuracy is {s['demand_grade']} ({s['demand_mape_pct']:.0f}% MAPE) — retrain or recalibrate the model before relying on it for pricing.")
    elif s["demand_grade"] in ("excellent", "good"):
        acts.append(f"Forecast accuracy is {s['demand_grade']} ({s['demand_mape_pct']:.0f}% MAPE) — safe to drive automated pricing from the demand model.")
    if s["category_concentration"] and s["category_concentration"] > 65:
        acts.append(f"Revenue is concentrated in one category ({s['category_concentration']:.0f}%) — diversify the product mix to reduce single-segment risk.")
    if s["weather_rev_corr"] is not None and s["weather_rev_corr"] > 0.3:
        acts.append("Revenue rises with temperature — build weather signals into short-term pricing and inventory decisions.")
    if s["revenue_trend"] == "declining":
        acts.append("Revenue is declining — investigate competitive, pricing, or demand-side causes and prioritize this site for review.")
    if not s["active"]:
        acts.append("Site is not yet active — validate data completeness and pricing thresholds before activation.")
    for a in ("Review pricing against the observed daily and seasonal demand curves.",
              "Monitor demand-forecast accuracy monthly and flag drift.",
              "Benchmark rate and occupancy against comparable sites in the segment."):
        if a not in acts:
            acts.append(a)
    return acts[:7]


def _highlights(s):
    h = []
    if s["ytd_revenue"] is not None: h.append(f"Revenue YTD: ${s['ytd_revenue']:,.0f}")
    if s["ytd_transactions"]: h.append(f"Transactions: {s['ytd_transactions']:,}")
    if s["occupancy"] is not None: h.append(f"Occupancy: {s['occupancy']:.0f}%")
    if s["avg_rate"] is not None: h.append(f"Avg rate: ${s['avg_rate']:.2f}")
    if s["peak_month"]: h.append(f"Peak: {MONTHS_ABBR[s['peak_month']]}")
    if s["demand_mape_pct"] is not None: h.append(f"Forecast MAPE: {s['demand_mape_pct']:.0f}%")
    return h


def generate_narrative(row, daily, api_key=None, use_llm=False):
    """Fully deterministic. api_key/use_llm accepted for backward-compat, ignored."""
    s = compute_stats(row, daily)
    return {
        "market_positioning": _positioning(s),
        "customer_profile": _customer_profile(s),
        "insights": _insights(s),
        "recommended_actions": _actions(s),
        "highlights": _highlights(s),
        "_stats": s,
    }


def _loc(s):
    return ", ".join([x for x in (s["city"], s["state"]) if x]) or "its market"


def _vol(cv):
    if cv is None:
        return "of unknown stability"
    return ("highly volatile" if cv > 0.6 else "moderately variable" if cv > 0.3 else "fairly steady")


def _clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    v = str(v).strip()
    return v if v and v.lower() != "nan" else None


def _num(v):
    try:
        return None if pd.isna(v) else round(float(v), 2)
    except Exception:
        return None


def _int(v):
    try:
        return None if pd.isna(v) else int(v)
    except Exception:
        return None


def _r(v, n=2):
    try:
        return None if v is None or pd.isna(v) else round(float(v), n)
    except Exception:
        return None
