"""Team structure page: leadership, headline metrics, and the product browser."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from common.styles import inject_css
from navigation import select_section
from team_data import (
    PORTFOLIO_GROUPS,
    build_team_metrics,
    count_by_location,
    email_display_name,
    get_governance_members,
    get_leadership_hierarchy,
    get_portfolio_members,
    get_portfolio_team,
    get_products,
    get_sub_products,
    load_team_structure_data,
)

_SELECTED_PORTFOLIO_KEY = "team_active_portfolio"
_SELECTED_PRODUCT_KEY = "team_active_product"
_SELECTED_SUB_PRODUCT_KEY = "team_active_sub_product"
_SELECTED_TEAM_DETAIL_KEY = "team_active_detail"
_SHOW_XID_KEY = "team_show_xid"
_METRIC_ICONS = (
    ":material/groups:",
    ":material/power:",
    ":material/flight:",
    ":material/verified_user:",
    ":material/support_agent:",
    ":material/groups:",
    ":material/person:",
)
_PORTFOLIO_ICONS = {
    PORTFOLIO_GROUPS[0]: ":material/account_tree:",
    PORTFOLIO_GROUPS[1]: ":material/trophy:",
    PORTFOLIO_GROUPS[2]: ":material/deployed_code:",
}


def _card_class(role: str) -> str:
    role_key = role.casefold()
    if "lead onsite" in role_key:
        return "lead-onsite"
    if "lead offshore" in role_key:
        return "lead-offshore"
    return "team-member"


def _is_rebadge(resource: pd.Series) -> bool:
    return resource["Vendor"].casefold() == "rebadge"


def _display_name_html(resource: pd.Series) -> str:
    name = escape(email_display_name(resource["Qentelli Mail ID"], resource["Resource Name"]))
    xid_html = ""
    if st.session_state.get(_SHOW_XID_KEY, True):
        xid = escape(resource["XID"].strip() or "NA")
        xid_html = f' <span class="team-xid">({xid})</span>'
    rebadge_label = " - Rebadge" if _is_rebadge(resource) else ""
    return f"{name}{xid_html}{rebadge_label}"


def _consultant_tag(resource: pd.Series) -> str:
    if not resource["Is Consultant"]:
        return ""
    return "<span class='consultant-tag'>Q Consultant</span>"


def _render_dashboard_header() -> None:
    with st.container(key="team-topbar"):
        home_column, brand_column = st.columns(
            [1.05, 8],
            gap="small",
            vertical_alignment="center",
        )
        with home_column:
            st.button(
                "Home",
                key="team_header_home",
                icon=":material/home:",
                type="primary",
                width="stretch",
                on_click=select_section,
                args=(None,),
            )
        with brand_column:
            st.markdown(
                """
                <div class="team-brand">
                    <svg class="team-brand-mark" viewBox="0 0 40 40" aria-hidden="true">
                        <path d="M20 2 36 11 20 20 4 11Z" fill="#35d8ff"/>
                        <path d="M4 14 20 23 20 38 4 29Z" fill="#1683ee"/>
                        <path d="M36 14 20 23 20 38 36 29Z" fill="#58b9ff"/>
                    </svg>
                    <span class="team-brand-divider"></span>
                    <div class="team-brand-copy">
                        <strong>Product Delivery Structure</strong>
                        <span>Overall workforce overview and C&amp;C leadership.</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_team_sidebar(
    frame: pd.DataFrame,
    selected_group: str | None,
    selected_product: str,
    selected_sub_product: str,
) -> None:
    with st.container(key="team-left-rail"):
        with st.container(key="team-portfolio-heading"):
            st.markdown("**Portfolio**")
        for group in PORTFOLIO_GROUPS:
            st.button(
                group,
                key=f"team_sidebar_portfolio_{group}",
                icon=_PORTFOLIO_ICONS[group],
                type="primary" if selected_group == group else "secondary",
                width="stretch",
                wrap=True,
                on_click=_select_team_portfolio,
                args=(group,),
            )
            if group == selected_group:
                products = get_products(get_portfolio_team(frame, group))
                with st.container(key="team-sidebar-products", gap="small"):
                    for product in products:
                        st.button(
                            product,
                            key=f"team_sidebar_product_{product}",
                            type="primary" if selected_product == product else "secondary",
                            width="stretch",
                            on_click=_select_team_product,
                            args=(product,),
                        )
                        if group == PORTFOLIO_GROUPS[1] and product == selected_product:
                            product_team = get_portfolio_team(frame, group)
                            sub_products = get_sub_products(product_team, product)
                            if sub_products:
                                with st.container(key="team-sidebar-sub-products", gap="small"):
                                    for sub_product in sub_products:
                                        st.button(
                                            sub_product,
                                            key=f"team_sidebar_sub_product_{product}_{sub_product}",
                                            type="primary" if selected_sub_product == sub_product else "secondary",
                                            width="stretch",
                                            on_click=_select_team_sub_product,
                                            args=(sub_product,),
                                        )
                            else:
                                st.caption("No sub-products listed.")


def render_team_member_card(resource: pd.Series) -> None:
    st.markdown(_team_member_card_html(resource), unsafe_allow_html=True)


def _team_member_card_html(resource: pd.Series) -> str:
    card_class = _card_class(resource["Role"])
    card_class += (
        " onsite-member"
        if resource["Location Normalized"] == "Onsite"
        else " offshore-member"
    )
    if _is_rebadge(resource):
        card_class += " rebadge-member"
    return (
        f'<div class="team-card {card_class}">'
        f'<div class="team-card-name">{_display_name_html(resource)}</div>'
        f"{_consultant_tag(resource)}</div>"
    )


def render_lead_card(resource: pd.Series) -> None:
    st.markdown(_lead_card_html(resource), unsafe_allow_html=True)


def _lead_card_html(resource: pd.Series) -> str:
    return (
        f'<div class="lead-card {_card_class(resource["Role"])}">'
        f'<div class="lead-heading"><div class="lead-name">{_display_name_html(resource)}</div>'
        f"{_consultant_tag(resource)}</div>"
        f'<div class="lead-role">{escape(resource["Role"])}</div></div>'
    )


def _leadership_node_html(node: dict, depth: int = 1) -> str:
    tier = min(depth, 4)
    children = "".join(_leadership_node_html(child, depth + 1) for child in node["children"])
    child_group = (
        f"<div class='leader-connector'></div><div class='leader-peer-row'>{children}</div>"
        if children
        else ""
    )
    return (
        "<div class='leader-branch'>"
        f"<div class='leader-bar leader-tier-{tier}'>{escape(node['name'])}</div>"
        f"{child_group}</div>"
    )


def render_governance_section(
    governance: pd.DataFrame,
    selected_group: str | None = None,
) -> None:
    hierarchy = get_leadership_hierarchy(governance)
    heading = (
        f"{escape(selected_group)} Leadership"
        if selected_group
        else "Leadership"
    )
    st.markdown(
        "<div class='governance-card'><div class='governance-heading'>"
        f"{heading}</div>"
        "<div class='leader-tree'>" + _leadership_node_html(hierarchy) + "</div></div>"
        "<div class='leadership-gap'></div>",
        unsafe_allow_html=True,
    )


def render_product_summary(frame: pd.DataFrame, selected_group: str | None = None) -> None:
    metric_frame = (
        get_portfolio_members(frame, selected_group)
        if selected_group in PORTFOLIO_GROUPS
        else frame
    )
    metrics = build_team_metrics(metric_frame)
    with st.container(key="product-summary", border=True):
        metric_columns = st.columns(len(metrics), gap="small")
        for column, (label, value), icon in zip(metric_columns, metrics, _METRIC_ICONS):
            with column:
                st.metric(f"{icon} {label}", value, border=True)


def _location_team_cards_html(product_frame: pd.DataFrame, location: str) -> str:
    team = product_frame[product_frame["Location Normalized"].eq(location)]
    leads = team[
        team["Role"].str.casefold().str.contains(f"lead {location.casefold()}")
    ]
    members = team[~team.index.isin(leads.index)]
    if team.empty:
        return f"<div class='team-roster-empty'>No {escape(location)} resources.</div>"
    cards = [_lead_card_html(resource) for _, resource in leads.iterrows()]
    cards.extend(_team_member_card_html(resource) for _, resource in members.iterrows())
    return "<div class='team-resource-list'>" + "".join(cards) + "</div>"


def _select_team_product(product: str) -> None:
    st.session_state[_SELECTED_PRODUCT_KEY] = product
    st.session_state.pop(_SELECTED_SUB_PRODUCT_KEY, None)
    st.session_state[_SELECTED_TEAM_DETAIL_KEY] = product


def _select_team_sub_product(sub_product: str) -> None:
    st.session_state[_SELECTED_SUB_PRODUCT_KEY] = sub_product
    st.session_state[_SELECTED_TEAM_DETAIL_KEY] = sub_product


def _select_team_portfolio(group: str) -> None:
    selected_group = st.session_state.get(_SELECTED_PORTFOLIO_KEY)
    st.session_state[_SELECTED_PORTFOLIO_KEY] = None if selected_group == group else group
    st.session_state.pop(_SELECTED_PRODUCT_KEY, None)
    st.session_state.pop(_SELECTED_SUB_PRODUCT_KEY, None)
    st.session_state.pop(_SELECTED_TEAM_DETAIL_KEY, None)


def _render_product_detail(selected_product: str, product_frame: pd.DataFrame) -> None:
    onsite_count, offshore_count = count_by_location(product_frame)
    st.markdown(
        f"""
        <div class="selected-product-panel">
            <div class="selected-product-name">{escape(selected_product)}</div>
            <div class="selected-product-stats">
                <div class="selected-product-stat">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5s-3 1.34-3 3 1.34 3 3 3ZM8 11c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5 5 6.34 5 8s1.34 3 3 3Zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5C15 14.17 10.33 13 8 13Zm8.01.01c-.29 0-.62.02-.97.05 1.16.84 1.96 1.96 1.96 3.44V19h6v-2.5c0-2.33-4.66-3.49-6.99-3.49Z"/></svg>
                    <strong>{onsite_count}</strong><span>Onsite resources</span>
                </div>
                <div class="selected-product-stat">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm6.92 9h-3.01a15.7 15.7 0 0 0-1.28-5.3A8.03 8.03 0 0 1 18.92 11ZM12 4c.83 1.2 1.46 3.14 1.76 7h-3.52c.3-3.86.93-5.8 1.76-7ZM9.37 5.7A15.7 15.7 0 0 0 8.09 11H5.08a8.03 8.03 0 0 1 4.29-5.3ZM5.08 13h3.01c.14 1.97.57 3.8 1.28 5.3A8.03 8.03 0 0 1 5.08 13ZM12 20c-.83-1.2-1.46-3.14-1.76-7h3.52c-.3 3.86-.93 5.8-1.76 7Zm2.63-1.7a15.7 15.7 0 0 0 1.28-5.3h3.01a8.03 8.03 0 0 1-4.29 5.3Z"/></svg>
                    <strong>{offshore_count}</strong><span>Offshore resources</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    lead_values = product_frame.get(
        "Lead",
        pd.Series("", index=product_frame.index, dtype="object"),
    ).fillna("").astype(str).str.strip()
    lead_values = lead_values.where(lead_values.ne(""), "Unassigned")
    grouped_frame = product_frame.assign(_dashboard_lead=lead_values)
    lead_names = sorted(
        grouped_frame["_dashboard_lead"].unique(),
        key=lambda name: (name == "Unassigned", name.casefold()),
    )
    roster = [
        "<div class='team-roster-heading'>Lead</div>",
        "<div class='team-roster-heading onsite-heading'>OnSite Team</div>",
        "<div class='team-roster-heading offshore-heading'>OffShore Team</div>",
    ]
    for lead_name in lead_names:
        lead_team = grouped_frame[grouped_frame["_dashboard_lead"].eq(lead_name)]
        roster.extend(
            [
                f"<div class='team-roster-lead'>{escape(lead_name)}</div>",
                f"<div class='team-roster-team'>{_location_team_cards_html(lead_team, 'Onsite')}</div>",
                f"<div class='team-roster-team'>{_location_team_cards_html(lead_team, 'Offshore')}</div>",
            ]
        )
    st.html(
        "<div class='team-roster-scroll'><div class='team-roster-grid'>"
        + "".join(roster)
        + "</div></div>",
    )


def render_team_structure(ccc_file_path: str, other_file_path: str) -> None:
    inject_css("team.css")
    frame = load_team_structure_data(ccc_file_path, other_file_path)
    selected_group: str | None = st.session_state.setdefault(_SELECTED_PORTFOLIO_KEY, None)
    if selected_group in PORTFOLIO_GROUPS:
        product_team = get_portfolio_team(frame, selected_group)
        products = get_products(product_team)
        selected_product = st.session_state.get(_SELECTED_PRODUCT_KEY, "")
        if selected_product not in products:
            selected_product = ""
            st.session_state.pop(_SELECTED_PRODUCT_KEY, None)
    else:
        product_team = frame.iloc[0:0].copy()
        products = []
        selected_product = ""

    with st.container(key="team-dashboard", gap="small"):
        _render_dashboard_header()
        sidebar_column, main_column = st.columns([1.05, 5], gap="small")
        with sidebar_column:
            _render_team_sidebar(
                frame,
                selected_group,
                selected_product,
                st.session_state.get(_SELECTED_SUB_PRODUCT_KEY, ""),
            )
        with main_column:
            title_column, toggle_column = st.columns([4, 1.2], vertical_alignment="center", wrap=False)
            with title_column:
                st.markdown("<h1 class='page-title'>Team Structure</h1>", unsafe_allow_html=True)
            with toggle_column:
                st.toggle("Show XID", value=True, key=_SHOW_XID_KEY)
            st.markdown("<div class='product-divider'></div>", unsafe_allow_html=True)

            render_product_summary(frame, selected_group)
            render_governance_section(get_governance_members(frame), selected_group)
            if selected_group not in PORTFOLIO_GROUPS:
                st.info("Select a portfolio on the left to expand its product teams.")
                return
            if not products:
                st.info(f"No product teams found for {selected_group}.")
                return

            selected_detail = st.session_state.get(_SELECTED_TEAM_DETAIL_KEY)
            sub_products = (
                get_sub_products(product_team, selected_product)
                if selected_group == PORTFOLIO_GROUPS[1]
                else []
            )
            detail_frame = None
            detail_title = ""
            if selected_detail == selected_product and not sub_products:
                detail_frame = product_team[product_team["Product"].eq(selected_product)].copy()
                detail_title = selected_product
            elif selected_group == PORTFOLIO_GROUPS[1] and selected_detail in sub_products:
                detail_frame = product_team[
                    product_team["Product"].eq(selected_product)
                    & product_team["Sub- Product"].eq(selected_detail)
                ].copy()
                detail_title = f"{selected_product} / {selected_detail}"
            if detail_frame is not None:
                _render_product_detail(detail_title, detail_frame)
