import json

import pytest

import config
from callpickle.menu import (find_item, format_menu_for_voice, load_menu, normalize_rows, parse_bool,
                             parse_price, write_menu_csv)


@pytest.mark.parametrize("raw, expected", [
    ("12.50", 12.5), ("$12.50", 12.5), ("12,50 €", 12.5), ("1,234.50", 1234.5),
    ("1.234,50", 1234.5), ("1,250", 1250.0), (9, 9.0), ("Rs 450", 450.0),
])
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


@pytest.mark.parametrize("raw", ["", "free", None, "-3"])
def test_parse_price_rejects(raw):
    with pytest.raises(ValueError):
        parse_price(raw)


def test_parse_bool():
    assert parse_bool("") and parse_bool("TRUE") and parse_bool("yes") and parse_bool(None)
    assert not parse_bool("FALSE") and not parse_bool("Sold out") and not parse_bool("no")


def test_sample_menu_loads():
    menu = load_menu(config.MENU_FILE)
    assert len(menu) == 17
    assert find_item(menu, "p01").name == "Margherita Pizza"
    assert not find_item(menu, "C01").available


def test_aliases_and_generated_ids():
    rows = [
        {"Section": "Pizza", "Item Name": "Margherita", "Cost": "$10", "In Stock": "yes"},
        {"Section": "Pizza", "Item Name": "Hawaiian", "Cost": "11.00"},
        {"Section": "Drinks", "Item Name": "Cola", "Cost": "2", "In Stock": "no"},
        {"Section": "", "Item Name": "", "Cost": ""},  # blank row is skipped
    ]
    items = normalize_rows(rows)
    assert [i.item_id for i in items] == ["P01", "P02", "D01"]
    assert items[0].price == 10.0 and items[2].available is False


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        normalize_rows([{"id": "A1", "name": "X", "price": "1"}, {"id": "a1", "name": "Y", "price": "2"}])


def test_missing_name_rejected():
    with pytest.raises(ValueError, match="missing item name"):
        normalize_rows([{"price": "5"}])


def test_nested_json_menu(tmp_path):
    items = load_menu(config.ROOT / "menu" / "example_other_format.json")
    names = {i.name: i for i in items}
    assert names["Chicken Tikka Masala"].category == "Curries"
    assert names["Chicken Tikka Masala"].price == 13.95
    assert names["Chana Masala"].tags == "vegan, medium"
    assert names["Lamb Rogan Josh"].available is False
    assert names["Garlic Naan"].item_id == "B01"

    # dict of category -> list
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"Soups": [{"title": "Tomato", "price": 4}]}))
    assert load_menu(path)[0].category == "Soups"


def test_semicolon_csv_round_trip(tmp_path):
    src = tmp_path / "menu.csv"
    src.write_text("Dish;Price;Course\nPasta;9,90;Mains\nSoup;4,50;Starters\n", encoding="utf-8")
    items = load_menu(src)
    assert [(i.name, i.price, i.category) for i in items] == [("Pasta", 9.9, "Mains"), ("Soup", 4.5, "Starters")]
    out = tmp_path / "out.csv"
    write_menu_csv(items, out)
    assert load_menu(out) == items


def test_format_menu_for_voice():
    menu = load_menu(config.MENU_FILE)
    text = format_menu_for_voice(menu, "USD")
    assert "[P01] Margherita Pizza, $12.50" in text
    assert "SOLD OUT TODAY: Tiramisu" in text
    assert "[C01]" not in text
    drinks = format_menu_for_voice(menu, "USD", category="drink")
    assert "Cola" in drinks and "Pizza" not in drinks
    assert "full menu" in format_menu_for_voice(menu, "USD", category="sushi")
