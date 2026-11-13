"""Home's "For you" order: the products a customer is most likely to want, first.

No stored profile and no machine learning: each request builds a small profile from
  - the products the signed-in customer ordered (strongest),
  - the products saved in Favorites, and the stores saved there,
  - the products viewed recently (the newest count most),
and scores every product that matches the filters on
  - its category, store and "For" (women / men / unisex) against that profile,
  - how many pieces it sold in the last 30 days, and how new it is,
  - a random part fixed by the list's seed.
A customer with no history gets popular, new and random products.

So that one taste doesn't fill the page and every store still gets seen, every 4th
product is a pure discovery pick (the seed's random order), and at most 3 products of one
category sit within any 10 in a row (when other categories are left). The same seed and
signals always give the same order, so the pages of one list never repeat or skip.
"""

import hashlib
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

ORDERED_WEIGHT = 5.0
SAVED_WEIGHT = 3.0
SAVED_STORE_WEIGHT = 3.0
# The newest viewed product counts this much, the oldest a quarter of it.
VIEWED_WEIGHT = 2.0

DISCOVERY_EVERY = 4
CATEGORY_WINDOW = 10
CATEGORY_LIMIT = 3
NEW_DAYS = 14


@dataclass
class Candidate:
    id: str
    store_id: str
    category_id: str | None
    gender: str | None
    created_at: datetime | None
    # Pieces in orders of the last 30 days, cancelled ones left out.
    recent_pieces: int = 0


@dataclass
class Profile:
    categories: dict[str, float] = field(default_factory=dict)
    stores: dict[str, float] = field(default_factory=dict)
    women: float = 0.0
    men: float = 0.0
    ordered_ids: set[str] = field(default_factory=set)
    viewed_ids: set[str] = field(default_factory=set)

    def add(self, store_id: str | None, category_id: str | None, gender: str | None, weight: float):
        if category_id:
            self.categories[category_id] = self.categories.get(category_id, 0) + weight
        if store_id:
            self.stores[store_id] = self.stores.get(store_id, 0) + weight
        if gender == "women":
            self.women += weight
        elif gender == "men":
            self.men += weight

    @property
    def empty(self) -> bool:
        return not self.categories and not self.stores


def build_profile(
    ordered: list[tuple[str, str, str | None, str | None]],
    saved: list[tuple[str, str, str | None, str | None]],
    viewed: list[tuple[str, str, str | None, str | None]],
    saved_store_ids: list[str],
) -> Profile:
    """Each product is (id, store id, category id, gender); `viewed` is newest first."""
    profile = Profile()
    for product_id, store_id, category_id, gender in ordered:
        profile.add(store_id, category_id, gender, ORDERED_WEIGHT)
        profile.ordered_ids.add(product_id)
    for _, store_id, category_id, gender in saved:
        profile.add(store_id, category_id, gender, SAVED_WEIGHT)
    for place, (product_id, store_id, category_id, gender) in enumerate(viewed):
        fade = 1 - 0.75 * place / max(len(viewed) - 1, 1)
        profile.add(store_id, category_id, gender, VIEWED_WEIGHT * fade)
        profile.viewed_ids.add(product_id)
    for store_id in saved_store_ids:
        profile.add(store_id, None, None, SAVED_STORE_WEIGHT)
    return profile


def chance(seed: int, product_id: str) -> float:
    """A number from 0 to 1, the same every time for this seed and product."""
    digest = hashlib.md5(f"{product_id}:{seed}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def score(
    product: Candidate, profile: Profile, seed: int, most_pieces: int, now: datetime
) -> float:
    popular = math.log1p(product.recent_pieces) / math.log1p(most_pieces) if most_pieces else 0.0
    age_days = (now - product.created_at).days if product.created_at else NEW_DAYS
    new = max(0.0, 1 - age_days / NEW_DAYS)
    luck = chance(seed, product.id)

    if profile.empty:
        return 0.15 * popular + 0.15 * new + 0.7 * luck

    top_category = max(profile.categories.values(), default=0)
    top_store = max(profile.stores.values(), default=0)
    category = profile.categories.get(product.category_id, 0) / top_category if top_category else 0
    store = profile.stores.get(product.store_id, 0) / top_store if top_store else 0

    gendered = profile.women + profile.men
    if product.gender == "unisex" or not gendered:
        fits = 1.0
    elif product.gender == "women":
        fits = profile.women / gendered
    elif product.gender == "men":
        fits = profile.men / gendered
    else:  # not set yet
        fits = 0.6

    total = 0.35 * category + 0.20 * store + 0.25 * fits + 0.05 * popular + 0.05 * new + 0.10 * luck
    if product.id in profile.ordered_ids:
        total *= 0.5  # bought already: show new things first
    elif product.id in profile.viewed_ids:
        total *= 0.8  # seen already: similar products first
    return total


def rank(candidates: list[Candidate], profile: Profile, seed: int, now: datetime | None = None):
    """The candidates' ids in "For you" order."""
    now = now or datetime.now(timezone.utc)
    most_pieces = max((c.recent_pieces for c in candidates), default=0)
    scores = {c.id: score(c, profile, seed, most_pieces, now) for c in candidates}
    by_score = sorted(candidates, key=lambda c: (-scores[c.id], c.id))
    by_luck = sorted(candidates, key=lambda c: (-chance(seed, c.id), c.id))

    chosen: list[Candidate] = []
    used: set[str] = set()
    best = luck = 0  # the first unused place in each list

    def first_unused(order: list[Candidate], start: int) -> int:
        while start < len(order) and order[start].id in used:
            start += 1
        return start

    # Each category's places in by_score, and its first unused one: the best pick of a category
    # is found at once, instead of reading through the whole list for every pick (which was
    # slow when one category fills the list).
    places: dict[str | None, list[int]] = {}
    for place, c in enumerate(by_score):
        places.setdefault(c.category_id, []).append(place)
    first: dict[str | None, int] = dict.fromkeys(places, 0)

    def best_of(category: str | None) -> int | None:
        own = places[category]
        at = first[category]
        while at < len(own) and by_score[own[at]].id in used:
            at += 1
        first[category] = at
        return own[at] if at < len(own) else None

    while len(chosen) < len(candidates):
        if not profile.empty and len(chosen) % DISCOVERY_EVERY == DISCOVERY_EVERY - 1:
            luck = first_unused(by_luck, luck)
            pick = by_luck[luck]
        else:
            best = first_unused(by_score, best)
            recent = [c.category_id for c in chosen[-(CATEGORY_WINDOW - 1) :]]
            pick = by_score[best]
            # Too many of this category lately: take the best of another, if there is one.
            allowed = [
                place
                for category in places
                if category is None or recent.count(category) < CATEGORY_LIMIT
                if (place := best_of(category)) is not None
            ]
            if allowed:
                pick = by_score[min(allowed)]
        chosen.append(pick)
        used.add(pick.id)
    return [c.id for c in chosen]
