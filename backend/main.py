from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from backend.admin_stores import router as admin_stores_router
from backend.auth import router as auth_router
from backend.database import close_pool, database_is_available, open_pool
from backend.order_models import OrderPreviewResponse, OrderRequest
from backend.schema import ensure_schema
from backend.admin_activity import router as admin_activity_router
from backend.store_photo import router as store_photo_router
from backend.store_products import router as store_products_router
from backend.store_settings import router as store_settings_router
from backend.store_orders import router as store_orders_router
from backend.store_receipts import router as store_receipts_router
from backend.store_overview import router as store_overview_router
from backend.store_accounts import router as store_accounts_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    open_pool()
    ensure_schema()
    yield
    close_pool()


app = FastAPI(title="Wasl Admin API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(admin_stores_router)
app.include_router(admin_activity_router)
app.include_router(store_photo_router)
app.include_router(store_products_router)
app.include_router(store_settings_router)
app.include_router(store_orders_router)
app.include_router(store_receipts_router)
app.include_router(store_overview_router)
app.include_router(store_accounts_router)
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/database")
def database_health():
    if not database_is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )
    return {"status": "ok"}


@app.post("/api/orders/preview")
def preview_order(order: OrderRequest) -> OrderPreviewResponse:
    return OrderPreviewResponse(
        valid=True,
        external_reference=order.external_reference,
        item_count=len(order.items),
        total_quantity=sum(item.quantity for item in order.items),
        saved=False,
    )
