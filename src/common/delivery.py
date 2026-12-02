"""Shared display labels and styles for the delivery views."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from common.styles import inject_css
from common.styles import dialog_table_height

DELIVERY_DISPLAY_COLUMNS = {"Team": "Product", "Activity / Project": "Release", "Progress (Source)": "Progress"}


def render_delivery_styles() -> None:
    inject_css("delivery.css")


def render_delivery_table(
    table: pd.DataFrame,
    alt: str,
    cell_styles: pd.DataFrame | None = None,
) -> None:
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
    ])
    if cell_styles is not None:
        styled_table = styled_table.apply(lambda _: cell_styles, axis=None)
    st.table(
        styled_table,
        border="horizontal",
        hide_index=True,
        width="stretch",
        height=dialog_table_height(len(table)),
        alt=alt,
    )
