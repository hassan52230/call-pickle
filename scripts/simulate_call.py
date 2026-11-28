"""Send a scripted fake phone call to your Make.com scenarios (or the dev server) and print
what the AI would hear back. Use it to test each scenario without making a real call, and
to give Make's webhooks a sample request so it can learn the data structure.

    python scripts/simulate_call.py                                 # uses the Make URLs in .env/config.py
    python scripts/simulate_call.py --dev http://127.0.0.1:8000     # uses dev_server.py
    python scripts/simulate_call.py --items P01:2,S01:1 --pickup
    python scripts/simulate_call.py --only menu                     # one step: menu|quote|order|status|log
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

import config  # noqa: E402
from callpickle.menu import load_menu  # noqa: E402
from callpickle.vapi import end_of_call_payload, tool_call_payload  # noqa: E402

TRANSCRIPT = ("AI: Hi, thanks for calling! How can I help?\n"
              "User: Hi, I'd like to order two margherita pizzas and garlic bread for delivery.\n"
              "AI: Sure! ... Your order number is PK-1128-4821.\n"
              "User: Great, thanks. Bye.")


def parse_items(text: str):
    items = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        item_id, _, qty = part.partition(":")
        items.append({"item_id": item_id.strip(), "quantity": int(qty or 1), "notes": ""})
    return items


def default_items():
    available = [i for i in load_menu(config.MENU_FILE) if i.available]
    return [{"item_id": available[0].item_id, "quantity": 2, "notes": ""},
            {"item_id": available[-1].item_id, "quantity": 1, "notes": ""}]


def post(url: str, payload: dict) -> None:
    if not url:
        print("   (skipped: no URL configured for this step)\n")
        return
    try:
        response = httpx.post(url, json=payload, timeout=30)
    except httpx.HTTPError as exc:
        print(f"   request failed: {exc}\n")
        return
    print(f"   HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        print(f"   body (not JSON!): {response.text[:500]}\n")
        return
    results = body.get("results") if isinstance(body, dict) else None
    if results:
        for r in results:
            print(f"   toolCallId: {r.get('toolCallId')}")
            print("   result    : " + str(r.get("result", "")).replace("\n", "\n               "))
    else:
        print(f"   body: {body}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dev", metavar="BASE_URL", help="dev server base URL, e.g. http://127.0.0.1:8000")
    parser.add_argument("--caller", default="+15550101234", help="fake caller ID")
    parser.add_argument("--items", help="item_id:quantity list, e.g. P01:2,S01:1 (default: from menu/menu.csv)")
    parser.add_argument("--pickup", action="store_true", help="pickup instead of delivery")
    parser.add_argument("--only", choices=["menu", "quote", "order", "status", "log"])
    args = parser.parse_args()

    if args.dev:
        base = args.dev.rstrip("/")
        urls = {"menu": f"{base}/menu", "order": f"{base}/order", "status": f"{base}/status", "log": f"{base}/call-log"}
    else:
        urls = {"menu": config.setting("MAKE_MENU_WEBHOOK_URL"), "order": config.setting("MAKE_ORDER_WEBHOOK_URL"),
                "status": config.setting("MAKE_STATUS_WEBHOOK_URL"), "log": config.setting("MAKE_CALL_LOG_WEBHOOK_URL")}
        if not any(urls.values()):
            sys.exit("No Make webhook URLs configured. Set them in .env/config.py, or use --dev URL.")

    order = {
        "order_type": "pickup" if args.pickup else "delivery",
        "items": parse_items(args.items) if args.items else default_items(),
        "customer_name": "Sam Tester",
        "address": "" if args.pickup else "42 Test Street, Apt 3, Springfield",
        "notes": "Simulated call - please ignore",
    }
    steps = [
        ("menu", "1. Caller asks about the menu -> get_menu", urls["menu"], tool_call_payload("get_menu", {}, args.caller)),
        ("quote", "2. AI checks the order and price -> place_order (confirmed=false)", urls["order"],
         tool_call_payload("place_order", dict(order, confirmed=False), args.caller)),
        ("order", "3. Caller says yes -> place_order (confirmed=true)", urls["order"],
         tool_call_payload("place_order", dict(order, confirmed=True), args.caller)),
        ("status", "4. Caller asks where the order is -> check_order_status", urls["status"],
         tool_call_payload("check_order_status", {}, args.caller)),
        ("log", "5. Call ends -> end-of-call-report", urls["log"],
         end_of_call_payload(args.caller, transcript=TRANSCRIPT, summary="Caller ordered pizza for delivery.")),
    ]
    for key, title, url, payload in steps:
        if args.only and key != args.only:
            continue
        print(f"{title}\n   POST {url or '-'}")
        post(url, payload)


if __name__ == "__main__":
    main()
