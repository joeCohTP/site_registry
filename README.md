
## Segmentation & deduplication (important)

Sites are classified by **`master_non_financial.BUSINESS_SEGMENT`** — the single
source of truth — NOT by which data pipeline a site's transactions live in.
Valid segments: **Hospitality, Commercial, Healthcare, Unassigned** (Unassigned =
NULL/blank BUSINESS_SEGMENT). This is what fixed segments "mixing."

The registry is built once by `registry_common.master_registry()`:
  1. Pull the site catalog + BUSINESS_SEGMENT + STATUS from `TP_EDW.dbo.MASTER_NON_FINANCIAL`.
  2. **Dedupe to one distinct row per SITE** (prefers the row with a non-null
     segment, then the most recent FIRST_WORKED_DATE).
  3. Join `TP_EDW.dbo.MNF_SITE_GEO` (also deduped per SITE) for lat/long.
  4. Merge YTD KPIs by SITE from whichever pipeline(s) have that site's data.

The segment **toggle** is a multiselect over the four segments (empty = all).
`get_registry(segment)` filters the master registry; `get_all_segments_registry()`
returns everything.

# Site Registry

A multi-segment Streamlit app for browsing every Towne Park site, mapping them,
and generating per-site insight reports. Three segments — **Commercial**,
**E-commerce**, **Hospitality** — each with its own data layer, unified into one
registry schema so the table, map, insights, and PDF code is identical across all
three.

## Flow

1. **Segment filter** (Commercial / E-commerce / Hospitality) at the top drives
   everything below.
2. **Filterable registry table** — every site in the segment with type, active
   status, location, days-active, and health KPIs (revenue, transactions,
   occupancy, avg rate). Filter by status / state / city / free-text search.
3. **Map** — US choropleth backdrop with state lines and city labels; site pins
   **color-coded active (green) / inactive (grey)**, sized by a KPI you choose,
   with health-KPI hover tooltips.
4. **Insights generator** (deterministic, no LLM) — weather trend, events map,
   transaction/revenue trend, and demand (predicted vs actual) for quick viewing.
5. **Report generator** — LLM narrative + a polished multi-page **PDF export**
   for the selected sites.

## Run

```bash
pip install streamlit plotly pandas numpy scipy reportlab matplotlib \
            pytz python-dotenv snowflake-connector-python cryptography pyodbc \
           
streamlit run app.py
```

Data is **live only**, through `connect.py` (`is_dev = "SNOW"` → Snowflake via
key-pair auth).

**No LLM / no API key required.** Every written section of the report — market
positioning, customer profile, the 8 insights, and recommended actions — is
generated deterministically in Python (`registry_narrative.py`) from the daily
data: revenue level/trend/growth, seasonality, weekend vs weekday behavior,
weather sensitivity, demand-forecast accuracy, category mix, occupancy, and
pricing. There is no Claude/Anthropic dependency and nothing to pay for.

### Offline demo / smoke test

Set `REGISTRY_SAMPLE=1` to run the entire UI on bundled fake data (no DB), for
demos or verifying the layout:

```bash
REGISTRY_SAMPLE=1 streamlit run app.py
```

## Files

| File | Role |
|------|------|
| `app.py` | **Main app.** Segment filter → table → map → insights → report. |
| `registry_common.py` | Unified registry builder. `commercial_site_registry()` runs `registry_commercial.sql`; `build_daily_segment_registry()` assembles ecom/hospitality from their daily layers + geo. One unified schema out. |
| `registry_visuals.py` | Plotly map (choropleth + active/inactive pins + tooltips) and the deterministic insight charts. |
| `registry_data.py` | Segment-aware fetchers for one site's daily frame + events (for charts/report). |
| `registry_narrative.py` | **Fully deterministic** analysis (positioning, customer profile, insights, actions) — no LLM, no key. |
| `registry_pdf.py` | Multi-page PDF: title, exec summary, per-site overview + charts. |
| `segment_ecommerce.py` | E-commerce data layer (from your upload) + registry adapter. |
| `segment_hospitality.py` | Hospitality data layer (from your upload) + registry adapter. |
| `registry_commercial.sql` | Comprehensive commercial per-site query (pricing + geo + POI + weather + events). |
| `connect.py`, `db_utils.py` | Shared connection layer (SQL Server / Snowflake). |
| `helpers/connection.py` | Shim so the uploaded ecom/hospitality layers resolve `read_the_query`. |
| `criteria.md` | The 10-part dynamic-pricing readiness scorecard (reference). |
| `_sample_for_test.py` | Sample-data generator (offline mode only). |

## How the three segments unify

Every segment produces the same registry columns:

```
SITE, SEGMENT, SITE_NAME, CITY, STATE, ZIP, LATITUDE, LONGITUDE,
ACTIVE, STATUS_RAW, DATA_START_DATE, DAYS_ACTIVE,
KPI_REVENUE, KPI_TRANSACTIONS, KPI_OCCUPANCY, KPI_AVG_RATE,
KPI_TOTAL_EVENTS, KPI_AVG_TEMP
```

Sites that only exist in some tables are handled: each segment resolves its own
tables via `resolve_table` / `resolve_table_or_none`, pulls its own site list,
and any missing table degrades that KPI to blank rather than erroring.

## Commercial vs daily segments

The commercial registry SQL is a rich site-level snapshot (pricing threshold +
geo + POI + weather rollup + events rollup + `STATUS`). E-commerce and
Hospitality are **daily-grain** revenue/transaction/occupancy models with a
`REVENUE_CATEGORY` dimension — no parking-duration or POI — so their insight
charts and report focus on revenue, demand, weather, and (where available)
predicted-vs-actual demand. The registry SQL currently excludes sites already in
`COMM_SITE_REGISTRY`; the dashboard strips that trailing `NOT EXISTS` so it shows
**all** commercial sites.

## Notes

- **Map tiles:** Plotly's built-in `albers usa` projection provides state
  outlines + land/lake fills (no Mapbox token needed). For true satellite/terrain
  raster tiles you'd switch to PyDeck/Mapbox and add a token.
- **Events `LATITUDE`/`LONGITUDE`:** the events map expects lat/long on the
  events table. If your `EVENT_INFO_PREDICTHQ_EVENTS` uses different column
  names, adjust the select in `registry_data.site_events`.
- **Commercial daily time-series** in `registry_data.site_daily` best-efforts a
  query against `VWSA_TRANSACTIONS_ML_INPUT`; point it at the correct commercial
  transactions source if that's not right for commercial sites.
