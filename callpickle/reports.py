"""End-of-day sales summary for the restaurant, built from the Orders sheet / orders.csv."""

import json
from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Dict, Iterable

from .orders import money

CANCELLED = "Cancelled"


def daily_summary(orders: Iterable[Dict], day: date, top: int = 5) -> Dict:
    """Totals for one calendar day. Cancelled orders are counted separately and add no revenue."""
    prefix = day.isoformat()
    todays = [o for o in orders if str(o.get("created_at", "")).startswith(prefix)]
    kept = [o for o in todays if o.get("status") != CANCELLED]

    revenue = sum((money(o.get("total") or 0) for o in kept), Decimal("0"))
    by_type = Counter(o.get("order_type") or "unknown" for o in kept)
    items = Counter()
    for order in kept:
        try:
            lines = json.loads(order.get("items_json") or "[]")
        except ValueError:
            lines = []
        for line in lines:
            items[line.get("name") or line.get("item_id") or "?"] += int(line.get("quantity") or 0)

    return {
        "date": prefix,
        "orders": len(kept),
        "cancelled": len(todays) - len(kept),
        "revenue": f"{revenue:.2f}",
        "average_order": f"{money(revenue / len(kept)) if kept else money(0):.2f}",
        "delivery": by_type.get("delivery", 0),
        "pickup": by_type.get("pickup", 0),
        "top_items": [{"name": name, "quantity": qty} for name, qty in
                      sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))[:top]],
    }
