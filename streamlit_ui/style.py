"""Modern Enterprise Design System for Streamlit UI."""

from typing import Any, Optional

import streamlit as st


def apply_custom_style():
    """Inject modern, clean enterprise CSS styling."""
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }

    /* Main Container Spacing */
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 3rem !important;
        max-width: 1350px !important;
    }

    /* ==========================================================================
       SIDEBAR ENTERPRISE STYLING
       ========================================================================== */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0f172a 0%, #1e293b 100%) !important;
        color: #f8fafc !important;
        border-right: 1px solid #334155 !important;
    }

    section[data-testid="stSidebar"] hr {
        border-color: #334155 !important;
        margin: 1rem 0 !important;
    }

    section[data-testid="stSidebar"] .stMarkdown p {
        color: #94a3b8 !important;
    }

    section[data-testid="stSidebar"] [data-testid="stSidebarNav"] span {
        color: #cbd5e1 !important;
        font-weight: 500 !important;
        font-size: 0.95rem !important;
    }

    section[data-testid="stSidebar"] [data-testid="stSidebarNav"] a:hover {
        background-color: rgba(255, 255, 255, 0.06) !important;
        border-radius: 8px !important;
    }

    section[data-testid="stSidebar"] [data-testid="stSidebarNav"] [aria-current="page"] {
        background: linear-gradient(90deg, rgba(59, 130, 246, 0.2) 0%, rgba(59, 130, 246, 0.05) 100%) !important;
        border-left: 3px solid #3b82f6 !important;
        border-radius: 0 8px 8px 0 !important;
    }

    section[data-testid="stSidebar"] [data-testid="stSidebarNav"] [aria-current="page"] span {
        color: #ffffff !important;
        font-weight: 600 !important;
    }

    .sidebar-brand-box {
        background: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 12px;
        padding: 1.1rem 1rem;
        margin-bottom: 1.25rem;
    }

    .sidebar-status-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.5rem;
        background: rgba(16, 185, 129, 0.12);
        border: 1px solid rgba(16, 185, 129, 0.3);
        color: #34d399;
        font-size: 0.775rem;
        font-weight: 600;
        padding: 0.25rem 0.65rem;
        border-radius: 9999px;
        margin-top: 0.5rem;
    }

    .pulse-dot {
        width: 8px;
        height: 8px;
        background-color: #10b981;
        border-radius: 50%;
        display: inline-block;
        box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7);
        animation: pulse 2s infinite;
    }

    @keyframes pulse {
        0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
        70% { transform: scale(1); box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); }
        100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
    }

    .sidebar-stat-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.45rem 0;
        border-bottom: 1px solid rgba(255, 255, 255, 0.05);
        font-size: 0.85rem;
    }
    .sidebar-stat-label { color: #94a3b8; }
    .sidebar-stat-val { font-weight: 600; color: #f8fafc; }

    /* ==========================================================================
       BUTTON ENTERPRISE SIZING & NO-OVERLAP RULES
       ========================================================================== */
    div.stButton > button {
        width: 100% !important;
        border-radius: 8px !important;
        padding: 0.65rem 1.25rem !important;
        font-weight: 600 !important;
        font-size: 0.95rem !important;
        line-height: 1.3 !important;
        min-height: 44px !important;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06) !important;
        white-space: normal !important;
        word-break: keep-all !important;
        margin-top: 0.4rem !important;
        margin-bottom: 0.4rem !important;
    }

    div.stButton > button:hover {
        transform: translateY(-1px) !important;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06) !important;
    }

    /* Tab Layout & Spacing */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px !important;
        border-bottom: 2px solid #e2e8f0 !important;
        margin-bottom: 1.25rem !important;
    }

    .stTabs [data-baseweb="tab"] {
        padding: 10px 18px !important;
        border-radius: 8px 8px 0 0 !important;
        font-weight: 600 !important;
        font-size: 0.95rem !important;
        color: #64748b !important;
    }

    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        color: #2563eb !important;
        border-bottom: 3px solid #2563eb !important;
        background: #f8fafc !important;
    }

    /* Card Panels */
    .enterprise-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.5rem;
        margin-bottom: 1.25rem;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05), 0 1px 2px rgba(0, 0, 0, 0.03);
    }

    .enterprise-card-header {
        font-size: 1.1rem;
        font-weight: 600;
        color: #1e293b;
        margin-bottom: 0.75rem;
        display: flex;
        align-items: center;
        gap: 0.5rem;
    }

    /* KPI Metric Cards */
    .kpi-container {
        background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.25rem 1.5rem;
        box-shadow: 0 2px 4px rgba(0,0,0,0.02);
        transition: transform 0.15s ease;
    }
    .kpi-container:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 6px -1px rgba(0,0,0,0.06);
    }
    .kpi-title {
        font-size: 0.825rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748b;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.9rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.2;
    }
    .kpi-sub {
        font-size: 0.8rem;
        color: #94a3b8;
        margin-top: 0.25rem;
    }

    /* Status Badges */
    .badge {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.25rem 0.65rem;
        font-size: 0.775rem;
        font-weight: 600;
        border-radius: 9999px;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    .badge-approved {
        background-color: #ecfdf5;
        color: #065f46;
        border: 1px solid #a7f3d0;
    }
    .badge-review {
        background-color: #fffbeb;
        color: #92400e;
        border: 1px solid #fde68a;
    }
    .badge-rejected {
        background-color: #fef2f2;
        color: #991b1b;
        border: 1px solid #fecaca;
    }
    .badge-info {
        background-color: #eff6ff;
        color: #1e40af;
        border: 1px solid #bfdbfe;
    }

    /* Discrepancy Alert Boxes */
    .discrepancy-card {
        border-left: 4px solid #f59e0b;
        background: #fffbeb;
        padding: 1rem 1.25rem;
        border-radius: 0 8px 8px 0;
        margin-bottom: 0.75rem;
    }
    .discrepancy-critical {
        border-left-color: #ef4444;
        background: #fef2f2;
    }
    .discrepancy-title {
        font-weight: 600;
        color: #991b1b;
        font-size: 0.95rem;
        margin-bottom: 0.25rem;
    }
    .discrepancy-desc {
        font-size: 0.875rem;
        color: #7f1d1d;
    }

    /* AI Response Card */
    .ai-response-card {
        background: #ffffff;
        border: 1px solid #c7d2fe;
        border-radius: 12px;
        padding: 1.5rem;
        margin-top: 1rem;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 6px -1px rgba(79, 70, 229, 0.08);
    }
    .ai-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        background: #eef2ff;
        color: #4338ca;
        padding: 0.25rem 0.75rem;
        border-radius: 9999px;
        font-size: 0.8rem;
        font-weight: 600;
        margin-bottom: 0.75rem;
    }

    /* Diff Highlight Table */
    .diff-table-wrapper {
        width: 100%;
        overflow-x: auto;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        margin: 0.75rem 0;
    }
    .diff-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.875rem;
    }
    .diff-table th {
        background: #f8fafc;
        padding: 0.65rem 0.85rem;
        text-align: left;
        color: #475569;
        border-bottom: 1px solid #e2e8f0;
        font-weight: 600;
    }
    .diff-table td {
        padding: 0.65rem 0.85rem;
        border-bottom: 1px solid #f1f5f9;
    }
    .val-old {
        color: #dc2626;
        text-decoration: line-through;
        background: #fee2e2;
        padding: 0.15rem 0.4rem;
        border-radius: 4px;
    }
    .val-new {
        color: #16a34a;
        font-weight: 600;
        background: #dcfce7;
        padding: 0.15rem 0.4rem;
        border-radius: 4px;
    }
    </style>
    """, unsafe_allow_html=True)


def render_kpi(col, title: str, value: Any, subtext: str = "", border_color: str = "#e2e8f0"):
    """Render a KPI metric card."""
    with col:
        st.markdown(f"""
        <div class="kpi-container" style="border-top: 3px solid {border_color};">
            <div class="kpi-title">{title}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{subtext}</div>
        </div>
        """, unsafe_allow_html=True)


def get_recommendation_badge(recommendation: str) -> str:
    """Return HTML badge for invoice recommendation."""
    rec = (recommendation or "UNKNOWN").upper()
    if rec == "APPROVE":
        return '<span class="badge badge-approved">● Approved</span>'
    elif rec in ["MANUAL_REVIEW", "REVIEW"]:
        return '<span class="badge badge-review">▲ Human Review Required</span>'
    elif rec == "REJECT":
        return '<span class="badge badge-rejected">✕ Rejected</span>'
    else:
        return f'<span class="badge badge-info">{rec}</span>'


def get_status_badge(status: str) -> str:
    """Return HTML badge for invoice processing status."""
    st_val = (status or "UNKNOWN").upper()
    if st_val in ["COMPLETED", "AUDITED"]:
        return '<span class="badge badge-approved">✓ Completed</span>'
    elif st_val in ["AWAITING_REVIEW", "FEEDBACK_RECEIVED"]:
        return '<span class="badge badge-review">⏳ Awaiting Review</span>'
    elif st_val == "FAILED":
        return '<span class="badge badge-rejected">✕ Failed</span>'
    elif st_val == "REJECTED":
        return '<span class="badge badge-rejected">✕ Rejected</span>'
    elif st_val in [
        "QUEUED", "RECEIVED", "PROCESSING", "MONITORED", "EXTRACTED",
        "TRANSLATED", "PARSED", "DATA_VALIDATED", "BUSINESS_VALIDATED", "RECOMMENDED",
    ]:
        return f'<span class="badge badge-info">⏳ {st_val}</span>'
    else:
        return f'<span class="badge badge-info">{st_val}</span>'


def render_sidebar(api_client: Optional[Any] = None):
    """Render modern enterprise sidebar with branding, live ledger stats, and quick actions."""
    with st.sidebar:
        # Branding Header
        st.markdown("""
        <div class="sidebar-brand-box">
            <div style="display: flex; align-items: center; gap: 0.75rem;">
                <span style="font-size: 1.8rem;">🛡️</span>
                <div>
                    <div style="font-weight: 700; font-size: 1.15rem; color: #f8fafc; letter-spacing: -0.02em;">INVOICE AUDITOR</div>
                    <div style="font-size: 0.72rem; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 500;">Enterprise AI Compliance</div>
                </div>
            </div>
            <div class="sidebar-status-pill">
                <span class="pulse-dot"></span>
                <span>Operational • Live Backend</span>
            </div>
        </div>
        """, unsafe_allow_html=True)

        # Quick stats from API if client provided
        if api_client:
            try:
                invoices = api_client.list_invoices()
                total = len(invoices)
                pending = sum(1 for i in invoices if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW")
                approved = sum(1 for i in invoices if i.get("recommendation") == "APPROVE")

                st.markdown(f"""
                <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; padding: 0.85rem; margin-bottom: 1rem;">
                    <div style="font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.05em; color: #94a3b8; font-weight: 600; margin-bottom: 0.5rem;">Ledger Real-Time Snapshot</div>
                    <div class="sidebar-stat-row">
                        <span class="sidebar-stat-label">Total Invoices</span>
                        <span class="sidebar-stat-val">{total}</span>
                    </div>
                    <div class="sidebar-stat-row">
                        <span class="sidebar-stat-label">Pending Review</span>
                        <span class="sidebar-stat-val" style="color: {'#fbbf24' if pending > 0 else '#34d399'};">{pending}</span>
                    </div>
                    <div class="sidebar-stat-row" style="border-bottom: none;">
                        <span class="sidebar-stat-label">Approved</span>
                        <span class="sidebar-stat-val" style="color: #34d399;">{approved}</span>
                    </div>
                </div>
                """, unsafe_allow_html=True)
            except Exception:
                pass

        # Quick utility action buttons
        col_act1, col_act2 = st.columns(2)
        with col_act1:
            if st.button("🔄 Refresh", use_container_width=True, help="Reload latest state from PostgreSQL"):
                st.rerun()
        with col_act2:
            if st.button("⚡ Sync RAG", use_container_width=True, help="Re-index all invoices into Qdrant"):
                if api_client:
                    try:
                        api_client.client.post(f"{api_client.base_url}/query/rebuild-index", timeout=10)
                        st.toast("✅ Qdrant Index Synchronized!", icon="⚡")
                    except Exception:
                        pass

        st.markdown("<hr>", unsafe_allow_html=True)

        # Tech Stack Pills
        st.markdown("""
        <div style="font-size: 0.72rem; color: #64748b; line-height: 1.5; text-align: center;">
            <span style="background: rgba(255,255,255,0.06); padding: 0.15rem 0.4rem; border-radius: 4px;">LangGraph</span>
            <span style="background: rgba(255,255,255,0.06); padding: 0.15rem 0.4rem; border-radius: 4px;">Google ADK</span>
            <span style="background: rgba(255,255,255,0.06); padding: 0.15rem 0.4rem; border-radius: 4px;">Qdrant</span>
            <span style="background: rgba(255,255,255,0.06); padding: 0.15rem 0.4rem; border-radius: 4px;">LiteLLM</span>
            <div style="margin-top: 0.4rem; font-size: 0.7rem; color: #475569;">Zero Auto-Rejection v2.1</div>
        </div>
        """, unsafe_allow_html=True)
