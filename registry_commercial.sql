/* ============================================================
   CTEs
   ============================================================ */

WITH WeatherRollup AS (

    SELECT
        SITE,
        AVG(AVG_TEMPERATURE)                      AS AVG_TEMP,
        MAX(AVG_TEMPERATURE)                      AS MAX_TEMP,
        MIN(AVG_TEMPERATURE)                      AS MIN_TEMP,
        SUM(PRECIPITATION)                        AS TOTAL_PRECIP,
        MAX(RAIN_FLAG)                            AS ANY_RAIN,
        MAX(SNOW_FLAG)                            AS ANY_SNOW,
        COUNT(CASE WHEN RAIN_FLAG = 1 THEN 1 END) AS RAINY_HOURS,
        COUNT(CASE WHEN SNOW_FLAG = 1 THEN 1 END) AS SNOWY_HOURS
    FROM TP_EDW.DBO.WEATHER_DATA_UPP
    GROUP BY SITE

),

EventBase AS (

    SELECT
        e.SITE,
        e.EVENT_ID,
        e.EVENT_PREDICTED_ATTENDANCE,
        e.PREDICTED_EVENT_SPEND,
        e.PREDICTED_EVENT_SPEND_TRANSPORTATION,
        MONTH(e.EVENT_START_LOCAL)                AS MONTH_NUM,
        CASE WHEN e.EVENT_CATEGORY = 'concerts'    THEN 1 ELSE 0 END AS IS_CONCERT,
        CASE WHEN e.EVENT_CATEGORY = 'sports'      THEN 1 ELSE 0 END AS IS_SPORTS,
        CASE WHEN e.EVENT_CATEGORY = 'conferences' THEN 1 ELSE 0 END AS IS_CONFERENCE,
        CASE WHEN e.EVENT_CATEGORY = 'festivals'   THEN 1 ELSE 0 END AS IS_FESTIVAL,
        w.ANY_RAIN,
        SUM(e.EVENT_PREDICTED_ATTENDANCE) OVER (
            PARTITION BY e.SITE, MONTH(e.EVENT_START_LOCAL)
        )                                         AS MONTHLY_ATTENDANCE
    FROM TP_EDW.DBO.EVENT_INFO_PREDICTHQ_EVENTS e
    LEFT JOIN WeatherRollup w ON TO_VARCHAR(e.SITE) = TO_VARCHAR(w.SITE)
    WHERE e.STATUS  = 'active'
      AND e.EVENT_START_LOCAL >= '2024-01-01'

),

EventWithRank AS (
    SELECT
        *,
        RANK() OVER (
            PARTITION BY SITE
            ORDER BY MONTHLY_ATTENDANCE DESC
        ) AS MONTHLY_RANK
    FROM EventBase
),

EventRollup AS (

    SELECT
        SITE,
        COUNT(DISTINCT EVENT_ID)                                          AS TOTAL_EVENTS,
        AVG(EVENT_PREDICTED_ATTENDANCE)                                   AS AVG_EVENT_ATTENDANCE,
        MAX(MONTHLY_ATTENDANCE)                                           AS PEAK_MONTH_ATTENDANCE,
        MIN(MONTHLY_ATTENDANCE)                                           AS LOW_MONTH_ATTENDANCE,
        MAX(MONTHLY_ATTENDANCE) - MIN(MONTHLY_ATTENDANCE)                 AS ATTENDANCE_MONTHLY_DISPARITY,
        STDDEV(MONTHLY_ATTENDANCE)                                         AS ATTENDANCE_MONTH_STDEV,
        MAX(CASE WHEN MONTHLY_RANK = 1 THEN MONTH_NUM END)                AS PEAK_MONTH_NUM,
        SUM(IS_CONCERT)                                                   AS CONCERT_COUNT,
        SUM(IS_SPORTS)                                                    AS SPORTS_COUNT,
        SUM(IS_CONFERENCE)                                                AS CONFERENCE_COUNT,
        SUM(IS_FESTIVAL)                                                  AS FESTIVAL_COUNT,
        SUM(PREDICTED_EVENT_SPEND)                                        AS TOTAL_PREDICTED_SPEND,
        SUM(PREDICTED_EVENT_SPEND_TRANSPORTATION)                         AS TOTAL_TRANSPORT_SPEND,
        AVG(CASE WHEN ANY_RAIN = 1 THEN EVENT_PREDICTED_ATTENDANCE END)   AS AVG_ATTEND_RAINY,
        AVG(CASE WHEN ANY_RAIN = 0 THEN EVENT_PREDICTED_ATTENDANCE END)   AS AVG_ATTEND_CLEAR
    FROM EventWithRank
    GROUP BY SITE

)

/* ============================================================
   Final select
   ============================================================ */

SELECT
    -- Pricing
    a.SITE,
    a.DATA_START_DATE,
    a.TRANSACTION_COUNT,
    a.AVG_MINUTES_PARKED,
    a.AVG_PER_HOUR,
    a.MIN_RATE_PER_HOUR,
    a.PRICE_ADJ_PERCENTAGE,
    a.STATUS,

    -- Geography
    b.SITE_NAME,
    b.CITY,
    b.STATE,
    b.ZIP,
    b.LATITUDE,
    b.LONGITUDE,
    b.CLEANSED_ADDRESS,

    -- Points of interest
    c.BUSINESS_NAME,
    c.BUSINESS_TYPE,
    c.DISTANCE_IN_MILES,
    c.BUSINESS_LAT,
    c.BUSINESS_LONG,

    -- Weather
    w.AVG_TEMP,
    w.MAX_TEMP,
    w.MIN_TEMP,
    w.TOTAL_PRECIP,
    w.ANY_RAIN,
    w.ANY_SNOW,
    w.RAINY_HOURS,
    w.SNOWY_HOURS,

    -- Events
    ev.TOTAL_EVENTS,
    ev.AVG_EVENT_ATTENDANCE,
    ev.PEAK_MONTH_NUM,
    ev.PEAK_MONTH_ATTENDANCE,
    ev.LOW_MONTH_ATTENDANCE,
    ev.ATTENDANCE_MONTHLY_DISPARITY,
    ev.ATTENDANCE_MONTH_STDEV,
    ev.CONCERT_COUNT,
    ev.SPORTS_COUNT,
    ev.CONFERENCE_COUNT,
    ev.FESTIVAL_COUNT,
    ev.TOTAL_PREDICTED_SPEND,
    ev.TOTAL_TRANSPORT_SPEND,

    -- Rain sensitivity
    ev.AVG_ATTEND_RAINY,
    ev.AVG_ATTEND_CLEAR,
    CASE
        WHEN ev.AVG_ATTEND_CLEAR > 0
        THEN ROUND(
            (ev.AVG_ATTEND_RAINY - ev.AVG_ATTEND_CLEAR)
            / ev.AVG_ATTEND_CLEAR * 100,
        1)
    END AS RAIN_ATTENDANCE_IMPACT_PCT

FROM       TP_DP.DBO.COMMERCIAL_DP_PRICE_THRESHOLD_NEW  a
JOIN       TP_EDW.DBO.MNF_SITE_GEO                      b  ON TO_VARCHAR(a.SITE) = TO_VARCHAR(b.SITE)
JOIN       TP_EDW.DBO.MNF_SITE_POI                      c  ON TO_VARCHAR(a.SITE) = TO_VARCHAR(c.SITE)
LEFT JOIN  WeatherRollup                                 w  ON TO_VARCHAR(a.SITE) = TO_VARCHAR(w.SITE)
LEFT JOIN  EventRollup                                   ev ON TO_VARCHAR(a.SITE) = TO_VARCHAR(ev.SITE)
WHERE NOT EXISTS (
    SELECT 1
    FROM TP_DP.DBO.COMM_SITE_REGISTRY r
    WHERE TO_VARCHAR(r.SITE) = TO_VARCHAR(a.SITE)
)