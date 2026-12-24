"""Landing page, section selection, and shared page headers."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

import streamlit as st

from common.styles import inject_css
from config import APP_TITLE, BRAND_IMAGE_PATH, SWA_IMAGE_PATH

SECTIONS: tuple[str, ...] = (
    "Project Delivery Status",
    "Baseline Metrics",
    "Team Structure",
    "ORG Structure",
    "Attrition",
    "Offshore Team Skillset",
    "Certifications",
    "Quick Links",
    "Billability",
)

_SECTION_STATE = "dashboard_section"
DELIVERY_VIEW_STATE = "project_delivery_view"

_IMAGE_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


@lru_cache(maxsize=4)
def _image_data_uri(path: str) -> str:
    image_path = Path(path)
    mime = _IMAGE_MIME.get(image_path.suffix.lower(), "image/png")
    return f"data:{mime};base64,{base64.b64encode(image_path.read_bytes()).decode()}"


def _render_logo(path: Path, width: int) -> None:
    st.markdown(
        f'<img class="brand-logo" src="{_image_data_uri(str(path))}" width="{width}" alt="">',
        unsafe_allow_html=True,
    )


def ensure_session_state() -> None:
    st.session_state.setdefault(_SECTION_STATE, None)


def select_section(section: str | None) -> None:
    st.session_state[_SECTION_STATE] = section
    st.session_state.pop(DELIVERY_VIEW_STATE, None)


def current_section() -> str | None:
    ensure_session_state()
    section = st.session_state[_SECTION_STATE]
    return section if isinstance(section, str) else None


_NAV_ROWS: tuple[tuple[str, ...], ...] = (
    SECTIONS[:1],
    SECTIONS[1:5],
    SECTIONS[5:],
)

_SECTION_ICONS = {
    "Project Delivery Status": ":material/rocket_launch:",
    "Baseline Metrics": ":material/trending_up:",
    "Team Structure": ":material/groups:",
    "ORG Structure": ":material/account_tree:",
    "Attrition": ":material/person_remove:",
    "Offshore Team Skillset": ":material/psychology:",
    "Certifications": ":material/workspace_premium:",
    "Quick Links": ":material/link:",
    "Billability": ":material/payments:",
}


def render_landing() -> None:
    inject_css("landing.css")
    _render_page_header(APP_TITLE, "home", landing=True)

    with st.container(key="navigation-grid"):
        for row_index, row_sections in enumerate(_NAV_ROWS):
            if row_index:
                st.space(10)

            with st.container(key=f"nav-group-{row_index}"):
                grid_columns = st.columns(
                    3 if row_index == 0 else max(4, len(row_sections))
                )

                row_columns = (
                    grid_columns[1:2]
                    if row_index == 0
                    else grid_columns[:len(row_sections)]
                )

                for column, section in zip(row_columns, row_sections):
                    with column, st.container(
                        key=f"navigation-item-{SECTIONS.index(section)}"
                    ):
                        st.button(
                            section,
                            key=f"navigation_{section}",
                            icon=_SECTION_ICONS[section],
                            width="stretch",
                            on_click=select_section,
                            args=(section,),
                        )


def _render_page_header(
    title: str,
    section_key: str,
    landing: bool = False,
) -> None:

    with st.container(key=f"section-heading-{section_key}"):

        home_column, title_column, logo_column = st.columns(
            [1.3, 4, 1.3],
            vertical_alignment="center",
            wrap=False,
        )

        if landing:
            with home_column:
                if BRAND_IMAGE_PATH.is_file():
                    _render_logo(BRAND_IMAGE_PATH, 100)
        else:
            with home_column:
                st.button(
                    "Home",
                    key="return-home",
                    icon=":material/home:",
                    type="primary",
                    width="stretch",
                    on_click=select_section,
                    args=(None,),
                )

        with title_column:
            st.title(title)

        with logo_column:
            right_logo_path = (
                SWA_IMAGE_PATH if landing else BRAND_IMAGE_PATH
            )

            if right_logo_path.is_file():
                _render_logo(right_logo_path, 100 if landing else 90)


def render_section_header(selected_section: str) -> None:
    section_key = selected_section.casefold().replace(" ", "-")
    _render_page_header(selected_section, section_key)