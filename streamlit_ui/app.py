"""Streamlit Application Main Shell."""

import streamlit as st

from streamlit_ui.api_client import OrchestratorAPIClient
from streamlit_ui.style import apply_custom_style, render_kpi, render_sidebar

st.set_page_config(
    page_title="AI Invoice Auditor",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded"
)

apply_custom_style()
api = OrchestratorAPIClient()
render_sidebar(api)

st.title("🧾 AI Invoice Auditor")
st.caption("Autonomous Multilingual Invoice Ingestion, ERP Cross-Referencing & Human Review Platform")

# Health & Metrics Section
col_h1, col_h2, col_h3, col_h4 = st.columns(4)

try:
    health = api.get_health()
    is_healthy = health.get("status") == "healthy"
    sys_status = "Operational" if is_healthy else "Degraded"
    sys_color = "#10b981" if is_healthy else "#ef4444"
except Exception:
    sys_status = "Offline"
    sys_color = "#ef4444"

try:
    all_invoices = api.list_invoices()
    total_invoices = len(all_invoices)
    approved_count = sum(1 for i in all_invoices if i.get("recommendation") == "APPROVE")
    pending_count = sum(1 for i in all_invoices if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW")
except Exception:
    total_invoices = 0
    approved_count = 0
    pending_count = 0

render_kpi(col_h1, "System Status", sys_status, "All Core Services Online", sys_color)
render_kpi(col_h2, "Total Invoices", total_invoices, "Indexed in System of Record", "#3b82f6")
render_kpi(col_h3, "Pending Review", pending_count, "Requires Auditor Attention", "#f59e0b" if pending_count > 0 else "#10b981")
render_kpi(col_h4, "Auto-Approved", approved_count, "Zero Discrepancies", "#10b981")

st.markdown("<br>", unsafe_allow_html=True)

# Architecture & Capabilities Showcase
c1, c2 = st.columns(2)

with c1:
    st.markdown("""
    <div class="enterprise-card">
        <div class="enterprise-card-header">🚀 Core Capabilities</div>
        <ul style="color: #475569; font-size: 0.95rem; line-height: 1.7; padding-left: 1.25rem;">
            <li><strong>Automated Multilingual Extraction:</strong> Ingests PDFs, Word docs, and scanned receipts with OCR and automated language translation.</li>
            <li><strong>Mock ERP Cross-Validation:</strong> Real-time 3-way matching against Purchase Orders, master SKU tables, pricing tiers, and vendor tax IDs.</li>
            <li><strong>Zero Auto-Rejection:</strong> Any detected variance is forwarded to the Human Review Console with full context.</li>
            <li><strong>Multi-Round Revalidation:</strong> Edit fields, enforce required inputs, and track review rounds (1, 2, 3...) with immutable audit trails.</li>
            <li><strong>Enterprise RAG & Guardrails:</strong> Natural-language queries grounded in Qdrant embeddings with Gemini reasoning and prompt injection protection.</li>
        </ul>
    </div>
    """, unsafe_allow_html=True)

with c2:
    st.markdown("""
    <div class="enterprise-card">
        <div class="enterprise-card-header">🧭 Quick Navigation</div>
        <div style="display: flex; flex-direction: column; gap: 0.75rem;">
            <p style="color: #64748b; font-size: 0.9rem; margin-bottom: 0.25rem;">Navigate using the sidebar or choose an action:</p>
        </div>
    </div>
    """, unsafe_allow_html=True)

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("📤 Upload Invoice", use_container_width=True, type="primary"):
            st.switch_page("pages/2_Invoices.py")
        if st.button("⚖️ Human Review Queue", use_container_width=True):
            st.switch_page("pages/3_Invoice_Review.py")
    with col_btn2:
        if st.button("📊 Operations Dashboard", use_container_width=True):
            st.switch_page("pages/1_Dashboard.py")
        if st.button("💬 Ask Questions (RAG)", use_container_width=True):
            st.switch_page("pages/5_Ask_Questions.py")
