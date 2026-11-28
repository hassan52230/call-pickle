import json

import pytest

import config
from callpickle.restaurant import load_restaurant
from callpickle.vapi import (build_assistant, caller_number, extract_tool_calls, render_prompt, tool_call_payload,
                             tool_results)

URLS = {"menu": "https://hook/menu", "order": "https://hook/order", "status": "https://hook/status"}


def test_extract_tool_calls_dict_and_string_arguments():
    payload = tool_call_payload("place_order", {"confirmed": False}, caller="+15550101234", tool_call_id="tc1")
    payload["message"]["toolCallList"].append(
        {"id": "tc2", "function": {"name": "get_menu", "arguments": json.dumps({"category": "pizza"})}})
    calls = extract_tool_calls(payload)
    assert [(c.id, c.name, c.arguments) for c in calls] == [
        ("tc1", "place_order", {"confirmed": False}), ("tc2", "get_menu", {"category": "pizza"})]
    assert caller_number(payload) == "+15550101234"


def test_bad_arguments_become_empty_dict():
    payload = {"message": {"toolCalls": [{"id": "x", "function": {"name": "get_menu", "arguments": "{oops"}}]}}
    assert extract_tool_calls(payload)[0].arguments == {}
    assert caller_number(payload) == ""


def test_tool_results_shape():
    assert tool_results([("a", "hello")]) == {"results": [{"toolCallId": "a", "result": "hello"}]}


def _prompt(can_transfer):
    template = config.PROMPT_FILE.read_text(encoding="utf-8")
    return render_prompt(template, load_restaurant(config.RESTAURANT_FILE), "Call Pickle", can_transfer)


def test_prompt_has_no_placeholders_left():
    prompt = _prompt(False)
    assert "{{" not in prompt
    assert "Pickle & Pie Pizzeria" in prompt and "$3.99" in prompt and "$40.00" in prompt
    assert "call back" in prompt
    assert "transferCall" in _prompt(True)


def test_unknown_placeholder_raises():
    with pytest.raises(ValueError, match="{{nope}}"):
        render_prompt("Hi {{nope}}", load_restaurant(config.RESTAURANT_FILE), "x", False)


def test_build_assistant():
    restaurant = load_restaurant(config.RESTAURANT_FILE)
    assistant = build_assistant(prompt="p", restaurant=restaurant, urls=URLS, call_log_url="https://hook/log",
                                transfer_number="+15551234567")
    tools = assistant["model"]["tools"]
    names = [t.get("function", {}).get("name", t["type"]) for t in tools]
    assert names == ["get_menu", "place_order", "check_order_status", "endCall", "transferCall"]
    assert tools[1]["server"]["url"] == "https://hook/order"
    assert assistant["server"]["url"] == "https://hook/log"
    assert assistant["serverMessages"] == ["end-of-call-report"]
    assert "Pickle & Pie Pizzeria" in assistant["firstMessage"]

    plain = build_assistant(prompt="p", restaurant=restaurant, urls=URLS)
    assert "server" not in plain
    assert [t["type"] for t in plain["model"]["tools"]][-1] == "endCall"
