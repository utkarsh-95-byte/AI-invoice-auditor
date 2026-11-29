"""Invoice domain schemas."""

from datetime import date
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """Line item within an invoice."""
    line_number: int
    item_code: Optional[str] = None
    description: str
    quantity: float
    unit_price: float
    line_total: float


class ExtractedInvoiceData(BaseModel):
    """Structured fields extracted from raw invoice text."""
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    vendor_name: Optional[str] = None
    po_number: Optional[str] = None
    currency: Optional[str] = "USD"
    total_amount: Optional[float] = None
    tax_amount: Optional[float] = 0.0
    line_items: List[LineItem] = Field(default_factory=list)
    raw_text: Optional[str] = None
    extracted_raw: Optional[Dict[str, Any]] = Field(default_factory=dict)


class InvoiceRecord(BaseModel):
    """Durable invoice record stored in database."""
    invoice_id: str
    file_path: str
    file_checksum: str
    extraction_method: str
    raw_extracted_text: str
    invoice_number: Optional[str] = None
    vendor_name: Optional[str] = None
    po_number: Optional[str] = None
    invoice_date: Optional[date] = None
    currency: Optional[str] = "USD"
    total_amount: Optional[float] = None
    tax_amount: Optional[float] = None
    validation_status: str = "PENDING"
    source_language: Optional[str] = "en"
    translated_text: Optional[str] = None
    translation_confidence: Optional[float] = 1.0
    recommendation: Optional[str] = "REVIEW"
    processing_status: str = "RECEIVED"
    thread_id: Optional[str] = None
