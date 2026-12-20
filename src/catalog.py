"""Load and normalise the Myntra catalog.

Source: data/catalog.csv (12,491 Myntra products, ~2021 scrape; prices are old).

Source columns -> output schema:
    ProductID      -> id
    ProductName    -> name
    ProductBrand   -> brand
    Gender         -> gender   (Women/Men/Girls/Boys/Unisex/Unisex Kids)
    Price (INR)    -> price    (INR)
    PrimaryColor   -> colour
    Description    -> used for category when the name gives none
    (none)         -> category (derived from name, then description, with word-boundary rules)

Category rules (revised after the audit):
  1. Non-fashion items (planters, bedding, quilts, luggage, ...) are excluded.
  2. Word boundaries treat a hyphen as part of a word, so "Tie-Wash" is not a tie
     and "Mid-Top" is not a top.
  3. Where several category words appear in the name, the one that appears LAST
     wins, because Myntra names put the product type at the end
     ("Oxford Polo T-shirt" -> topwear; "Shoe Liners" -> accessory).
  4. Shirt-family items are never bottomwear.
  5. If the name gives no category, the first sentence of the description is used.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.csv"

CATEGORIES = ("topwear", "bottomwear", "footwear", "accessory", "one-piece")


def _word(terms: str) -> str:
    """Whole-word match where a hyphen or letter/digit on either side blocks the match."""
    return r"(?<![\w-])(?:" + terms + r")(?![\w-])"


# One-piece takes priority over everything else, so "kurta with churidar" is a
# kurta set and "shirt dress" is a dress, not a shirt.
ONE_PIECE_RE = re.compile(
    _word(r"dress|dresses|jumpsuits?|sarees?|saris?|gowns?|rompers?|playsuits?|"
          r"anarkalis?|lehengas?|lehenga choli|kurtas? sets?|suits?")
    + r"|(?<![\w-])kurth?as?\s+(?:with|set)(?![\w-]).*"
    + _word(r"churidars?|pants?|pyjamas?|patiala|dhotis?|salwars?|palazzos?|shararas?|trousers?|skirts?|sets?")
)

CATEGORY_TERMS: dict[str, re.Pattern[str]] = {
    "footwear": re.compile(_word(
        r"shoes?|sneakers?|sandals?|flip[- ]?flops?|heels?|boots?|loafers?|slippers?|"
        r"floaters?|juttis?|mojaris?|oxfords?|toe flats?|ballerinas?|ballet flats?|"
        r"pumps?|mules?|wedges?|derbys?|slip-ons?")),
    "accessory": re.compile(_word(
        r"watch|watches|belts?|bags?|handbags?|backpacks?|wallets?|sunglasses|caps?|hats?|"
        r"scarf|scarves|stoles?|shawls?|dupattas?|bracelets?|necklaces?|earrings?|rings?|"
        r"jewellery|jewelry|socks?|clutch|clutches|bow ?ties?|cufflinks?|headbands?|"
        r"mufflers?|jhumkas?|studs?|chandbalis?|beanies?|shoe ?liners?|liners?|sling bags?")),
    "bottomwear": re.compile(_word(
        r"jeans|trousers?|treggings?|tights?|pants?|shorts?|skirts?|leggings?|jeggings?|palazzos?|"
        r"churidars?|dhotis?|track ?pants|joggers?|capris?|chinos?|salwars?|sharara|"
        r"cargos?|culottes?|dungarees?|pyjamas?|pajamas?")),
    "topwear": re.compile(_word(
        r"shirts?|t-?shirts?|tees?|tops?|kurth?as?|kurtis?|blouses?|sweaters?|"
        r"sweatshirts?|jackets?|blazers?|hoodies|hoodie|tunics?|waistcoats?|polos?|"
        r"tank tops?|camisoles?|cardigans?|shrugs?|sherwanis?|jerseys?|bodysuits?|"
        r"crop tops?|angrakhas?")),
}

SHIRT_FAMILY_RE = re.compile(_word(r"shirts?|t-?shirts?|tees?|polos?|tops?|kurth?as?|kurtis?|tunics?"))

# Non-fashion items. Matched against the product name only.
NON_FASHION_RE = re.compile(_word(
    r"planters?|pots?|mugs?|cups?|bowls?|vases?|candles?|diffusers?|bed ?sheets?|"
    r"bed ?covers?|quilts?|dohars?|blankets?|pillows?|pillow ?covers?|cushions?|"
    r"curtains?|towels?|rugs?|carpets?|placemats?|lamps?|lampshades?|table ?runners?|"
    r"coasters?|tablecloths?|trolley(?: bags?)?|suitcases?|luggage|cabin bags?|"
    r"duffles?|duffel bags?|perfumes?|fragrances?|deodorants?|photo frames?|wall ?art|"
    r"clocks?|napkins?|tumblers?|bottles?|jars?|notebooks?|journals?|stationery"),
    re.IGNORECASE)

# Myntra's Gender column -> normalised gender. "kids" is never shown to adults.
GENDER_MAP = {
    "Women": "female",
    "Men": "male",
    "Girls": "girl",
    "Boys": "boy",
    "Unisex": "unisex",
    "Unisex Kids": "kids",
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
    """Remove a leading brand so brand words ("Calvin Klein Jeans") cannot match a category."""
    brand = brand.strip()
    if brand and name.lower().startswith(brand.lower()):
        return name[len(brand):]
    return name


def _last_category(text: str) -> str | None:
    """Category whose term appears last in the text, or None."""
    best_pos, best_cat = -1, None
    for category, pattern in CATEGORY_TERMS.items():
        for match in pattern.finditer(text):
            if match.start() >= best_pos:
                best_pos, best_cat = match.start(), category
    if best_cat == "bottomwear" and SHIRT_FAMILY_RE.search(text):
        return "topwear"  # shirts are never bottomwear
    return best_cat


def _first_sentence(description: str) -> str:
    text = (description or "").strip()
    cut = re.split(r"[.\n]", text, maxsplit=1)[0]
    return cut[:200]


def classify(name: str, brand: str = "", description: str = "") -> tuple[str | None, str]:
    """Return (category or None, reason).

    reason is one of: 'non-fashion', 'one-piece', 'name', 'description', 'no match'.
    """
    clean = strip_brand(name, brand)
    if NON_FASHION_RE.search(clean):
        return None, "non-fashion"
    if ONE_PIECE_RE.search(clean.lower()):
        return "one-piece", "one-piece"
    category = _last_category(clean.lower())
    if category:
        return category, "name"

    sentence = _first_sentence(description).lower()
    if sentence and not NON_FASHION_RE.search(sentence):
        if ONE_PIECE_RE.search(sentence):
            return "one-piece", "description"
        category = _last_category(sentence)
        if category:
            return category, "description"
    return None, "no match"


def derive_category(name: str, brand: str = "", description: str = "") -> str | None:
    return classify(name, brand, description)[0]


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
    dropped_non_fashion: int = 0
    uncategorised: int = 0
    categorised_from_description: int = 0
    kept: int = 0


def load_catalog(path: Path = CATALOG_PATH) -> tuple[list[Product], LoadReport]:
    """Load, normalise and filter the catalog.

    Dropped, each counted in the report: rows with no id, products with no price,
    unknown gender, non-fashion items, and products with no category match.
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
            category, reason = classify(name, brand, row.get("Description") or "")
            if reason == "non-fashion":
                report.dropped_non_fashion += 1
                continue
            if category is None:
                report.uncategorised += 1
                continue
            if reason == "description":
                report.categorised_from_description += 1

            report.kept += 1
            products.append(
                Product(
                    id=product_id,
                    name=name,
                    brand=brand,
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
