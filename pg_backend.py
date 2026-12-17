"""PostgreSQL connection and atomic workbook publishing for the SWA dashboard."""
from __future__ import annotations

import hashlib
import json
import os

import pandas as pd
from pandas.api.types import is_bool_dtype, is_integer_dtype, is_float_dtype

CATALOG = "swa_workbook_catalog"
ROW_ORDER = "_swa_row_order"
# Both the pipeline writer and dashboard readers coordinate their transactions.
LOCK_ID = 630521083047
IDENTIFIER_LIMIT = 63


def backend_name():
    name = os.getenv("SWA_DATABASE_BACKEND", "sqlite").strip().lower()
    if name not in ("sqlite", "postgresql"):
        raise ValueError("SWA_DATABASE_BACKEND must be sqlite or postgresql.")
    return name


def pg_settings(role="reader"):
    host = os.getenv("SWA_PG_HOST", "localhost")
    port = int(os.getenv("SWA_PG_PORT", "5432"))
    database = os.getenv("SWA_PG_DATABASE", "swa_dashboard")
    local = host in ("localhost", "127.0.0.1", "::1")
    sslmode = os.getenv("SWA_PG_SSLMODE", "prefer" if local else "verify-full")
    if not local and sslmode != "verify-full":
        raise ValueError("Nonlocal PostgreSQL requires TLS with verify-full and an approved network route.")
    settings = dict(host=host, port=port, dbname=database,
                    user=os.getenv("SWA_PG_USER", "swa_" + role),
                    sslmode=sslmode, connect_timeout=10)
    if os.getenv("SWA_PG_SSLROOTCERT"):
        settings["sslrootcert"] = os.environ["SWA_PG_SSLROOTCERT"]
    if "SWA_PG_PASSWORD" in os.environ:
        settings["password"] = os.environ["SWA_PG_PASSWORD"]
    return settings


def pg_connect(role="reader"):
    import psycopg2
    try:
        return psycopg2.connect(**pg_settings(role))
    except psycopg2.Error as exc:
        raise ValueError(
            f"PostgreSQL connection failed for the {role} account. "
            "Check the service, host, database name and credentials."
        ) from None


def pg_identity():
    cfg = pg_settings()
    return f'postgresql://{cfg["host"]}:{cfg["port"]}/{cfg["dbname"]}'


def quote(name):
    name = str(name)
    if "\x00" in name or not name:
        raise ValueError("Invalid database identifier.")
    return '"' + name.replace('"', '""') + '"'


def qualified(name):
    return "public." + quote(name)


def pg_lock(conn, *, writer=False):
    with conn.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout = '30s'")
        cur.execute("SELECT pg_advisory_xact_lock" + ("" if writer else "_shared") + "(%s)", (LOCK_ID,))


def column_names(columns):
    """Preserve original header names via a catalog map where PG's limit applies."""
    originals = [str(c) for c in columns]
    if len(set(originals)) != len(originals):
        raise ValueError("Duplicate worksheet column names.")
    used = set(originals) | {ROW_ORDER}
    physical, restore = [], {}
    for name in originals:
        if not name or len(name.encode("utf-8")) > IDENTIFIER_LIMIT or name == ROW_ORDER:
            suffix = hashlib.sha256(name.encode()).hexdigest()[:20]
            base = "swa_col_" + suffix
            candidate = base
            index = 0
            while candidate in used:
                index += 1
                candidate = f"{base}_{index}"
            used.add(candidate)
            physical.append(candidate)
            restore[candidate] = name
        else:
            physical.append(name)
    return physical, restore


def column_type(series):
    if is_bool_dtype(series.dtype):
        # SQLite stores booleans as 0/1.
        return "BIGINT"
    if is_integer_dtype(series.dtype):
        return "BIGINT"
    if is_float_dtype(series.dtype):
        return "DOUBLE PRECISION"
    return "TEXT"


def convert_cell(value, sql_type):
    if pd.isna(value):
        return None
    if sql_type == "BIGINT":
        return int(value)
    if sql_type == "DOUBLE PRECISION":
        return float(value)
    return str(value)


def prepare_payload(tables, catalog):
    if CATALOG in tables:
        raise ValueError("Worksheet table conflicts with the reserved catalog name.")
    catalog = catalog.copy()
    mappings = {}
    payload = {}
    for name, frame in tables.items():
        if len(name.encode("utf-8")) > IDENTIFIER_LIMIT:
            raise ValueError(f"Worksheet table name exceeds PostgreSQL's identifier limit: {name}")
        physical, restore = column_names(frame.columns)
        mappings[name] = restore
        payload[name] = (frame, physical)
    catalog["column_map_json"] = catalog["table_name"].map(
        lambda name: json.dumps(mappings.get(name, {}), ensure_ascii=False))
    payload[CATALOG] = (catalog, list(catalog.columns))
    return payload


def publish_postgresql(tables, catalog):
    """Replace the managed tables and catalog in one transaction, or change nothing."""
    payload = prepare_payload(tables, catalog)
    conn = pg_connect("loader")
    try:
        pg_lock(conn, writer=True)
        with conn.cursor() as cur:
            reader = quote(os.getenv("SWA_PG_READER_ROLE", "swa_reader"))
            for name, (frame, physical) in payload.items():
                sql_types = [column_type(frame.iloc[:, i]) for i in range(len(physical))]
                definition = [quote(ROW_ORDER) + " BIGINT NOT NULL PRIMARY KEY"]
                definition += [quote(c) + " " + t for c, t in zip(physical, sql_types)]
                target = qualified(name)
                cur.execute(f"DROP TABLE IF EXISTS {target}")
                cur.execute(f"CREATE TABLE {target} ({', '.join(definition)})")
                placeholders = ", ".join(["%s"] * (len(physical) + 1))
                rows = [
                    (i, *(convert_cell(v, t) for v, t in zip(row, sql_types)))
                    for i, row in enumerate(frame.itertuples(index=False, name=None))
                ]
                if rows:
                    cur.executemany(f"INSERT INTO {target} VALUES ({placeholders})", rows)
                cur.execute(f"GRANT SELECT ON TABLE {target} TO {reader}")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
