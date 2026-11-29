"""Mock ERP Pydantic response schemas."""

from datetime import date
from typing import List, Optional

from pydantic import BaseModel


class VendorResponse(BaseModel):
    vendor_id: str
    vendor_name: str
    country_code: Optional[str] = None
    currency: str = "USD"
    payment_terms: Optional[str] = None
    status: str = "ACTIVE"


class POLineItemResponse(BaseModel):
    line_number: int
    sku_code: str
    description: str
    quantity: float
    unit_price: float
    line_total: float


class PurchaseOrderResponse(BaseModel):
    po_number: str
    vendor_id: str
    order_date: date
    total_amount: float
    currency: str = "USD"
    status: str = "OPEN"
    line_items: List[POLineItemResponse] = []


class SKUResponse(BaseModel):
    sku_code: str
    description: str
    standard_unit_price: float
    currency: str = "USD"
    uom: str = "EA"
    category: Optional[str] = None
