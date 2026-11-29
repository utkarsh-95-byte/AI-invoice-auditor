#!/usr/bin/env python3
"""Generate direcotry_explain.pdf for Capstone Project Defense."""

import os
import sys
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.pdfgen import canvas

class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas to dynamically compute and print total page numbers."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        
        # Header (pages > 1)
        if self._pageNumber > 1:
            self.drawString(54, 750, "AI Invoice Auditor — Codebase Directory & Reviewer Navigation Guide")
            self.setStrokeColor(colors.HexColor("#CBD5E1"))
            self.setLineWidth(0.5)
            self.line(54, 745, 558, 745)
            
        # Footer
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(54, 45, 558, 45)
        
        footer_text = "Capstone Defense Preparation — Google ADK / LangGraph / A2A / MCP / Langfuse / Guardrails"
        self.drawString(54, 32, footer_text)
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(558, 32, page_str)
        self.restoreState()


def build_pdf(output_path: str):
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54
    )

    styles = getSampleStyleSheet()

    # Custom typography styles
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=6
    )
    subtitle_style = ParagraphStyle(
        "DocSubTitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#475569"),
        spaceAfter=14
    )
    h1_style = ParagraphStyle(
        "Heading1_Custom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True
    )
    h2_style = ParagraphStyle(
        "Heading2_Custom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#0369A1"),
        spaceBefore=8,
        spaceAfter=4,
        keepWithNext=True
    )
    body_style = ParagraphStyle(
        "Body_Custom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
        spaceAfter=5
    )
    bullet_style = ParagraphStyle(
        "Bullet_Custom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11.5,
        textColor=colors.HexColor("#334155"),
        leftIndent=12,
        spaceAfter=3
    )
    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#1E293B")
    )
    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=colors.white
    )
    code_inline_style = ParagraphStyle(
        "CodeInline",
        parent=styles["Normal"],
        fontName="Courier-Bold",
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#0F172A")
    )
    box_text_style = ParagraphStyle(
        "BoxText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11.5,
        textColor=colors.HexColor("#1E3A8A")
    )

    story = []

    # Title Banner
    story.append(Paragraph("AI Invoice Auditor — Codebase Directory & Reviewer Navigation Guide", title_style))
    story.append(Paragraph("<b>Capstone Project Defense Reference:</b> Microservice Mapping, File-by-File Breakdown, Code Anchors, and Team Implementation Distribution.", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1E3A8A"), spaceAfter=10))

    # Section 1: "Show Me The Code" Cheat Sheet
    story.append(Paragraph("1. 'Show Me The Code' — Reviewer Quick-Navigation Cheat Sheet", h1_style))
    story.append(Paragraph("Use this index when reviewers ask for immediate proof of implementation during the oral defense:", body_style))

    cheat_data = [
        [
            Paragraph("Reviewer Query", table_header_style),
            Paragraph("File Location", table_header_style),
            Paragraph("Key Code Section / Function / Responsibility", table_header_style)
        ],
        [
            Paragraph("<b>Where is A2A implemented?</b>", table_cell_style),
            Paragraph("<code>agents/base_a2a.py</code>", code_inline_style),
            Paragraph("<code>BaseA2AAgent</code> class, <code>GET /.well-known/agent.json</code> (Agent Card), and <code>POST /tasks/send</code> handler.", table_cell_style)
        ],
        [
            Paragraph("<b>Where is A2A called by Orchestrator?</b>", table_cell_style),
            Paragraph("<code>orchestrator/clients/a2a_client.py</code><br/><code>orchestrator/graph/nodes.py</code>", code_inline_style),
            Paragraph("<code>A2AClient.send_task()</code> invoked inside <code>translation_node</code> (L118), <code>business_validation_node</code> (L219), and <code>recommendation_node</code> (L260).", table_cell_style)
        ],
        [
            Paragraph("<b>Where are MCP Tool Servers defined?</b>", table_cell_style),
            Paragraph("<code>mcp_servers/base_mcp.py</code><br/><code>mcp_servers/*_mcp/server.py</code>", code_inline_style),
            Paragraph("<code>BaseMCPServer</code> registering tool endpoints on Ports 8101-8105 (e.g. <code>extract_pdf_text</code>, <code>check_required_fields</code>, <code>chunk_invoice_document</code>).", table_cell_style)
        ],
        [
            Paragraph("<b>Where are MCP tools called?</b>", table_cell_style),
            Paragraph("<code>orchestrator/clients/mcp_client.py</code><br/><code>orchestrator/graph/nodes.py</code>", code_inline_style),
            Paragraph("<code>MCPClient.call_tool()</code> invoked in <code>monitor_node</code>, <code>extractor_node</code>, <code>parsing_node</code>, and <code>data_validation_node</code>.", table_cell_style)
        ],
        [
            Paragraph("<b>Where is Langfuse Tracing implemented?</b>", table_cell_style),
            Paragraph("<code>observability/langfuse.py</code>", code_inline_style),
            Paragraph("<code>LangFuseTracker</code> class: <code>ensure_otel_trace_id()</code> (32-char hex), <code>trace_event()</code>, and <code>log_score()</code> for RAG metrics.", table_cell_style)
        ],
        [
            Paragraph("<b>Where are Guardrails enforced?</b>", table_cell_style),
            Paragraph("<code>guardrails/guardrail_service.py</code><br/><code>guardrails/prompt_injection_guard.py</code>", code_inline_style),
            Paragraph("<code>validate_input()</code> (length & injection regex), <code>sanitize_retrieved_context()</code> (neutralizes prompts in invoice text), and <code>validate_output()</code>.", table_cell_style)
        ],
        [
            Paragraph("<b>Where is Main LangGraph built?</b>", table_cell_style),
            Paragraph("<code>orchestrator/graph/main_graph.py</code>", code_inline_style),
            Paragraph("<code>build_invoice_graph()</code>: node additions, conditional edges (<code>check_duplicate_decision</code>, <code>review_decision</code>), and checkpointer.", table_cell_style)
        ],
        [
            Paragraph("<b>Where are the 11 Agent Nodes?</b>", table_cell_style),
            Paragraph("<code>orchestrator/graph/nodes.py</code>", code_inline_style),
            Paragraph("Full logic for monitor, extractor, translation, parsing, data validation, business validation, recommendation, human review, revalidation, report, indexing.", table_cell_style)
        ],
        [
            Paragraph("<b>Where is RAG Subgraph & Reflection?</b>", table_cell_style),
            Paragraph("<code>orchestrator/graph/rag_graph/graph.py</code><br/><code>.../rag_graph/reflection.py</code>", code_inline_style),
            Paragraph("<code>build_query_rag_graph()</code>: <code>reflect_node</code> computes RAG Triad (relevance, groundedness), checks >0.70 threshold, and drives 3-retry loop.", table_cell_style)
        ],
        [
            Paragraph("<b>Where is Human-in-the-Loop handled?</b>", table_cell_style),
            Paragraph("<code>orchestrator/graph/nodes.py</code><br/><code>streamlit_ui/pages/3_Invoice_Review.py</code>", code_inline_style),
            Paragraph("<code>human_review_node</code> calls <code>interrupt()</code>. Auditor inputs are stored in <code>audit.human_feedback</code> without overwriting raw OCR values.", table_cell_style)
        ],
        [
            Paragraph("<b>Where are business rules configured?</b>", table_cell_style),
            Paragraph("<code>configs/rules.yaml</code>", code_inline_style),
            Paragraph("Price variance (±5%), quantity variance (0%), tax variance (±2%), required fields, accepted currencies, and auto-approval threshold (0.95).", table_cell_style)
        ]
    ]

    t_cheat = Table(cheat_data, colWidths=[120, 130, 254])
    t_cheat.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_cheat)
    story.append(Spacer(1, 12))

    # Section 2: Why 15 Services & Service Mapping
    story.append(Paragraph("2. Why 15 Microservices Instead of 6-7 Services?", h1_style))
    story.append(Paragraph(
        "In our older version, 6-7 monolithic containers ran all logic in one Python process. In our current enterprise stack, <b>15 microservices</b> run in Docker Compose. "
        "This decoupling provides four critical architectural benefits: (1) <b>Fault Isolation:</b> OCR crashes in <code>document-mcp</code> cannot crash the LangGraph state machine; "
        "(2) <b>Heterogeneous Scaling:</b> Heavy embedding/translation services scale independently; (3) <b>Zero-Trust Security:</b> ERP tables are inaccessible to AI agents and isolated behind HTTP; "
        "(4) <b>Clean Responsibility:</b> Tools (MCP) execute actions, Specialists (A2A) reason, and LangGraph orchestrates workflow state.",
        body_style
    ))

    services_data = [
        [Paragraph("Port", table_header_style), Paragraph("Container Service", table_header_style), Paragraph("Category", table_header_style), Paragraph("Architectural Responsibility", table_header_style)],
        [Paragraph("5432", code_inline_style), Paragraph("postgres", code_inline_style), Paragraph("Database", table_cell_style), Paragraph("Durable PostgreSQL 16 with isolated <code>langgraph</code>, <code>audit</code>, and <code>erp</code> schemas.", table_cell_style)],
        [Paragraph("6379", code_inline_style), Paragraph("redis", code_inline_style), Paragraph("Cache", table_cell_style), Paragraph("In-memory cache for machine translations and validated RAG query-answer pairs.", table_cell_style)],
        [Paragraph("6333", code_inline_style), Paragraph("qdrant", code_inline_style), Paragraph("Vector Store", table_cell_style), Paragraph("Vector database storing semantic chunks of processed invoices and audit reports.", table_cell_style)],
        [Paragraph("4000", code_inline_style), Paragraph("litellm", code_inline_style), Paragraph("LLM Gateway", table_cell_style), Paragraph("Centralized gateway proxying Bedrock/OpenAI models using unified aliases.", table_cell_style)],
        [Paragraph("8001", code_inline_style), Paragraph("mock-erp", code_inline_style), Paragraph("Enterprise Data", table_cell_style), Paragraph("Isolated FastAPI master data service exposing POs, vendors, and SKUs over REST.", table_cell_style)],
        [Paragraph("8101", code_inline_style), Paragraph("document-mcp", code_inline_style), Paragraph("MCP Tool", table_cell_style), Paragraph("Tools: SHA-256 duplicate hashing, MIME detection, PDF/DOCX/OCR extraction.", table_cell_style)],
        [Paragraph("8102", code_inline_style), Paragraph("translation-mcp", code_inline_style), Paragraph("MCP Tool", table_cell_style), Paragraph("Tools: Language identification, multilingual English translation, cache lookup.", table_cell_style)],
        [Paragraph("8103", code_inline_style), Paragraph("validation-erp-mcp", code_inline_style), Paragraph("MCP Tool", table_cell_style), Paragraph("Tools: Field completeness, arithmetic total matching, tax calculation, ERP queries.", table_cell_style)],
        [Paragraph("8104", code_inline_style), Paragraph("rag-mcp", code_inline_style), Paragraph("MCP Tool", table_cell_style), Paragraph("Tools: Semantic chunking, embedding generation via LiteLLM, Qdrant search, reranking.", table_cell_style)],
        [Paragraph("8105", code_inline_style), Paragraph("reporting-audit-mcp", code_inline_style), Paragraph("MCP Tool", table_cell_style), Paragraph("Tools: JSON report generation, HTML audit report rendering, schema verification.", table_cell_style)],
        [Paragraph("9001", code_inline_style), Paragraph("translation-agent", code_inline_style), Paragraph("A2A Specialist", table_cell_style), Paragraph("Google ADK autonomous agent handling language translation and confidence scoring.", table_cell_style)],
        [Paragraph("9002", code_inline_style), Paragraph("business-validation-agent", code_inline_style), Paragraph("A2A Specialist", table_cell_style), Paragraph("Google ADK autonomous agent cross-validating invoice line items against POs.", table_cell_style)],
        [Paragraph("9003", code_inline_style), Paragraph("reporting-agent", code_inline_style), Paragraph("A2A Specialist", table_cell_style), Paragraph("Google ADK autonomous agent formulating audit recommendations (APPROVE/REVIEW/REJECT).", table_cell_style)],
        [Paragraph("8000", code_inline_style), Paragraph("agent-orchestrator", code_inline_style), Paragraph("Orchestrator", table_cell_style), Paragraph("LangGraph state machine coordinator, checkpointer, and primary REST API gateway.", table_cell_style)],
        [Paragraph("8501", code_inline_style), Paragraph("streamlit-ui", code_inline_style), Paragraph("Frontend UI", table_cell_style), Paragraph("5-page web console: Dashboard, Invoices, Human Review, Reports, RAG Q&A.", table_cell_style)]
    ]

    t_serv = Table(services_data, colWidths=[38, 110, 80, 276])
    t_serv.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#0369A1")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(t_serv)
    story.append(PageBreak())

    # Section 3: Detailed Folder-by-Folder and File-by-File Explanation
    story.append(Paragraph("3. Detailed File-by-File Breakdown & Code Anatomy", h1_style))
    story.append(Paragraph("A comprehensive structural directory reference describing what each file does:", body_style))

    # Subsection: agents/
    story.append(Paragraph("A. <code>agents/</code> — Google ADK Autonomous Agents (A2A Protocol)", h2_style))
    story.append(Paragraph("• <b><code>base_a2a.py</code></b>: Defines <code>BaseA2AAgent</code>. Automates <code>GET /.well-known/agent.json</code> (Agent Card metadata) and handles <code>POST /tasks/send</code> request/response lifecycles.", bullet_style))
    story.append(Paragraph("• <b><code>translation/server.py</code></b> (Port 9001): Implements the autonomous Translation Agent. Calls <code>translation-mcp</code> (:8102) for language translation and checks Redis translation cache.", bullet_style))
    story.append(Paragraph("• <b><code>business_validation/server.py</code></b> (Port 9002): Implements Business Validation Agent. Receives parsed invoice data, calls <code>validation-erp-mcp</code> (:8103) to fetch POs from <code>mock-erp</code>, and calculates line discrepancies.", bullet_style))
    story.append(Paragraph("• <b><code>reporting/server.py</code></b> (Port 9003): Implements Reporting Agent. Formulates recommendation (APPROVE/REVIEW/REJECT) and renders audit reports via <code>reporting-audit-mcp</code> (:8105).", bullet_style))
    story.append(Spacer(1, 6))

    # Subsection: mcp_servers/
    story.append(Paragraph("B. <code>mcp_servers/</code> — Model Context Protocol (MCP) Tool Servers", h2_style))
    story.append(Paragraph("• <b><code>base_mcp.py</code></b>: FastMCP base wrapper exposing <code>GET /tools/list</code> and <code>POST /tools/call</code> over standardized JSON-RPC.", bullet_style))
    story.append(Paragraph("• <b><code>document_mcp/server.py</code></b> (Port 8101): Tools: <code>calculate_file_checksum</code>, <code>detect_document_type</code>, <code>extract_pdf_text</code>, <code>extract_docx_text</code>, <code>perform_ocr</code>, <code>parse_invoice_fields</code>.", bullet_style))
    story.append(Paragraph("• <b><code>translation_mcp/server.py</code></b> (Port 8102): Tools: <code>detect_language</code>, <code>translate_to_english</code>, <code>get_translation_cache</code>, <code>save_translation_cache</code>.", bullet_style))
    story.append(Paragraph("• <b><code>validation_erp_mcp/server.py</code></b> (Port 8103): Tools: <code>check_required_fields</code>, <code>validate_invoice_totals</code>, <code>validate_tax_calculation</code>, <code>get_purchase_order</code>, <code>get_vendor_details</code>, <code>calculate_discrepancies</code>.", bullet_style))
    story.append(Paragraph("• <b><code>rag_mcp/server.py</code></b> (Port 8104): Tools: <code>chunk_invoice_document</code>, <code>generate_embeddings</code>, <code>retrieve_semantic_chunks</code>, <code>rerank_chunks</code>.", bullet_style))
    story.append(Paragraph("• <b><code>reporting_audit_mcp/server.py</code></b> (Port 8105): Tools: <code>generate_json_report</code>, <code>generate_html_report</code>, <code>format_recommendation</code>.", bullet_style))
    story.append(Spacer(1, 6))

    # Subsection: orchestrator/
    story.append(Paragraph("C. <code>orchestrator/</code> — LangGraph Workflow Engine & API Gateway", h2_style))
    story.append(Paragraph("• <b><code>main.py</code></b> (Port 8000): FastAPI application hosting <code>POST /invoices/process</code>, <code>POST /query/ask</code>, <code>GET /review/pending</code>, and <code>POST /review/submit</code>.", bullet_style))
    story.append(Paragraph("• <b><code>graph/state.py</code></b>: Defines <code>InvoiceGraphState</code> and <code>QueryGraphState</code> tracking all graph attributes.", bullet_style))
    story.append(Paragraph("• <b><code>graph/main_graph.py</code></b>: Builds the primary invoice LangGraph StateGraph. Links entry points, sequential edges, and conditional edges (<code>check_duplicate_decision</code>, <code>review_decision</code>) with the PostgreSQL checkpointer.", bullet_style))
    story.append(Paragraph("• <b><code>graph/nodes.py</code></b>: The 11 agent nodes: <code>monitor_node</code>, <code>extractor_node</code>, <code>translation_node</code>, <code>parsing_node</code>, <code>data_validation_node</code>, <code>business_validation_node</code>, <code>recommendation_node</code>, <code>human_review_node</code>, <code>revalidate_node</code>, <code>report_node</code>, <code>indexing_node</code>.", bullet_style))
    story.append(Paragraph("• <b><code>graph/edges.py</code></b>: Routing decisions: terminates if duplicate; interrupts to human review if discrepancy requires manual review.", bullet_style))
    story.append(Paragraph("• <b><code>graph/rag_graph/</code></b>: RAG LangGraph subgraph. <code>graph.py</code> compiles the flow; <code>retrieval.py</code> (Agent 8) searches Qdrant; <code>augmentation.py</code> (Agent 9) reranks and sanitizes context; <code>generation.py</code> (Agent 10) calls LiteLLM; <code>reflection.py</code> (Agent 11) evaluates RAG Triad scores and controls the 3-attempt retry loop; <code>indexing.py</code> (Agent 7) creates vector embeddings.", bullet_style))
    story.append(Paragraph("• <b><code>clients/</code></b>: <code>a2a_client.py</code> (calls ports 9001-9003) and <code>mcp_client.py</code> (calls ports 8101-8105).", bullet_style))
    story.append(Paragraph("• <b><code>persistence/</code></b>: <code>checkpointer.py</code> (LangGraph PostgreSQL checkpointer) and <code>invoice_repository.py</code> (CRUD for invoices, reports, and human feedback).", bullet_style))
    story.append(Paragraph("• <b><code>watcher.py</code></b>: Background file watcher polling <code>/app/storage/incoming</code> for instant invoice ingestion.", bullet_style))
    story.append(Spacer(1, 6))

    # Subsection: guardrails/ & observability/
    story.append(Paragraph("D. <code>guardrails/</code> & <code>observability/</code> — Responsible AI & Telemetry", h2_style))
    story.append(Paragraph("• <b><code>guardrails/guardrail_service.py</code></b>: Coordinates <code>InputGuard</code> (length, violence, prompt injection) and <code>OutputGuard</code>. Features <code>sanitize_retrieved_context()</code> which strips instruction markers from invoice text.", bullet_style))
    story.append(Paragraph("• <b><code>guardrails/prompt_injection_guard.py</code></b>: Regex and pattern matcher detecting jailbreaks ('ignore previous instructions', 'dan mode', 'system prompt override').", bullet_style))
    story.append(Paragraph("• <b><code>observability/langfuse.py</code></b>: <code>LangFuseTracker</code> class. Converts trace IDs to 32-character hex OTEL format, manages spans, and logs quantitative RAG Triad scores via <code>log_score()</code>.", bullet_style))
    story.append(Paragraph("• <b><code>observability/redaction.py</code></b>: Masks sensitive API tokens, passwords, and PII from trace payloads before shipping to Langfuse.", bullet_style))
    story.append(Spacer(1, 6))

    # Subsection: configs/, database/, streamlit_ui/
    story.append(Paragraph("E. <code>configs/</code>, <code>database/</code>, and <code>streamlit_ui/</code>", h2_style))
    story.append(Paragraph("• <b><code>configs/rules.yaml</code></b>: Validation rules: required fields, tolerances (price ±5%, qty 0%, tax ±2%), and auto-approve threshold (0.95).", bullet_style))
    story.append(Paragraph("• <b><code>configs/guardrails.yaml</code></b>: Guardrail policy: max input length (2000), violence threshold (0.5), and blocked injection phrases.", bullet_style))
    story.append(Paragraph("• <b><code>database/init/</code></b>: SQL scripts initializing <code>langgraph</code> (checkpoints), <code>erp</code> (POs, vendors, SKUs), and <code>audit</code> (invoice audit trail, feedback).", bullet_style))
    story.append(Paragraph("• <b><code>streamlit_ui/pages/</code></b>: 5 pages: <code>1_Dashboard.py</code> (analytics), <code>2_Invoices.py</code> (upload/table), <code>3_Invoice_Review.py</code> (human review), <code>4_Audit_Reports.py</code> (HTML viewer), <code>5_Ask_Questions.py</code> (RAG Q&A).", bullet_style))
    story.append(Spacer(1, 12))

    # Section 4: 4-Person Presentation Distribution
    story.append(Paragraph("4. 4-Person Presentation Distribution & Talking Points", h1_style))
    story.append(Paragraph("Role assignments and slide ownership for the capstone team defense:", body_style))

    team_data = [
        [Paragraph("Team Member", table_header_style), Paragraph("Assigned Implementation Scope", table_header_style), Paragraph("Key Presentation Talking Points", table_header_style)],
        [
            Paragraph("<b>Person 1</b><br/>Security & Observability Lead", table_cell_style),
            Paragraph("• <code>guardrails/</code> (Input, Context, Output)<br/>• <code>observability/</code> (Langfuse, Redaction)<br/>• <code>configs/guardrails.yaml</code>", table_cell_style),
            Paragraph("Explains blind execution and prompt injection vulnerabilities in older version. Demonstrates 3-layer guardrail defense and Langfuse distributed tracing dashboard with RAG Triad scores.", table_cell_style)
        ],
        [
            Paragraph("<b>Person 2</b><br/>Ingestion & Document Tooling Specialist", table_cell_style),
            Paragraph("• <code>document-mcp</code> (:8101)<br/>• <code>translation-mcp</code> (:8102)<br/>• <code>translation-agent</code> (:9001 - A2A)", table_cell_style),
            Paragraph("Explains OCR bottlenecks in older version. Demonstrates SHA-256 duplicate catching, multi-format extraction via Document MCP, and multilingual translation using Google ADK Translation Agent with Redis caching.", table_cell_style)
        ],
        [
            Paragraph("<b>Person 3</b><br/>Enterprise Validation & ERP Specialist", table_cell_style),
            Paragraph("• <code>validation-erp-mcp</code> (:8103)<br/>• <code>business-validation-agent</code> (:9002 - A2A)<br/>• <code>mock-erp</code> (:8001) & <code>rules.yaml</code>", table_cell_style),
            Paragraph("Explains direct database query security flaws in older version. Demonstrates Mock ERP REST isolation, typed Validation MCP tools, and Business Validation Agent tolerance checks (0% qty, ±5% price).", table_cell_style)
        ],
        [
            Paragraph("<b>Person 4</b><br/>Architecture, Reporting & RAG Lead", table_cell_style),
            Paragraph("• <code>agent-orchestrator</code> (LangGraph)<br/>• <code>reporting-agent</code> (:9003 - A2A)<br/>• <code>rag-mcp</code> (:8104) & <code>docker-compose.yml</code>", table_cell_style),
            Paragraph("Explains monolithic LangGraph failure in older version. Demonstrates LangGraph state machine, Human-in-the-Loop review interrupts, immutable feedback storage, dual JSON/HTML reports, and 15-container Docker orchestration.", table_cell_style)
        ]
    ]

    t_team = Table(team_data, colWidths=[110, 160, 234])
    t_team.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_team)

    # Build the document
    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Successfully generated: {output_path}")

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "direcotry_explain.pdf"
    build_pdf(out)
