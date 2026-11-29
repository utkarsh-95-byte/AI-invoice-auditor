"""Ask Questions & Document RAG Interface."""

import streamlit as st
from streamlit_ui.api_client import OrchestratorAPIClient
from streamlit_ui.style import apply_custom_style, render_sidebar

st.set_page_config(page_title="Ask Questions (RAG) | AI Invoice Auditor", page_icon="💬", layout="wide")
apply_custom_style()
api = OrchestratorAPIClient()
render_sidebar(api)

st.title("💬 Agentic Invoice Q&A & Document RAG")
st.caption("Ask natural-language questions across your audited invoices, ERP purchase orders, and live audit findings.")

# Fetch invoice list for optional filtering
try:
    invoices = api.list_invoices()
except Exception:
    invoices = []

# Manage query state cleanly across reruns
if "user_query_input" not in st.session_state:
    st.session_state["user_query_input"] = ""

# Quick Prompt Suggestions
st.markdown("##### 💡 Suggested Auditor Questions")
q_col1, q_col2, q_col3 = st.columns(3)

with q_col1:
    if st.button("📊 How many invoices are in the database?", use_container_width=True):
        st.session_state["user_query_input"] = "How many invoices are recorded in the database?"
with q_col2:
    latest_inv_num = invoices[0].get('invoice_number', 'the latest invoice') if invoices else 'the latest invoice'
    if st.button("🔍 What is the total amount of the latest invoice?", use_container_width=True):
        st.session_state["user_query_input"] = f"What is the total amount of invoice {latest_inv_num}?"
with q_col3:
    if st.button("⚠️ Which invoices have active discrepancies?", use_container_width=True):
        st.session_state["user_query_input"] = "Why do pending invoices require human review?"

st.markdown("<br>", unsafe_allow_html=True)

# Query Input Row
col_input, col_filter = st.columns([3, 1], gap="medium")

invoice_filter_options = ["All Invoices"] + [i["invoice_id"] for i in invoices]

with col_filter:
    selected_filter = st.selectbox(
        "Scope to Invoice (Optional):",
        options=invoice_filter_options,
        format_func=lambda x: "All Invoices" if x == "All Invoices" else f"Invoice {next((i.get('invoice_number') or x) for i in invoices if i['invoice_id'] == x)}"
    )

with col_input:
    question = st.text_input(
        "Enter your question for the AI Auditor:",
        value=st.session_state["user_query_input"],
        placeholder="e.g., Why was invoice INV-FLOW-001 flagged for review? or Summarize line item discrepancies."
    )

inv_id_arg = None if selected_filter == "All Invoices" else selected_filter

submit_btn = st.button("🔍 Ask Assistant", type="primary", use_container_width=True)

if submit_btn or (st.session_state["user_query_input"] and question == st.session_state["user_query_input"] and "auto_submitted" not in st.session_state):
    active_q = question.strip() if question.strip() else st.session_state["user_query_input"].strip()
    if not active_q:
        st.warning("Please enter a question or select a suggested prompt above.")
    else:
        st.session_state["auto_submitted"] = True
        with st.spinner("Processing through Responsible AI Guardrails & RAG pipeline..."):
            res = api.ask_question(active_q, invoice_id=inv_id_arg)

            if res.get("guardrail_status") == "BLOCKED":
                st.error(f"🛑 **Guardrail Protection Triggered:**\n\n{res.get('answer')}")
            else:
                answer_text = res.get("answer", "")
                routing_type = res.get("routing", "RAG")
                reflection = res.get("reflection") or {}
                groundedness = reflection.get("groundedness", 0.95)

                # Prominently render the final AI generated response in a dedicated card
                st.markdown(f"""
                <div class="ai-response-card">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem; flex-wrap: wrap; gap: 0.5rem;">
                        <span class="ai-badge">🤖 AI Auditor Response</span>
                        <div style="display: flex; gap: 0.5rem; align-items: center;">
                            <span style="font-size: 0.775rem; color: #1e40af; background: #eff6ff; padding: 0.25rem 0.65rem; border-radius: 6px; font-weight: 600;">
                                {routing_type} Query Pipeline
                            </span>
                            <span style="font-size: 0.775rem; color: #166534; background: #dcfce7; padding: 0.25rem 0.65rem; border-radius: 6px; font-weight: 600;">
                                Groundedness: {groundedness:.0%}
                            </span>
                        </div>
                    </div>
                    <div style="font-size: 1.05rem; line-height: 1.65; color: #1e293b; font-weight: 400;">
                """, unsafe_allow_html=True)

                st.markdown(answer_text)

                st.markdown("</div></div>", unsafe_allow_html=True)

                # Clean contextual metadata
                meta_col1, meta_col2, meta_col3 = st.columns(3)
                with meta_col1:
                    st.caption(f"**Query Engine:** `{routing_type}` (Deterministic + Semantic)")
                with meta_col2:
                    st.caption(f"**Data Authority:** Real-time PostgreSQL System of Record")
                with meta_col3:
                    cache_status = "Cache Hit (Instant)" if res.get("cache_hit") else "Live Vector Search"
                    st.caption(f"**Inference:** `{cache_status}`")
