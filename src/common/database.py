"""Read-only SQLite and PostgreSQL helpers and the workbook-to-table catalog."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

import pandas as pd

from config import DATABASE_PATH
from pg_backend import backend_name, pg_connect, pg_identity, pg_lock, qualified, ROW_ORDER
from datetime import datetime

CATALOG = "swa_workbook_catalog"


@contextmanager
def get_connection():
    if backend_name() == "postgresql":
        import psycopg2
        conn = pg_connect("reader")
        try:
            conn.set_session(readonly=True, isolation_level="READ COMMITTED")
            pg_lock(conn)
            yield conn
        except psycopg2.Error:
            raise ValueError("PostgreSQL read failed. Check database tables and reader permissions.") from None
        finally:
            conn.close()
        return
    db_path = DATABASE_PATH.resolve()
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")
    conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=60)
    try:
        yield conn
    finally:
        conn.close()


def _query(conn, query, params=None):
    if backend_name() == "postgresql":
        with conn.cursor() as cur:
            cur.execute(query, params)
            columns = [column.name for column in cur.description]
            return pd.DataFrame.from_records(cur.fetchall(), columns=columns)
    return pd.read_sql_query(query, conn, params=params)


def execute_query(query, params=None):
    try:
        with get_connection() as conn:
            return _query(conn, query, params)
    except (sqlite3.Error, pd.errors.DatabaseError) as error:
        raise ValueError(f"Database read failed: {error}") from error


def get_table_names():
    if backend_name() == "postgresql":
        return execute_query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
        )
    return execute_query(
        "SELECT name AS table_name FROM sqlite_master "
        "WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name"
    )


def _pg_table_on_connection(conn, table_name, metadata=None):
    columns = _query(conn, "SELECT column_name FROM information_schema.columns "
                     "WHERE table_schema='public' AND table_name=%s", (table_name,))
    if columns.empty:
        raise ValueError(f"Table not found or not readable: {table_name}")
    ordered = ROW_ORDER in columns["column_name"].tolist()
    order = f' ORDER BY "{ROW_ORDER}"' if ordered else ""
    frame = _query(conn, f"SELECT * FROM {qualified(table_name)}{order}")
    if ordered:
        frame = frame.drop(columns=[ROW_ORDER])
    if metadata is not None:
        mapping = metadata.get("column_map_json")
        if isinstance(mapping, str):
            frame = frame.rename(columns=json.loads(mapping))
    return frame


def read_table(table_name):
    if backend_name() == "postgresql":
        with get_connection() as conn:
            metadata = None
            if table_name != CATALOG:
                exists = _query(conn, "SELECT to_regclass(%s) AS found", ("public." + CATALOG,))
                if pd.notna(exists.iloc[0]["found"]):
                    rows = _query(conn, f"SELECT * FROM {qualified(CATALOG)} WHERE table_name=%s",
                                  (table_name,))
                    if not rows.empty:
                        metadata = rows.iloc[0]
            return _pg_table_on_connection(conn, table_name, metadata)
    if table_name not in get_table_names()["table_name"].tolist():
        raise ValueError(f"Table not found: {table_name}")
    safe_name = table_name.replace('"', '""')
    return execute_query(f'SELECT * FROM "{safe_name}" ORDER BY rowid')


def database_token():
    """Revision used to invalidate cached reads for either backend."""
    if backend_name() == "postgresql":
        result = execute_query(f"SELECT MAX(refreshed_at_utc) AS revision FROM {qualified(CATALOG)}")
        revision = result.iloc[0]["revision"]
        if not isinstance(revision, str):
            raise ValueError("PostgreSQL database has not been populated.")
        timestamp = datetime.fromisoformat(revision)
        return pg_identity(), int(timestamp.timestamp() * 1_000_000), 0
    path = DATABASE_PATH.resolve()
    stat = path.stat()
    mtime, size = stat.st_mtime_ns, stat.st_size
    wal = Path(str(path) + "-wal")
    try:
        wal_stat = wal.stat()
    except FileNotFoundError:
        pass
    else:
        mtime, size = max(mtime, wal_stat.st_mtime_ns), size + wal_stat.st_size
    return str(path), mtime, size


def _catalog_on_connection(conn, file_path):
    if backend_name() == "postgresql":
        name = Path(file_path).name
        exists = _query(conn, "SELECT to_regclass(%s) AS found", ("public." + CATALOG,))
        if pd.isna(exists.iloc[0]["found"]):
            raise ValueError("Workbook catalog missing. Run the PostgreSQL pipeline first.")
        rows = _query(conn, f"SELECT * FROM {qualified(CATALOG)} "
                      "WHERE LOWER(workbook)=LOWER(%s) ORDER BY sheet_index", (name,))
        if rows.empty:
            raise ValueError(f"Workbook not found in the database catalog: {name}")
        return rows.drop(columns=[ROW_ORDER], errors="ignore")
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (CATALOG,)).fetchone()
    if not exists:
        raise ValueError("Workbook catalog missing. Run the updated root data_pipeline.py once first.")
    name = Path(file_path).name
    rows = pd.read_sql_query(
        f'SELECT * FROM "{CATALOG}" WHERE workbook = ? COLLATE NOCASE ORDER BY sheet_index',
        conn, params=(name,),
    )
    if rows.empty:
        raise ValueError(f"Workbook not found in the database catalog: {name}")
    return rows


def workbook_catalog(file_path):
    try:
        with get_connection() as conn:
            return _catalog_on_connection(conn, file_path)
    except (sqlite3.Error, pd.errors.DatabaseError) as error:
        raise ValueError(f"Database read failed: {error}") from error


def _select_sheet(rows, file_path, sheet_name):
    if isinstance(sheet_name, int):
        selected = rows.loc[rows["sheet_index"].eq(sheet_name)]
    else:
        selected = rows.loc[rows["sheet"].eq(sheet_name)]
        if selected.empty:
            selected = rows.loc[rows["sheet"].str.strip().str.casefold().eq(str(sheet_name).strip().casefold())]
    if len(selected) != 1:
        raise ValueError(f"Worksheet '{sheet_name}' not found or ambiguous in {Path(file_path).name}")
    return selected.iloc[0]


def sheet_metadata(file_path, sheet_name):
    return _select_sheet(workbook_catalog(file_path), file_path, sheet_name)


def _apply_cell_types(frame, metadata):
    types = json.loads(metadata["cell_types_json"] or "{}")
    for column, hints in types.items():
        if column not in frame.columns:
            continue
        values = frame[column].astype(object).copy()
        for index in hints.get("numeric_rows", []):
            if index < len(values) and pd.notna(values.iloc[index]):
                values.iloc[index] = float(values.iloc[index])
        for index in hints.get("datetime_rows", []):
            if index < len(values) and pd.notna(values.iloc[index]):
                values.iloc[index] = pd.Timestamp(values.iloc[index])
        frame[column] = values
    return frame


def read_workbook_sheet(file_path, sheet_name):
    try:
        with get_connection() as conn:
            if backend_name() == "sqlite":
                conn.execute("BEGIN")
            metadata = _select_sheet(_catalog_on_connection(conn, file_path), file_path, sheet_name)
            if pd.isna(metadata["table_name"]):
                return pd.DataFrame()
            safe_name = metadata["table_name"].replace('"', '""')
            if backend_name() == "postgresql":
                frame = _pg_table_on_connection(conn, metadata["table_name"], metadata)
            else:
                frame = pd.read_sql_query(f'SELECT * FROM "{safe_name}" ORDER BY rowid', conn)
            frame.columns = [str(column).strip() for column in frame.columns]
            return _apply_cell_types(frame, metadata)
    except (sqlite3.Error, pd.errors.DatabaseError) as error:
        raise ValueError(f"Database read failed: {error}") from error


def decode_frame(payload):
    if not isinstance(payload, str):
        raise ValueError("Worksheet data not stored in the catalog.")
    data = json.loads(payload)
    return pd.DataFrame(data["data"], columns=data["columns"])


def read_baseline_frame(file_path, sheet_name):
    metadata = sheet_metadata(file_path, sheet_name)
    if isinstance(metadata["metadata_error"], str):
        raise ValueError(metadata["metadata_error"])
    return decode_frame(metadata["baseline_json"])


def read_raw_baseline(file_path, sheet_name):
    return decode_frame(sheet_metadata(file_path, sheet_name)["raw_json"])


def baseline_sheets(file_path):
    rows = workbook_catalog(file_path)
    return tuple(rows.loc[rows["visible"].eq(1) & rows["nonempty"].eq(1), "sheet"])


def read_quick_links(file_path, sheet_name):
    metadata = sheet_metadata(file_path, sheet_name)
    if isinstance(metadata["metadata_error"], str):
        raise ValueError(metadata["metadata_error"])
    if not isinstance(metadata["quick_links_json"], str):
        raise ValueError("Quick link destinations not stored. Run the updated data pipeline.")
    return json.loads(metadata["quick_links_json"])
