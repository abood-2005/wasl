"""Every API route has the right sign-in check, or is on the list below on purpose.

A route that forgets its check looks just like one that has it, so this reads the checks from
the running app. When it fails for a new route: add the check to the route. Add the route to
a list here only when it really must work without it.
"""

import unittest

from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute

from backend import auth, customer_auth
from backend.main import app
from backend.permissions import Permission

# Anyone may call these: nobody is signed in yet, or they show only what every guest sees.
PUBLIC = {
    # Health checks, contact details, a store's shared link.
    "GET /health",
    "GET /health/database",
    "GET /robots.txt",
    "GET /api/contact",
    "GET /s/{code}",
    # Signing in.
    "POST /api/auth/admin/login",
    "POST /api/auth/store/login",
    "GET /api/customer/auth/check",
    "POST /api/customer/auth/code",
    "POST /api/customer/auth/verify",
    # Ending a session: does nothing without that session's own token.
    "POST /api/auth/admin/logout",
    "POST /api/auth/store/logout",
    # What the shop shows to guests.
    "GET /api/customer/ai",
    "GET /api/customer/banners",
    "GET /api/customer/banners/{banner_id}/photo",
    "GET /api/customer/categories",
    "GET /api/customer/events/{event_id}",
    "GET /api/customer/new-this-week",
    "GET /api/customer/products",
    "GET /api/customer/products/by-ids",
    "GET /api/customer/products/flash-sale",
    "GET /api/customer/products/from-stores",
    "GET /api/customer/products/new-arrivals",
    "GET /api/customer/products/on-sale",
    "GET /api/customer/products/trending",
    "GET /api/customer/products/{product_id}",
    "GET /api/customer/products/{product_id}/complete-look",
    "GET /api/customer/products/{product_id}/looks-like",
    "GET /api/customer/products/{product_id}/more-from-store",
    "GET /api/customer/products/{product_id}/reviews",
    "GET /api/customer/products/{product_id}/reviews/{reference}/photo",
    "GET /api/customer/stores",
    "GET /api/customer/stores/{store_id}",
    "GET /api/customer/stores/{store_id}/best-sellers",
    "GET /api/customer/stores/{store_id}/categories",
    "GET /api/customer/stores/{store_id}/photo",
    "GET /api/customer/stores/{store_id}/products",
    "GET /api/customer/stores/{store_id}/products/{product_id}/colors/{color}/photo",
    "GET /api/customer/stores/{store_id}/products/{product_id}/photo",
    "GET /api/customer/stores/{store_id}/products/{product_id}/video",
    "GET /api/customer/stores/{store_id}/products/{product_id}/video/photo",
    # A guest's phone, known by its push token.
    "PUT /api/customer/push-device",
    "POST /api/customer/announcements/{announcement_id}/tap",
    "POST /api/customer/cart-reminders",
    "POST /api/customer/stock-alerts",
    "POST /api/customer/stock-alerts/list",
    "POST /api/customer/stock-alerts/remove",
    # Guests see reviews too, so they can report one (hiding a person needs sign-in).
    "POST /api/customer/reviews/report",
}
# An admin who hasn't set up two-step sign-in yet may call only these.
ADMIN_BEFORE_TWO_STEP = {
    "GET /api/auth/me",
    "GET /api/auth/admin/two-factor",
    "POST /api/auth/admin/two-factor/setup",
    "POST /api/auth/admin/two-factor/enable",
    "POST /api/auth/admin/two-factor/disable",
}
# A store account with a temporary password, or two-step sign-in still to set up, may call
# only these (its own account).
STORE_BEFORE_READY = {
    "GET /api/auth/store/me",
    "POST /api/auth/store/password",
    "GET /api/store/two-factor",
    "POST /api/store/two-factor/setup",
    "POST /api/store/two-factor/enable",
    "POST /api/store/two-factor/disable",
}
# Every role of the store may call these; the others name the permission they need.
STORE_ANY_ROLE = {
    "GET /api/store/analytics",
    "GET /api/store/delivery-fees",
    "GET /api/store/overview",
    "GET /api/store/pause",
    "GET /api/store/photo",
    "GET /api/store/settings",
}
# FastAPI's own pages, off on production (backend/main.py).
DOCS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def all_routes(routes):
    """The routes, with those of the routers inside (FastAPI keeps each router whole)."""
    for route in routes:
        inside = getattr(route, "original_router", None)
        if inside is None:
            yield route
        else:
            yield from all_routes(inside.routes)


def checks(dependant) -> set:
    """Every dependency of a route, and theirs."""
    found = set()
    for dependency in dependant.dependencies:
        found |= {dependency.call} | checks(dependency)
    return found


def named(route) -> list[str]:
    return [f"{method} {route.path}" for method in sorted(route.methods)]


def asks_permission(calls: set) -> bool:
    return any(
        getattr(call, "__qualname__", "").startswith("require_permission.") for call in calls
    )


def problem(name: str, calls: set) -> str | None:
    """What is wrong with this route's checks, or None."""
    path = name.split(" ", 1)[1]
    if name in PUBLIC:
        return None
    if name in ADMIN_BEFORE_TWO_STEP:
        return None if auth.admin_session in calls else "needs an admin session"
    if path.startswith(("/api/admin/", "/api/auth/admin/")):
        return None if auth.require_admin in calls else "needs require_admin"
    if name in STORE_BEFORE_READY:
        return None if auth.require_store in calls else "needs require_store"
    if name in STORE_ANY_ROLE:
        return None if auth.require_ready_store in calls else "needs require_ready_store"
    if path.startswith("/api/store/"):
        return None if asks_permission(calls) else "needs require_permission(...)"
    if path.startswith("/api/customer/"):
        return None if customer_auth.require_customer in calls else "needs require_customer"
    return "is not in any part this test knows"


class EveryRouteTests(unittest.TestCase):
    def setUp(self):
        self.routes = list(all_routes(app.routes))
        self.api = [route for route in self.routes if isinstance(route, APIRoute)]

    def test_each_has_its_check_or_is_public_on_purpose(self):
        wrong = []
        for route in self.api:
            calls = checks(route.dependant)
            for name in named(route):
                if trouble := problem(name, calls):
                    wrong.append(f"{name} ({route.endpoint.__name__}) {trouble}")
        self.assertEqual(wrong, [], "Add the check to the route; see the top of this file.")

    def test_no_route_is_missed(self):
        # FastAPI's own list of the API: a route the walk above can't find fails here.
        found = {name for route in self.api for name in named(route)}
        listed = {
            f"{method.upper()} {path}"
            for path, methods in app.openapi()["paths"].items()
            for method in methods
        }
        self.assertGreater(len(listed), 200)
        self.assertEqual(listed - found, set())
        # Nothing else answers requests: no mounted folder, no websocket.
        others = {route.path for route in self.routes if not isinstance(route, APIRoute)}
        self.assertEqual(others - DOCS, set())

    def test_the_lists_hold_only_routes_that_exist(self):
        found = {name for route in self.api for name in named(route)}
        lists = (PUBLIC, ADMIN_BEFORE_TWO_STEP, STORE_BEFORE_READY, STORE_ANY_ROLE)
        self.assertEqual(set().union(*lists) - found, set())


class ForgottenCheckTests(unittest.TestCase):
    """The test itself notices a route without its check."""

    def trouble(self, path: str, *guards) -> str | None:
        router = APIRouter()
        router.add_api_route(path, lambda: None, dependencies=[Depends(g) for g in guards])
        small = FastAPI(openapi_url=None)
        small.include_router(router)
        (route,) = all_routes(small.routes)
        return problem(f"GET {path}", checks(route.dependant))

    def test_admin(self):
        self.assertTrue(self.trouble("/api/admin/new"))
        self.assertTrue(self.trouble("/api/admin/new", auth.require_admin_session))
        self.assertTrue(self.trouble("/api/admin/new", auth.require_store))
        self.assertIsNone(self.trouble("/api/admin/new", auth.require_admin))

    def test_store(self):
        self.assertTrue(self.trouble("/api/store/new"))
        # Signed in, but no permission named.
        self.assertTrue(self.trouble("/api/store/new", auth.require_ready_store))
        allowed = auth.require_permission(Permission.VIEW_ORDERS)
        self.assertIsNone(self.trouble("/api/store/new", allowed))

    def test_customer(self):
        self.assertTrue(self.trouble("/api/customer/new"))
        self.assertIsNone(self.trouble("/api/customer/new", customer_auth.require_customer))

    def test_anywhere_else(self):
        self.assertTrue(self.trouble("/debug"))


if __name__ == "__main__":
    unittest.main()
