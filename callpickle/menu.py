"""Load any restaurant menu (CSV or JSON, common column names) into one standard format.

The standard format is the same one used by the `Menu` tab of the Google Sheet that the
Make.com scenarios read: item_id, category, name, description, price, available, tags.
"""

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

FIELDS = ["item_id", "category", "name", "description", "price", "available", "tags"]

ALIASES = {
    "item_id": ["item_id", "id", "item id", "sku", "code", "item code", "product id", "plu"],
    "category": ["category", "section", "group", "course", "menu section", "type"],
    "name": ["name", "item", "item name", "dish", "product", "product name", "title"],
    "description": ["description", "desc", "details", "ingredients", "info"],
    "price": ["price", "cost", "amount", "unit price", "price (usd)", "price usd"],
    "available": ["available", "availability", "in stock", "active", "enabled", "is available"],
    "tags": ["tags", "dietary", "labels", "diet"],
}

FALSE_WORDS = {"false", "no", "n", "0", "off", "sold out", "soldout", "unavailable", "inactive", "disabled"}

CURRENCY_SYMBOLS = {"USD": "$", "CAD": "$", "AUD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "PKR": "Rs "}


def _norm(header: str) -> str:
    return re.sub(r"[\s_\-]+", " ", str(header).strip().lower())


_HEADER_LOOKUP = {_norm(alias): field for field, names in ALIASES.items() for alias in names}


@dataclass(frozen=True)
class MenuItem:
    item_id: str
    category: str
    name: str
    description: str
    price: float
    available: bool = True
    tags: str = ""


def parse_price(value) -> float:
    """Parse '12.50', '$12.50', '12,50 €', '1,234.50' or 12.5 into a float."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        text = re.sub(r"[^\d.,\-]", "", str(value if value is not None else ""))
        if not re.search(r"\d", text):
            raise ValueError(f"not a price: {value!r}")
        if "," in text and "." in text:
            if text.rfind(",") > text.rfind("."):  # 1.234,50
                text = text.replace(".", "").replace(",", ".")
            else:  # 1,234.50
                text = text.replace(",", "")
        elif "," in text:
            whole, _, frac = text.rpartition(",")
            text = f"{whole.replace(',', '')}.{frac}" if len(frac) <= 2 else text.replace(",", "")
        number = float(text)
    if number < 0:
        raise ValueError(f"price cannot be negative: {value!r}")
    return round(number, 2)


def parse_bool(value) -> bool:
    """Availability flag: empty means available; 'no', 'FALSE', 'sold out' etc. mean not."""
    if isinstance(value, bool):
        return value
    return str(value if value is not None else "").strip().lower() not in FALSE_WORDS


def _tags(value) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v).strip() for v in value if str(v).strip())
    return str(value or "").strip()


def _make_id(category: str, used: set) -> str:
    letters = re.sub(r"[^A-Za-z]", "", category)
    prefix = letters[0].upper() if letters else "X"
    n = 1
    while f"{prefix}{n:02d}" in used:
        n += 1
    return f"{prefix}{n:02d}"


def normalize_rows(rows: Iterable[Dict], default_category: str = "Menu") -> List[MenuItem]:
    """Turn rows with any common column names into MenuItems (ids are generated if missing)."""
    items: List[MenuItem] = []
    used_ids: set = set()
    for n, row in enumerate(rows, start=1):
        data: Dict = {}
        for key, value in row.items():
            if key is None:
                continue
            field = _HEADER_LOOKUP.get(_norm(key))
            if field and field not in data:
                data[field] = value
        name = str(data.get("name") or "").strip()
        if not name and not str(data.get("price") or "").strip():
            continue  # blank line
        if not name:
            raise ValueError(f"row {n}: missing item name")
        try:
            price = parse_price(data.get("price"))
        except ValueError:
            raise ValueError(f"row {n} ({name}): invalid price {data.get('price')!r}") from None
        category = str(data.get("category") or "").strip() or default_category
        item_id = str(data.get("item_id") or "").strip().upper()
        if item_id in used_ids:
            raise ValueError(f"row {n} ({name}): duplicate item_id {item_id}")
        if not item_id:
            item_id = _make_id(category, used_ids)
        used_ids.add(item_id)
        items.append(
            MenuItem(
                item_id=item_id,
                category=category,
                name=name,
                description=str(data.get("description") or "").strip(),
                price=price,
                available=parse_bool(data.get("available")),
                tags=_tags(data.get("tags")),
            )
        )
    return items


def _rows_from_json(data) -> List[Dict]:
    """Accept a list of items, {"items": [...]}, {"categories": [{"name", "items"}]},
    {"menu": ...} or {"Pizza": [...], "Drinks": [...]}."""
    if isinstance(data, dict):
        if "menu" in data:
            return _rows_from_json(data["menu"])
        if isinstance(data.get("categories"), list):
            data = data["categories"]
        elif isinstance(data.get("items"), list):
            data = data["items"]
        else:
            rows = []
            for category, entries in data.items():
                if isinstance(entries, list):
                    rows += [dict(e, category=e.get("category") or category) for e in entries if isinstance(e, dict)]
            return rows
    rows: List[Dict] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get("items"), list):
            category = entry.get("name") or entry.get("category") or entry.get("title") or ""
            rows += [dict(i, category=i.get("category") or category) for i in entry["items"] if isinstance(i, dict)]
        else:
            rows.append(entry)
    return rows


def load_menu(path: Union[str, Path]) -> List[MenuItem]:
    """Load a menu from a .csv/.tsv or .json file."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        return normalize_rows(_rows_from_json(json.loads(path.read_text(encoding="utf-8"))))
    text = path.read_text(encoding="utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return normalize_rows(csv.DictReader(text.splitlines(), dialect=dialect))


def write_menu_csv(items: List[MenuItem], path: Union[str, Path]) -> None:
    """Write the standard menu CSV (ready to import into the Google Sheet's Menu tab)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        for i in items:
            writer.writerow([i.item_id, i.category, i.name, i.description, f"{i.price:.2f}",
                             "TRUE" if i.available else "FALSE", i.tags])


def format_price(value, currency: str = "USD") -> str:
    symbol = CURRENCY_SYMBOLS.get(currency.upper())
    return f"{symbol}{float(value):,.2f}" if symbol else f"{float(value):,.2f} {currency}"


def format_menu_for_voice(items: List[MenuItem], currency: str = "USD", category: Optional[str] = None) -> str:
    """Compact menu text for the voice AI: grouped by category, with item ids and prices."""
    available = [i for i in items if i.available]
    note = ""
    if category:
        wanted = category.strip().lower()
        matching = [i for i in available if wanted in i.category.lower()]
        if matching:
            available = matching
        else:
            note = f"(No category matches '{category}', so here is the full menu.)\n"
    lines = [note + "MENU (use the item_id in brackets when ordering):"]
    categories: List[str] = []
    for item in available:
        if item.category not in categories:
            categories.append(item.category)
    for cat in categories:
        lines.append(f"{cat.upper()}:")
        for i in available:
            if i.category != cat:
                continue
            line = f"- [{i.item_id}] {i.name}, {format_price(i.price, currency)}"
            if i.description:
                line += f" - {i.description}"
            if i.tags:
                line += f" ({i.tags})"
            lines.append(line)
    sold_out = [i.name for i in items if not i.available]
    if sold_out:
        lines.append("SOLD OUT TODAY: " + ", ".join(sold_out))
    return "\n".join(lines)


def find_item(items: List[MenuItem], key: str) -> Optional[MenuItem]:
    """Find an item by id (case-insensitive) or, failing that, by exact name."""
    key = str(key or "").strip()
    for i in items:
        if i.item_id.lower() == key.lower():
            return i
    for i in items:
        if i.name.casefold() == key.casefold():
            return i
    return None
