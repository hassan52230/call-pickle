"""Dev server: a local stand-in for the four Make.com scenarios.

It speaks exactly the same webhook contract as the Make scenarios, so you can:
- try the phone agent end to end before building anything in Make (expose it with ngrok), and
- compare its answers with your Make scenarios using scripts/simulate_call.py.

Run:  python dev_server.py      (or: uvicorn callpickle.server:app --reload)
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Optional

from fastapi import Body, FastAPI, HTTPException, Query, Request

import config

from .menu import format_menu_for_voice, format_price, load_menu
from .orders import check_details, describe_order, new_order_id, price_order
from .reports import daily_summary
from .restaurant import load_restaurant
from .store import STATUSES, CsvStore
from .vapi import caller_number, extract_tool_calls, tool_results


def is_true(value) -> bool:
    return value is True or str(value).strip().lower() in ("true", "yes", "1")


def call_log_row(payload: Dict) -> Dict:
    message = payload.get("message") or {}
    artifact = message.get("artifact") or {}
    analysis = message.get("analysis") or {}
    return {
        "call_id": (message.get("call") or {}).get("id", ""),
        "ended_at": datetime.now().isoformat(timespec="seconds"),
        "phone": caller_number(payload),
        "duration_seconds": message.get("durationSeconds", ""),
        "ended_reason": message.get("endedReason", ""),
        "summary": message.get("summary") or analysis.get("summary", ""),
        "transcript": message.get("transcript") or artifact.get("transcript", ""),
        "recording_url": message.get("recordingUrl") or artifact.get("recordingUrl", ""),
    }


def create_app(menu_file: Optional[Path] = None, restaurant_file: Optional[Path] = None,
               data_dir: Optional[Path] = None) -> FastAPI:
    menu_file = Path(menu_file or config.MENU_FILE)
    restaurant_file = Path(restaurant_file or config.RESTAURANT_FILE)
    store = CsvStore(data_dir or config.DATA_DIR)
    app = FastAPI(title="Call Pickle dev server",
                  description="Local stand-in for the Make.com scenarios (same webhook contract).")

    # Files are re-read on every request, like the Google Sheet: edit the menu and it applies at once.
    def get_menu(args: Dict, caller: str) -> str:
        restaurant = load_restaurant(restaurant_file)
        return format_menu_for_voice(load_menu(menu_file), restaurant["currency"], args.get("category"))

    def place_order(args: Dict, caller: str) -> str:
        restaurant = load_restaurant(restaurant_file)
        currency = restaurant["currency"]
        order = price_order(args.get("items") or [], load_menu(menu_file), restaurant, args.get("order_type", ""))
        confirmed = is_true(args.get("confirmed"))
        problems = list(order.problems)
        if confirmed:
            problems += check_details(order.order_type, args.get("customer_name", ""), args.get("address", ""))
        if problems:
            return "ORDER NOT PLACED. " + " ".join(problems)
        summary = describe_order(order, currency)
        if not confirmed:
            return (f"QUOTE (not placed yet): {summary} Read this back to the caller and ask them to confirm. "
                    "If they say yes, call place_order again with confirmed=true.")
        existing = store.order_ids()
        order_id = new_order_id()
        while order_id in existing:
            order_id = new_order_id()
        store.add_order({
            "order_id": order_id,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "customer_name": str(args.get("customer_name", "")).strip(),
            "phone": str(args.get("phone") or caller or "").strip(),
            "order_type": order.order_type,
            "address": str(args.get("address") or "").strip() if order.order_type == "delivery" else "",
            "items": order.items_text,
            "subtotal": f"{order.subtotal:.2f}",
            "delivery_fee": f"{order.delivery_fee:.2f}",
            "tax": f"{order.tax:.2f}",
            "total": f"{order.total:.2f}",
            "status": "Received",
            "notes": str(args.get("notes") or "").strip(),
            "items_json": json.dumps([dict(vars(line), unit_price=str(line.unit_price)) for line in order.lines]),
        })
        when = restaurant["delivery_time"] if order.order_type == "delivery" else restaurant["pickup_time"]
        return (f"ORDER PLACED. Order number {order_id}. {summary} Estimated {order.order_type} time: {when}. "
                "Tell the caller the order number, the total and the time.")

    def check_order_status(args: Dict, caller: str) -> str:
        restaurant = load_restaurant(restaurant_file)
        order = store.find_order(args.get("order_id", ""), args.get("phone") or caller)
        if not order:
            return "NO ORDER FOUND for that order number or phone number. Ask the caller for their order number."
        return (f"Order {order['order_id']} for {order['customer_name']}: status {order['status']}. "
                f"Placed {order['created_at'].replace('T', ' ')}. {order['order_type'].capitalize()}. "
                f"Items: {order['items']}. Total {format_price(order['total'], restaurant['currency'])}.")

    tools = {"get_menu": get_menu, "place_order": place_order, "check_order_status": check_order_status}

    def handle(payload: Dict) -> Dict:
        message = payload.get("message") or {}
        if message.get("type") == "end-of-call-report":
            store.log_call(call_log_row(payload))
            return {"ok": True}
        caller = caller_number(payload)
        results = []
        for call in extract_tool_calls(payload):
            tool = tools.get(call.name)
            try:
                text = tool(call.arguments, caller) if tool else f"ERROR: unknown tool '{call.name}'."
            except Exception as exc:  # the caller must always get an answer
                text = f"ERROR: {exc}. Apologise, and offer to take a message for the restaurant."
            results.append((call.id, text))
        return tool_results(results)

    async def webhook(request: Request) -> Dict:
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "Body must be JSON") from None
        if not isinstance(payload, dict):
            raise HTTPException(400, "Body must be a JSON object")
        return handle(payload)

    # One URL per Make scenario (so the tool URLs look the same), plus /webhook for everything.
    for path in ("/webhook", "/menu", "/order", "/status", "/call-log"):
        app.add_api_route(path, webhook, methods=["POST"])

    @app.get("/")
    def health() -> Dict:
        return {"ok": True, "restaurant": load_restaurant(restaurant_file)["name"],
                "menu_items": len(load_menu(menu_file)), "orders": len(store.list_orders())}

    @app.get("/orders")
    def list_orders() -> Dict:
        return {"orders": store.list_orders()}

    @app.post("/orders/{order_id}/status")
    def update_status(order_id: str, status: str = Body(..., embed=True)) -> Dict:
        match = next((s for s in STATUSES if s.lower() == status.strip().lower()), None)
        if not match:
            raise HTTPException(400, f"status must be one of: {', '.join(STATUSES)}")
        if not store.update_status(order_id, match):
            raise HTTPException(404, f"order {order_id} not found")
        return {"order_id": order_id, "status": match}

    @app.get("/summary")
    def summary(day: Optional[str] = Query(None, alias="date", description="YYYY-MM-DD, default today")) -> Dict:
        try:
            when = date.fromisoformat(day) if day else date.today()
        except ValueError:
            raise HTTPException(400, "date must look like 2026-11-30") from None
        return daily_summary(store.list_orders(), when)

    @app.get("/calls")
    def list_calls() -> Dict:
        return {"calls": store.list_calls()}

    return app


app = create_app()
