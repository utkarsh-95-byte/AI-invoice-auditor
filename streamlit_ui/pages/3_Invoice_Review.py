"""Human-in-the-Loop Review & Approval Console."""

import streamlit as st
import pandas as pd
from streamlit_ui.api_client import OrchestratorAPIClient
from streamlit_ui.style import apply_custom_style, render_sidebar, get_recommendation_badge, get_status_badge

st.set_page_config(page_title="Human Review | AI Invoice Auditor", page_icon="⚖️", layout="wide")
apply_custom_style()
api = OrchestratorAPIClient()
render_sidebar(api)

st.title("⚖️ Human-in-the-Loop Review Console")
st.caption("Review flagged variances, execute one-click approvals/rejections, or edit headers and line items to trigger revalidation against ERP records.")

# 1. Action Notification Banner
if "review_action_result" in st.session_state:
    last = st.session_state["review_action_result"]
    act = last.get("action", "PROCESSED")
    if act == "APPROVE":
        bg_col = "#ecfdf5"
        border_col = "#10b981"
        title_text = "✅ Action Completed: Invoice Formally Approved"
        desc_text = f"Invoice <strong>{last.get('invoice_number', 'N/A')}</strong> has been approved. Active discrepancies are resolved and status is updated in PostgreSQL."
    elif act == "REJECT":
        bg_col = "#fef2f2"
        border_col = "#ef4444"
        title_text = "❌ Action Completed: Invoice Formally Rejected"
        desc_text = f"Invoice <strong>{last.get('invoice_number', 'N/A')}</strong> has been rejected. Processing terminated and recorded in PostgreSQL."
    elif act == "REVALIDATED_APPROVED":
        bg_col = "#ecfdf5"
        border_col = "#10b981"
        title_text = f"🎉 Revalidation Succeeded in Review Round #{last.get('round', 2)}!"
        desc_text = f"All auditor corrections (headers & line items) for Invoice <strong>{last.get('invoice_number', 'N/A')}</strong> matched ERP records with zero remaining variances."
    else:
        bg_col = "#fffbeb"
        border_col = "#f59e0b"
        title_text = f"⚠️ Revalidation Completed: Review Round #{last.get('round', 2)}"
        desc_text = f"Review Round #{last.get('round', 2)} revalidated against ERP records. {last.get('disc_count', 0)} discrepancy(ies) remain for Invoice <strong>{last.get('invoice_number', 'N/A')}</strong>."

    st.markdown(f"""
    <div style="background: {bg_col}; border: 1px solid {border_col}; border-radius: 8px; padding: 1.25rem; margin-bottom: 1.5rem;">
        <h4 style="margin: 0; color: #1e293b;">{title_text}</h4>
        <div style="margin-top: 0.5rem; color: #334155; font-size: 0.95rem;">{desc_text}</div>
    </div>
    """, unsafe_allow_html=True)
    if st.button("👉 Continue to Next Review Queue Item", type="primary", key="ack_review_btn"):
        del st.session_state["review_action_result"]
        st.rerun()

# 2. Fetch Review Queue
try:
    pending = api.get_pending_reviews()
except Exception as e:
    st.error(f"Failed to fetch review queue: {e}")
    pending = []

if not pending:
    st.success("🎉 **No invoices currently awaiting review.** All submissions have been approved or audited.")
    all_invoices = api.list_invoices()
    if all_invoices:
        st.info("You can inspect historical decisions or audit reports from the sidebar.")
else:
    st.warning(f"⚠️ There are **{len(pending)}** invoice(s) awaiting human auditor action.")

    inv_options = [p["invoice_id"] for p in pending]
    selected_inv_id = st.selectbox(
        "Select Invoice from Review Queue:",
        options=inv_options,
        format_func=lambda x: f"Invoice: {next((p.get('invoice_number') or 'Unknown') for p in pending if p['invoice_id'] == x)} | Vendor: {next((p.get('vendor_name') or 'N/A') for p in pending if p['invoice_id'] == x)} (Round #{next((p.get('review_count') or 1) for p in pending if p['invoice_id'] == x)})"
    )

    if selected_inv_id:
        inv = api.get_invoice(selected_inv_id)
        if inv:
            current_round = inv.get("review_count", 1)

            # Master Header Card (Full Width)
            st.markdown(f"""
            <div class="enterprise-card" style="border-left: 4px solid #f59e0b; margin-top: 1rem; margin-bottom: 1.5rem;">
                <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem;">
                    <div>
                        <h3 style="margin: 0; color: #1e293b; font-size: 1.35rem;">Reviewing Invoice: {inv.get('invoice_number', 'N/A')}</h3>
                        <div style="color: #64748b; font-size: 0.9rem; margin-top: 0.25rem;">
                            Vendor: <strong>{inv.get('vendor_name', 'N/A')}</strong> &nbsp;|&nbsp; 
                            PO: <code>{inv.get('po_number', 'N/A')}</code> &nbsp;|&nbsp; 
                            Current Cycle: <strong style="color: #2563eb;">Round #{current_round}</strong>
                        </div>
                    </div>
                    <div>
                        {get_recommendation_badge(inv.get('recommendation', 'MANUAL_REVIEW'))}
                        &nbsp;
                        {get_status_badge(inv.get('processing_status', 'AWAITING_REVIEW'))}
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # --- SECTION 1: Active Discrepancies & Variances (Full Width) ---
            st.subheader("🔍 Active Discrepancies & Variances")
            discrepancies = inv.get("discrepancies", [])
            if not discrepancies:
                st.success("🎉 No active discrepancies. All fields match ERP purchase orders.")
            else:
                for d in discrepancies:
                    sev = d.get("severity", "WARNING").upper()
                    sev_class = "discrepancy-critical" if sev == "CRITICAL" else "discrepancy-card"
                    st.markdown(f"""
                    <div class="{sev_class}" style="margin-bottom: 0.75rem;">
                        <div class="discrepancy-title">⚠️ {d.get('field_name', '').upper()}: {sev} VARIANCE</div>
                        <div class="discrepancy-desc">{d.get('description', '')}</div>
                        <div style="font-size: 0.85rem; color: #475569; margin-top: 0.4rem;">
                            <strong>Invoice Stated:</strong> <code>{d.get('invoice_value')}</code> &nbsp;|&nbsp; 
                            <strong>ERP Expected:</strong> <code>{d.get('erp_value')}</code> &nbsp;|&nbsp; 
                            <strong>Variance:</strong> {d.get('deviation_pct', 0.0):.2f}%
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)

            # --- SECTION 2: Invoice Overview Metrics (Full Width) ---
            st.subheader("📋 Extraction Details & Context")
            col_m1, col_m2, col_m3, col_m4, col_m5 = st.columns(5)
            with col_m1:
                st.markdown(f"**Vendor Name:**\n\n{inv.get('vendor_name', 'N/A')}")
            with col_m2:
                st.markdown(f"**PO Number:**\n\n`{inv.get('po_number', 'N/A')}`")
            with col_m3:
                st.markdown(f"**Invoice Date:**\n\n{inv.get('invoice_date', 'N/A')}")
            with col_m4:
                st.markdown(f"**Total Stated:**\n\n**{inv.get('currency', 'USD')} {float(inv.get('total_amount') or 0.0):,.2f}**")
            with col_m5:
                st.markdown(f"**Language:**\n\n`{inv.get('source_language', 'en')}` ({float(inv.get('translation_confidence') or 1.0):.2f})")

            st.markdown("<br>", unsafe_allow_html=True)

            # --- SECTION 3: Auditor Decision & Action Console (Full Width) ---
            st.subheader("⚡ Auditor Decision Center")
            st.caption("Perform an action on this invoice: edit headers and line items to revalidate against ERP, or grant one-click approval/rejection.")

            action_tab1, action_tab2, action_tab3 = st.tabs([
                "🔄 Edit & Revalidate",
                "✅ Approve",
                "❌ Reject"
            ])

            # Tab 1: Submit Edits & Revalidate (Headers + Line Items)
            with action_tab1:
                st.markdown("##### 📝 1. Edit Header Fields")
                st.caption("Modify header fields if needed. All mandatory fields (*) must have valid non-empty values.")

                col_h1, col_h2, col_h3 = st.columns(3)
                with col_h1:
                    edit_inv_num = st.text_input("Invoice Number *", value=inv.get("invoice_number") or "", key="e_inv_num")
                    edit_vendor = st.text_input("Vendor Name *", value=inv.get("vendor_name") or "", key="e_vendor")
                with col_h2:
                    edit_date = st.text_input("Invoice Date (YYYY-MM-DD) *", value=inv.get("invoice_date") or "2024-05-15", key="e_date")
                    edit_po = st.text_input("PO Number *", value=inv.get("po_number") or "", key="e_po")
                with col_h3:
                    edit_currency = st.text_input("Currency *", value=inv.get("currency") or "USD", key="e_curr")
                    edit_total = st.number_input("Total Amount *", value=float(inv.get("total_amount") or 0.0), min_value=0.0, format="%.2f", key="e_total")

                st.markdown("<br>", unsafe_allow_html=True)
                st.markdown("##### 📦 2. Edit Line Items")
                st.caption("You can edit any line item, correct SKU codes, descriptions, quantities, or prices, and add or remove rows. Descriptions are always displayed in English.")

                # Prepare DataFrame for data_editor
                raw_lines = inv.get("line_items") or []
                if raw_lines:
                    table_rows = []
                    for idx, item in enumerate(raw_lines, 1):
                        table_rows.append({
                            "line_number": int(item.get("line_number") or idx),
                            "item_code": str(item.get("item_code") or ""),
                            "description": str(item.get("description") or ""),
                            "quantity": float(item.get("quantity") or 0.0),
                            "unit_price": float(item.get("unit_price") or 0.0),
                            "line_total": float(item.get("line_total") or 0.0),
                        })
                    df_lines = pd.DataFrame(table_rows)
                else:
                    df_lines = pd.DataFrame({
                        "line_number": [1],
                        "item_code": [""],
                        "description": [""],
                        "quantity": [1.0],
                        "unit_price": [0.0],
                        "line_total": [0.0],
                    })

                edited_df = st.data_editor(
                    df_lines,
                    num_rows="dynamic",
                    use_container_width=True,
                    column_config={
                        "line_number": st.column_config.NumberColumn("Line #", min_value=1, step=1, required=True, width="small"),
                        "item_code": st.column_config.TextColumn("SKU / Item Code", width="medium"),
                        "description": st.column_config.TextColumn("Description (English)", required=True, width="large"),
                        "quantity": st.column_config.NumberColumn("Quantity", min_value=0.0, step=1.0, format="%.2f", required=True, width="small"),
                        "unit_price": st.column_config.NumberColumn("Unit Price", min_value=0.0, format="%.2f", required=True, width="small"),
                        "line_total": st.column_config.NumberColumn("Line Total", min_value=0.0, format="%.2f", required=True, width="small"),
                    },
                    key=f"editor_line_items_{selected_inv_id}_{current_round}"
                )

                # Helpful calculation summary
                calc_lines_sum = float(edited_df["line_total"].sum()) if not edited_df.empty and "line_total" in edited_df.columns else 0.0
                st.info(f"💡 **Line Items Subtotal:** `{edit_currency} {calc_lines_sum:,.2f}` | **Stated Header Total:** `{edit_currency} {edit_total:,.2f}`")

                st.markdown("<br>", unsafe_allow_html=True)
                st.markdown("##### 💬 3. Auditor Rationale & Submission")
                reval_comments = st.text_area("Revision Notes / Rationale:", placeholder="e.g., Corrected line item quantity and unit price to match ERP Purchase Order.", key="reval_cmt")
                reval_by = st.text_input("Auditor Name / ID:", value="Senior Auditor", key="reval_by")

                if st.button("🔄 Submit Corrections & Revalidate", type="primary", use_container_width=True):
                    # 1. Mandatory Header Fields Validation
                    required_dict = {
                        "Invoice Number": edit_inv_num,
                        "Vendor Name": edit_vendor,
                        "PO Number": edit_po,
                        "Invoice Date": edit_date,
                        "Currency": edit_currency
                    }
                    missing_fields = [k for k, v in required_dict.items() if not v or not str(v).strip()]
                    if edit_total <= 0.0:
                        missing_fields.append("Total Amount (must be > 0)")

                    if missing_fields:
                        st.error(f"❌ Revalidation blocked: The following mandatory fields are required: **{', '.join(missing_fields)}**")
                    else:
                        # 2. Package line items from edited DataFrame
                        cleaned_lines = []
                        for idx, row in edited_df.iterrows():
                            q = float(row.get("quantity") or 0.0)
                            p = float(row.get("unit_price") or 0.0)
                            lt = float(row.get("line_total") or (q * p))
                            cleaned_lines.append({
                                "line_number": int(row.get("line_number") or (idx + 1)),
                                "item_code": str(row.get("item_code") or "").strip(),
                                "description": str(row.get("description") or "").strip(),
                                "quantity": q,
                                "unit_price": p,
                                "line_total": round(lt, 2)
                            })

                        # 3. Collect corrections payload
                        corrections_payload = {
                            "invoice_number": edit_inv_num,
                            "vendor_name": edit_vendor,
                            "po_number": edit_po,
                            "invoice_date": edit_date,
                            "total_amount": edit_total,
                            "currency": edit_currency,
                            "line_items": cleaned_lines
                        }

                        with st.spinner(f"Submitting edits and triggering Review Round #{current_round + 1} revalidation..."):
                            res = api.submit_feedback(
                                invoice_id=selected_inv_id,
                                action="REVALIDATE",
                                corrections=corrections_payload,
                                comments=reval_comments,
                                corrected_by=reval_by
                            )

                            new_rec = res.get("new_recommendation")
                            remaining_disc = res.get("discrepancies", [])
                            new_round = res.get("review_count", current_round + 1)
                            action_type = "REVALIDATED_APPROVED" if (new_rec == "APPROVE" or len(remaining_disc) == 0) else "REVALIDATED_PENDING"

                            st.session_state["review_action_result"] = {
                                "action": action_type,
                                "invoice_id": selected_inv_id,
                                "invoice_number": edit_inv_num,
                                "round": new_round,
                                "disc_count": len(remaining_disc)
                            }
                            st.rerun()

            # Tab 2: Direct Approval
            with action_tab2:
                st.markdown("##### Accept & Approve Invoice")
                st.info("Approving accepts the invoice and marks it as Approved. Active discrepancies are resolved.")
                appr_comments = st.text_area("Approval Justification / Exception Notes:", placeholder="e.g., Authorized vendor price variance per Procurement Director approval.", key="appr_cmt")
                appr_by = st.text_input("Auditor Name / ID:", value="Senior Auditor", key="appr_by")

                if st.button("🟢 Confirm & Approve Invoice", type="primary", use_container_width=True):
                    with st.spinner("Recording approval decision..."):
                        res = api.submit_feedback(
                            invoice_id=selected_inv_id,
                            action="APPROVE",
                            corrections={},
                            comments=appr_comments,
                            corrected_by=appr_by
                        )
                        st.session_state["review_action_result"] = {
                            "action": "APPROVE",
                            "invoice_id": selected_inv_id,
                            "invoice_number": inv.get("invoice_number")
                        }
                        st.rerun()

            # Tab 3: Direct Rejection
            with action_tab3:
                st.markdown("##### Formally Reject Invoice")
                st.warning("Rejecting stops processing and records the invoice as Rejected.")
                rej_comments = st.text_area("Rejection Reason:", placeholder="e.g., Vendor PO mismatch; unauthorized billing item.", key="rej_cmt")
                rej_by = st.text_input("Auditor Name / ID:", value="Senior Auditor", key="rej_by")

                if st.button("🔴 Confirm & Reject Invoice", type="primary", use_container_width=True):
                    with st.spinner("Recording rejection decision..."):
                        res = api.submit_feedback(
                            invoice_id=selected_inv_id,
                            action="REJECT",
                            corrections={},
                            comments=rej_comments,
                            corrected_by=rej_by
                        )
                        st.session_state["review_action_result"] = {
                            "action": "REJECT",
                            "invoice_id": selected_inv_id,
                            "invoice_number": inv.get("invoice_number")
                        }
                        st.rerun()

            st.markdown("<br><hr>", unsafe_allow_html=True)

            # --- SECTION 4: Contextual Expanders (Tolerances, Texts, Cryptographic Hashes) ---
            with st.expander("⚙️ Active Validation Tolerances (from rules.yaml)", expanded=False):
                st.markdown("""
                - **Price Tolerance:** ±5.0%
                - **Quantity Tolerance:** 0.0% (Exact match required)
                - **Tax Tolerance:** ±2.0%
                - **Accepted Currencies:** `USD`, `EUR`, `INR`, `GBP`
                """)

            with st.expander("📄 Verbatim Raw & Translated Text", expanded=False):
                col_t1, col_t2 = st.columns(2)
                with col_t1:
                    st.text_area("Original document text as extracted:", value=inv.get("raw_extracted_text") or "No raw text available.", height=200, disabled=True, key="rev_raw_txt")
                with col_t2:
                    st.text_area("English translated content:", value=inv.get("translated_text") or inv.get("raw_extracted_text") or "No translated text available.", height=200, disabled=True, key="rev_trans_txt")

            with st.expander("🔐 Cryptographic Checksum & LangGraph Thread ID", expanded=False):
                st.markdown(f"- **File Checksum (SHA-256):** `{inv.get('file_checksum', 'N/A')}`")
                st.markdown(f"- **LangGraph Thread ID:** `{inv.get('thread_id', 'N/A')}`")
                st.markdown(f"- **File Path:** `{inv.get('file_path', 'N/A')}`")

            # --- SECTION 5: Revision History & Audit Changelog (Full Width) ---
            feedback_history = inv.get("human_feedback_history", [])
            if feedback_history:
                st.markdown("<br>", unsafe_allow_html=True)
                st.subheader("📝 Revision History & Audit Changelog")
                history_rows = []
                for h in feedback_history:
                    history_rows.append({
                        "Field": h.get("field_name") or "General",
                        "Prior Value": str(h.get("original_value") or "N/A"),
                        "Edited Value": str(h.get("corrected_value") or "N/A"),
                        "Action": h.get("action") or "EDIT",
                        "Auditor": h.get("corrected_by") or "auditor",
                        "Timestamp": str(h.get("created_at", ""))[:19],
                    })
                df_history = pd.DataFrame(history_rows)
                st.dataframe(
                    df_history,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Field": st.column_config.TextColumn("Field", width="medium"),
                        "Prior Value": st.column_config.TextColumn("Prior Value", width="medium"),
                        "Edited Value": st.column_config.TextColumn("Edited Value", width="medium"),
                        "Action": st.column_config.TextColumn("Action", width="small"),
                        "Auditor": st.column_config.TextColumn("Auditor", width="small"),
                        "Timestamp": st.column_config.TextColumn("Timestamp", width="medium"),
                    },
                )
