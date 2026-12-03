"""Invoices Upload and Management Page."""

import pandas as pd
import streamlit as st

from streamlit_ui.api_client import OrchestratorAPIClient
from streamlit_ui.style import apply_custom_style, get_recommendation_badge, get_status_badge, render_sidebar

st.set_page_config(page_title="Invoices | AI Invoice Auditor", page_icon="📄", layout="wide")
apply_custom_style()
api = OrchestratorAPIClient()
render_sidebar(api)

st.title("📄 Invoice Ingestion & Inspector")
st.caption("Upload new invoices (PDF, DOCX, PNG, JPG) and inspect detailed audit findings.")

# 1. Upload Section
with st.expander("📤 Ingest New Invoice Document", expanded=True):
    col_u1, col_u2 = st.columns([2, 1])
    with col_u1:
        uploaded_file = st.file_uploader(
            "Select invoice document:",
            type=["pdf", "docx", "png", "jpg", "jpeg"],
            help="Files are processed automatically through extraction, translation, and ERP cross-referencing."
        )
    with col_u2:
        st.markdown("""
        <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 1rem; font-size: 0.85rem; color: #64748b;">
            <strong>Intelligent Processing Flow:</strong>
            <ol style="margin-top: 0.5rem; padding-left: 1.25rem;">
                <li>SHA-256 duplicate detection</li>
                <li>OCR / text extraction</li>
                <li>Language detection & translation</li>
                <li>Real-time ERP cross-referencing</li>
                <li>Zero auto-reject: routes variances to Human Review</li>
            </ol>
        </div>
        """, unsafe_allow_html=True)

    if uploaded_file is not None:
        if st.button("🚀 Ingest & Audit Invoice", type="primary", use_container_width=True):
            bytes_data = uploaded_file.getvalue()
            with st.spinner("Submitting invoice for audit..."):
                res = api.upload_invoice(bytes_data, uploaded_file.name)

            if "error" in res:
                st.error(f"Upload failed: {res['error']}")
            elif res.get("is_duplicate") and res.get("status") == "SKIPPED_DUPLICATE":
                exist = res.get("existing_invoice") or {}
                st.warning("⚠️ **Duplicate Invoice Detected — Ingestion Skipped**")
                st.markdown(f"""
                This file has an identical SHA-256 checksum to an invoice already processed:
                - **Original Invoice ID:** `{exist.get('invoice_id', res.get('invoice_id'))}`
                - **Invoice Number:** `{exist.get('invoice_number', 'N/A')}`
                - **Vendor Name:** **{exist.get('vendor_name', 'N/A')}**
                - **PO Number:** `{exist.get('po_number', 'N/A')}`
                - **Billed Total:** {exist.get('currency', 'USD')} {float(exist.get('total_amount') or 0.0):,.2f}
                - **Current Status:** `{exist.get('validation_status', 'N/A')}` | **Recommendation:** `{exist.get('recommendation', 'N/A')}`
                - **Initial Ingestion Date:** {str(exist.get('processed_at', ''))[:19]}

                *Zero duplicate records were created. To re-audit or view reports, select this invoice below.*
                """)
            else:
                inv_id = res.get("invoice_id")
                status_box = st.empty()
                if res.get("is_duplicate"):
                    status_box.info(
                        f"ℹ️ Invoice `{inv_id}` is already queued/processing "
                        f"(`{res.get('processing_status', res.get('status'))}`). Tracking live progress..."
                    )
                else:
                    status_box.info(f"⏳ Invoice `{inv_id}` queued for background processing...")

                def _on_poll_status(st_payload: dict) -> None:
                    stage = st_payload.get("processing_status") or st_payload.get("status") or "PROCESSING"
                    status_box.info(f"⏳ Processing Invoice `{inv_id}` — Current stage: `{stage}`")

                final_res = api.poll_invoice_until_complete(
                    inv_id,
                    timeout_seconds=180.0,
                    poll_interval=2.0,
                    on_status=_on_poll_status,
                )
                status_box.empty()

                final_status = final_res.get("processing_status")
                if final_res.get("timed_out") or final_status == "TIMEOUT":
                    st.warning(
                        f"⏳ **Background Processing Continuing** — Invoice `{inv_id}` is still running "
                        "(e.g., slow translation or validation). Refresh or select it in the Invoice Master Inspector below."
                    )
                elif final_status == "FAILED":
                    st.error(
                        f"❌ **Invoice Processing Failed** (ID: `{inv_id}`): "
                        f"{final_res.get('error_message') or 'Unknown background processing error.'}"
                    )
                else:
                    rec = final_res.get("recommendation")
                    discrepancies = final_res.get("discrepancies", [])
                    requires_review = final_res.get("requires_human_review", False) or final_status == "AWAITING_REVIEW"

                    if requires_review or rec == "MANUAL_REVIEW":
                        st.warning("⚠️ **Invoice Ingested — Forwarded to Human Review (Review Round #1)**")
                        st.markdown(f"""
                        - **Invoice ID:** `{inv_id}`
                        - **Identified Discrepancies:** {len(discrepancies)} variance(s) flagged against ERP records.
                        - **Recommendation:** `MANUAL_REVIEW` (Invoices with discrepancies are never auto-rejected).
                        """)
                        if st.button("👉 Proceed to Human Review Console", type="primary"):
                            st.switch_page("pages/3_Invoice_Review.py")
                    else:
                        st.success("✅ **Invoice Ingested & Approved!** Zero discrepancies detected.")
                        st.markdown(f"- **Invoice ID:** `{inv_id}` | **Status:** `APPROVED`")

st.divider()

# 2. Detailed Invoice Inspector
st.subheader("Invoice Master Inspector")
invoices = api.list_invoices()

if not invoices:
    st.info("No invoices currently in the system of record. Upload an invoice above to get started.")
else:
    options = [i["invoice_id"] for i in invoices]
    selected_id = st.selectbox(
        "Choose Invoice to Inspect:",
        options=options,
        format_func=lambda x: f"Invoice: {next((i.get('invoice_number') or 'Unknown') for i in invoices if i['invoice_id'] == x)} | Vendor: {next((i.get('vendor_name') or 'N/A') for i in invoices if i['invoice_id'] == x)} | Round #{next((i.get('review_count') or 1) for i in invoices if i['invoice_id'] == x)}"
    )

    if selected_id:
        details = api.get_invoice(selected_id)
        if details:
            rec_badge = get_recommendation_badge(details.get("recommendation", "UNKNOWN"))
            status_badge = get_status_badge(details.get("processing_status", "UNKNOWN"))
            review_round = details.get("review_count", 1)

            st.markdown(f"""
            <div class="enterprise-card">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem;">
                    <div>
                        <span style="font-size: 1.3rem; font-weight: 700; color: #0f172a;">Invoice {details.get('invoice_number', 'N/A')}</span>
                        <span style="margin-left: 0.75rem; color: #64748b; font-size: 0.9rem;">Review Cycle: <strong>Round #{review_round}</strong></span>
                    </div>
                    <div>
                        {rec_badge} &nbsp; {status_badge}
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            if details.get("processing_status") == "FAILED" and details.get("error_message"):
                st.error(f"Processing Failed: {details.get('error_message')}")
            elif details.get("processing_status") in {
                "QUEUED", "RECEIVED", "PROCESSING", "MONITORED", "EXTRACTED",
                "TRANSLATED", "PARSED", "DATA_VALIDATED", "BUSINESS_VALIDATED", "RECOMMENDED"
            }:
                st.info(f"⏳ Background workflow is currently in stage `{details.get('processing_status')}`. Click Refresh in the sidebar to update.")

            # Metadata grid
            col_m1, col_m2, col_m3, col_m4 = st.columns(4)
            with col_m1:
                st.markdown(f"**Vendor Name:**\n\n{details.get('vendor_name', 'N/A')}")
                st.markdown(f"**Invoice Date:**\n\n{details.get('invoice_date', 'N/A')}")
            with col_m2:
                st.markdown(f"**PO Number:**\n\n`{details.get('po_number', 'N/A')}`")
                st.markdown(f"**Total Amount:**\n\n**{details.get('currency', 'USD')} {float(details.get('total_amount') or 0.0):,.2f}**")
            with col_m3:
                st.markdown(f"**Extraction Method:**\n\n`{details.get('extraction_method', 'N/A')}`")
                st.markdown(f"**Source Language:**\n\n`{details.get('source_language', 'en')}` (Confidence: {details.get('translation_confidence', 1.0):.2f})")
            with col_m4:
                st.markdown(f"**Audit Status:**\n\n`{details.get('validation_status', 'N/A')}`")
                st.markdown(f"**Processed Timestamp:**\n\n{str(details.get('processed_at') or '')[:19]}")

            # Discrepancies Section
            discrepancies = details.get("discrepancies", [])
            st.markdown("### Discrepancies & ERP Variances")
            if not discrepancies:
                st.success("🎉 No active discrepancies for this invoice. All fields matched ERP purchase orders.")
            else:
                for d in discrepancies:
                    sev = d.get("severity", "WARNING").upper()
                    sev_class = "discrepancy-critical" if sev == "CRITICAL" else "discrepancy-card"
                    st.markdown(f"""
                    <div class="{sev_class}">
                        <div class="discrepancy-title">⚠️ {d.get('field_name', '').upper()}: {sev} VARIANCE</div>
                        <div class="discrepancy-desc">{d.get('description', '')}</div>
                        <div style="font-size: 0.825rem; color: #475569; margin-top: 0.35rem;">
                            <strong>Invoice Value:</strong> <code>{d.get('invoice_value')}</code> |
                            <strong>ERP Expected Value:</strong> <code>{d.get('erp_value')}</code> |
                            <strong>Deviation:</strong> {d.get('deviation_pct', 0.0):.2f}%
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            # Line items
            line_items = details.get("line_items", [])
            st.markdown("### 📦 Extracted Line Items (English)")
            if line_items:
                items_df = pd.DataFrame(line_items)
                cols_to_show = ["line_number", "item_code", "description", "quantity", "unit_price", "line_total"]
                valid_cols = [c for c in cols_to_show if c in items_df.columns]
                st.dataframe(
                    items_df[valid_cols],
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "line_number": st.column_config.NumberColumn("Line #", format="%d", width="small"),
                        "item_code": st.column_config.TextColumn("SKU / Item Code", width="medium"),
                        "description": st.column_config.TextColumn("Description (English)", width="large"),
                        "quantity": st.column_config.NumberColumn("Quantity", format="%.2f", width="small"),
                        "unit_price": st.column_config.NumberColumn("Unit Price", format="%.2f", width="small"),
                        "line_total": st.column_config.NumberColumn("Line Total", format="%.2f", width="small"),
                    }
                )
            else:
                st.info("No line items extracted for this document.")

            # Raw & Translated Text Viewers (Collapsible)
            col_t1, col_t2 = st.columns(2)
            with col_t1:
                with st.expander("📄 Verbatim Raw Extracted Text", expanded=False):
                    st.text_area("Original document text as extracted:", value=details.get("raw_extracted_text") or "No raw text available.", height=260, disabled=True, key="raw_txt_view")
            with col_t2:
                with st.expander("🌐 English Translated Text & Metadata", expanded=False):
                    st.markdown(f"**Detected Source Language:** `{details.get('source_language', 'en')}` | **Confidence:** {float(details.get('translation_confidence') or 1.0):.2f}")
                    st.text_area("English translated content:", value=details.get("translated_text") or details.get("raw_extracted_text") or "No translated text available.", height=230, disabled=True, key="trans_txt_view")

            # Technical Audit & Checksum Metadata
            with st.expander("🔐 Cryptographic & Storage Audit Trail", expanded=False):
                col_c1, col_c2 = st.columns(2)
                with col_c1:
                    st.markdown(f"**SHA-256 Checksum:**\n\n`{details.get('file_checksum', 'N/A')}`")
                    st.markdown(f"**Source File Path:**\n\n`{details.get('file_path', 'N/A')}`")
                with col_c2:
                    st.markdown(f"**LangGraph Thread ID:**\n\n`{details.get('thread_id', 'N/A')}`")
                    st.markdown(f"**Tax Amount Billed:**\n\n**{details.get('currency', 'USD')} {float(details.get('tax_amount') or 0.0):,.2f}**")

            # Audit / Revision History
            feedback_history = details.get("human_feedback_history", [])
            if feedback_history:
                st.markdown("### 📝 Human Review & Revision Changelog")
                st.markdown("""
                <table class="diff-table">
                    <thead>
                        <tr>
                            <th>Field Name</th>
                            <th>Original Extracted Value</th>
                            <th>Auditor Corrected Value</th>
                            <th>Action</th>
                            <th>Auditor</th>
                            <th>Comments</th>
                            <th>Timestamp</th>
                        </tr>
                    </thead>
                    <tbody>
                """, unsafe_allow_html=True)

                rows_html = ""
                for h in feedback_history:
                    orig = h.get('original_value') or 'None'
                    corr = h.get('corrected_value') or 'None'
                    rows_html += f"""
                    <tr>
                        <td><strong>{h.get('field_name') or 'N/A'}</strong></td>
                        <td><span class="val-old">{orig}</span></td>
                        <td><span class="val-new">{corr}</span></td>
                        <td><code>{h.get('action')}</code></td>
                        <td>{h.get('corrected_by', 'auditor')}</td>
                        <td>{h.get('comments') or 'None'}</td>
                        <td>{str(h.get('created_at', ''))[:19]}</td>
                    </tr>
                    """

                st.markdown(rows_html + "</tbody></table>", unsafe_allow_html=True)
