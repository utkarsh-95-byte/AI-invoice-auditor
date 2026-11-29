"""Validation domain schemas."""

from typing import List, Optional

from pydantic import BaseModel, Field


class DiscrepancyItem(BaseModel):
    """Detailed discrepancy found between invoice and PO / ERP."""
    field_name: str
    invoice_value: Optional[str] = None
    erp_value: Optional[str] = None
    deviation_pct: Optional[float] = 0.0
    severity: str = "WARNING"  # INFO, WARNING, CRITICAL
    description: str


class DataValidationResult(BaseModel):
    """Deterministic field completeness and arithmetic validation results."""
    is_valid: bool
    missing_fields: List[str] = Field(default_factory=list)
    arithmetic_errors: List[str] = Field(default_factory=list)
    tax_valid: bool = True
    calculated_total: float = 0.0
    reported_total: float = 0.0
    details: List[str] = Field(default_factory=list)


class BusinessValidationResult(BaseModel):
    """ERP match validation results."""
    is_valid: bool
    po_found: bool = True
    vendor_matched: bool = True
    discrepancies: List[DiscrepancyItem] = Field(default_factory=list)
    summary: str = ""
