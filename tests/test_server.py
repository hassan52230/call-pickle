import pytest
from fastapi.testclient import TestClient

import config
from callpickle.server import create_app
from callpickle.vapi import end_of_call_payload, tool_call_payload

CALLER = "+1 (555) 010-1234"
ORDER = {
    "order_type": "delivery",
    "items": [{"item_id": "P01", "quantity": 2, "notes": ""}, {"item_id": "S01", "quantity": 1}],
    "customer_name": "Sam",
    "address": "42 Test Street, Apt 3",
}


@pytest.fixture
def client(tmp_path):
    app = create_app(config.MENU_FILE, config.RESTAURANT_FILE, tmp_path)
    return TestClient(app)


def call(client, name, args, path="/webhook", caller=CALLER):
    response = client.post(path, json=tool_call_payload(name, args, caller=caller, tool_call_id="tc-1"))
    assert response.status_code == 200
    body = response.json()
    assert body["results"][0]["toolCallId"] == "tc-1"
    return body["results"][0]["result"]


def test_menu(client):
    text = call(client, "get_menu", {}, path="/menu")
    assert "[P05] Dill Pickle Pizza, $13.50" in text and "SOLD OUT TODAY: Tiramisu" in text


def test_full_order_flow(client):
    quote = call(client, "place_order", dict(ORDER, confirmed=False), path="/order")
    assert quote.startswith("QUOTE") and "total $35.85" in quote
    assert client.get("/orders").json()["orders"] == []  # a quote places nothing

    placed = call(client, "place_order", dict(ORDER, confirmed=True), path="/order")
    assert placed.startswith("ORDER PLACED. Order number PK-")
    order = client.get("/orders").json()["orders"][0]
    assert order["total"] == "35.85" and order["status"] == "Received" and order["phone"] == CALLER

    # status by caller ID, written differently
    status = call(client, "check_order_status", {}, path="/status", caller="+15550101234")
    assert f"Order {order['order_id']} for Sam: status Received" in status

    response = client.post(f"/orders/{order['order_id']}/status", json={"status": "out for delivery"})
    assert response.json()["status"] == "Out for delivery"
    by_id = call(client, "check_order_status", {"order_id": order["order_id"][-4:]}, caller="+19999999999")
    assert "status Out for delivery" in by_id


def test_confirmed_order_needs_name_and_address(client):
    text = call(client, "place_order", dict(ORDER, confirmed=True, customer_name="", address=""))
    assert text.startswith("ORDER NOT PLACED") and "name" in text and "address" in text
    assert client.get("/orders").json()["orders"] == []


def test_unknown_item_not_placed(client):
    text = call(client, "place_order", dict(ORDER, confirmed=True, items=[{"item_id": "X1", "quantity": 1}]))
    assert text.startswith("ORDER NOT PLACED") and "'X1' is not on the menu." in text


def test_confirmed_as_string(client):
    assert call(client, "place_order", dict(ORDER, confirmed="false")).startswith("QUOTE")


def test_no_order_found(client):
    assert call(client, "check_order_status", {}).startswith("NO ORDER FOUND")


def test_unknown_tool_and_bad_status(client):
    assert call(client, "teleport", {}).startswith("ERROR: unknown tool")
    assert client.post("/orders/PK-1/status", json={"status": "Eaten"}).status_code == 400
    assert client.post("/orders/PK-1/status", json={"status": "Delivered"}).status_code == 404


def test_end_of_call_report_is_logged(client):
    response = client.post("/call-log", json=end_of_call_payload(transcript="AI: Hi\nUser: Bye", summary="Short call"))
    assert response.json() == {"ok": True}
    logged = client.get("/calls").json()["calls"][0]
    assert logged["summary"] == "Short call" and logged["phone"] == "+15550101234"


def test_other_server_messages_are_ignored(client):
    assert client.post("/webhook", json={"message": {"type": "status-update"}}).json() == {"results": []}
    assert client.post("/webhook", content="nope").status_code == 400


def test_health(client):
    assert client.get("/").json()["menu_items"] == 17


def test_daily_summary(client):
    call(client, "place_order", dict(ORDER, confirmed=True), path="/order")  # 2 Margherita + 1 Garlic Bread, $35.85
    pickup = dict(ORDER, order_type="pickup", items=[{"item_id": "P01", "quantity": 3}], address="")
    call(client, "place_order", dict(pickup, confirmed=True), path="/order")
    cancelled = dict(ORDER, items=[{"item_id": "P05", "quantity": 4}])
    call(client, "place_order", dict(cancelled, confirmed=True), path="/order")
    orders = client.get("/orders").json()["orders"]
    client.post(f"/orders/{orders[-1]['order_id']}/status", json={"status": "Cancelled"})

    today = client.get("/summary").json()
    pickup_total = orders[1]["total"]
    assert today["orders"] == 2 and today["cancelled"] == 1
    assert today["delivery"] == 1 and today["pickup"] == 1
    assert today["revenue"] == f"{35.85 + float(pickup_total):.2f}"
    assert today["top_items"][0] == {"name": "Margherita Pizza", "quantity": 5}
    assert "Dill Pickle Pizza" not in [i["name"] for i in today["top_items"]]  # only in the cancelled order

    empty = client.get("/summary", params={"date": "2020-01-01"}).json()
    assert empty["orders"] == 0 and empty["revenue"] == "0.00" and empty["average_order"] == "0.00"
    assert client.get("/summary", params={"date": "yesterday"}).status_code == 400
