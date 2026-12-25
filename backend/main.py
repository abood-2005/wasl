import os
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from backend.admin_activity import router as admin_activity_router
from backend.admin_analytics import router as admin_analytics_router
from backend.admin_announcements import customer_router as announcement_taps_router
from backend.admin_announcements import router as admin_announcements_router
from backend.admin_banners import router as admin_banners_router
from backend.admin_categories import router as admin_categories_router
from backend.admin_cleanup import router as admin_cleanup_router
from backend.admin_coupons import router as admin_coupons_router
from backend.admin_customers import router as admin_customers_router
from backend.admin_events import router as admin_events_router
from backend.admin_exchanges import router as admin_exchanges_router
from backend.admin_flash_sales import router as admin_flash_sales_router
from backend.admin_free_delivery import router as admin_free_delivery_router
from backend.admin_invites import router as admin_invites_router
from backend.admin_launch import router as admin_launch_router
from backend.admin_money_report import router as admin_money_report_router
from backend.admin_orders import router as admin_orders_router
from backend.admin_points import router as admin_points_router
from backend.admin_products import router as admin_products_router
from backend.admin_rating_comments import router as admin_rating_comments_router
from backend.admin_security import router as admin_security_router
from backend.admin_signups import router as admin_signups_router
from backend.admin_store_health import router as admin_store_health_router
from backend.admin_stores import router as admin_stores_router
from backend.admin_two_factor import router as admin_two_factor_router
from backend.ai import router as ai_router
from backend.ai_chat import router as ai_chat_router
from backend.ai_photo import router as ai_photo_router
from backend.auth import router as auth_router
from backend.background_jobs import run_in_api, start_all, stop_all
from backend.body_limit import BodyLimitMiddleware
from backend.cart_reminders import router as cart_reminders_router
from backend.complete_look import router as complete_look_router
from backend.contact import router as contact_router
from backend.content_reports import router as content_reports_router
from backend.customer_auth import router as customer_auth_router
from backend.customer_banners import router as customer_banners_router
from backend.customer_coupons import router as customer_coupons_router
from backend.customer_events import router as customer_events_router
from backend.customer_favorites import router as customer_favorites_router
from backend.customer_orders import router as customer_orders_router
from backend.customer_points import router as customer_points_router
from backend.customer_products import router as customer_products_router
from backend.customer_push import router as customer_push_router
from backend.customer_reviews import router as customer_reviews_router
from backend.customer_stores import router as customer_stores_router
from backend.database import close_pool, database_is_available, open_pool
from backend.delivery_fees import admin_router as admin_delivery_fees_router
from backend.delivery_fees import router as delivery_fees_router
from backend.first_order_nudge import router as first_order_nudge_router
from backend.invites import router as invites_router
from backend.looks import router as looks_router
from backend.observability import (
    RequestContextMiddleware,
    configure_logging,
    log_context,
    logger,
)
from backend.order_exchanges import customer_router as exchanges_customer_router
from backend.order_exchanges import store_router as exchanges_store_router
from backend.origin_guard import OriginGuardMiddleware
from backend.product_videos import admin_router as admin_videos_router
from backend.product_videos import customer_router as customer_videos_router
from backend.product_videos import store_router as store_videos_router
from backend.r2 import SETTINGS as R2_SETTINGS
from backend.rating_photos import customer_router as customer_rating_photos_router
from backend.rating_photos import store_router as store_rating_photos_router
from backend.row_rules_guard import check_row_rules
from backend.search_log import router as search_log_router
from backend.security_headers import SecurityHeadersMiddleware
from backend.stock_alerts import router as stock_alerts_router
from backend.store_accounts import router as store_accounts_router
from backend.store_activity import router as store_activity_router
from backend.store_analytics import router as store_analytics_router
from backend.store_bundle_deals import router as store_bundle_deals_router
from backend.store_coupons import router as store_coupons_router
from backend.store_customers import router as store_customers_router
from backend.store_events import router as store_events_router
from backend.store_flash_sales import router as store_flash_sales_router
from backend.store_links import page_router as store_link_page_router
from backend.store_links import router as store_links_router
from backend.store_mooda_payments import router as store_mooda_payments_router
from backend.store_orders import router as store_orders_router
from backend.store_overview import router as store_overview_router
from backend.store_pause import router as store_pause_router
from backend.store_photo import router as store_photo_router
from backend.store_product_sheet import router as store_product_sheet_router
from backend.store_products import router as store_products_router
from backend.store_ratings import router as store_ratings_router
from backend.store_reports import router as store_reports_router
from backend.store_restock import router as store_restock_router
from backend.store_settings import router as store_settings_router
from backend.store_two_factor import router as store_two_factor_router
from backend.weekly_news import router as weekly_news_router

configure_logging()


def relaxed() -> bool:
    """Test and this computer (no Railway environment) may skip the protections below;
    every other environment (production, or a copy of it under another name) must have them."""
    return (os.getenv("RAILWAY_ENVIRONMENT_NAME") or None) in (None, "test")


RELAXED = relaxed()


def missing_settings() -> list[str]:
    """The protection settings this environment needs but doesn't have."""
    if relaxed():
        return []
    # Without ORIGIN_SECRET the API would answer requests that went around Cloudflare; without
    # the R2 settings no photo could be saved or shown (backend/photo_store.py).
    return [name for name in ("ORIGIN_SECRET", *R2_SETTINGS) if not os.getenv(name, "").strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Not started at all rather than started without its protections: Railway then
    # keeps the last working deployment running.
    missing = missing_settings()
    if missing:
        logger.critical("Not started: set %s on this environment", ", ".join(missing))
        raise RuntimeError("Missing settings: " + ", ".join(missing))
    # The schema is managed by Alembic (`alembic upgrade head`), which Railway
    # runs as the pre-deploy command before this process starts.
    open_pool()
    # The database account must not be able to skip the row rules (superuser,
    # BYPASSRLS or table owner): on Railway the API refuses to start with one.
    check_row_rules()
    logger.info("Startup complete: database pool open")
    # The background jobs run here unless the worker service runs them (BACKGROUND_JOBS=worker,
    # backend/background_jobs.py).
    if run_in_api():
        stops = start_all()
    else:
        stops = []
        logger.info("Background jobs run in the worker service, not here")
    yield
    stop_all(stops)
    close_pool()
    logger.info("Shutdown complete: database pool closed")


# The API's documentation pages (/docs, /redoc, /openapi.json) are on the test environment and
# on this computer only: anywhere else they would show anyone a map of every endpoint. To use
# them on production for a while, set the Railway variable API_DOCS=on there, and delete it
# afterwards.
SHOW_DOCS = RELAXED or os.getenv("API_DOCS", "").strip().lower() == "on"

app = FastAPI(
    title="Wasl Admin API",
    lifespan=lifespan,
    docs_url="/docs" if SHOW_DOCS else None,
    redoc_url="/redoc" if SHOW_DOCS else None,
    openapi_url="/openapi.json" if SHOW_DOCS else None,
)


@app.exception_handler(HTTPException)
async def log_refusal(request: Request, error: HTTPException):
    """Adds why a request was refused to its log line, then answers as usual."""
    detail = error.detail
    if isinstance(detail, dict) and isinstance(detail.get("code"), str):
        log_context(errorCode=detail["code"])
    elif isinstance(detail, str):
        log_context(reason=detail[:160])
    return await http_exception_handler(request, error)


@app.exception_handler(RequestValidationError)
async def log_invalid_request(request: Request, error: RequestValidationError):
    """Which fields were wrong (never the values sent, which may be personal)."""
    fields = ", ".join(".".join(str(part) for part in item["loc"]) for item in error.errors())
    log_context(errorCode="invalid_request", reason=fields[:160])
    try:
        return await request_validation_exception_handler(request, error)
    except UnicodeEncodeError:
        # Half an emoji: the usual answer repeats the text sent, which can't be written.
        return unreadable_text()


UNREADABLE_TEXT = "The text has a character that can't be used. Remove it and try again."


def unreadable_text() -> JSONResponse:
    return JSONResponse({"detail": UNREADABLE_TEXT}, status_code=422)


@app.exception_handler(psycopg.DataError)
async def refuse_zero_character(request: Request, error: psycopg.DataError):
    """PostgreSQL can't keep a zero character (NUL) in text: psycopg refuses one in a value,
    and Postgres one inside JSON. Any other data error is a mistake of ours: still a 500."""
    in_json = isinstance(error, psycopg.errors.UntranslatableCharacter)
    if not in_json and "NUL (0x00)" not in str(error):
        raise error
    log_context(errorCode="unreadable_text")
    return unreadable_text()


# The only websites a browser lets call the API. To try a local copy of a site against
# the test environment, set the Railway variable EXTRA_CORS_ORIGINS on test
# (comma-separated, for example "http://localhost:3100"). Ignored on production.
SITE_ORIGINS = ["https://seller.mooda.company", "https://admin.mooda.company"]
EXTRA_ORIGINS = (
    [origin.strip() for origin in os.getenv("EXTRA_CORS_ORIGINS", "").split(",") if origin.strip()]
    if RELAXED
    else []
)

# Innermost: a request body over the limit is refused before a route reads it all.
app.add_middleware(BodyLimitMiddleware)
# Added first so CORS wraps it: error responses it creates still get CORS
# headers, and the browser shows the message instead of a network error.
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=SITE_ORIGINS + EXTRA_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    max_age=7200,
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Wasl-Background"],
    expose_headers=["X-Request-ID", "Content-Disposition", "X-Settlement-Count"],
)

# Added last, so it is outermost: every response gets the headers, CORS
# answers and server errors included.
app.add_middleware(SecurityHeadersMiddleware)
# Outermost of all: a request that went around Cloudflare is refused before anything else.
app.add_middleware(OriginGuardMiddleware)

app.include_router(auth_router)
app.include_router(contact_router)
app.include_router(admin_two_factor_router)
app.include_router(admin_stores_router)
app.include_router(admin_activity_router)
app.include_router(admin_analytics_router)
app.include_router(admin_cleanup_router)
app.include_router(admin_coupons_router)
app.include_router(admin_points_router)
app.include_router(admin_invites_router)
app.include_router(admin_launch_router)
app.include_router(admin_signups_router)
app.include_router(admin_exchanges_router)
app.include_router(admin_free_delivery_router)
app.include_router(admin_customers_router)
app.include_router(admin_orders_router)
app.include_router(admin_categories_router)
app.include_router(admin_announcements_router)
app.include_router(announcement_taps_router)
app.include_router(admin_banners_router)
app.include_router(admin_events_router)
app.include_router(admin_flash_sales_router)
app.include_router(admin_money_report_router)
app.include_router(search_log_router)
app.include_router(admin_products_router)
app.include_router(admin_videos_router)
app.include_router(admin_rating_comments_router)
app.include_router(admin_store_health_router)
app.include_router(admin_security_router)
app.include_router(store_photo_router)
app.include_router(store_products_router)
app.include_router(store_videos_router)
app.include_router(store_product_sheet_router)
app.include_router(store_settings_router)
app.include_router(delivery_fees_router)
app.include_router(admin_delivery_fees_router)
app.include_router(store_orders_router)
app.include_router(store_overview_router)
app.include_router(store_analytics_router)
app.include_router(store_restock_router)
app.include_router(store_flash_sales_router)
app.include_router(store_bundle_deals_router)
app.include_router(store_ratings_router)
app.include_router(store_rating_photos_router)
app.include_router(store_customers_router)
app.include_router(store_pause_router)
app.include_router(store_accounts_router)
app.include_router(store_reports_router)
app.include_router(store_mooda_payments_router)
app.include_router(store_activity_router)
app.include_router(store_coupons_router)
app.include_router(exchanges_store_router)
app.include_router(store_events_router)
app.include_router(store_two_factor_router)
app.include_router(customer_stores_router)
app.include_router(store_links_router)
app.include_router(store_link_page_router)
app.include_router(complete_look_router)
app.include_router(customer_videos_router)
app.include_router(customer_products_router)
app.include_router(customer_reviews_router)
app.include_router(content_reports_router)
app.include_router(customer_banners_router)
app.include_router(customer_events_router)
app.include_router(customer_push_router)
app.include_router(stock_alerts_router)
app.include_router(cart_reminders_router)
app.include_router(customer_auth_router)
app.include_router(customer_orders_router)
app.include_router(customer_rating_photos_router)
app.include_router(customer_coupons_router)
app.include_router(first_order_nudge_router)
app.include_router(weekly_news_router)
app.include_router(customer_points_router)
app.include_router(invites_router)
app.include_router(exchanges_customer_router)
app.include_router(customer_favorites_router)
app.include_router(ai_router)
app.include_router(ai_chat_router)
app.include_router(ai_photo_router)
app.include_router(looks_router)


@app.get("/health")
def health():
    return {"status": "ok"}


# The API is for the app and the sites only: no crawler needs any of it.
@app.get("/robots.txt", include_in_schema=False, response_class=PlainTextResponse)
def robots_txt():
    return "User-agent: *\nDisallow: /\n"


@app.get("/health/database")
def database_health():
    if not database_is_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )
    return {"status": "ok"}
