"""Bundle deals: a store's "Buy 2 or more, get 10% off", on all its products or on the ones
it chooses (backend/store_bundle_deals.py sets them on the seller site).

wasl_stores.bundle_deals: a list of {id, on, minPieces, percent, productIds, startsOn,
endsOn}; productIds null means all the store's products. A deal runs while it is on and
today (Baghdad) is within its days, both optional.

At checkout (customer_orders.place_order, and the app the same way, mobile/src/data/
bundle-deals.ts) each deal works on its own products: the pieces of those products in the
order are counted, and with minPieces or more, `percent` comes off their price. A product a
deal names belongs to that deal; the all-products deal takes the rest. Pieces in a flash sale
(backend/flash_sales.py) don't count and get no bundle discount. The store pays the whole
discount. Coupons then work on the price after it, and so do Mooda points and free delivery.
"""

from datetime import date

MIN_PIECES = 2
MAX_PIECES = 10
MIN_PERCENT = 5
MAX_PERCENT = 50
MOST_DEALS = 10


def day(value) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def running(deal: dict, today: date) -> bool:
    if not isinstance(deal, dict) or deal.get("on") is not True:
        return False
    starts, ends = day(deal.get("startsOn")), day(deal.get("endsOn"))
    return not ((starts and today < starts) or (ends and today > ends))


def deals_now(deals, today: date) -> list[dict]:
    """The deals running today, as the app gets them: {id, minPieces, percent, productIds,
    endsOn}."""
    if not isinstance(deals, list):
        return []
    return [
        {
            "id": deal.get("id"),
            "minPieces": deal.get("minPieces"),
            "percent": deal.get("percent"),
            "productIds": deal.get("productIds"),
            "endsOn": deal.get("endsOn"),
        }
        for deal in deals
        if running(deal, today)
    ]


def deal_for(product_id: str, deals: list[dict]) -> dict | None:
    """The running deal a product belongs to: one that names it, else the all-products one."""
    for deal in deals:
        if isinstance(deal.get("productIds"), list) and product_id in deal["productIds"]:
            return deal
    return next((deal for deal in deals if deal.get("productIds") is None), None)


def bundle_discounts(lines: list[dict], deals: list[dict]) -> list[dict]:
    """The deals an order reaches, each with its discount. `lines`: {productId, priceIqd,
    quantity, flashSale (true for pieces at a flash sale price)}; `deals`: deals_now's."""
    groups: dict[str, dict] = {}
    for line in lines:
        if line.get("flashSale"):
            continue
        deal = deal_for(line["productId"], deals)
        if deal is None:
            continue
        group = groups.setdefault(deal["id"], {"deal": deal, "pieces": 0, "amount": 0})
        group["pieces"] += line["quantity"]
        group["amount"] += line["priceIqd"] * line["quantity"]
    reached = []
    for group in groups.values():
        deal = group["deal"]
        if group["pieces"] < deal["minPieces"]:
            continue
        reached.append(
            {
                "dealId": deal["id"],
                "minPieces": deal["minPieces"],
                "percent": deal["percent"],
                "pieces": group["pieces"],
                "discountIqd": group["amount"] * deal["percent"] // 100,
            }
        )
    return reached


def bundles_text(bundles: list[dict]) -> str:
    """'buy 2, get 10% off: 3,000 IQD; ...' for the activity log."""
    return "; ".join(
        f"buy {bundle['minPieces']}, get {bundle['percent']}% off: {bundle['discountIqd']:,} IQD"
        for bundle in bundles
    )
