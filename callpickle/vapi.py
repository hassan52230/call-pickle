"""Everything about the voice layer (Vapi): the assistant definition, its tools, and the
JSON that Vapi sends to / expects back from the Make.com webhooks.

Request Vapi sends when the AI calls a tool (trimmed):

    {"message": {"type": "tool-calls",
                 "call": {"id": "...", "customer": {"number": "+15550101234"}},
                 "toolCallList": [{"id": "call_abc", "type": "function",
                                   "function": {"name": "place_order", "arguments": {...}}}]}}

Response Vapi expects (the `result` text is what the AI reads):

    {"results": [{"toolCallId": "call_abc", "result": "ORDER PLACED. ..."}]}
"""

import json
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .menu import format_price

PLACE_ORDER_PARAMETERS = {
    "type": "object",
    "properties": {
        "confirmed": {
            "type": "boolean",
            "description": "false = only check the items and get the price (nothing is placed). "
                           "true = place the order. Use true ONLY after the caller clearly said yes to the read-back.",
        },
        "order_type": {"type": "string", "enum": ["delivery", "pickup"]},
        "items": {
            "type": "array",
            "minItems": 1,
            "description": "Items from get_menu.",
            "items": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "The id in brackets from get_menu, e.g. P01"},
                    "quantity": {"type": "integer", "minimum": 1},
                    "notes": {"type": "string", "description": "e.g. 'no onions', 'extra spicy'. Empty if none."},
                },
                "required": ["item_id", "quantity"],
            },
        },
        "customer_name": {"type": "string"},
        "phone": {"type": "string", "description": "Only if the caller wants a number other than the one they call from."},
        "address": {"type": "string", "description": "Full delivery address. Empty for pickup."},
        "notes": {"type": "string", "description": "Order notes, e.g. 'ring the bell twice'."},
    },
    "required": ["confirmed", "order_type", "items"],
}

GET_MENU_PARAMETERS = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "description": "Optional, e.g. 'pizza' or 'drinks'. Leave empty for the full menu."},
    },
}

ORDER_STATUS_PARAMETERS = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "Order number if the caller has it, e.g. PK-1128-4821."},
        "phone": {"type": "string", "description": "Only if the order was placed from a different number."},
    },
}


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: Dict


def _message(payload: Dict) -> Dict:
    message = payload.get("message")
    return message if isinstance(message, dict) else payload


def extract_tool_calls(payload: Dict) -> List[ToolCall]:
    """Read the tool calls out of a Vapi server message (arguments may be a dict or a JSON string)."""
    message = _message(payload)
    raw_calls = message.get("toolCallList") or message.get("toolCalls") or []
    calls = []
    for raw in raw_calls:
        fn = raw.get("function") or {}
        args = fn.get("arguments", raw.get("arguments", {}))
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except ValueError:
                args = {}
        calls.append(ToolCall(id=str(raw.get("id", "")), name=str(fn.get("name") or raw.get("name") or ""),
                              arguments=args if isinstance(args, dict) else {}))
    return calls


def caller_number(payload: Dict) -> str:
    message = _message(payload)
    for source in ((message.get("call") or {}).get("customer"), message.get("customer")):
        if isinstance(source, dict) and source.get("number"):
            return str(source["number"])
    return ""


def tool_results(results: Sequence[Tuple[str, str]]) -> Dict:
    return {"results": [{"toolCallId": call_id, "result": text} for call_id, text in results]}


# --- Fake payloads (for scripts/simulate_call.py and the tests) ----------------
def tool_call_payload(name: str, arguments: Dict, caller: str = "+15550101234",
                      call_id: str = "sim-call-1", tool_call_id: str = "") -> Dict:
    return {
        "message": {
            "type": "tool-calls",
            "call": {"id": call_id, "customer": {"number": caller}},
            "toolCallList": [{"id": tool_call_id or f"tc-{name}", "type": "function",
                              "function": {"name": name, "arguments": arguments}}],
        }
    }


def end_of_call_payload(caller: str = "+15550101234", call_id: str = "sim-call-1",
                        transcript: str = "", summary: str = "") -> Dict:
    return {
        "message": {
            "type": "end-of-call-report",
            "endedReason": "customer-ended-call",
            "call": {"id": call_id, "customer": {"number": caller}},
            "durationSeconds": 95,
            "summary": summary,
            "transcript": transcript,
            "recordingUrl": "",
        }
    }


# --- Assistant definition --------------------------------------------------------
def render_prompt(template: str, restaurant: Dict, assistant_name: str, can_transfer: bool) -> str:
    currency = restaurant.get("currency", "USD")
    free_over = restaurant.get("free_delivery_over")
    policies = restaurant.get("policies") or []
    values = {
        "assistant_name": assistant_name,
        "restaurant_name": restaurant["name"],
        "address": restaurant["address"],
        "phone": restaurant.get("phone") or "not listed",
        "hours": restaurant["hours"],
        "delivery_area": restaurant["delivery_area"],
        "delivery_time": restaurant["delivery_time"],
        "pickup_time": restaurant["pickup_time"],
        "delivery_fee": format_price(restaurant.get("delivery_fee") or 0, currency),
        "free_delivery_over": format_price(free_over, currency) if free_over not in (None, "") else "never (always charged)",
        "minimum_order": format_price(restaurant.get("minimum_order") or 0, currency),
        "payment": restaurant["payment"],
        "policies": "\n".join(f"- {p}" for p in policies) or "- None",
        "transfer_instructions": (
            "Use the transferCall tool to connect the caller to a staff member."
            if can_transfer else
            "No staff line is available: take the caller's name and a short note, and promise a call back from the manager."
        ),
    }
    text = template
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    if "{{" in text:
        leftover = text[text.index("{{"):].split("}}")[0] + "}}"
        raise ValueError(f"Unknown placeholder in system prompt: {leftover}")
    return text


def _function_tool(name: str, description: str, parameters: Dict, url: str, wait_message: str) -> Dict:
    return {
        "type": "function",
        "async": False,
        "function": {"name": name, "description": description, "parameters": parameters},
        "server": {"url": url},
        "messages": [{"type": "request-start", "content": wait_message}],
    }


def build_tools(urls: Dict[str, str], transfer_number: str = "") -> List[Dict]:
    tools = [
        _function_tool("get_menu",
                       "Get today's menu with item ids, prices, descriptions and sold-out items. "
                       "Call it before answering any menu question or taking an order.",
                       GET_MENU_PARAMETERS, urls["menu"], "Let me pull up the menu."),
        _function_tool("place_order",
                       "Price and check an order (confirmed=false), then place it (confirmed=true) "
                       "after the caller agrees to the read-back.",
                       PLACE_ORDER_PARAMETERS, urls["order"], "One moment, let me check that for you."),
        _function_tool("check_order_status",
                       "Look up the caller's latest order (by order number, otherwise by phone number).",
                       ORDER_STATUS_PARAMETERS, urls["status"], "Let me look that up."),
        {"type": "endCall"},
    ]
    if transfer_number:
        tools.append({
            "type": "transferCall",
            "destinations": [{"type": "number", "number": transfer_number,
                              "message": "Sure, connecting you to a member of our team now."}],
        })
    return tools


def build_assistant(*, prompt: str, restaurant: Dict, urls: Dict[str, str], name: str = "Call Pickle",
                    llm_provider: str = "openai", llm_model: str = "gpt-4o-mini",
                    voice_provider: str = "vapi", voice_id: str = "Elliot",
                    transcriber_provider: str = "deepgram", transcriber_model: str = "nova-2",
                    language: str = "en", transfer_number: str = "",
                    call_log_url: Optional[str] = None) -> Dict:
    """The JSON body for Vapi's `POST /assistant` (or `PATCH /assistant/{id}`)."""
    assistant = {
        "name": name,
        "firstMessage": f"Hi, thanks for calling {restaurant['name']}! I can tell you about the menu, "
                        "take your order, or check on a delivery. How can I help?",
        "model": {
            "provider": llm_provider,
            "model": llm_model,
            "temperature": 0.3,
            "messages": [{"role": "system", "content": prompt}],
            "tools": build_tools(urls, transfer_number),
        },
        "voice": {"provider": voice_provider, "voiceId": voice_id},
        "transcriber": {"provider": transcriber_provider, "model": transcriber_model, "language": language},
        "endCallMessage": "Thanks for calling. Enjoy your meal!",
        "silenceTimeoutSeconds": 30,
        "maxDurationSeconds": 900,
    }
    if call_log_url:
        assistant["server"] = {"url": call_log_url}
        assistant["serverMessages"] = ["end-of-call-report"]
    return assistant
