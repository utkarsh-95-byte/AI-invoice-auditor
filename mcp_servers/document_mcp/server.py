"""Document Processing MCP Server."""

import os
import re
from typing import Any, Dict

from mcp_servers.base_mcp import BaseMCPServer
from shared.utils.hash import calculate_file_checksum
from shared.utils.logger import get_logger

logger = get_logger("document_mcp")

server = BaseMCPServer(name="document-mcp", port=8101)


def scan_incoming_directory(directory_path: str) -> Dict[str, Any]:
    """Scan incoming directory for new invoices."""
    if not os.path.exists(directory_path):
        os.makedirs(directory_path, exist_ok=True)
    files = [
        os.path.join(directory_path, f)
        for f in os.listdir(directory_path)
        if os.path.isfile(os.path.join(directory_path, f))
    ]
    return {"file_paths": files, "count": len(files)}


def calc_checksum(file_path: str) -> Dict[str, Any]:
    """Calculate SHA-256 checksum of a document."""
    if not os.path.exists(file_path):
        return {"error": f"File {file_path} does not exist"}
    checksum = calculate_file_checksum(file_path)
    return {"file_path": file_path, "checksum": checksum}


def detect_document_type(file_path: str) -> Dict[str, Any]:
    """Identify file extension and extraction strategy."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return {"doc_type": "pdf", "strategy": "pdfplumber_with_ocr_fallback"}
    elif ext in [".docx", ".doc"]:
        return {"doc_type": "docx", "strategy": "python_docx"}
    elif ext in [".png", ".jpg", ".jpeg", ".tiff"]:
        return {"doc_type": "image", "strategy": "tesseract_ocr"}
    return {"doc_type": "unknown", "strategy": "raw_text"}


def extract_pdf_text(file_path: str) -> Dict[str, Any]:
    """Extract embedded text from digital PDF using pdfplumber."""
    try:
        import pdfplumber
        text = ""
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        if len(text.strip()) > 30:
            return {"extracted_text": text, "method": "pdfplumber", "pages": len(pdf.pages)}
    except Exception as e:
        logger.debug(f"pdfplumber extraction failed or not installed: {e}")

    # Fallback to OCR if embedded text layer is absent or pdfplumber is missing
    return perform_ocr(file_path)


def extract_docx_text(file_path: str) -> Dict[str, Any]:
    """Extract text from DOCX using python-docx."""
    try:
        import docx
        doc = docx.Document(file_path)
        full_text = []
        for p in doc.paragraphs:
            if p.text:
                full_text.append(p.text)
        for table in doc.tables:
            for row in table.rows:
                full_text.append(" | ".join(cell.text.strip() for cell in row.cells))
        return {"extracted_text": "\n".join(full_text), "method": "docx"}
    except Exception as e:
        logger.debug(f"docx extraction error: {e}")
        # Try raw reading or fallback
        with open(file_path, "rb") as f:
            content = f.read().decode("utf-8", errors="ignore")
        return {"extracted_text": content, "method": "raw_fallback"}


def perform_ocr(file_path: str) -> Dict[str, Any]:
    """Perform Tesseract OCR on scanned document or PDF."""
    try:
        import pytesseract
        from PIL import Image
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            from pdf2image import convert_from_path
            images = convert_from_path(file_path)
            ocr_text = ""
            for img in images:
                ocr_text += pytesseract.image_to_string(img) + "\n"
            return {"extracted_text": ocr_text, "method": "tesseract_ocr"}
        else:
            img = Image.open(file_path)
            ocr_text = pytesseract.image_to_string(img)
            return {"extracted_text": ocr_text, "method": "tesseract_ocr"}
    except Exception as e:
        logger.debug(f"Tesseract OCR failed/not available: {e}")
        # Fallback reading
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                return {"extracted_text": f.read(), "method": "text_fallback"}
        except Exception:
            return {"extracted_text": f"[DOCUMENT CONTENT FROM {os.path.basename(file_path)}]", "method": "dummy_fallback"}


def _rule_based_fallback_parse(raw_text: str) -> Dict[str, Any]:
    """Enhanced deterministic regex fallback parser."""
    parsed = {
        "invoice_number": None,
        "invoice_date": None,
        "vendor_name": None,
        "po_number": None,
        "currency": "USD",
        "total_amount": None,
        "tax_amount": None,
        "line_items": []
    }

    # Invoice Number: require word boundaries and explicit labels
    inv_match = re.search(
        r"(?i)\b(?:invoice|factura|rechnung|facture|debit\s*note)\s*(?:no\.?|number|#|num)?\s*[:\s#]*([A-Z0-9\-_/]{3,})\b",
        raw_text
    )
    if inv_match:
        val = inv_match.group(1).strip()
        if val.lower() not in {"to", "we", "translate", "invoice", "the", "date", "from", "for"}:
            parsed["invoice_number"] = val

    # PO Number: require word boundaries to avoid matching inside words like "Transporte"
    po_match = re.search(
        r"(?i)\b(?:po|p\.o\.|purchase\s*order|pedido|bestell(?:ung|nummer))\s*(?:no\.?|number|#|ref(?:erence)?)?[:\s#]*([A-Z0-9\-_]{3,})\b",
        raw_text
    )
    if po_match:
        val = po_match.group(1).strip()
        if val.lower() not in {"to", "we", "rt", "rte", "reference", "po", "none", "order"}:
            parsed["po_number"] = val

    # Date
    date_match = re.search(r"(?i)\b(?:date|fecha|datum)\s*[:\s]*([0-9]{1,4}[-/.][0-9]{1,2}[-/.][0-9]{1,4})\b", raw_text)
    if not date_match:
        date_match = re.search(r"\b([0-9]{4}-[0-9]{2}-[0-9]{2})\b", raw_text)
    if date_match:
        parsed["invoice_date"] = date_match.group(1).strip()

    # Vendor Name: check first few non-empty lines
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    for ln in lines[:4]:
        if not re.search(r"(?i)\b(invoice|factura|rechnung|facture|date|po|tel|fax|email|phone)\b", ln):
            if len(ln) > 3 and not re.match(r"^[0-9\W]+$", ln):
                parsed["vendor_name"] = ln
                break

    # Total Amount
    tot_match = re.search(
        r"(?i)(?:total\s*amount|grand\s*total|amount\s*due|gesamtbetrag|total)\s*[:\s]*[\$€£₹¥]?\s*([0-9,]+(?:\.[0-9]{2})?)",
        raw_text
    )
    if tot_match:
        try:
            parsed["total_amount"] = float(tot_match.group(1).replace(",", ""))
        except Exception:
            pass

    # Tax Amount
    tax_match = re.search(r"(?i)(?:tax|iva|steuern|vat)\s*(?:\([^)]*\))?\s*[:\s]*[\$€£₹¥]?\s*([0-9,]+(?:\.[0-9]{2})?)", raw_text)
    if tax_match:
        try:
            parsed["tax_amount"] = float(tax_match.group(1).replace(",", ""))
        except Exception:
            pass

    # Currency
    if "€" in raw_text or "EUR" in raw_text:
        parsed["currency"] = "EUR"
    elif "£" in raw_text or "GBP" in raw_text:
        parsed["currency"] = "GBP"
    elif "₹" in raw_text or "INR" in raw_text:
        parsed["currency"] = "INR"
    elif "¥" in raw_text or "JPY" in raw_text:
        parsed["currency"] = "JPY"
    else:
        parsed["currency"] = "USD"

    # Line item table detection (pipe-delimited or space-separated)
    pipe_rows = re.findall(
        r"(?i)(SKU-[0-9A-Z]+)\s*\|\s*([^|]+?)\s*\|\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*[\$€£₹¥]?\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*[\$€£₹¥]?\s*([0-9]+(?:\.[0-9]+)?)",
        raw_text
    )
    for idx, (sku, desc, qty, price, total) in enumerate(pipe_rows, 1):
        parsed["line_items"].append({
            "line_number": idx,
            "item_code": sku.strip(),
            "description": desc.strip(),
            "quantity": float(qty),
            "unit_price": float(price),
            "line_total": float(total)
        })

    if not parsed["line_items"]:
        space_rows = re.findall(
            r"(?i)\b(SKU-[0-9A-Z]+)\s+([A-Za-z0-9\s\-]+?)\s+([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)\b",
            raw_text
        )
        for idx, (sku, desc, qty, price, total) in enumerate(space_rows, 1):
            parsed["line_items"].append({
                "line_number": idx,
                "item_code": sku.strip(),
                "description": desc.strip(),
                "quantity": float(qty),
                "unit_price": float(price),
                "line_total": float(total)
            })

    if parsed["total_amount"] is None and parsed["line_items"]:
        sub = sum(item["line_total"] for item in parsed["line_items"])
        tax = parsed["tax_amount"] or 0.0
        parsed["total_amount"] = round(sub + tax, 2)

    return parsed


def parse_invoice_fields(raw_text: str) -> Dict[str, Any]:
    """
    Hybrid invoice parsing:
    1. Try LiteLLM gateway with invoice_parsing prompt for robust structured extraction.
    2. Normalize currency, dates, arithmetic, and filter invalid tokens (e.g., 'To', 'we').
    3. Fall back to enhanced deterministic regex parser if LiteLLM is unavailable.
    """
    if not raw_text or not raw_text.strip():
        return _rule_based_fallback_parse("")

    try:
        import json

        from llm.client import get_llm_client
        llm = get_llm_client()

        prompt = f"""Extract structured invoice fields in valid JSON matching this schema:
{{
  "invoice_number": str or null,
  "invoice_date": "YYYY-MM-DD" or null,
  "vendor_name": str or null,
  "po_number": str or null,
  "currency": "USD" | "EUR" | "INR" | "GBP",
  "total_amount": float or null,
  "tax_amount": float or null,
  "line_items": [
    {{"line_number": int, "item_code": str or null, "description": "English translated item description", "quantity": float, "unit_price": float, "line_total": float}}
  ]
}}

CRITICAL REQUIREMENTS:
1. All line item descriptions MUST be translated into clear, accurate English (e.g., 'Cajas de cartón' -> 'Cardboard boxes', 'Cước vận tải biển' -> 'Ocean freight charges', 'Phí xếp hàng' -> 'Loading charges', 'Sicherheitswesten' -> 'Safety vests'). Never output untranslated foreign words in the description field.
2. Every line item MUST contain valid numeric quantity, unit_price, and line_total.

Document Text:
\"\"\"{raw_text}\"\"\"

Output ONLY valid raw JSON."""

        resp = llm.generate_completion(
            model_alias="invoice-reasoning",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"},
            workflow_stage="document_parsing",
        )
        clean = resp.strip()
        if clean.startswith("```"):
            clean = clean.replace("```json", "").replace("```", "").strip()

        parsed = json.loads(clean)

        # Sanitize invoice_number against common stop-words
        inv_no = parsed.get("invoice_number")
        if inv_no:
            inv_str = str(inv_no).strip()
            if inv_str.lower() in {"to", "we", "translate", "invoice", "the", "a", "an", "none", "null", "n/a", "date", "from"}:
                parsed["invoice_number"] = None
            else:
                parsed["invoice_number"] = inv_str
        else:
            parsed["invoice_number"] = None

        # Sanitize po_number
        po_no = parsed.get("po_number")
        if po_no:
            po_str = str(po_no).strip()
            if po_str.lower() in {"to", "we", "rt", "rte", "reference", "po", "none", "null", "n/a"}:
                parsed["po_number"] = None
            else:
                parsed["po_number"] = po_str
        else:
            parsed["po_number"] = None

        # Currency normalization
        curr = str(parsed.get("currency") or "USD").upper()
        if curr in {"$", "US$", "USD"}:
            parsed["currency"] = "USD"
        elif curr in {"€", "EUR"}:
            parsed["currency"] = "EUR"
        elif curr in {"£", "GBP"}:
            parsed["currency"] = "GBP"
        elif curr in {"₹", "INR"}:
            parsed["currency"] = "INR"
        else:
            parsed["currency"] = curr

        # Ensure line items have line_number and correct numeric values
        line_items = parsed.get("line_items") or []
        cleaned_items = []
        for idx, item in enumerate(line_items, 1):
            q = float(item.get("quantity") or 0.0)
            p = float(item.get("unit_price") or 0.0)
            lt = float(item.get("line_total") or (q * p))
            cleaned_items.append({
                "line_number": int(item.get("line_number") or idx),
                "item_code": item.get("item_code"),
                "description": str(item.get("description") or ""),
                "quantity": q,
                "unit_price": p,
                "line_total": round(lt, 2)
            })
        parsed["line_items"] = cleaned_items

        # Ensure total_amount is a valid float
        if parsed.get("total_amount") is not None:
            parsed["total_amount"] = float(parsed["total_amount"])
        elif cleaned_items:
            sub = sum(item["line_total"] for item in cleaned_items)
            tax = float(parsed.get("tax_amount") or 0.0)
            parsed["total_amount"] = round(sub + tax, 2)

        return parsed
    except Exception as e:
        logger.warning(f"Hybrid LLM extraction failed or timed out ({e}). Using deterministic regex fallback.")
        return _rule_based_fallback_parse(raw_text)


# Register tools
server.register_tool(
    name="scan_incoming_directory",
    description="Scan directory for new invoice files to process",
    input_schema={"type": "object", "properties": {"directory_path": {"type": "string"}}, "required": ["directory_path"]},
    handler=scan_incoming_directory
)
server.register_tool(
    name="calculate_file_checksum",
    description="Compute SHA-256 content checksum of invoice file",
    input_schema={"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
    handler=calc_checksum
)
server.register_tool(
    name="detect_document_type",
    description="Determine file format and parsing strategy",
    input_schema={"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
    handler=detect_document_type
)
server.register_tool(
    name="extract_pdf_text",
    description="Extract text from digital PDF with OCR fallback",
    input_schema={"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
    handler=extract_pdf_text
)
server.register_tool(
    name="extract_docx_text",
    description="Extract text from DOCX file",
    input_schema={"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
    handler=extract_docx_text
)
server.register_tool(
    name="perform_ocr",
    description="Perform OCR on scanned invoice or image",
    input_schema={"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
    handler=perform_ocr
)
server.register_tool(
    name="parse_invoice_fields",
    description="Extract structured invoice fields and line items from text",
    input_schema={"type": "object", "properties": {"raw_text": {"type": "string"}}, "required": ["raw_text"]},
    handler=parse_invoice_fields
)

app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8101)
