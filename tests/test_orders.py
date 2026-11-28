import random
from datetime import datetime
from decimal import Decimal

import pytest

import config
from callpickle.menu import load_menu
from callpickle.orders import check_details, describe_order, new_order_id, price_order
from callpickle.restaurant import load_restaurant


@pytest.fixture
def menu():
    return load_menu(config.MENU_FILE)


@pytest.fixture
def restaurant():
    return load_restaurant(config.RESTAURANT_FILE)


def test_delivery_order_totals(menu, restaurant):
    order = price_order([{"item_id": "P01", "quantity": 2}, {"item_id": "S01", "quantity": 1, "notes": "extra garlic"}],
                        menu, restaurant, "delivery")
    assert order.ok
    assert order.subtotal == Decimal("29.50")
    assert order.delivery_fee == Decimal("3.99")
    assert order.tax == Decimal("2.36")
    assert order.total == Decimal("35.85")
    assert order.items_text == "2x Margherita Pizza, 1x Garlic Bread (extra garlic)"
    assert describe_order(order) == ("2x Margherita Pizza, 1x Garlic Bread (extra garlic). Subtotal $29.50, "
                                     "delivery $3.99, tax $2.36, total $35.85.")


def test_free_delivery_over_threshold(menu, restaurant):
    order = price_order([{"item_id": "P04", "quantity": 3}], menu, restaurant, "Delivery")
    assert order.ok and order.delivery_fee == 0
    assert order.total == Decimal("50.22")
    assert "delivery free" in describe_order(order)


def test_pickup_has_no_fee_or_minimum(menu, restaurant):
    order = price_order([{"item_id": "R01", "quantity": 2}], menu, restaurant, "pickup")
    assert order.ok
    assert (order.subtotal, order.delivery_fee, order.total) == (Decimal("4.00"), 0, Decimal("4.32"))


def test_delivery_minimum(menu, restaurant):
    order = price_order([{"item_id": "R01", "quantity": 2}], menu, restaurant, "delivery")
    assert not order.ok
    assert "at least $15.00" in order.problems[0]


def test_unknown_sold_out_and_bad_quantity(menu, restaurant):
    order = price_order([{"item_id": "Z99"}, {"item_id": "C01"}, {"item_id": "P01", "quantity": 0},
                         {"item_id": "P02", "quantity": "two"}], menu, restaurant, "pickup")
    assert len(order.problems) == 4
    assert "'Z99' is not on the menu." in order.problems
    assert "Tiramisu is sold out today." in order.problems


def test_lookup_by_name_and_default_quantity(menu, restaurant):
    order = price_order([{"name": "fries"}], menu, restaurant, "pickup")
    assert order.ok and order.lines[0].quantity == 1 and order.lines[0].item_id == "S02"


def test_order_type_and_empty_order(menu, restaurant):
    order = price_order([], menu, restaurant, "")
    assert any("delivery or pickup" in p for p in order.problems)
    assert "The order has no items." in order.problems


def test_check_details():
    assert check_details("delivery", "Sam", "42 Test Street") == []
    assert len(check_details("delivery", "", "")) == 2
    assert check_details("pickup", "Sam", "") == []


def test_order_id_format():
    order_id = new_order_id(datetime(2026, 11, 28, 18, 0), random.Random(1))
    assert order_id.startswith("PK-1128-") and len(order_id) == 12
