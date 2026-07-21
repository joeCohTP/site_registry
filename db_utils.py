"""Shared database-access foundation for the Streamlit apps monorepo.

This is the single source of truth for opening connections and dispatching reads
across **SQL Server** (the current backend for every app) and **Snowflake** (the
opt-in alternative). It mirrors the proven ``src/db_utils.py`` in the Flowbird-UPP
repo so the two codebases share one dual-backend pattern.

Why this exists
---------------
Today each app hard-codes its own ``pyodbc.connect("SERVER=EDW-NODE-02\\TP_EDW02;
...;DRIVER={SQL Server}")`` string inline in a ``query_run`` / ``sitemap`` /
``helper`` module. There is no shared factory, no backend toggle, and the one
Snowflake code path (``flowbird_reporting``) is gated behind a hard-coded env. To
make any app Snowflake-read-capable, route its reads through the helpers here.

Import bootstrap (apps use bare, app-dir-relative imports)
----------------------------------------------------------
This module lives at the repo root. An app file adds the repo root to ``sys.path``
once, then imports it::

    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root
    from db_utils import get_sqlserver_connection, get_snowflake_connection, read_dual_backend

(``elasticity_app/elasticity_streamlit.py`` already performs the ``parent.parent``
insert, so it can import this module as-is.)

Lazy optional dependencies
--------------------------
``snowflake-connector-python``, ``cryptography``, and ``pyodbc`` are imported
**inside** the functions that need them, so importing this module never fails on a
machine that only has the SQL Server stack installed. Snowflake reads require
``snowflake-connector-python[pandas,secure-local-storage]`` + ``cryptography``
(declared in ``pyproject.toml``; install via ``uv sync``).

Backend selection
-----------------
``_resolve_backend_toggle(explicit, env_var_name, default)`` resolves a bool from
an explicit arg → env var → default. The convention env var is ``READ_SNOWFLAKE``::

    read_from_snowflake = _resolve_backend_toggle(None, "READ_SNOWFLAKE", False)
    df = read_dual_backend(MSSQL_SQL, SNOWFLAKE_SQL, read_from_snowflake=read_from_snowflake,
                           cnxn=cnxn, cnxn_sf=cnxn_sf, parse_dates=["tx_date"])

Required Snowflake env vars (see ``.env.example``): ``SNOWFLAKE_USER``,
``SNOWFLAKE_ACCOUNT``, ``SNOWFLAKE_WAREHOUSE``, ``SNOWFLAKE_DATABASE``,
``SNOWFLAKE_SCHEMA``, ``SNOWFLAKE_ROLE``, plus one auth method:
``SNOWFLAKE_PRIVATE_KEY_PATH`` (key-pair), ``SNOWFLAKE_ETL_DEV_PAT`` (password/PAT),
or ``SNOWFLAKE_AUTHENTICATOR=externalbrowser`` (SSO).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

_VALID_OBJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
_SSO_AUTHENTICATORS = frozenset({"externalbrowser"})

# Streamlit-apps default SQL Server target (every app reads from this instance).
DEFAULT_SQLSERVER = "EDW-NODE-02\\TP_EDW02"
DEFAULT_DATABASE = "TP_EDW"
DEFAULT_DRIVER = "{ODBC Driver 17 for SQL Server}"


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------
def sql_in_clause(values) -> str:
    """Build a SQL ``IN (...)`` payload safe for any number of values.

    ``str(('8489',))`` produces ``('8489',)`` — a 1-tuple's trailing comma is a
    SQL Server syntax error. This helper emits a comma-joined parenthesized
    payload that handles 1-element, N-element, and bare-string inputs cleanly::

        >>> sql_in_clause(["8489"])
        "('8489')"
        >>> sql_in_clause(["8388", "8389"])
        "('8388','8389')"
        >>> sql_in_clause("8489")
        "('8489')"

    Each value is wrapped in single quotes (numeric values are stringified first,
    which is correct for VARCHAR site_id columns). Embedded single quotes are
    doubled (``'`` -> ``''``) so a value containing a quote produces valid SQL on
    both backends and can't break out of the literal — a no-op for normal site IDs.
    """
    if isinstance(values, str):
        values = [values]
    return "(" + ",".join("'" + str(v).replace("'", "''") + "'" for v in values) + ")"


def to_uppercase_column_names(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of *df* with all column names uppercased.

    Snowflake folds unquoted identifiers to UPPER while SQL Server preserves the
    query's casing, so callers normalise after a dual-backend read to keep the
    downstream column references stable.
    """
    transformed_df = df.copy()
    transformed_df.columns = [str(column_name).upper() for column_name in transformed_df.columns]
    return transformed_df


def _resolve_backend_toggle(explicit_value, env_var_name: str, default: bool) -> bool:
    """Resolve a boolean backend toggle: explicit arg → env var → default.

    Truthy env values (case-insensitive): ``1``, ``true``, ``t``, ``yes``, ``y``, ``on``.

    Args:
        explicit_value: Caller override; pass ``None`` to skip.
        env_var_name: Environment variable to consult (e.g. ``"READ_SNOWFLAKE"``).
        default: Fallback when neither explicit nor env-var is set.
    """
    if explicit_value is not None:
        return bool(explicit_value)
    load_dotenv()
    env_value = os.getenv(env_var_name)
    if env_value is None:
        return default
    return env_value.strip().lower() in {"1", "true", "t", "yes", "y", "on"}


# ---------------------------------------------------------------------------
# SQL Server
# ---------------------------------------------------------------------------
def get_sqlserver_connection(
    server: str = DEFAULT_SQLSERVER,
    database: str = DEFAULT_DATABASE,
    *,
    driver: str = DEFAULT_DRIVER,
    port: int | None = 1433,
    timeout: int | None = None,
    uid: str | None = None,
    pwd: str | None = None,
):
    """Open a SQL Server connection (pyodbc).

    Centralises the inline connection strings duplicated across every app's
    ``query_run`` / ``sitemap`` / ``helper`` module. Defaults target the
    streamlit-apps instance ``EDW-NODE-02\\TP_EDW02`` / ``TP_EDW``; pass
    ``database="TP_DP"`` for the pricing/strategy tables. ``timeout`` (seconds) is
    forwarded to ``pyodbc.connect`` only when set.

    **Authentication.** When both ``uid`` and ``pwd`` are supplied the connection
    uses **SQL authentication** (``UID``/``PWD`` + ``TrustServerCertificate=yes``);
    otherwise it falls back to **Windows Trusted Authentication**
    (``Trusted_Connection=yes``). The SQL-auth path is what the multi-env reporting
    apps (``flowbird_reporting`` / ``hospitality_reporting``) need for their live
    ``PRD`` connection.

    **Port.** Pass ``port=None`` to omit the ``PORT=`` keyword entirely — required
    when the target server is reached via a name/alias on a non-1433 port (the
    reporting apps' ``PRD`` connection strings carry no explicit port).

    ``pyodbc`` is imported lazily so importing this module never requires the ODBC
    driver to be present. Server / database / driver also honour the env vars
    ``SQLSERVER_SERVER`` / ``SQLSERVER_DATABASE`` / ``SQLSERVER_DRIVER`` when the
    caller leaves the defaults in place, so a deployment can retarget without code
    changes.

    Note:
        The default Trusted-auth string (``port=1433``, no ``uid``/``pwd``) is
        byte-identical to the prior implementation, so already-wired callers are
        unaffected.
    """
    import pyodbc

    load_dotenv()
    if server == DEFAULT_SQLSERVER:
        server = os.getenv("SQLSERVER_SERVER", server)
    if database == DEFAULT_DATABASE:
        database = os.getenv("SQLSERVER_DATABASE", database)
    if driver == DEFAULT_DRIVER:
        driver = os.getenv("SQLSERVER_DRIVER", driver)

    parts = [f"DRIVER={driver}", f"SERVER={server}"]
    if port is not None:
        parts.append(f"PORT={port}")
    parts.append(f"DATABASE={database}")
    if uid and pwd:
        parts.extend([f"UID={uid}", f"PWD={pwd}", "TrustServerCertificate=yes"])
    else:
        parts.append("Trusted_Connection=yes")
    conn_str = ";".join(parts) + ";"

    if timeout is not None:
        return pyodbc.connect(conn_str, timeout=timeout)
    return pyodbc.connect(conn_str)


# ---------------------------------------------------------------------------
# Snowflake
# ---------------------------------------------------------------------------
def _validate_snowflake_object_name(name: str, object_type: str) -> str:
    """Validate/normalise a Snowflake object name (letters, digits, underscore)."""
    normalized = (name or "").strip()
    if not normalized:
        raise ValueError(f"{object_type} must be a non-empty string.")
    if not _VALID_OBJECT_NAME_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"Invalid {object_type} '{name}'. Allowed characters: letters, digits, underscore.",
        )
    return normalized.upper()


def _load_private_key(key_path: str, passphrase: Optional[str] = None) -> bytes:
    """Load a PEM RSA private key and return DER-encoded PKCS8 bytes.

    ``cryptography`` is imported lazily so the module imports without it installed.
    """
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import serialization

    path = Path(key_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Private key file not found: {path}")

    pem_data = path.read_bytes()
    pwd = passphrase.encode() if passphrase else None
    private_key = serialization.load_pem_private_key(pem_data, password=pwd, backend=default_backend())
    return private_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def _resolve_connection_config(
    user: Optional[str] = None,
    password: Optional[str] = None,
    authenticator: Optional[str] = None,
    account: Optional[str] = None,
    warehouse: Optional[str] = None,
    database: Optional[str] = None,
    schema: Optional[str] = None,
    role: Optional[str] = None,
    private_key_path: Optional[str] = None,
    private_key_passphrase: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve Snowflake settings from args + environment.

    Authentication priority (first match wins):
      1. Key-pair — ``private_key_path`` / ``SNOWFLAKE_PRIVATE_KEY_PATH``
      2. Password / PAT — ``password`` / ``SNOWFLAKE_ETL_DEV_PAT``
      3. Authenticator — ``authenticator`` / ``SNOWFLAKE_AUTHENTICATOR`` (e.g. externalbrowser)

    Raises ``ValueError`` if no auth method or a required field is missing.
    """
    load_dotenv()

    resolved_key_path = private_key_path if private_key_path is not None else os.getenv("SNOWFLAKE_PRIVATE_KEY_PATH")
    resolved_key_passphrase = (
        private_key_passphrase if private_key_passphrase is not None else os.getenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE")
    )

    resolved = {
        "user": (user if user is not None else os.getenv("SNOWFLAKE_USER")),
        "password": (password if password is not None else os.getenv("SNOWFLAKE_ETL_DEV_PAT")),
        "authenticator": (authenticator if authenticator is not None else os.getenv("SNOWFLAKE_AUTHENTICATOR")),
        "account": (account if account is not None else os.getenv("SNOWFLAKE_ACCOUNT")),
        "warehouse": (warehouse if warehouse is not None else os.getenv("SNOWFLAKE_WAREHOUSE")),
        "database": (database if database is not None else os.getenv("SNOWFLAKE_DATABASE")),
        "schema": (schema if schema is not None else os.getenv("SNOWFLAKE_SCHEMA")),
        "role": (role if role is not None else os.getenv("SNOWFLAKE_ROLE")),
    }

    normalized: dict[str, Any] = {
        key: value.strip() if isinstance(value, str) else value for key, value in resolved.items()
    }

    has_key_path = bool(resolved_key_path and resolved_key_path.strip())
    has_password = bool(normalized.get("password"))
    has_authenticator = bool(normalized.get("authenticator"))

    if has_key_path:
        normalized["private_key"] = _load_private_key(
            resolved_key_path.strip(),
            resolved_key_passphrase.strip() if resolved_key_passphrase else None,
        )
        normalized.pop("password", None)
        normalized.pop("authenticator", None)
        logger.info("Using key-pair authentication.")
    elif has_password:
        normalized.pop("authenticator", None)
        logger.info("Using password/PAT authentication.")
    elif has_authenticator:
        auth_value = normalized["authenticator"].lower()
        if auth_value in _SSO_AUTHENTICATORS:
            normalized["client_store_temporary_credential"] = True
            logger.info(
                "Using '%s' authenticator with ID token caching enabled.",
                normalized["authenticator"],
            )
        else:
            logger.info("Using authenticator '%s'.", normalized["authenticator"])
        normalized.pop("password", None)
    else:
        raise ValueError(
            "Missing Snowflake credentials. Provide one of: "
            "(1) SNOWFLAKE_PRIVATE_KEY_PATH for key-pair auth, "
            "(2) SNOWFLAKE_ETL_DEV_PAT for password/PAT auth, or "
            "(3) SNOWFLAKE_AUTHENTICATOR (e.g. externalbrowser).",
        )

    required_fields = ["user", "account", "warehouse", "database", "schema", "role"]
    missing_fields = [field for field in required_fields if not normalized.get(field)]
    if missing_fields:
        raise ValueError("Missing required Snowflake connection settings: " + ", ".join(sorted(missing_fields)))

    return {key: value for key, value in normalized.items() if value is not None and value != ""}


def get_snowflake_connection(
    user: Optional[str] = None,
    password: Optional[str] = None,
    authenticator: Optional[str] = None,
    account: Optional[str] = None,
    warehouse: Optional[str] = None,
    database: Optional[str] = None,
    schema: Optional[str] = None,
    role: Optional[str] = None,
    private_key_path: Optional[str] = None,
    private_key_passphrase: Optional[str] = None,
):
    """Create and return an authenticated Snowflake connection.

    All arguments are optional and fall back to the ``SNOWFLAKE_*`` env vars (see
    the module docstring / ``.env.example``). ``snowflake-connector-python`` is
    imported lazily.

    Raises:
        ValueError: Missing required connection settings.
        RuntimeError: Connection attempt failed.
    """
    import snowflake.connector
    from snowflake.connector.errors import Error as SnowflakeError

    resolved_config = _resolve_connection_config(
        user=user,
        password=password,
        authenticator=authenticator,
        account=account,
        warehouse=warehouse,
        database=database,
        schema=schema,
        role=role,
        private_key_path=private_key_path,
        private_key_passphrase=private_key_passphrase,
    )

    try:
        return snowflake.connector.connect(**resolved_config)
    except SnowflakeError as exc:
        logger.error("Snowflake connection error.", exc_info=True)
        raise RuntimeError("Failed to connect to Snowflake.") from exc


def fetch_data_from_snowflake(conn, query: str, params: Optional[Sequence[Any]] = None) -> pd.DataFrame:
    """Execute a SELECT in Snowflake and return a pandas DataFrame.

    On an empty result the returned frame **preserves the column schema** (built
    from ``cursor.description``) so it matches pandas ``read_sql`` and downstream
    code that indexes specific columns won't ``KeyError`` on a zero-row read.

    Raises:
        ValueError: Query is empty.
        RuntimeError: Query execution fails.
    """
    if not query or not isinstance(query, str):
        raise ValueError("Query must be a non-empty string.")

    try:
        with conn.cursor() as cursor:
            cursor.execute(query, params) if params else cursor.execute(query)
            df = cursor.fetch_pandas_all()
            if df is None or df.empty:
                logger.warning("Query returned no results.")
                columns = [col[0] for col in cursor.description] if cursor.description else []
                return pd.DataFrame(columns=columns)
            logger.info("Data fetched successfully from Snowflake. Rows: %s", len(df))
            return df
    except Exception as exc:
        logger.error("Error fetching data from Snowflake: %s...", query[:100], exc_info=True)
        raise RuntimeError("Failed to fetch data from Snowflake.") from exc


# ---------------------------------------------------------------------------
# Dual-backend dispatcher
# ---------------------------------------------------------------------------
def read_dual_backend(
    sql_server_query: str,
    snowflake_query: str,
    *,
    read_from_snowflake: bool,
    cnxn: Any = None,
    cnxn_sf: Any = None,
    **read_sql_kwargs: Any,
) -> pd.DataFrame:
    """Read a query from whichever backend ``read_from_snowflake`` selects.

    Snowflake when the toggle is set AND a live ``cnxn_sf`` is supplied; otherwise
    SQL Server via ``cnxn``. ``read_sql_kwargs`` (e.g. ``parse_dates``) apply to the
    SQL Server path only. Callers do any further post-processing
    (column-case normalisation via :func:`to_uppercase_column_names`, etc.).

    Raises ``ValueError`` (fail-fast, actionable) if the SQL Server path is
    selected but no ``cnxn`` was provided — instead of a cryptic
    ``pd.read_sql(sql, None)`` DBAPI error.
    """
    if read_from_snowflake and cnxn_sf is not None:
        return fetch_data_from_snowflake(cnxn_sf, snowflake_query)
    if cnxn is None:
        raise ValueError(
            "read_dual_backend selected the SQL Server path but no SQL Server connection "
            "was provided (cnxn is None). Pass cnxn=, or set read_from_snowflake=True with "
            "a live cnxn_sf=. (The Snowflake path is only taken when both read_from_snowflake "
            "is set AND cnxn_sf is non-None.)"
        )
    return pd.read_sql(sql_server_query, cnxn, **read_sql_kwargs)


# ---------------------------------------------------------------------------
# Snowflake write primitives
# ---------------------------------------------------------------------------
# The write twin of the read path. Writes are too heterogeneous for a single
# dispatcher like read_dual_backend (one app does a clean DataFrame INSERT, the
# other a DELETE + per-row existence-checked INSERT), so callers compose these
# primitives under the WRITE_SQLSERVER / WRITE_SNOWFLAKE toggles (resolved via
# _resolve_backend_toggle, defaults: SQL Server on, Snowflake off). The
# SQL-Server path each app already had stays unchanged; the Snowflake branch is
# opt-in and only fires when WRITE_SNOWFLAKE is set AND a live cnxn_sf exists.
def execute_snowflake_sql(conn, sql: str) -> int:
    """Execute a single DML/DDL statement in Snowflake and commit.

    Returns the affected row count (``cursor.rowcount``). Use for DELETE / UPDATE
    / DDL; for inserting the rows of a DataFrame prefer the bulk
    :func:`insert_data_to_snowflake`. The connection is rolled back before the
    error is re-raised so a failed statement never leaves a half-open transaction.

    Raises:
        ValueError: SQL is empty.
        RuntimeError: Execution fails.
    """
    if not sql or not isinstance(sql, str):
        raise ValueError("SQL must be a non-empty string.")
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql)
            affected = cursor.rowcount
        conn.commit()
        logger.info("Snowflake DML committed. Rows affected: %s", affected)
        return affected
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            logger.debug("rollback after failed Snowflake DML also failed", exc_info=True)
        logger.error("Error executing Snowflake SQL: %s...", sql[:100], exc_info=True)
        raise RuntimeError("Failed to execute Snowflake SQL.") from exc


def insert_data_to_snowflake(
    conn,
    df: pd.DataFrame,
    table: str,
    *,
    database: Optional[str] = None,
    schema: str = "DBO",
) -> int:
    """Bulk-insert a DataFrame into a Snowflake table via ``write_pandas``.

    Column names are uppercased first (Snowflake folds unquoted identifiers to
    UPPER) so they line up with the destination columns, and identifiers are left
    unquoted (``quote_identifiers=False``) so ``table`` / ``schema`` / ``database``
    resolve case-insensitively. Returns the number of rows inserted; an empty
    frame is a no-op returning 0.

    Raises:
        RuntimeError: ``write_pandas`` reports failure.
    """
    if df is None or df.empty:
        logger.warning("insert_data_to_snowflake: empty frame, nothing to insert into %s.", table)
        return 0
    from snowflake.connector.pandas_tools import write_pandas

    payload = to_uppercase_column_names(df)
    success, _nchunks, nrows, _output = write_pandas(
        conn,
        payload,
        table_name=table.upper(),
        database=database.upper() if database else None,
        schema=schema.upper() if schema else None,
        quote_identifiers=False,
    )
    if not success:
        raise RuntimeError(f"write_pandas reported failure inserting into {table}.")
    logger.info("Inserted %s rows into Snowflake %s.", nrows, table)
    return nrows