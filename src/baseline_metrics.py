"""Baseline metrics dashboard for CCC and Concourse workbooks."""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
from openpyxl import load_workbook

from common.charts import create_activity_line_chart
from common.excel import require_workbook, workbook_token
from common.styles import inject_css, inject_css_rules

_EXCLUDED_ACTIVITIES = frozenset({"total"})
_ACTIVITY_HEADERS = frozenset({"activity", "activities", "category", "catagory"})
_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MONTH_ABBREVIATIONS = (
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "oct", "nov", "dec",
)
_CHART_ACCENTS = ("#087f8c", "#d96c38", "#087f8c", "#d96c38", "#087f8c", "#d96c38", "#087f8c")
_SELECTED_PORTFOLIO_KEY = "baseline_selected_portfolio"
_SELECTED_PRODUCT_KEY = "baseline_selected_product_sheet"


def load_baseline_products(file_path: str) -> tuple[str, ...]:
    """List non-empty, visible worksheets in a portfolio workbook."""
    path = require_workbook(file_path, "Baseline metrics workbook not found: {path}")
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        products = []
        for sheet in workbook.worksheets:
            if sheet.sheet_state != "visible":
                continue
            if any(value is not None for row in sheet.iter_rows(values_only=True) for value in row):
                products.append(sheet.title)
        return tuple(products)
    finally:
        workbook.close()


def load_baseline_data(file_path: str, product_sheet: str) -> pd.DataFrame:
    """Read one visible workbook sheet as a monthly activity table or a metrics table."""
    path = require_workbook(file_path, "Baseline metrics workbook not found: {path}")
    resolved, mtime_ns, size = workbook_token(path)
    return _read_baseline_data_cached(resolved, mtime_ns, size, product_sheet)[0]


def _is_month_column(value: object) -> bool:
    label = str(value).strip().casefold()
    return any(label.startswith(month) for month in _MONTH_NAMES) or any(
        re.match(rf"^{month}(?:\b|[^a-z])", label) for month in _MONTH_ABBREVIATIONS
    )


@st.cache_data(show_spinner=False, ttl="30m", max_entries=32)
def _read_baseline_data_cached(
    file_path: str, mtime_ns: int, size: int, product_sheet: str
) -> tuple[pd.DataFrame, tuple[str, ...]]:
    del mtime_ns, size
    raw = pd.read_excel(file_path, sheet_name=product_sheet, header=None, engine="openpyxl")
    header_row = None
    for row_index, row in raw.iterrows():
        labels = {str(value).strip().casefold() for value in row if pd.notna(value)}
        if labels & _ACTIVITY_HEADERS or "sla metric" in labels or "kpi name" in labels:
            header_row = row_index
            break
    if header_row is None:
        raise ValueError(f"Could not find a metrics table header in sheet '{product_sheet}'.")

    frame = pd.read_excel(
        file_path, sheet_name=product_sheet, header=header_row, engine="openpyxl"
    )
    frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all").copy()
    frame.columns = [str(column).strip() for column in frame.columns]

    activity_column = next(
        (column for column in frame.columns if column.casefold() in _ACTIVITY_HEADERS),
        None,
    )
    month_columns = tuple(column for column in frame.columns if _is_month_column(column))
    if activity_column is None or not month_columns:
        return frame.reset_index(drop=True), ()

    frame = frame[[activity_column, *month_columns]].rename(columns={activity_column: "Activity"})
    frame = frame[frame["Activity"].notna()].copy()
    frame["Activity"] = frame["Activity"].astype(str).str.strip()
    for column in month_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.reset_index(drop=True), month_columns


def clean_baseline_data(raw: pd.DataFrame) -> pd.DataFrame:
    """Drop the sheet's Total summary row and rows with no monthly data."""
    if raw.empty or "Activity" not in raw.columns:
        return raw
    month_columns = [column for column in raw.columns if column != "Activity"]
    cleaned = raw[~raw["Activity"].str.strip().str.casefold().isin(_EXCLUDED_ACTIVITIES)].copy()
    cleaned = cleaned[cleaned[month_columns].notna().any(axis=1)]
    return cleaned.reset_index(drop=True)


def calculate_mom(previous: float | None, current: float | None) -> float | None:
    """Percent change from ``previous`` to ``current``; ``None`` when it can't be computed safely."""
    if previous is None or current is None or pd.isna(previous) or pd.isna(current):
        return None
    if previous == 0:
        return None
    return (current - previous) / previous * 100


def _format_value(value: object) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{int(round(float(value))):,}"


def _format_mom(mom: float | None) -> tuple[str, str]:
    """Return (label, css_class) for a MoM percentage, safe for missing/zero baselines."""
    if mom is None:
        return "\u2013 N/A", "neutral"
    if abs(mom) < 0.05:
        return "\u2013 0.0% MoM", "neutral"
    if mom > 0:
        return f"\u25b2 +{mom:.1f}% MoM", "positive"
    return f"\u25bc {mom:.1f}% MoM", "negative"


def _render_chart_card(
    index: int, activity_name: str, months: list[str], values: list[float | None], accent: str
) -> None:
    latest_value = values[-1]
    mom = calculate_mom(values[-2] if len(values) > 1 else None, latest_value)
    mom_label, mom_class = _format_mom(mom)
    with st.container(key=f"baseline-chart-{index}", border=True):
        st.markdown(
            f"<div class='baseline-accent-tick' style='background:{accent}'></div>"
            f"<div class='baseline-chart-title'>{escape(activity_name)}</div>"
            "<div class='baseline-chart-meta'>"
            f"<span class='baseline-chart-value'>{_format_value(latest_value)}</span>"
            f"<span class='baseline-mom {mom_class}'>{escape(mom_label)}</span>"
            "</div>",
            unsafe_allow_html=True,
        )
        figure = create_activity_line_chart(activity_name, months, values, accent=accent)
        st.plotly_chart(figure, config={"displayModeBar": False}, key=f"baseline-plot-{index}")


def _select_baseline_product(product_sheet: str | None) -> None:
    st.session_state[_SELECTED_PRODUCT_KEY] = product_sheet


def _render_product_picker(products: tuple[str, ...]) -> None:
    product_color_rules = "\n".join(
        f".st-key-baseline-product-option-{index} {{ --baseline-product-hue: {360 * index / len(products):.2f}deg; }}"
        for index in range(len(products))
    )
    inject_css_rules(product_color_rules)

    for start in range(0, len(products), 4):
        product_row = products[start : start + 4]
        columns = st.columns(4, gap="medium")
        for column, (product_index, product) in zip(columns, enumerate(product_row, start=start)):
            with column:
                with st.container(key=f"baseline-product-option-{product_index}"):
                    st.button(
                        product,
                        key=f"baseline-select-{product}",
                        width="stretch",
                        on_click=_select_baseline_product,
                        args=(product,),
                    )


def render_baseline_metrics(ccc_file_path: str, concourse_file_path: str) -> None:
    """Show CCC and Concourse baseline workbooks as portfolio and sheet choices."""
    inject_css("baseline_metrics.css")
    portfolio = st.selectbox("Portfolio", ("CCC", "Concourse"), key=_SELECTED_PORTFOLIO_KEY)
    file_path = {"CCC": ccc_file_path, "Concourse": concourse_file_path}[portfolio]
    products = load_baseline_products(file_path)
    if not products:
        st.info(f"No metric sheets were found in the {portfolio} workbook.")
        return

    selected_product = st.session_state.get(_SELECTED_PRODUCT_KEY)
    if selected_product not in products:
        selected_product = None
        st.session_state[_SELECTED_PRODUCT_KEY] = None

    if selected_product is None:
        st.markdown(
            "<div class='baseline-header'>"
            "<h1 class='baseline-title'>BASELINE METRICS</h1>"
            "<p class='baseline-subtitle'>Select a product or metrics sheet to view baseline performance</p>"
            "</div>",
            unsafe_allow_html=True,
        )
        _render_product_picker(products)
        return

    st.button(
        "All products",
        key="baseline-all-products",
        on_click=_select_baseline_product,
        args=(None,),
    )
    raw, month_columns = _read_baseline_data_cached(
        *workbook_token(Path(file_path)), selected_product
    )
    subtitle = (
        f"Monthly Activity Overview | {month_columns[0]} – {month_columns[-1]}"
        if month_columns
        else "Baseline metrics"
    )
    st.markdown(
        "<div class='baseline-header'>"
        f"<h1 class='baseline-title'>{escape(selected_product.upper())} — {escape(portfolio.upper())} BASELINE METRICS</h1>"
        f"<p class='baseline-subtitle'>{escape(subtitle)}</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    if not month_columns:
        if raw.empty:
            st.info(f"No baseline metrics were found for {selected_product}.")
            return
        st.dataframe(raw, width="stretch", hide_index=True)
        return

    if len(month_columns) < 2:
        st.error(f"The '{selected_product}' sheet needs at least two month columns.")
        return

    clean = clean_baseline_data(raw)
    if clean.empty:
        st.info(f"No activity data was found for {selected_product}.")
        return

    st.markdown("<h2 class='baseline-section-heading'>Activity Trends</h2>", unsafe_allow_html=True)
    activities = clean["Activity"].tolist()
    for start in range(0, len(activities), 2):
        row_activities = activities[start : start + 2]
        columns = st.columns(2, gap="medium")
        for offset, (column, activity_name) in enumerate(zip(columns, row_activities)):
            chart_index = start + offset
            row = clean.loc[clean["Activity"] == activity_name].iloc[0]
            values = [None if pd.isna(row[month]) else float(row[month]) for month in month_columns]
            accent = _CHART_ACCENTS[chart_index % len(_CHART_ACCENTS)]
            with column:
                _render_chart_card(chart_index, activity_name, month_columns, values, accent)
