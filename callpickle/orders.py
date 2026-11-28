"""Order pricing and checks. Plain, deterministic code: the AI never does the maths.

These are the same rules the Make.com "Place order" scenario applies, so the dev
server and the Make scenario give the same totals.
"""

import random
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional

from .menu import MenuItem, find_item, format_price

MAX_QUANTITY = 50
ORDER_TYPES = ("delivery", "pickup")


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class OrderLine:
    item_id: str
    name: str
    quantity: int
    unit_price: Decimal
    notes: str = ""

    @property
    def line_total(self) -> Decimal:
        return money(self.unit_price * self.quantity)

    @property
    def text(self) -> str:
        return f"{self.quantity}x {self.name}" + (f" ({self.notes})" if self.notes else "")


@dataclass
class PricedOrder:
    order_type: str
    lines: List[OrderLine] = field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    delivery_fee: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    problems: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def items_text(self) -> str:
        return ", ".join(line.text for line in self.lines)


def _quantity(value) -> Optional[int]:
    if value in (None, ""):
        return 1
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() and 1 <= number <= MAX_QUANTITY else None


def price_order(requested: List[Dict], menu: List[MenuItem], restaurant: Dict, order_type: str) -> PricedOrder:
    """Look up every requested item on the menu and compute subtotal, fees, tax and total."""
    currency = restaurant.get("currency", "USD")
    order = PricedOrder(order_type=str(order_type or "").strip().lower())
    if order.order_type not in ORDER_TYPES:
        order.problems.append("Ask the caller whether this is for delivery or pickup.")
    if not requested:
        order.problems.append("The order has no items.")
    for entry in requested or []:
        if not isinstance(entry, dict):
            entry = {"item_id": str(entry)}
        key = entry.get("item_id") or entry.get("name") or ""
        item = find_item(menu, key)
        if item is None:
            order.problems.append(f"'{key}' is not on the menu.")
            continue
        if not item.available:
            order.problems.append(f"{item.name} is sold out today.")
            continue
        qty = _quantity(entry.get("quantity"))
        if qty is None:
            order.problems.append(f"Invalid quantity for {item.name}: use a whole number from 1 to {MAX_QUANTITY}.")
            continue
        order.lines.append(OrderLine(item.item_id, item.name, qty, money(item.price),
                                     str(entry.get("notes") or "").strip()))

    order.subtotal = money(sum((line.line_total for line in order.lines), Decimal("0")))
    if order.order_type == "delivery":
        minimum = money(restaurant.get("minimum_order") or 0)
        if order.lines and order.subtotal < minimum:
            order.problems.append(
                f"Delivery orders need at least {format_price(minimum, currency)} of food; this order is "
                f"{format_price(order.subtotal, currency)}. Suggest adding items or choosing pickup."
            )
        free_over = restaurant.get("free_delivery_over")
        if free_over not in (None, "") and order.subtotal >= money(free_over):
            order.delivery_fee = money(0)
        else:
            order.delivery_fee = money(restaurant.get("delivery_fee") or 0)
    order.tax = money(order.subtotal * Decimal(str(restaurant.get("tax_rate") or 0)))
    order.total = money(order.subtotal + order.delivery_fee + order.tax)
    return order


def check_details(order_type: str, customer_name: str, address: str) -> List[str]:
    """Details needed only when the order is actually placed."""
    problems = []
    if not str(customer_name or "").strip():
        problems.append("Ask for the caller's name.")
    if str(order_type or "").strip().lower() == "delivery" and len(str(address or "").strip()) < 5:
        problems.append("Ask for the full delivery address (street, number, area).")
    return problems


def describe_order(order: PricedOrder, currency: str = "USD") -> str:
    parts = [f"{order.items_text}.", f"Subtotal {format_price(order.subtotal, currency)}"]
    if order.order_type == "delivery":
        fee = "free" if order.delivery_fee == 0 else format_price(order.delivery_fee, currency)
        parts.append(f"delivery {fee}")
    if order.tax:
        parts.append(f"tax {format_price(order.tax, currency)}")
    parts.append(f"total {format_price(order.total, currency)}.")
    return parts[0] + " " + ", ".join(parts[1:])


def new_order_id(now: Optional[datetime] = None, rng: Optional[random.Random] = None) -> str:
    now = now or datetime.now()
    rng = rng or random
    return f"PK-{now:%m%d}-{rng.randint(1000, 9999)}"
