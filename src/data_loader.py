"""Load billability data from the CCC Resources workbook."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from common.excel import CACHE_TTL, require_workbook, workbook_token, read_resource_list


def build_billability_summary(
    file_path: str,
    group_by: str = "Billability"
) -> tuple[pd.DataFrame, pd.DataFrame]:

    del group_by
    path = require_workbook(file_path, "Resources workbook not found: {path}")
    return _billability_summary(*workbook_token(path))


@st.cache_data(
    show_spinner=False,
    ttl=CACHE_TTL,
    max_entries=8
)
def _billability_summary(
    file_path: str,
    mtime_ns: int,
    size: int
) -> tuple[pd.DataFrame, pd.DataFrame]:

    del mtime_ns, size
    frame = read_resource_list(file_path)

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
            f"Missing Resource List columns: {', '.join(missing)}"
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
