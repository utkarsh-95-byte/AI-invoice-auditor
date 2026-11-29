#!/usr/bin/env python3
"""Generate presentation_defense_master_guide.pdf for Capstone Project Defense."""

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
            self.drawString(54, 752, "AI Invoice Auditor — Presentation & Defense Master Guide")
            self.setStrokeColor(colors.HexColor("#CBD5E1"))
            self.setLineWidth(0.5)
            self.line(54, 747, 558, 747)
            
        # Footer
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(54, 45, 558, 45)
        
        footer_text = "Capstone Presentation & Defense — A2A / MCP / Langfuse / Guardrails / LangGraph"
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
        topMargin=50,
        bottomMargin=50
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        "DocSubTitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10
    )
    h1_style = ParagraphStyle(
        "Heading1_Custom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=14.5,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=8,
        spaceAfter=4,
        keepWithNext=True
    )
    h2_style = ParagraphStyle(
        "Heading2_Custom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12.5,
        textColor=colors.HexColor("#0369A1"),
        spaceBefore=6,
        spaceAfter=3,
        keepWithNext=True
    )
    body_style = ParagraphStyle(
        "Body_Custom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.2,
        leading=11.5,
        textColor=colors.HexColor("#334155"),
        spaceAfter=3.5
    )
    bullet_style = ParagraphStyle(
        "Bullet_Custom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11.2,
        textColor=colors.HexColor("#334155"),
        leftIndent=10,
        spaceAfter=2.5
    )
    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.2,
        leading=9.8,
        textColor=colors.HexColor("#1E293B")
    )
    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10.5,
        textColor=colors.white
    )
    script_box_style = ParagraphStyle(
        "ScriptBox",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=7.6,
        leading=10.6,
        textColor=colors.HexColor("#1E3A8A")
    )

    story = []

    # ================= PAGE 1 =================
    # Title Banner
    story.append(Paragraph("AI Invoice Auditor — Presentation & Defense Master Guide", title_style))
    story.append(Paragraph("<b>Capstone Defense Companion:</b> Problem Statement, Architectural Bottlenecks, Trade-Off Justifications, 15 Services, and Individual Speaking Scripts.", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#1E3A8A"), spaceAfter=8))

    # Section 1: Problem Statement & Bottlenecks
    story.append(Paragraph("1. Problem Statement & Bottlenecks in the Older Version", h1_style))
    story.append(Paragraph("<b>The Core Problem:</b> Enterprise invoice auditing requires ingesting multi-format (PDF, DOCX, scanned images), multilingual documents, extracting structured financial line items, validating them against ERP Purchase Orders, detecting arithmetic and tax variances, flagging discrepancies, and answering natural language audit inquiries through RAG.", body_style))
    story.append(Paragraph("<b>Why the Older Version Failed in Enterprise Production (The Bottlenecks):</b>", h2_style))
    story.append(Paragraph("1. <b>Tight Monolithic Coupling & Cascading Failures:</b> All 11 agents ran as in-process sequential functions inside a single LangGraph loop. If an OCR task failed or translation timed out, the entire graph crashed, dropping the in-flight state. No agent could be updated, restarted, or scaled independently.", bullet_style))
    story.append(Paragraph("2. <b>Spaghetti Tool Access & Security Violations:</b> Agents directly executed raw Python functions and ran direct SQL queries against database tables and ERP systems without a standardized tool abstraction (no MCP), risking SQL injection and breaking compliance.", bullet_style))
    story.append(Paragraph("3. <b>Blind Execution (Zero Observability):</b> Debugging relied strictly on unformatted terminal print logs. There was no distributed tracing across agent handoffs, no tracking of latency or token costs, and no way to measure whether RAG answers were factual or hallucinated.", bullet_style))
    story.append(Paragraph("4. <b>Security & Prompt Vulnerability (Unprotected LLMs):</b> User queries were fed directly into LLMs without screening for prompt injection (<code>ignore previous instructions</code>, <code>jailbreak</code>). Third-party invoice text was ingested blindly into RAG prompts, opening the door to indirect prompt injection.", bullet_style))
    story.append(Spacer(1, 4))

    # Section 2: How Modern Stack Solves Bottlenecks
    story.append(Paragraph("2. How the Modern Stack Solves These Bottlenecks", h1_style))
    story.append(Paragraph("• <b>Agent-to-Agent Protocol (A2A):</b> Decouples specialized reasoning into autonomous Google ADK microservices (<code>translation-agent</code> :9001, <code>business-validation-agent</code> :9002, <code>reporting-agent</code> :9003) communicating via Agent Cards (<code>/.well-known/agent.json</code>) and task endpoints (<code>POST /tasks/send</code>) with isolated execution lifecycles.", bullet_style))
    story.append(Paragraph("• <b>Model Context Protocol (MCP):</b> Extracts all tool and data operations into 5 dedicated MCP servers (<code>document-mcp</code>, <code>translation-mcp</code>, <code>validation-erp-mcp</code>, <code>rag-mcp</code>, <code>reporting-audit-mcp</code>), standardizing tool schemas over HTTP/JSON-RPC and isolating backend databases from agents.", bullet_style))
    story.append(Paragraph("• <b>Langfuse Observability:</b> End-to-end distributed tracing using 32-character OpenTelemetry-compliant trace IDs. Captures latency, token counts, and costs per span. Logs quantitative RAG Triad scores (Context Relevance, Groundedness, Answer Relevance) and redacts PII before transmission.", bullet_style))
    story.append(Paragraph("• <b>Responsible AI Guardrails:</b> Enforces a 3-layer security perimeter: Input Guard (length, toxicity, prompt injection), Context Sanitizer (neutralizes instruction markers like <code>System:</code> in invoice text), and Output Guard (screens generated answers before caching or delivery).", bullet_style))
    story.append(PageBreak())

    # ================= PAGE 2 =================
    # Section 3: Integration Approaches & Trade-offs
    story.append(Paragraph("3. Integration Approaches & Architectural Trade-offs", h1_style))
    story.append(Paragraph("Comparison of architectural paths considered versus the chosen implementation:", body_style))

    tradeoff_data = [
        [Paragraph("Component", table_header_style), Paragraph("Alternative Paths Considered", table_header_style), Paragraph("Why We Chose Our Specific Architecture", table_header_style)],
        [
            Paragraph("<b>A2A Integration</b>", table_cell_style),
            Paragraph("• Option A: In-process Python imports.<br/>• Option B: Async message queues (Kafka / RabbitMQ).", table_cell_style),
            Paragraph("<b>Chosen: Standardized HTTP/JSON-RPC REST with Agent Cards</b>.<br/>Option A retains monolithic coupling. Option B adds massive operational overhead and conflicts with synchronous LangGraph step transitions. HTTP REST complies with Google ADK standards and allows independent microservice scaling and testing.", table_cell_style)
        ],
        [
            Paragraph("<b>MCP Tooling</b>", table_cell_style),
            Paragraph("• Option A: Embedded in-memory tool libraries inside each agent.<br/>• Option B: Standalone containerized MCP microservices.", table_cell_style),
            Paragraph("<b>Chosen: Dedicated Containerized MCP Servers (Ports 8101–8105)</b>.<br/>Option A creates dependency bloat (mixing heavy Tesseract C libraries into agent code). Dedicated microservices encapsulate dependencies, expose typed JSON-RPC endpoints, and allow shared tool consumption across agents.", table_cell_style)
        ],
        [
            Paragraph("<b>Observability</b>", table_cell_style),
            Paragraph("• Option A: ELK Stack (Elasticsearch) or Prometheus/Grafana.<br/>• Option B: Langfuse SDK with OTEL trace wrapper.", table_cell_style),
            Paragraph("<b>Chosen: Langfuse Distributed Tracing</b>.<br/>ELK/Prometheus monitor system infrastructure, not LLM reasoning. Langfuse natively understands prompts, model aliases, token usage, nested agent spans, and logs quantitative RAG Triad evaluation scores.", table_cell_style)
        ],
        [
            Paragraph("<b>Guardrails</b>", table_cell_style),
            Paragraph("• Option A: Cloud vendor APIs (AWS Bedrock Guardrails, Azure Content Safety).<br/>• Option B: In-pipeline layered Guardrail Service.", table_cell_style),
            Paragraph("<b>Chosen: In-Pipeline Config-Driven Guardrail Service (<code>configs/guardrails.yaml</code>)</b>.<br/>Cloud APIs introduce round-trip network latency, per-request billing, and vendor lock-in. An in-pipeline service executes in sub-milliseconds with zero API costs and integrates directly into LangGraph conditional edges.", table_cell_style)
        ]
    ]

    t_tradeoff = Table(tradeoff_data, colWidths=[90, 155, 259])
    t_tradeoff.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_tradeoff)
    story.append(Spacer(1, 6))

    # Section 4: Why 15 Services & Breakdown
    story.append(Paragraph("4. Why 15 Services Instead of 6-7 Services?", h1_style))
    story.append(Paragraph(
        "<b>Old Architecture (~6-7 Services):</b> Monolithic Backend, Postgres, Qdrant, Redis, Mock ERP, Streamlit.<br/>"
        "<b>Current Architecture (15 Services):</b> 1. <code>postgres</code> (5432) | 2. <code>redis</code> (6379) | 3. <code>qdrant</code> (6333) | 4. <code>litellm</code> (4000) | 5. <code>mock-erp</code> (8001) | 6. <code>document-mcp</code> (8101) | 7. <code>translation-mcp</code> (8102) | 8. <code>validation-erp-mcp</code> (8103) | 9. <code>rag-mcp</code> (8104) | 10. <code>reporting-audit-mcp</code> (8105) | 11. <code>translation-agent</code> (9001) | 12. <code>business-validation-agent</code> (9002) | 13. <code>reporting-agent</code> (9003) | 14. <code>agent-orchestrator</code> (8000) | 15. <code>streamlit-ui</code> (8501).",
        body_style
    ))
    story.append(Paragraph("<b>Key Justifications for 15 Separate Services:</b>", h2_style))
    story.append(Paragraph("1. <b>Fault Isolation (Blast Radius Containment):</b> A segmentation fault in Tesseract OCR or a timeout in PDF parsing in <code>document-mcp</code> cannot crash the <code>agent-orchestrator</code> or disrupt active database transactions.", bullet_style))
    story.append(Paragraph("2. <b>Heterogeneous Resource Scaling:</b> OCR and embedding tasks are CPU/GPU-intensive; business validation is lightweight I/O. Decoupled containers allow independent resource allocation and horizontal scaling.", bullet_style))
    story.append(Paragraph("3. <b>Security & ERP Boundary Governance:</b> Enterprise compliance forbids giving AI agents direct SQL access to ERP databases. Housing <code>mock-erp</code> in its own container and exposing it strictly via <code>validation-erp-mcp</code> enforces zero-trust boundaries.", bullet_style))
    story.append(Paragraph("4. <b>Clean Division of Responsibility:</b> Tools (MCP) execute actions; Specialists (A2A) reason about business logic; Orchestrator (LangGraph) manages state transitions and interrupts.", bullet_style))
    story.append(PageBreak())

    # ================= PAGE 3 =================
    # Section 5: Presenter 1 & Presenter 2
    story.append(Paragraph("5. 4-Person Team Distribution & Defense Scripts (Part 1)", h1_style))
    story.append(Paragraph("Role assignments, owned code files, and speaking scripts for Presenters 1 and 2:", body_style))

    # Presenter 1
    story.append(Paragraph("Person 1: Security, Safety & Observability Lead", h2_style))
    story.append(Paragraph("<b>Scope Owned:</b> <code>guardrails/</code> (<code>guardrail_service.py</code>, <code>input_guard.py</code>, <code>output_guard.py</code>, <code>prompt_injection_guard.py</code>, <code>configs/guardrails.yaml</code>), <code>observability/</code> (<code>langfuse.py</code>, <code>tracing.py</code>, <code>redaction.py</code>).", body_style))
    story.append(Paragraph("<b>Presentation Slides:</b> Slide 1: Securing Agentic Workflows with Guardrails | Slide 2: Enterprise Observability with Langfuse.", body_style))
    script1 = (
        "<b>Speaking Script:</b><br/>"
        "\"In the older version, our system operated blindly and without protection. A malicious user could inject prompts, or a scanned invoice could contain adversarial text instructing our LLM to ignore audit rules. To solve this, I designed and implemented our Centralized Guardrail Service and Langfuse Observability stack.<br/><br/>"
        "On the security side, every incoming query passes through our Input Guardrail to block prompt injections, toxic patterns, and oversized payloads. Furthermore, when our RAG pipeline retrieves invoice text, my context sanitizer neutralizes instruction markers like 'System:' or 'Assistant:', treating third-party invoice data strictly as inert evidence.<br/><br/>"
        "On the observability side, I integrated Langfuse with OpenTelemetry tracing. Every user query and invoice workflow gets a unique 32-character trace ID. Langfuse records execution latency, token costs, and evaluates every RAG answer against the RAG Triad—Answer Relevance, Context Relevance, and Groundedness. This ensures that only verified, hallucination-free answers reach our auditors.\""
    )
    t_script1 = Table([[Paragraph(script1, script_box_style)]], colWidths=[504])
    t_script1.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_script1)
    story.append(Spacer(1, 8))

    # Presenter 2
    story.append(Paragraph("Person 2: Ingestion & Document Tooling Specialist", h2_style))
    story.append(Paragraph("<b>Scope Owned:</b> <code>document-mcp</code> (:8101), <code>translation-mcp</code> (:8102), <code>translation-agent</code> (Google ADK A2A :9001), File watcher, SHA-256 duplicate detection, OCR extraction engine.", body_style))
    story.append(Paragraph("<b>Presentation Slides:</b> Slide 1: Document Processing via Model Context Protocol (MCP) | Slide 2: Autonomous Multilingual Translation via A2A.", body_style))
    script2 = (
        "<b>Speaking Script:</b><br/>"
        "\"In the older project, file ingestion, OCR parsing, and translation were hardcoded directly inside sequential LangGraph nodes. If a PDF was corrupted or OCR crashed, the entire pipeline stalled. I decoupled this by engineering two standalone MCP microservices and our first Google ADK A2A agent.<br/><br/>"
        "First, document-mcp runs on port 8101. It handles file hashing to catch duplicate invoices instantly, detects document MIME types, and routes extraction to pdfplumber, docx, or Tesseract OCR.<br/><br/>"
        "Second, I built our Translation Agent on port 9001 using Google ADK, connected via the Agent-to-Agent protocol. When an invoice in Spanish, German, or Japanese arrives, the orchestrator dispatches an A2A task. The Translation Agent discovers tools from translation-mcp (port 8102), leverages our Redis translation cache for sub-second responses, and returns standardized English text alongside a translation confidence score.\""
    )
    t_script2 = Table([[Paragraph(script2, script_box_style)]], colWidths=[504])
    t_script2.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_script2)
    story.append(PageBreak())

    # ================= PAGE 4 =================
    # Section 5: Presenter 3 & Presenter 4
    story.append(Paragraph("5. 4-Person Team Distribution & Defense Scripts (Part 2)", h1_style))
    story.append(Paragraph("Role assignments, owned code files, and speaking scripts for Presenters 3 and 4:", body_style))

    # Presenter 3
    story.append(Paragraph("Person 3: Enterprise Validation & ERP Integration Specialist", h2_style))
    story.append(Paragraph("<b>Scope Owned:</b> <code>validation-erp-mcp</code> (:8103), <code>business-validation-agent</code> (Google ADK A2A :9002), <code>mock-erp</code> service (:8001), <code>configs/rules.yaml</code> rules engine.", body_style))
    story.append(Paragraph("<b>Presentation Slides:</b> Slide 1: ERP Boundary & Tool Decoupling with Validation MCP | Slide 2: Autonomous Business Validation via A2A & Rules Engine.", body_style))
    script3 = (
        "<b>Speaking Script:</b><br/>"
        "\"In the earlier version, business validation was tightly coupled, and agents had direct database queries into ERP tables. In an enterprise setting, this violates security and audit compliance. I resolved this by establishing a strict architectural boundary around enterprise data and deploying an autonomous Business Validation Agent.<br/><br/>"
        "I containerized our Mock ERP system behind a dedicated REST API on port 8001. Then, I implemented validation-erp-mcp on port 8103. Agents cannot touch the ERP database; they must invoke typed MCP tools like get_purchase_order and calculate_discrepancies.<br/><br/>"
        "On top of this, I built the Business Validation Agent on port 9002 using Google ADK. It cross-checks invoice line items against ERP Purchase Orders based on our configurable rules in configs/rules.yaml—enforcing 0% quantity tolerance, ±5% unit price variance, and ±2% tax calculation. Any variance is automatically classified into INFO, WARNING, or CRITICAL discrepancies.\""
    )
    t_script3 = Table([[Paragraph(script3, script_box_style)]], colWidths=[504])
    t_script3.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_script3)
    story.append(Spacer(1, 8))

    # Presenter 4
    story.append(Paragraph("Person 4: System Architecture, Reporting & Vector Search Lead", h2_style))
    story.append(Paragraph("<b>Scope Owned:</b> <code>agent-orchestrator</code> (LangGraph state machine, conditional edges, PostgreSQL checkpointer), <code>reporting-agent</code> (Google ADK A2A :9003) & <code>reporting-audit-mcp</code> (:8105), <code>rag-mcp</code> (:8104) & Qdrant vector indexing, Human-in-the-Loop review interrupt (<code>audit.human_feedback</code>), Docker Compose 15-container stack configuration.", body_style))
    story.append(Paragraph("<b>Presentation Slides:</b> Slide 1: LangGraph State Machine & Human-in-the-Loop Interrupts | Slide 2: A2A Reporting, RAG MCP Indexing, and 15-Service Microservice Orchestration.", body_style))
    script4 = (
        "<b>Speaking Script:</b><br/>"
        "\"My role was bringing all these components together into a cohesive, resilient architecture. I developed the central LangGraph orchestrator, our Reporting Agent, the RAG indexing system, and containerized our 15-service stack.<br/><br/>"
        "While my teammates built the specialized A2A agents and MCP tools, I engineered the LangGraph state machine that coordinates them. Crucially, I implemented Human-in-the-Loop audit compliance. If our Business Validation or Reporting Agent flags an invoice as 'MANUAL_REVIEW', the orchestrator pauses execution and checkpoints state to PostgreSQL. In the Streamlit UI, human auditors review discrepancies and submit corrections. I ensured all auditor adjustments are inserted immutably into audit.human_feedback—the raw extracted OCR values are never overwritten.<br/><br/>"
        "Finally, once approved, our Reporting Agent on port 9003 uses reporting-audit-mcp to generate both structured JSON and executive HTML reports, while rag-mcp chunks and indexes the verified document into Qdrant for semantic search. Everything runs in harmony across 15 Docker containers managed via Docker Compose.\""
    )
    t_script4 = Table([[Paragraph(script4, script_box_style)]], colWidths=[504])
    t_script4.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t_script4)

    # Build PDF
    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Successfully generated: {output_path}")

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "presentation_defense_master_guide.pdf"
    build_pdf(out)
