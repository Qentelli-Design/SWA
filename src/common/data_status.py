"""Show the actual reporting source and its recorded refresh time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import streamlit as st

from common.database import execute_query
from pg_backend import backend_name

IST = timezone(timedelta(hours=5, minutes=30))


def source_status() -> tuple[str, str]:
    """Return a source label and the PostgreSQL catalog's source-load time."""
    try:
        backend = backend_name()
    except ValueError:
        return "Not configured", "Data source unavailable"

    if backend == "postgresql":
        source = "PostgreSQL (live connection)"
        catalog = 'public."swa_workbook_catalog"'
    else:
        # This deployment uses the database file created by the manual exporter.
        source = "PostgreSQL (exported snapshot via SQLite)"
        catalog = '"swa_workbook_catalog"'

    try:
        result = execute_query(f"SELECT MAX(refreshed_at_utc) AS refreshed_at FROM {catalog}")
        value = result.iloc[0]["refreshed_at"]
        if not isinstance(value, str) or not value.strip():
            return source, "Refresh time unavailable"
        refreshed = datetime.fromisoformat(value)
        if refreshed.tzinfo is None:
            refreshed = refreshed.replace(tzinfo=timezone.utc)
        formatted = refreshed.astimezone(IST).strftime("%d %b %Y, %I:%M:%S %p IST")
        return source, f"Last PostgreSQL refresh: {formatted}"
    except (OSError, ValueError, TypeError, IndexError, KeyError):
        return source, "Data unavailable — refresh time cannot be verified"


def render_data_source_status() -> None:
    source, refresh = source_status()
    st.caption(f"**Source: {source}**  ·  {refresh}")
