"""JobHunter AI: local-first job search dashboard."""
from __future__ import annotations

import importlib

import streamlit as st

from config import APP_NAME, DB_PATH, NAV_ITEMS, PAGE_ICON, PUBLIC_DEMO_MODE, setup_page
from database import init_db, seed_demo_jobs, validate_public_demo_database
from pages import views as page_views
from matching import scoring as matching_scoring, sorting as matching_sorting


def main() -> None:
    setup_page()
    if PUBLIC_DEMO_MODE:
        try:
            if DB_PATH.name != "jobhunter_public_demo.db":
                raise ValueError("A dedicated public demo database is required.")
            validate_public_demo_database()
        except Exception:
            st.error("The fictional demo data failed its safety check. The app stopped to protect visitor data.", title="Demo unavailable")
            st.stop()
    elif DB_PATH.name == "jobhunter_public_demo.db":
        st.error("This is the protected public-demo database. Start the app with JOBHUNTER_PUBLIC_DEMO=1.", title="Demo mode required")
        st.stop()
    else:
        init_db()
        seed_demo_jobs()
    importlib.reload(matching_scoring)
    importlib.reload(matching_sorting)
    importlib.reload(page_views)

    st.markdown(
        """<style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
        :root{color-scheme:light;--ink:#1F2937;--heading:#111827;--muted:#475569;--accent:#6D28D9;--green:#5B21B6;--mint:#F3EEFF;--line:#E2DDF3;--paper:#FFFFFF;--card:#FFFFFF;}
        html,body,[class*="css"]{font-family:'DM Sans',sans-serif;color:var(--ink)!important;color-scheme:light}
        html,body,.stApp,[data-testid="stAppViewContainer"],[data-testid="stHeader"]{background:#F8F7FF!important;color:#1F2937!important;opacity:1!important}
        .block-container{max-width:1280px;padding-top:1.5rem;padding-bottom:3rem}
        h1,h2,h3,h4,h5,h6,[data-testid="stHeadingWithActionElements"]{font-family:'Manrope',sans-serif;letter-spacing:-.025em;color:#111827!important;opacity:1!important}
        h1{font-size:2.15rem!important} .eyebrow{font-size:.72rem;font-weight:700;letter-spacing:.12em;color:#5B21B6!important;text-transform:uppercase;opacity:1!important}
        p,li,label,small,summary,.stMarkdown,[data-testid="stMarkdownContainer"],[data-testid="stCaptionContainer"],.small-muted{color:#475569!important;opacity:1!important}
        .hero{background:linear-gradient(115deg,#EDE7FF,#F5F1FF 58%,#EAE6FF);color:#1F2937;padding:1.6rem 1.8rem;border-radius:18px;border:1px solid #CBD5E1;margin:.2rem 0 1.4rem}
        .hero h2,.hero p{color:#17133B!important}
        .job-card{background:#FFFFFF;border:1px solid #E2DDF3;border-radius:14px;padding:1.05rem 1.15rem;margin:.5rem 0 .7rem;box-shadow:0 2px 8px #0F172A12;color:#1F2937}
        .job-title{font:700 1.05rem 'Manrope',sans-serif;color:#111827!important}.job-meta{color:#475569!important;font-size:.9rem;margin:.25rem 0 .6rem}
        .pill{display:inline-block;padding:.22rem .58rem;margin:.12rem .18rem .12rem 0;border-radius:20px;background:#F3EEFF;color:#493477!important;font-size:.78rem;border:1px solid #D8CCF5}
        .demo-pill{background:#FFF4D6;color:#674400!important;border-color:#E4C56B}.score{color:#5B21B6!important;font-weight:700}.small-muted{color:#475569!important;font-size:.9rem}
        [data-testid="stSidebar"]{background:#F7F5FF!important;border-right:1px solid #E2DDF3}
        [data-testid="stSidebar"] *{opacity:1!important}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"], [data-testid="stSidebar"] [data-testid="stCaptionContainer"]{color:#475569!important}
        .nav-active{display:flex;align-items:center;gap:.5rem;box-sizing:border-box;width:100%;min-height:2.5rem;margin:.25rem 0;padding:.55rem .75rem;border-radius:9px;background:#6D28D9!important;color:#FFFFFF!important;-webkit-text-fill-color:#FFFFFF!important;border:1px solid #5521A8;font-weight:700}
        .nav-active *{color:#FFFFFF!important;-webkit-text-fill-color:#FFFFFF!important;opacity:1!important}
        [data-testid="stMetric"]{background:#FFFFFF!important;border:1px solid #E2DDF3;padding:.9rem 1rem;border-radius:13px;color:#1F2937!important}
        [data-testid="stMetricLabel"],[data-testid="stMetricLabel"] p{color:#475569!important;opacity:1!important}
        [data-testid="stMetricValue"],[data-testid="stMetricValue"] div{color:#111827!important;opacity:1!important}
        [data-testid="stWidgetLabel"],[data-testid="stWidgetLabel"] p,[data-testid="stWidgetLabel"] label{color:#1F2937!important;font-weight:600!important;opacity:1!important}
        input,textarea,[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"]>div,[data-baseweb="datepicker"] input{background:#FFFFFF!important;color:#1F2937!important;border-color:#94A3B8!important;opacity:1!important}
        input::placeholder,textarea::placeholder{color:#64748B!important;opacity:1!important;-webkit-text-fill-color:#64748B!important}
        [data-baseweb="select"] *,[data-baseweb="input"] *,[data-baseweb="textarea"] *{color:#1F2937!important;opacity:1!important}
        input:focus,textarea:focus,[data-baseweb="select"]>div:focus-within{border-color:#6D28D9!important;box-shadow:0 0 0 2px #6D28D933!important}
        [data-baseweb="popover"],[data-baseweb="menu"],[role="listbox"],[role="option"]{background:#F8F7FF!important;color:#1F2937!important;opacity:1!important}
        [role="option"]:hover,[role="option"][aria-selected="true"]{background:#F1F5F9!important;color:#111827!important}
        [data-testid="stBaseButton-primary"],button[kind="primary"]{background:#6D28D9!important;color:#FFFFFF!important;border:1px solid #B52F3E!important;opacity:1!important}
        [data-testid="stBaseButton-secondary"],button[kind="secondary"]{background:#FFFFFF!important;color:#1F2937!important;border:1px solid #94A3B8!important;opacity:1!important}
        [data-testid="stLinkButton"] a,.stLinkButton a{background:#FFFFFF!important;color:#1F2937!important;-webkit-text-fill-color:#1F2937!important;border:1px solid #94A3B8!important;border-radius:8px!important;opacity:1!important}
        [data-testid="stLinkButton"] a *,.stLinkButton a *{color:#1F2937!important;-webkit-text-fill-color:#1F2937!important;opacity:1!important}
        [data-testid="stLinkButton"] a:hover,.stLinkButton a:hover{background:#F5F0FF!important;border-color:#6D28D9!important}
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"], [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] *, [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"], [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] *, [data-testid="stSidebar"] button[kind="primary"], [data-testid="stSidebar"] button[kind="primary"] *, [data-testid="stBaseButton-primary"] *,button[kind="primary"] *{color:#FFFFFF!important;-webkit-text-fill-color:#FFFFFF!important;fill:#FFFFFF!important;opacity:1!important;text-shadow:0 0 1px #FFFFFF!important}
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"],[data-testid="stSidebar"] button[kind="primary"]{color:#FFFFFF!important;-webkit-text-fill-color:#FFFFFF!important}
        [data-testid="stBaseButton-secondary"] *,button[kind="secondary"] *{color:#1F2937!important;-webkit-text-fill-color:#1F2937!important;opacity:1!important}
        [data-testid="stBaseButton-primary"]:hover{background:#5521A8!important;color:#FFFFFF!important}
        [data-testid="stBaseButton-secondary"]:hover{background:#F5F0FF!important;border-color:#6D28D9!important}
        button:focus-visible,[role="button"]:focus-visible,input:focus-visible,textarea:focus-visible{outline:3px solid #8B5CF6!important;outline-offset:2px!important}
        button:disabled,[aria-disabled="true"]{opacity:1!important;color:#475569!important;background:#E2E8F0!important}
        .stTooltipHoverTarget,[data-testid="stTooltipHoverTarget"],[data-testid="stTooltipIcon"],button[aria-label*="help" i],button[aria-label*="tooltip" i]{display:flex!important;align-items:center!important;justify-content:center!important;min-width:1rem!important;min-height:1rem!important;padding:0!important;color:#1F2937!important;-webkit-text-fill-color:#1F2937!important;background:#E2E8F0!important;border:1px solid #475569!important;border-radius:50%!important;opacity:1!important;filter:none!important}
        .stTooltipHoverTarget svg,.stTooltipHoverTarget svg *,[data-testid="stTooltipHoverTarget"] svg,[data-testid="stTooltipHoverTarget"] svg *,[data-testid="stTooltipIcon"] svg,button[aria-label*="help" i] svg,button[aria-label*="tooltip" i] svg{color:#334155!important;fill:#334155!important;stroke:#334155!important;opacity:1!important}
        .stTooltipHoverTarget svg,[data-testid="stTooltipHoverTarget"] svg,[data-testid="stTooltipIcon"] svg,button[aria-label*="help" i] svg,button[aria-label*="tooltip" i] svg{width:.65rem!important;height:.65rem!important}
        .stTooltipContent,[data-testid="stTooltipContent"],[role="tooltip"],[data-baseweb="tooltip"]{background:#1F2937!important;color:#FFFFFF!important;border:1px solid #475569!important;opacity:1!important}
        .stTooltipContent *,[data-testid="stTooltipContent"] *,[role="tooltip"] *,[data-baseweb="tooltip"] *{color:#FFFFFF!important;opacity:1!important}
        [data-testid="stAlert"]{background:#F3EEFF!important;border:1px solid #C4B5FD!important;color:#1F2937!important;opacity:1!important}
        [data-testid="stAlert"] p,[data-testid="stAlert"] div,[data-testid="stAlert"] span,[data-testid="stAlert"] svg{color:#1F2937!important;fill:#1F2937!important;opacity:1!important}
        [data-testid="stDataFrame"],[data-testid="stTable"],table{background:#FFFFFF!important;color:#1F2937!important}
        [data-testid="stDataFrame"] *,[data-testid="stTable"] *,table th,table td{color:#1F2937!important;opacity:1!important;border-color:#CBD5E1!important}
        /* Streamlit's editable grids draw their cells from Glide theme variables. */
        [data-testid="stDataFrame"]{color-scheme:light!important;background:#FFFFFF!important;border:1px solid #CBD5E1!important;border-radius:10px!important;overflow:hidden!important}
        [data-testid="stDataFrame"] .stDataFrameGlideDataEditor{
          color-scheme:light!important;
          --gdg-bg-cell:#FFFFFF!important;--gdg-bg-cell-medium:#F8FAFC!important;
          --gdg-bg-header:#E2E8F0!important;--gdg-bg-header-hovered:#CBD5E1!important;--gdg-bg-header-has-focus:#CBD5E1!important;
          --gdg-bg-group-header:#F1F5F9!important;--gdg-bg-group-header-hovered:#E2E8F0!important;
          --gdg-text-dark:#1F2937!important;--gdg-text-medium:#334155!important;--gdg-text-light:#475569!important;
          --gdg-text-header:#1F2937!important;--gdg-text-group-header:#1F2937!important;--gdg-text-header-selected:#111827!important;
          --gdg-bg-icon-header:#334155!important;--gdg-fg-icon-header:#1F2937!important;
          --gdg-border-color:#CBD5E1!important;--gdg-horizontal-border-color:#CBD5E1!important;
          --gdg-cell-horizontal-padding:12px!important;--gdg-cell-vertical-padding:8px!important;
          --gdg-header-font-style:600 14px!important;--gdg-base-font-style:400 14px!important;
          font-size:14px!important;color:#1F2937!important;background:#FFFFFF!important;
        }
        [data-testid="stDataFrame"] [role="grid"]{color:#1F2937!important;background:#FFFFFF!important;font-size:14px!important}
        [data-testid="stDataFrame"] [role="columnheader"]{background:#E2E8F0!important;color:#1F2937!important;font-weight:700!important;padding:12px!important;border-color:#CBD5E1!important}
        [data-testid="stDataFrame"] [role="gridcell"]{background:#FFFFFF!important;color:#1F2937!important;font-size:14px!important;line-height:1.5!important;white-space:pre-wrap!important;overflow-wrap:anywhere!important;vertical-align:top!important;padding:12px!important;border-color:#CBD5E1!important}
        [data-testid="stDataFrame"] [role="rowgroup"] [role="row"]:nth-child(even) [role="gridcell"]{background:#F8FAFC!important}
        [data-testid="stDataFrame"] canvas{color-scheme:light!important}
        a{color:#5B21B6!important;text-decoration-thickness:1px}
        @media(max-width:700px){.block-container{padding:1rem}.hero{padding:1.15rem}h1{font-size:1.7rem!important}}
        /* Light theme for editable resume tables */
[data-testid="stDataEditor"] {
    color-scheme: light !important;
    background: #FFFFFF !important;
    color: #1F2937 !important;
    border: 1px solid #CBD5E1 !important;
    border-radius: 10px !important;
}

[data-testid="stDataEditor"] .stDataFrameGlideDataEditor {
    color-scheme: light !important;
    --gdg-bg-cell: #FFFFFF !important;
    --gdg-bg-cell-medium: #F8FAFC !important;
    --gdg-bg-header: #E2E8F0 !important;
    --gdg-bg-header-hovered: #CBD5E1 !important;
    --gdg-text-dark: #1F2937 !important;
    --gdg-text-medium: #334155 !important;
    --gdg-text-light: #475569 !important;
    --gdg-text-header: #1F2937 !important;
    --gdg-border-color: #CBD5E1 !important;
    font-size: 14px !important;
}

[data-testid="stDataEditor"] [role="grid"] {
    background: #FFFFFF !important;
    color: #1F2937 !important;
    font-size: 14px !important;
}

[data-testid="stDataEditor"] [role="columnheader"] {
    background: #E2E8F0 !important;
    color: #1F2937 !important;
    font-weight: 700 !important;
}
</style>""",
        unsafe_allow_html=True,
    )

    if PUBLIC_DEMO_MODE:
        st.info("Public portfolio demo · read-only. The sample profile is fictional; live public-feed results are temporary. Profile edits, resume uploads, and shared activity changes are disabled.")

    with st.sidebar:
        st.markdown(f"## {PAGE_ICON} {APP_NAME}")
        st.caption("Your focused workspace for the next move.")
        st.toggle("Dark mode", key="dark_mode")
        st.divider()
        if "page" not in st.session_state:
            st.session_state.page = "Dashboard"
        for item in NAV_ITEMS:
            label, icon = item
            if st.session_state.page == label:
                st.markdown(f'<div class="nav-active" aria-current="page">{icon} &nbsp; {label}</div>', unsafe_allow_html=True)
            elif st.button(f"{icon}  {label}", key=f"nav_{label}", width="stretch", type="secondary"):
                st.session_state.page = label
                st.rerun()
        st.divider()
        if PUBLIC_DEMO_MODE:
            st.markdown('<span class="pill">● Public demo · read-only</span>', unsafe_allow_html=True)
            st.caption("Fictional profile. Live results are session-only; profile and resume uploads are disabled.")
        else:
            st.markdown('<span class="pill">● Local workspace</span>', unsafe_allow_html=True)
            st.caption("No applications are submitted automatically.")


    if st.session_state.get("dark_mode", False):
        st.markdown(
            """<style>
            :root { color-scheme: dark !important; }
            html, body, .stApp, [data-testid="stAppViewContainer"],
            [data-testid="stHeader"] {
                background: #11101A !important;
                color: #E8E5F2 !important;
                color-scheme: dark !important;
            }
            h1, h2, h3, h4, h5, h6,
            [data-testid="stHeadingWithActionElements"] {
                color: #F5F1FF !important;
            }
            p, li, label, small, summary, .stMarkdown,
            [data-testid="stMarkdownContainer"],
            [data-testid="stCaptionContainer"], .small-muted {
                color: #C6C0D5 !important;
            }
            [data-testid="stSidebar"] {
                background: #191725 !important;
                border-right: 1px solid #393249 !important;
            }
            [data-testid="stSidebar"] *,
            [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
            [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
                color: #D8D2E8 !important;
            }
            .nav-active {
                background: #6D28D9 !important;
                color: #FFFFFF !important;
                border-color: #8B5CF6 !important;
            }
            .nav-active * {
                color: #FFFFFF !important;
                -webkit-text-fill-color: #FFFFFF !important;
            }
            .hero {
                background: linear-gradient(115deg, #29213F, #211C32 58%, #302345) !important;
                border-color: #51416F !important;
                color: #F5F1FF !important;
            }
            .hero h2, .hero p { color: #F5F1FF !important; }
            .job-card, [data-testid="stMetric"] {
                background: #201D2C !important;
                color: #E8E5F2 !important;
                border-color: #393249 !important;
                box-shadow: 0 2px 8px #00000030 !important;
            }
            .job-title, [data-testid="stMetricValue"],
            [data-testid="stMetricValue"] div {
                color: #F5F1FF !important;
            }
            .job-meta, [data-testid="stMetricLabel"],
            [data-testid="stMetricLabel"] p {
                color: #BDB5D0 !important;
            }
            .pill {
                background: #302544 !important;
                color: #E9DFFF !important;
                border-color: #59447B !important;
            }
            .score, .eyebrow { color: #C4A7FF !important; }
            [data-testid="stWidgetLabel"],
            [data-testid="stWidgetLabel"] p,
            [data-testid="stWidgetLabel"] label {
                color: #E8E5F2 !important;
            }
            input, textarea, [data-baseweb="input"],
            [data-baseweb="textarea"], [data-baseweb="select"]>div,
            [data-baseweb="datepicker"] input {
                background: #201D2C !important;
                color: #F5F1FF !important;
                border-color: #51496A !important;
                -webkit-text-fill-color: #F5F1FF !important;
            }
            input::placeholder, textarea::placeholder {
                color: #A79DBB !important;
                -webkit-text-fill-color: #A79DBB !important;
            }
            [data-baseweb="select"] *, [data-baseweb="input"] *,
            [data-baseweb="textarea"] * {
                color: #F5F1FF !important;
            }
            [data-baseweb="popover"], [data-baseweb="menu"],
            [role="listbox"], [role="option"] {
                background: #201D2C !important;
                color: #F5F1FF !important;
            }
            [role="option"]:hover, [role="option"][aria-selected="true"] {
                background: #39304D !important;
                color: #FFFFFF !important;
            }
            [data-testid="stBaseButton-secondary"],
            button[kind="secondary"],
            [data-testid="stLinkButton"] a, .stLinkButton a {
                background: #292437 !important;
                color: #F5F1FF !important;
                -webkit-text-fill-color: #F5F1FF !important;
                border-color: #51496A !important;
            }
            [data-testid="stBaseButton-secondary"] *,
            button[kind="secondary"] *,
            [data-testid="stLinkButton"] a *,
            .stLinkButton a * {
                color: #F5F1FF !important;
                -webkit-text-fill-color: #F5F1FF !important;
            }
            [data-testid="stBaseButton-primary"],
            button[kind="primary"] {
                background: #6D28D9 !important;
                color: #FFFFFF !important;
                border-color: #8B5CF6 !important;
            }
            [data-testid="stAlert"] {
                background: #29213F !important;
                color: #E8E5F2 !important;
                border-color: #59447B !important;
            }
            [data-testid="stAlert"] p,
            [data-testid="stAlert"] div,
            [data-testid="stAlert"] span {
                color: #E8E5F2 !important;
            }
            [data-testid="stDataFrame"], [data-testid="stTable"], table,
            [data-testid="stDataEditor"] {
                background: #201D2C !important;
                color: #E8E5F2 !important;
                border-color: #51496A !important;
                color-scheme: dark !important;
            }
            [data-testid="stDataFrame"] *,
            [data-testid="stDataEditor"] *,
            [data-testid="stTable"] *, table th, table td {
                color: #E8E5F2 !important;
                border-color: #51496A !important;
            }
            [data-testid="stDataFrame"] .stDataFrameGlideDataEditor,
            [data-testid="stDataEditor"] .stDataFrameGlideDataEditor {
                color-scheme: dark !important;
                --gdg-bg-cell: #201D2C !important;
                --gdg-bg-cell-medium: #292437 !important;
                --gdg-bg-header: #393249 !important;
                --gdg-bg-header-hovered: #51496A !important;
                --gdg-bg-header-has-focus: #51496A !important;
                --gdg-bg-group-header: #292437 !important;
                --gdg-bg-group-header-hovered: #393249 !important;
                --gdg-text-dark: #F5F1FF !important;
                --gdg-text-medium: #E8E5F2 !important;
                --gdg-text-light: #C6C0D5 !important;
                --gdg-text-header: #F5F1FF !important;
                --gdg-text-group-header: #F5F1FF !important;
                --gdg-text-header-selected: #FFFFFF !important;
                --gdg-bg-icon-header: #C6C0D5 !important;
                --gdg-fg-icon-header: #E8E5F2 !important;
                --gdg-border-color: #51496A !important;
                --gdg-horizontal-border-color: #51496A !important;
            }
            [data-testid="stDataFrame"] [role="grid"],
            [data-testid="stDataEditor"] [role="grid"] {
                background: #201D2C !important;
                color: #E8E5F2 !important;
            }
            [data-testid="stDataFrame"] [role="columnheader"],
            [data-testid="stDataEditor"] [role="columnheader"] {
                background: #393249 !important;
                color: #F5F1FF !important;
            }
            [data-testid="stDataFrame"] [role="gridcell"],
            [data-testid="stDataEditor"] [role="gridcell"] {
                background: #201D2C !important;
                color: #E8E5F2 !important;
            }
            [data-testid="stDataFrame"] canvas { color-scheme: dark !important; }
            a { color: #C4A7FF !important; }
            </style>""",
            unsafe_allow_html=True,
        )

    page_views.render_page(st.session_state.page)


if __name__ == "__main__":
    main()
