"""Phase 1: load and normalise the Myntra catalog.

Source: data/catalog.csv (12,491 Myntra products, ~2021 scrape; prices are old).

Source columns -> output schema:
    ProductID      -> id
    ProductName    -> name
    ProductBrand   -> brand
    Gender         -> gender   (Women/Men/Girls/Boys/Unisex/Unisex Kids)
    Price (INR)    -> price    (INR)
    PrimaryColor   -> colour
    (none)         -> category (derived from name with keyword rules)
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.csv"

CATEGORIES = ("topwear", "bottomwear", "footwear", "accessory", "one-piece")

# Keyword rules, checked in this order. One-piece first so "kurta set" and
# "dress" are not misread as topwear; footwear/accessory before bottomwear so
# e.g. "belt" or "sandal" never falls through to a clothing bucket.
CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("one-piece", re.compile(
        r"\b(dress|dresses|jumpsuits?|sarees?|saris?|gowns?|rompers?|playsuits?|"
        r"anarkalis?|lehenga|lehengas|lehenga choli|kurtas? sets?|suits?)\b"
        # A kurta paired with bottoms is a kurta set, not a standalone top.
        r"|\bkurth?as?\s+(with|set)\b.*\b(churidars?|pants?|pyjamas?|patiala|dhotis?|"
        r"salwars?|palazzos?|shararas?|trousers?|sets?)\b")),
    ("footwear", re.compile(
        r"\b(shoes?|sneakers?|sandals?|flip[- ]?flops?|heels?|boots?|loafers?|"
        r"slippers?|floaters?|juttis?|mojaris?|oxfords?|toe flats?|ballerinas?|"
        r"ballet flats?|pumps?|mules?|wedges?|derbys?|slip-ons?)\b")),
    ("accessory", re.compile(
        r"\b(watch|watches|belts?|bags?|backpacks?|wallets?|sunglasses|caps?|"
        r"hats?|scarf|scarves|stoles?|shawls?|dupattas?|bracelets?|necklaces?|"
        r"earrings?|rings?|jewellery|jewelry|socks?|handbags?|clutch|ties?|"
        r"bow ties?|cufflinks?|headbands?|mufflers?|jhumkas?|studs?|chandbalis?|"
        r"beanies?)\b")),
    ("bottomwear", re.compile(
        r"\b(jeans|trousers?|treggings?|pants?|shorts?|skirts?|leggings?|jeggings?|"
        r"palazzos?|churidars?|dhotis?|track pants|joggers?|capris?|chinos?|tights?|"
        r"salwars?|sharara|cargos?|culottes?|dungarees?)\b")),
    ("topwear", re.compile(
        r"\b(shirts?|t-?shirts?|tops?|kurth?as?|kurtis?|blouses?|sweaters?|"
        r"sweatshirts?|jackets?|blazers?|hoodies|hoodie|tunics?|waistcoats?|"
        r"polos?|tank tops?|camisoles?|cardigans?|shrugs?|sherwanis?|jerseys?|"
        r"bodysuits?|crop tops?|angrakhas?)\b")),
]

# Gender column values -> normalised gender.
GENDER_MAP = {
    "Women": "female",
    "Men": "male",
    "Girls": "girl",
    "Boys": "boy",
    "Unisex": "unisex",
    "Unisex Kids": "unisex",
}


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    brand: str
    gender: str
    price: float  # INR
    colour: str
    category: str


def strip_brand(name: str, brand: str) -> str:
    """Remove a leading brand so brand words ("Calvin Klein Jeans") cannot
    trigger a category rule. Myntra names start with the brand."""
    brand = brand.strip()
    if brand and name.lower().startswith(brand.lower()):
        return name[len(brand):]
    return name


def derive_category(name: str, brand: str = "") -> str | None:
    """Return the category for a product name, or None if no rule matches."""
    lowered = strip_brand(name, brand).lower()
    for category, pattern in CATEGORY_RULES:
        if pattern.search(lowered):
            return category
    return None


def derive_gender(raw: str) -> str | None:
    return GENDER_MAP.get((raw or "").strip())


def parse_price(raw: str) -> float | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


@dataclass
class LoadReport:
    raw_rows: int = 0
    dropped_no_id: int = 0
    dropped_no_price: int = 0
    dropped_no_gender: int = 0
    uncategorised: int = 0
    kept: int = 0


def load_catalog(path: Path = CATALOG_PATH) -> tuple[list[Product], LoadReport]:
    """Load, normalise and filter the catalog.

    Dropped, each counted in the report: rows with no id, products with no
    price, products with an unknown gender value (gender is a required filter
    downstream), and products whose name matches no category rule (they cannot
    be placed in an outfit slot).
    """
    report = LoadReport()
    products: list[Product] = []

    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            report.raw_rows += 1
            product_id = (row.get("ProductID") or "").strip()
            if not product_id:
                report.dropped_no_id += 1
                continue

            price = parse_price(row.get("Price (INR)", ""))
            if price is None:
                report.dropped_no_price += 1
                continue

            gender = derive_gender(row.get("Gender", ""))
            if gender is None:
                report.dropped_no_gender += 1
                continue

            name = (row.get("ProductName") or "").strip()
            brand = (row.get("ProductBrand") or "").strip()
            category = derive_category(name, brand)
            if category is None:
                report.uncategorised += 1
                continue

            report.kept += 1
            products.append(
                Product(
                    id=product_id,
                    name=name,
                    brand=(row.get("ProductBrand") or "").strip(),
                    gender=gender,
                    price=price,
                    colour=(row.get("PrimaryColor") or "").strip(),
                    category=category,
                )
            )
    return products, report


def counts(products: list[Product]) -> tuple[Counter, Counter]:
    by_category = Counter(p.category for p in products)
    by_gender = Counter(p.gender for p in products)
    return by_category, by_gender
