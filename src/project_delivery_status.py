"""Portfolio and team delivery activities from the product status workbook."""

from __future__ import annotations

from html import escape
from numbers import Real

import pandas as pd
import streamlit as st

from common.delivery import DELIVERY_DISPLAY_COLUMNS, render_delivery_styles
from common.excel import CACHE_TTL, DATA_ERRORS, read_sheet, require_workbook, workbook_token
from common.styles import dialog_table_height, inject_css
from common.text import display_portfolio_name
from navigation import DELIVERY_VIEW_STATE
from risks import render_risks

SHEETS = ("CCC", "Concourse")
REQUIRED_COLUMNS = (
    "Portfolio", "Team", "Activity / Project", "Progress (Source)",
    "Status (Source)", "Lead Confirms Risk? (Yes/No)",
)
PORTFOLIOS = ("C&C", "C360 and Other Products", "Concourse")
PORTFOLIO_STATE = "delivery_selected_portfolio"
ACTIVE_RELEASE_DETAILS_STATE = "delivery_active_release_details"


def format_progress(value: object) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, Real) and not isinstance(value, bool):
        percentage = value * 100 if 0 <= value <= 1 else value
        return f"{percentage:.12g}%"
    return str(value).strip()


def load_delivery_activities(file_path: str) -> pd.DataFrame:
    path = require_workbook(file_path, "Product status workbook not found: {path}")
    return _load_delivery_activities(*workbook_token(path))


@st.cache_data(show_spinner=False, ttl=CACHE_TTL, max_entries=8)
def _load_delivery_activities(file_path: str, mtime_ns: int, size: int) -> pd.DataFrame:
    del mtime_ns, size
    sheets = []
    for sheet_name in SHEETS:
        frame = read_sheet(file_path, sheet_name).dropna(how="all")
        missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
        if missing:
            raise ValueError(f"Sheet '{sheet_name}' is missing required columns: {', '.join(missing)}.")
        frame = frame.loc[:, list(REQUIRED_COLUMNS)].copy()
        frame["Progress (Source)"] = frame["Progress (Source)"].map(format_progress)
        for column in REQUIRED_COLUMNS:
            frame[column] = frame[column].fillna("").astype(str).str.strip()
        sheets.append(frame)
    return pd.concat(sheets, ignore_index=True)


def select_portfolio(frame: pd.DataFrame, portfolio: str) -> pd.DataFrame:
    values = frame["Portfolio"].str.casefold()
    if portfolio == PORTFOLIOS[0]:
        return frame.loc[values.eq("ccc")]
    if portfolio == PORTFOLIOS[1]:
        return frame.loc[~values.isin(("ccc", "concourse"))]
    if portfolio == PORTFOLIOS[2]:
        return frame.loc[values.eq("concourse")]
    raise ValueError(f"Unknown portfolio tab: {portfolio}")


def prepare_display(frame: pd.DataFrame) -> pd.DataFrame:
    display = frame.copy()
    for column in REQUIRED_COLUMNS:
        display[column] = display[column].replace("", "Not available")
    display["Portfolio"] = display["Portfolio"].map(display_portfolio_name)
    return display.reset_index(drop=True)


def render_activity_table(frame: pd.DataFrame) -> None:
    display = prepare_display(frame)
    risk_rows = display["Lead Confirms Risk? (Yes/No)"].str.casefold().eq("yes")
    table = display.loc[:, ["Team", "Activity / Project", "Progress (Source)"]].rename(columns=DELIVERY_DISPLAY_COLUMNS)
    styles = pd.DataFrame("", index=table.index, columns=table.columns)
    styles.loc[risk_rows, :] = "background-color: #fbe5e5; color: #a00000"
    styled_table = table.style.set_table_styles([
        {
            "selector": "table",
            "props": [
                ("border-collapse", "collapse"),
                ("font-family", "'DM Sans', sans-serif"),
                ("font-size", "0.75rem"),
                ("width", "100%"),
            ],
        },
        {
            "selector": "thead th",
            "props": [
                ("border-bottom", "1px solid #e8e8e8"),
                ("color", "#12263f"),
                ("font-size", "0.82rem"),
                ("font-weight", "700"),
                ("padding", "0.25rem 0.5rem 0.35rem"),
                ("text-align", "left"),
            ],
        },
        {
            "selector": "tbody td",
            "props": [
                ("border-bottom", "1px solid #eeeeee"),
                ("color", "#17212b"),
                ("font-size", "0.75rem"),
                ("padding", "0.25rem 0.5rem"),
            ],
        },
    ]).apply(lambda _: styles, axis=None)
    st.table(
        styled_table,
        border="horizontal",
        hide_index=True,
        width="stretch",
        height=dialog_table_height(len(table)),
        alt="Product release activities and progress with confirmed-risk highlighting",
    )


def summarize_products(frame: pd.DataFrame) -> pd.DataFrame:
    display = prepare_display(frame)
    team_keys = display["Team"].str.casefold()
    rows = []
    for _, activities in display.groupby(team_keys, sort=False):
        risks = activities["Lead Confirms Risk? (Yes/No)"].str.casefold().eq("yes").sum()
        rows.append({
            "Product": activities["Team"].iloc[0],
            "Releases": len(activities),
            "Risks": int(risks),
            "Risk indicator": "ⓘ Risk identified" if risks else "✓ No risks",
        })
    return pd.DataFrame(rows)


def _toggle_activity_details(portfolio: str, product: str | None) -> None:
    selection = (portfolio, product)
    if st.session_state.get(ACTIVE_RELEASE_DETAILS_STATE) == selection:
        st.session_state[ACTIVE_RELEASE_DETAILS_STATE] = None
    else:
        st.session_state[ACTIVE_RELEASE_DETAILS_STATE] = selection


def render_activity_details(title: str, frame: pd.DataFrame) -> None:
    st.markdown(
        "<div class='release-details-heading'>"
        f"<span class='release-details-title'>{escape(title)} - Release Activities</span>"
        "<span class='release-details-note'>- Confirmed risks are highlighted in red.</span>"
        "</div>",
        unsafe_allow_html=True,
    )
    render_activity_table(frame)


def render_product_table(frame: pd.DataFrame, tab_index: int, portfolio: str) -> None:
    products = summarize_products(frame)
    if products.empty:
        st.info("No activities found for this portfolio.")
        return

    st.markdown(
        "<div class='delivery-release-hint'>Click on the Product for release details.</div>",
        unsafe_allow_html=True,
    )
    display = prepare_display(frame)
    activities = frame.reset_index(drop=True)
    with st.container(key="delivery-product-table", border=True):
        with st.container(key="delivery-product-header"):
            header_columns = st.columns([3.2, 1.1, 0.9, 2.5], gap="small", wrap=False)
            for column, heading, alignment in zip(
                header_columns,
                ("Product", "Releases", "Risks", "Risk indicator"),
                ("left", "center", "center", "center"),
            ):
                with column:
                    if heading:
                        st.markdown(f"**{heading}**", text_alignment=alignment)

        for index, row in products.iterrows():
            product = str(row["Product"])
            releases = int(row["Releases"])
            risks = int(row["Risks"])
            matching = display["Team"].str.casefold().eq(product.casefold())
            product_activities = activities.loc[matching]
            with st.container(key=f"delivery-product-row-{tab_index}-{index}"):
                columns = st.columns(
                    [3.2, 1.1, 0.9, 2.5],
                    gap="small",
                    wrap=False,
                    vertical_alignment="center",
                )
                with columns[0]:
                    if st.button(
                        product,
                        key=f"delivery_details_{tab_index}_{index}",
                        type="tertiary",
                        width="content",
                    ):
                        _toggle_activity_details(portfolio, product)
                with columns[1]:
                    st.markdown(str(releases), text_alignment="center")
                with columns[2]:
                    st.markdown(
                        f":red[{risks}]" if risks else f":green[{risks}]",
                        text_alignment="center",
                    )
                with columns[3]:
                    indicator = (
                        ":red[:material/error_outline:] Risk identified"
                        if risks
                        else ":green[:material/check_circle:] No risks"
                    )
                    st.markdown(indicator, text_alignment="center")
            if st.session_state.get(ACTIVE_RELEASE_DETAILS_STATE) == (portfolio, product):
                with st.container(key=f"delivery-product-details-{tab_index}-{index}", border=True):
                    render_activity_details(product, product_activities)


def render_active_releases(file_path: str) -> None:
    with st.container(key="delivery-page", border=True):
        selected = st.session_state.get(PORTFOLIO_STATE, PORTFOLIOS[0])
        if selected == "CCC":
            selected = PORTFOLIOS[0]
        if selected not in PORTFOLIOS:
            selected = PORTFOLIOS[0]
        st.session_state[PORTFOLIO_STATE] = selected
        load_error = None
        try:
            activities = load_delivery_activities(file_path)
        except DATA_ERRORS as error:
            load_error = error

        if load_error is not None:
            st.error(str(load_error))
            return

        with st.container(key="delivery-portfolio-navigation"):
            selected = st.segmented_control(
                "Portfolio",
                options=PORTFOLIOS,
                key=PORTFOLIO_STATE,
                label_visibility="collapsed",
                required=True,
                width="stretch",
                wrap=True,
            )
        index = PORTFOLIOS.index(selected)
        portfolio_frame = select_portfolio(activities, selected)
        details_selection = st.session_state.get(ACTIVE_RELEASE_DETAILS_STATE)
        if (
            isinstance(details_selection, tuple)
            and len(details_selection) == 2
            and details_selection[0] != selected
        ):
            st.session_state[ACTIVE_RELEASE_DETAILS_STATE] = None

        product_table = summarize_products(portfolio_frame)
        risk_total = int(portfolio_frame["Lead Confirms Risk? (Yes/No)"].str.casefold().eq("yes").sum())
        summary_row_columns = st.columns(
            [3, 2.5] if not portfolio_frame.empty else [1],
            gap="medium",
            vertical_alignment="center",
        )
        with summary_row_columns[0]:
            with st.container(key="delivery-summary"):
                summary_columns = st.columns(3, gap="small")
                for column, (key, label, value) in zip(summary_columns, (
                    ("products", "Total products", len(product_table)),
                    ("releases", "Total releases", len(portfolio_frame)),
                    ("risks", "Total risks", risk_total),
                )):
                    with column:
                        with st.container(key=f"delivery-total-{key}"):
                            st.metric(label, value)

        if not portfolio_frame.empty:
            with summary_row_columns[1]:
                with st.container(
                    key="delivery-summary-actions",
                    horizontal=True,
                    horizontal_alignment="right",
                    vertical_alignment="center",
                    gap="small",
                    wrap=True,
                ):
                    if st.button(
                        f"View all releases ({len(portfolio_frame)})",
                        key=f"delivery_view_all_{index}",
                        icon=":material/list_alt:",
                        type="primary",
                        width="content",
                    ):
                        _toggle_activity_details(selected, None)
                    display = prepare_display(portfolio_frame)
                    st.download_button(
                        "Download CSV",
                        data=display.rename(columns=DELIVERY_DISPLAY_COLUMNS).to_csv(index=False).encode("utf-8"),
                        file_name=f"releases_{index + 1}.csv",
                        mime="text/csv",
                        key=f"delivery_download_{index}",
                        icon=":material/download:",
                        on_click="ignore",
                        width="content",
                    )

        render_product_table(portfolio_frame, index, selected)
        if st.session_state.get(ACTIVE_RELEASE_DETAILS_STATE) == (selected, None):
            with st.container(key=f"delivery-all-release-details-{index}", border=True):
                render_activity_details(selected, portfolio_frame)


def _select_portfolio(portfolio: str) -> None:
    st.session_state[PORTFOLIO_STATE] = portfolio


def render_project_delivery_status(file_path: str) -> None:
    inject_css("summary_cards.css")
    render_delivery_styles()
    selected = st.session_state.get(DELIVERY_VIEW_STATE)
    with st.container(key="delivery-navigation"):
        sections = ("Active Releases", "Risks", "Governance")
        for column, section in zip(st.columns(3), sections):
            with column, st.container(key=f"delivery-nav-{section.lower().replace(' ', '-')}"):
                st.button(
                    section,
                    key=f"delivery_section_{section}",
                    type="primary" if selected == section else "secondary",
                    width="stretch",
                    on_click=_select_delivery_view,
                    args=(section,),
                )

    if selected == "Active Releases":
        render_active_releases(file_path)
    elif selected == "Risks":
        try:
            render_risks(file_path)
        except DATA_ERRORS as error:
            st.error(str(error))
    elif selected == "Governance":
        st.info("Governance details will be added later.")


def _select_delivery_view(section: str | None) -> None:
    st.session_state[ACTIVE_RELEASE_DETAILS_STATE] = None
    if st.session_state.get(DELIVERY_VIEW_STATE) == section:
        st.session_state[DELIVERY_VIEW_STATE] = None
        return
    st.session_state[DELIVERY_VIEW_STATE] = section
    if section == "Active Releases":
        st.session_state[PORTFOLIO_STATE] = PORTFOLIOS[0]
