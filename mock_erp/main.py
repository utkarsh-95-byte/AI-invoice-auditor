"""Mock ERP FastAPI Service."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status

from mock_erp.database import get_purchase_order_by_number, get_sku_by_code, get_vendor_by_id
from mock_erp.schemas import PurchaseOrderResponse, SKUResponse, VendorResponse
from mock_erp.sync_erp_data import sync_all_erp_data
from shared.utils.logger import get_logger

logger = get_logger("mock_erp")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Sync ERP mock data on startup
    try:
        sync_all_erp_data()
    except Exception as e:
        logger.warning(f"Startup ERP sync failed: {e}")
    yield


app = FastAPI(
    title="Mock ERP Master Data Service",
    version="1.0.0",
    description="Provides authoritative enterprise purchase order and vendor master data over HTTP.",
    lifespan=lifespan
)


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "healthy", "service": "mock-erp"}


@app.get("/po/{po_number}", response_model=PurchaseOrderResponse, tags=["Purchase Orders"])
def get_po(po_number: str):
    """Retrieve purchase order header and line items."""
    po = get_purchase_order_by_number(po_number)
    if not po:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase order '{po_number}' not found in ERP records."
        )
    return po


@app.get("/vendor/{vendor_id}", response_model=VendorResponse, tags=["Vendors"])
def get_vendor(vendor_id: str):
    """Retrieve vendor master record."""
    vendor = get_vendor_by_id(vendor_id)
    if not vendor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vendor '{vendor_id}' not found in ERP records."
        )
    return vendor


@app.get("/sku/{sku_code}", response_model=SKUResponse, tags=["SKUs"])
def get_sku(sku_code: str):
    """Retrieve SKU master record."""
    sku = get_sku_by_code(sku_code)
    if not sku:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SKU code '{sku_code}' not found in ERP records."
        )
    return sku


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
