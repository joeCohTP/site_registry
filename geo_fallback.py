"""
geo_fallback.py
==============
Impute missing site coordinates so every site can appear on the map:
  1. If LATITUDE/LONGITUDE present -> keep.
  2. Else if CITY+STATE match a known city center -> use it.
  3. Else if STATE matches -> use the state's geographic center.
  4. Else -> leave NaN (site simply won't plot).

A flag column COORD_SOURCE records "exact" | "city" | "state" | "none" so the
map/table can distinguish real coordinates from imputed ones.

The lookups are bundled (no API/network). STATE_CENTERS covers all 50 states +
DC + PR. CITY_CENTERS covers a large set of common US cities; extend as needed.
"""

from __future__ import annotations

import pandas as pd

# State geographic centers (lat, lon) — 50 states + DC + PR
STATE_CENTERS = {
    "AL": (32.806, -86.791), "AK": (61.370, -152.404), "AZ": (33.729, -111.431),
    "AR": (34.970, -92.373), "CA": (36.116, -119.682), "CO": (39.059, -105.311),
    "CT": (41.598, -72.755), "DE": (39.319, -75.507), "DC": (38.897, -77.026),
    "FL": (27.766, -81.687), "GA": (33.040, -83.643), "HI": (21.094, -157.498),
    "ID": (44.240, -114.478), "IL": (40.349, -88.986), "IN": (39.849, -86.258),
    "IA": (42.011, -93.210), "KS": (38.526, -96.726), "KY": (37.668, -84.670),
    "LA": (31.169, -91.867), "ME": (44.693, -69.381), "MD": (39.064, -76.802),
    "MA": (42.230, -71.530), "MI": (43.326, -84.536), "MN": (45.694, -93.900),
    "MS": (32.741, -89.678), "MO": (38.456, -92.288), "MT": (46.921, -110.454),
    "NE": (41.125, -98.268), "NV": (38.313, -117.055), "NH": (43.452, -71.564),
    "NJ": (40.298, -74.521), "NM": (34.841, -106.248), "NY": (42.166, -74.948),
    "NC": (35.630, -79.806), "ND": (47.528, -99.784), "OH": (40.388, -82.764),
    "OK": (35.565, -96.928), "OR": (44.572, -122.071), "PA": (40.590, -77.209),
    "RI": (41.680, -71.512), "SC": (33.856, -80.945), "SD": (44.299, -99.438),
    "TN": (35.747, -86.692), "TX": (31.055, -97.563), "UT": (40.150, -111.862),
    "VT": (44.045, -72.710), "VA": (37.769, -78.170), "WA": (47.400, -121.490),
    "WV": (38.491, -80.954), "WI": (44.268, -89.616), "WY": (42.756, -107.302),
    "PR": (18.220, -66.590),
}

# Common city centers keyed by (CITY_UPPER, STATE_UPPER).
CITY_CENTERS = {
    ("NEW YORK", "NY"): (40.7128, -74.0060), ("LOS ANGELES", "CA"): (34.0522, -118.2437),
    ("CHICAGO", "IL"): (41.8781, -87.6298), ("HOUSTON", "TX"): (29.7604, -95.3698),
    ("PHOENIX", "AZ"): (33.4484, -112.0740), ("PHILADELPHIA", "PA"): (39.9526, -75.1652),
    ("SAN ANTONIO", "TX"): (29.4241, -98.4936), ("SAN DIEGO", "CA"): (32.7157, -117.1611),
    ("DALLAS", "TX"): (32.7767, -96.7970), ("SAN JOSE", "CA"): (37.3382, -121.8863),
    ("AUSTIN", "TX"): (30.2672, -97.7431), ("JACKSONVILLE", "FL"): (30.3322, -81.6557),
    ("FORT WORTH", "TX"): (32.7555, -97.3308), ("COLUMBUS", "OH"): (39.9612, -82.9988),
    ("CHARLOTTE", "NC"): (35.2271, -80.8431), ("SAN FRANCISCO", "CA"): (37.7749, -122.4194),
    ("INDIANAPOLIS", "IN"): (39.7684, -86.1581), ("SEATTLE", "WA"): (47.6062, -122.3321),
    ("DENVER", "CO"): (39.7392, -104.9903), ("WASHINGTON", "DC"): (38.9072, -77.0369),
    ("BOSTON", "MA"): (42.3601, -71.0589), ("NASHVILLE", "TN"): (36.1627, -86.7816),
    ("MEMPHIS", "TN"): (35.1495, -90.0490), ("PORTLAND", "OR"): (45.5152, -122.6784),
    ("OKLAHOMA CITY", "OK"): (35.4676, -97.5164), ("LAS VEGAS", "NV"): (36.1699, -115.1398),
    ("LOUISVILLE", "KY"): (38.2527, -85.7585), ("BALTIMORE", "MD"): (39.2904, -76.6122),
    ("MILWAUKEE", "WI"): (43.0389, -87.9065), ("ALBUQUERQUE", "NM"): (35.0844, -106.6504),
    ("TUCSON", "AZ"): (32.2226, -110.9747), ("FRESNO", "CA"): (36.7378, -119.7871),
    ("SACRAMENTO", "CA"): (38.5816, -121.4944), ("KANSAS CITY", "MO"): (39.0997, -94.5786),
    ("MESA", "AZ"): (33.4152, -111.8315), ("ATLANTA", "GA"): (33.7490, -84.3880),
    ("OMAHA", "NE"): (41.2565, -95.9345), ("COLORADO SPRINGS", "CO"): (38.8339, -104.8214),
    ("RALEIGH", "NC"): (35.7796, -78.6382), ("MIAMI", "FL"): (25.7617, -80.1918),
    ("VIRGINIA BEACH", "VA"): (36.8529, -75.9780), ("OAKLAND", "CA"): (37.8044, -122.2712),
    ("MINNEAPOLIS", "MN"): (44.9778, -93.2650), ("TULSA", "OK"): (36.1540, -95.9928),
    ("TAMPA", "FL"): (27.9506, -82.4572), ("ARLINGTON", "TX"): (32.7357, -97.1081),
    ("NEW ORLEANS", "LA"): (29.9511, -90.0715), ("WICHITA", "KS"): (37.6872, -97.3301),
    ("CLEVELAND", "OH"): (41.4993, -81.6944), ("BAKERSFIELD", "CA"): (35.3733, -119.0187),
    ("ORLANDO", "FL"): (28.5383, -81.3792), (" St. LOUIS".upper(), "MO"): (38.6270, -90.1994),
    ("SAINT LOUIS", "MO"): (38.6270, -90.1994), ("PITTSBURGH", "PA"): (40.4406, -79.9959),
    ("CINCINNATI", "OH"): (39.1031, -84.5120), ("ANCHORAGE", "AK"): (61.2181, -149.9003),
    ("HENDERSON", "NV"): (36.0395, -114.9817), ("GREENSBORO", "NC"): (36.0726, -79.7920),
    ("PLANO", "TX"): (33.0198, -96.6989), ("NEWARK", "NJ"): (40.7357, -74.1724),
    ("LINCOLN", "NE"): (40.8136, -96.7026), ("TOLEDO", "OH"): (41.6528, -83.5379),
    ("ORLANDO", "FL"): (28.5383, -81.3792), ("JERSEY CITY", "NJ"): (40.7178, -74.0431),
    ("CHANDLER", "AZ"): (33.3062, -111.8413), ("MADISON", "WI"): (43.0731, -89.4012),
    ("BUFFALO", "NY"): (42.8864, -78.8784), ("KEY WEST", "FL"): (24.5551, -81.7800),
    ("CHARLESTON", "SC"): (32.7765, -79.9311), ("SAVANNAH", "GA"): (32.0809, -81.0912),
    ("ANNAPOLIS", "MD"): (38.9784, -76.4922), ("FRANKLIN", "TN"): (35.9251, -86.8689),
    ("SCOTTSDALE", "AZ"): (33.4942, -111.9261), ("HONOLULU", "HI"): (21.3069, -157.8583),
    ("SALT LAKE CITY", "UT"): (40.7608, -111.8910), ("RENO", "NV"): (39.5296, -119.8138),
    ("RICHMOND", "VA"): (37.5407, -77.4360), ("BIRMINGHAM", "AL"): (33.5186, -86.8104),
    ("SANTA FE", "NM"): (35.6870, -105.9378), ("PROVIDENCE", "RI"): (41.8240, -71.4128),
    ("HARTFORD", "CT"): (41.7658, -72.6734), ("DES MOINES", "IA"): (41.5868, -93.6250),
    ("LITTLE ROCK", "AR"): (34.7465, -92.2896), ("BOISE", "ID"): (43.6150, -116.2023),
    ("SPOKANE", "WA"): (47.6588, -117.4260), ("TACOMA", "WA"): (47.2529, -122.4443),
    ("BATON ROUGE", "LA"): (30.4515, -91.1871), ("COLUMBIA", "SC"): (34.0007, -81.0348),
    ("FORT LAUDERDALE", "FL"): (26.1224, -80.1373), ("ST. PETERSBURG", "FL"): (27.7676, -82.6403),
    ("SAINT PETERSBURG", "FL"): (27.7676, -82.6403),
}


def _clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def impute_coords(reg):
    """Add/repair LATITUDE, LONGITUDE and a COORD_SOURCE column on a registry
    frame. Returns a new frame (does not mutate input)."""
    df = reg.copy()
    lat = pd.to_numeric(df.get("LATITUDE"), errors="coerce")
    lon = pd.to_numeric(df.get("LONGITUDE"), errors="coerce")
    source = []
    out_lat, out_lon = [], []

    for i in range(len(df)):
        la, lo = lat.iloc[i], lon.iloc[i]
        if pd.notna(la) and pd.notna(lo):
            out_lat.append(float(la)); out_lon.append(float(lo)); source.append("exact")
            continue
        city = _clean(df.iloc[i].get("CITY")).upper()
        state = _clean(df.iloc[i].get("STATE")).upper()[:2]
        key = (city, state)
        if key in CITY_CENTERS:
            c = CITY_CENTERS[key]
            out_lat.append(c[0]); out_lon.append(c[1]); source.append("city")
        elif state in STATE_CENTERS:
            c = STATE_CENTERS[state]
            out_lat.append(c[0]); out_lon.append(c[1]); source.append("state")
        else:
            out_lat.append(float("nan")); out_lon.append(float("nan")); source.append("none")

    df["LATITUDE"] = out_lat
    df["LONGITUDE"] = out_lon
    df["COORD_SOURCE"] = source
    return df
