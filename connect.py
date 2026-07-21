"""Shared DB connection layer for the registry helpers.

``is_dev`` selects the runtime — TEST (SQL Server Trusted to the DataMart-01
test instance), PRD (SQL Server SQL-auth from the ``DB_*`` env vars), or SNOW
(the live Snowflake path, currently active) — and this module centralises
everything that selection drives so callers (``register.py``) import one
connection layer instead of hand-rolling their own connect/query logic:

- ``get_connection()``            — the backend connection factory for the env
- ``get_cached_connection()``     — session-cached connection (avoids reconnect cost)
- ``read_the_query()``            — query → DataFrame (fetch_pandas_all on Snowflake)
- ``snow_date`` / ``is_dev``      — the DATEPART/DATE_PART token + resolved env

Connections are built through the shared ``db_utils`` factories so credentials
live in ``.env`` / ``os.environ``, never in source.
"""

import os
import time

import pandas as pd
import streamlit as st

import snowflake.connector
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend

from db_utils import get_sqlserver_connection, get_snowflake_connection

cache_time = 3600 * 2  # 2 hours

is_dev = "SNOW"

if is_dev == "TEST":
    snow_date = "DATEPART"

    def get_connection():
        """SQL Server connection (Trusted auth) to the DataMart-01 test instance."""
        return get_sqlserver_connection(server="DataMart-01", database="TP_EDW")

elif is_dev == "PRD":
    from dotenv import load_dotenv

    load_dotenv()
    snow_date = "DATEPART"

    def get_connection():
        """Live SQL Server connection (SQL auth) built from the DB_* env vars.

        The four credential vars are read via ``os.environ[...]`` so a missing one
        fails fast with a clear ``KeyError`` naming the var, instead of passing
        ``None`` into the factory and surfacing an opaque pyodbc connection-string
        error. ``DB_DRIVER`` is optional — it falls back to the factory default.
        """
        return get_sqlserver_connection(
            server=os.environ["DB_SERVER"],
            database=os.environ["DB_DATABASE"],
            driver=os.getenv("DB_DRIVER", "ODBC Driver 17 for SQL Server"),
            uid=os.environ["DB_USERNAME"],
            pwd=os.environ["DB_PASSWORD"],
            port=None,
            timeout=30,
        )

elif is_dev == "SNOW":
    snow_date = "DATE_PART"

    def get_connection():
        """Snowflake connection — the LIVE hospitality runtime path (set_env() == "SNOW").

        Routed through the shared db_utils factory (so it reuses the key loading,
        auth resolution, and error handling) but every setting falls back to the
        original ActiveBatch value when its env var is unset, so the existing
        deployment .env (which carries SNOW_KEY_PATH, not the SNOWFLAKE_* vars)
        keeps working unchanged. Set the SNOWFLAKE_* vars to override.

        load_dotenv() runs FIRST so the os.getenv(...) argument expressions below
        see the .env values: get_snowflake_connection's own load_dotenv runs too
        late (Python evaluates these args before the call, so on a cold process the
        vars would otherwise be missing and fall through to the defaults).
        """
        # from dotenv import load_dotenv

        # load_dotenv()
        return get_snowflake_connection(
            user=os.getenv("SNOWFLAKE_USER", "TPACTIVEBATCH@TOWNEPARK.COM"),
            account=os.getenv("SNOWFLAKE_ACCOUNT", "PMHJDYN-TOWNE"),
            warehouse=os.getenv("SNOWFLAKE_WAREHOUSE", "ETL_WH"),
            database=os.getenv("SNOWFLAKE_DATABASE", "TP_OPS"),
            schema=os.getenv("SNOWFLAKE_SCHEMA", "DBO"),
            role=os.getenv("SNOWFLAKE_ROLE", "ETL_ROLE"),
            private_key_path=os.getenv("SNOWFLAKE_PRIVATE_KEY_PATH")
            or os.getenv(
                "SNOW_KEY_PATH",
                "~/github/streamlit_apps/flowbird_reporting/tpactivebatch_prod_private_pkcs8.pem",
            ),
        )

elif is_dev == "SNOW_TEST":

    snow_date = "DATE_PART"
    deli_part = "eCOMM.dbo.PRICE_STRATEGY_FLOWBIRD_delivered"

    # Path to the PKCS8 private key on the deployment box. Overridable via env.
    _SNOW_TEST_KEY_PATH = os.getenv(
        "SNOW_KEY_PATH", "C:/talend/keys/tpactivebatch_prod_private_pkcs8.pem"
    )

    def _load_private_key():
        """Read + parse the PKCS8 key. Lazy so merely importing this module off
        the deployment box (where the key path doesn't exist) doesn't error."""
        with open(_SNOW_TEST_KEY_PATH, "rb") as key:
            p_key = serialization.load_pem_private_key(
                key.read(), password=None, backend=default_backend()
            )
        return p_key.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

    def get_connection():
        """Establishes a connection to the Snowflake database."""
        conn = snowflake.connector.connect(
            user="TPACTIVEBATCH@TOWNEPARK.COM",
            account="PMHJDYN-TOWNE",
            private_key=_load_private_key(),
            warehouse="ETL_WH",
            database="TP_OPS",
            schema="DBO",
            role="ETL_ROLE",
        )

        return conn

else:
    raise ValueError(f"Unsupported environment from set_env(): {is_dev}")


@st.cache_resource(ttl=cache_time)
def get_cached_connection():
    """
    Cached database connection, reused across queries within a session so we
    don't pay Snowflake connect overhead (~1-3s) on every cache miss.
    Streamlit keeps one instance per worker via @st.cache_resource.
    """
    return get_connection()


def _fresh_or_cached_connection():
    """Return the cached connection, reconnecting once if it has gone stale."""
    try:
        cnxn = get_cached_connection()
        if is_dev == "SNOW":
            cur = cnxn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
        return cnxn
    except Exception:
        get_cached_connection.clear()
        return get_cached_connection()


def read_the_query(query, cnxn=None, max_retries=3, retry_delay=5):
    """
    Execute a query and return a DataFrame. If no connection is supplied, the
    cached connection is reused. On Snowflake we use fetch_pandas_all(), which
    is substantially faster than pd.read_sql for large result sets.
    """

    if cnxn is None:
        cnxn = _fresh_or_cached_connection()

    for attempt in range(max_retries):
        try:
            if is_dev == "SNOW":
                cur = cnxn.cursor()
                try:
                    cur.execute(query)
                    try:
                        data = cur.fetch_pandas_all()
                    except Exception:
                        rows = cur.fetchall()
                        cols = [d[0] for d in cur.description]
                        data = pd.DataFrame(rows, columns=cols)
                finally:
                    cur.close()
            else:
                data = pd.read_sql_query(query, con=cnxn)
            return data
        except Exception as e:
            # Retry on transient SQL Server availability replica errors (3948)
            if attempt < max_retries - 1 and "3948" in str(e):
                time.sleep(retry_delay)
            else:
                raise
