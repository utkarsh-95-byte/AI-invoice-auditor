"""Reporting domain schemas."""

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from shared.schemas.validation import DiscrepancyItem


class RecommendationEnum(str, Enum):
    APPROVE = "APPROVE"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    REJECT = "REJECT"


class AuditReport(BaseModel):
    """Structured audit report for an invoice."""
    invoice_id: str
    invoice_number: Optional[str] = None
    vendor_name: Optional[str] = None
    po_number: Optional[str] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = "USD"
    source_language: Optional[str] = "en"
    translation_confidence: Optional[float] = 1.0
    recommendation: RecommendationEnum = RecommendationEnum.MANUAL_REVIEW
    recommendation_reason: str = ""
    missing_fields: List[str] = Field(default_factory=list)
    discrepancies: List[DiscrepancyItem] = Field(default_factory=list)
    line_item_count: int = 0
    generated_at: str = ""
    summary: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)
