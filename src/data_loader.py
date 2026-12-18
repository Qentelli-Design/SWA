"""Load billability data from the SQLite database."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from common.database import read_table, database_token

CACHE_TTL = "30m"

BILLABILITY_TABLE = "ccc_resources_resource_list"


def build_billability_summary(
    file_path: str,
    group_by: str = "Billability"
) -> tuple[pd.DataFrame, pd.DataFrame]:

    # Retained for compatibility with existing dashboard calls.
    del file_path, group_by

    return _billability_summary(*database_token())


@st.cache_data(
    show_spinner=False,
    ttl=CACHE_TTL,
    max_entries=8
)
def _billability_summary(
    db_path: str,
    mtime_ns: int,
    size: int
) -> tuple[pd.DataFrame, pd.DataFrame]:

    del db_path, mtime_ns, size

    # Read data directly from SQLite.
    frame = read_table(BILLABILITY_TABLE)

    # Normalize column names.
    frame.columns = [
        str(column).strip()
        for column in frame.columns
    ]

    required = [
        "Resource Name",
        "Billable",
        "Product"
    ]

    missing = [
        column
        for column in required
        if column not in frame.columns
    ]

    if missing:
        raise ValueError(
            f"Missing database columns: {', '.join(missing)}"
        )

    details = frame[required].copy()

    details["Resource Name"] = (
        details["Resource Name"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    details["Billable"] = (
        details["Billable"]
        .fillna("Unknown")
        .astype(str)
        .str.strip()
    )

    details["Product"] = (
        details["Product"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    details = details[
        details["Resource Name"].ne("")
    ].reset_index(drop=True)

    summary = (
        details.groupby("Billable", dropna=False)
        ["Resource Name"]
        .nunique()
        .reset_index(name="Resources")
    )

    summary = summary.rename(
        columns={"Billable": "Billability"}
    )

    summary = summary.sort_values(
        "Resources",
        ascending=False
    ).reset_index(drop=True)

    return summary, details
