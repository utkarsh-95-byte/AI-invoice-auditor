"""Operations Dashboard Page."""

import pandas as pd
import streamlit as st

from streamlit_ui.api_client import OrchestratorAPIClient
from streamlit_ui.style import (
    apply_custom_style,
    render_kpi,
    render_sidebar,
)

st.set_page_config(page_title="Dashboard | AI Invoice Auditor", page_icon="📊", layout="wide")
apply_custom_style()
api = OrchestratorAPIClient()
render_sidebar(api)

st.title("📊 Operations & Audit Dashboard")
st.caption("Live monitoring of invoice intake, automated validation results, and human review throughput.")

# Fetch invoices
try:
    invoices = api.list_invoices()
except Exception as e:
    st.error(f"Failed to connect to Orchestrator API: {e}")
    invoices = []

total_count = len(invoices)
approved_count = sum(1 for i in invoices if i.get("recommendation") == "APPROVE")
pending_count = sum(1 for i in invoices if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW")
rejected_count = sum(1 for i in invoices if i.get("recommendation") == "REJECT" or i.get("processing_status") == "REJECTED")

# Top KPI row
c1, c2, c3, c4 = st.columns(4)
render_kpi(c1, "Total Ingested", total_count, "All Invoices Processed", "#3b82f6")
render_kpi(c2, "Auto-Approved", approved_count, "Passed All ERP Checks", "#10b981")
render_kpi(c3, "Awaiting Review", pending_count, "Requires Human Review", "#f59e0b" if pending_count > 0 else "#64748b")
render_kpi(c4, "Formally Rejected", rejected_count, "Auditor Rejected", "#ef4444")

st.markdown("<br>", unsafe_allow_html=True)

# Filter Controls
col_f1, col_f2 = st.columns([3, 1])
with col_f1:
    filter_choice = st.radio(
        "Filter Invoices by Status:",
        ["All Invoices", "In Progress", "Awaiting Review", "Approved", "Rejected", "Failed"],
        horizontal=True
    )
with col_f2:
    if pending_count > 0:
        if st.button(f"⚖️ Review Pending ({pending_count})", type="primary", use_container_width=True):
            st.switch_page("pages/3_Invoice_Review.py")

# Apply filter
if filter_choice == "In Progress":
    filtered = [
        i for i in invoices
        if i.get("processing_status") in {
            "QUEUED", "RECEIVED", "PROCESSING", "MONITORED", "EXTRACTED",
            "TRANSLATED", "PARSED", "DATA_VALIDATED", "BUSINESS_VALIDATED", "RECOMMENDED"
        }
    ]
elif filter_choice == "Awaiting Review":
    filtered = [i for i in invoices if i.get("recommendation") == "MANUAL_REVIEW" or i.get("processing_status") == "AWAITING_REVIEW"]
elif filter_choice == "Approved":
    filtered = [i for i in invoices if i.get("recommendation") == "APPROVE"]
elif filter_choice == "Rejected":
    filtered = [i for i in invoices if i.get("recommendation") == "REJECT" or i.get("processing_status") == "REJECTED"]
elif filter_choice == "Failed":
    filtered = [i for i in invoices if i.get("processing_status") == "FAILED"]
else:
    filtered = invoices

# Invoices Ledger
st.subheader("Invoice Audit Ledger")

if not filtered:
    st.info(f"No invoices matching filter '{filter_choice}'.")
else:
    # Build clean display table
    table_data = []
    for inv in filtered:
        rev_count = inv.get("review_count", 1)
        rev_label = f"Round #{rev_count}" if rev_count > 1 else "Initial (Round 1)"
        table_data.append({
            "Invoice #": inv.get("invoice_number") or "N/A",
            "Vendor": inv.get("vendor_name") or "Unknown",
            "PO Number": inv.get("po_number") or "None",
            "Total Amount": f"{inv.get('currency', 'USD')} {float(inv.get('total_amount') or 0.0):,.2f}",
            "Review Cycle": rev_label,
            "Recommendation": inv.get("recommendation", "UNKNOWN"),
            "Processing Status": inv.get("processing_status", "UNKNOWN"),
            "Processed Date": str(inv.get("processed_at") or "")[:19]
        })

    df = pd.DataFrame(table_data)
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("<br>", unsafe_allow_html=True)
    st.caption("💡 Tip: Navigate to 'Invoice Management' or 'Human Review Console' to inspect line-item details or submit corrections.")
