"""Create (or update) the Call Pickle phone assistant on Vapi.

It builds the assistant from:
  - assistant/system_prompt.md   (how the agent behaves)
  - menu/restaurant.json         (hours, address, fees: put into the prompt)
  - your Make.com webhook URLs   (the tools the agent calls during the call)

    python scripts/create_assistant.py --print                  # show the JSON, send nothing
    python scripts/create_assistant.py                          # create it on Vapi
    python scripts/create_assistant.py --update <assistant-id>  # update an existing one
    python scripts/create_assistant.py --dev-url https://<id>.ngrok.app   # use the dev server instead of Make
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

import config  # noqa: E402
from callpickle.restaurant import load_restaurant  # noqa: E402
from callpickle.vapi import build_assistant, render_prompt  # noqa: E402

VAPI_URL = "https://api.vapi.ai"


def webhook_urls(dev_url: str) -> dict:
    if dev_url:
        base = dev_url.rstrip("/")
        return {"menu": f"{base}/menu", "order": f"{base}/order", "status": f"{base}/status",
                "call_log": f"{base}/call-log"}
    urls = {
        "menu": config.setting("MAKE_MENU_WEBHOOK_URL"),
        "order": config.setting("MAKE_ORDER_WEBHOOK_URL"),
        "status": config.setting("MAKE_STATUS_WEBHOOK_URL"),
        "call_log": config.setting("MAKE_CALL_LOG_WEBHOOK_URL"),
    }
    missing = [k for k in ("menu", "order", "status") if not urls[k]]
    if missing:
        names = ", ".join(f"MAKE_{k.upper()}_WEBHOOK_URL" for k in missing)
        sys.exit(f"Missing webhook URL(s): {names}. Set them in .env or config.py "
                 "(see docs/make-scenarios.md), or use --dev-url for the local dev server.")
    return urls


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--print", action="store_true", help="print the assistant JSON and exit")
    parser.add_argument("--update", metavar="ASSISTANT_ID", help="update this assistant instead of creating one")
    parser.add_argument("--dev-url", default="", help="public URL of dev_server.py (instead of Make)")
    args = parser.parse_args()

    urls = webhook_urls(args.dev_url) if not args.print or args.dev_url else {
        "menu": config.setting("MAKE_MENU_WEBHOOK_URL") or "https://hook.make.com/<menu-webhook>",
        "order": config.setting("MAKE_ORDER_WEBHOOK_URL") or "https://hook.make.com/<order-webhook>",
        "status": config.setting("MAKE_STATUS_WEBHOOK_URL") or "https://hook.make.com/<status-webhook>",
        "call_log": config.setting("MAKE_CALL_LOG_WEBHOOK_URL") or "https://hook.make.com/<call-log-webhook>",
    }
    restaurant = load_restaurant(config.RESTAURANT_FILE)
    transfer = config.setting("TRANSFER_NUMBER")
    prompt = render_prompt(Path(config.PROMPT_FILE).read_text(encoding="utf-8"), restaurant,
                           config.ASSISTANT_NAME, can_transfer=bool(transfer))
    assistant = build_assistant(
        prompt=prompt, restaurant=restaurant, urls=urls, name=config.ASSISTANT_NAME,
        llm_provider=config.LLM_PROVIDER, llm_model=config.LLM_MODEL,
        voice_provider=config.VOICE_PROVIDER, voice_id=config.VOICE_ID,
        transcriber_provider=config.TRANSCRIBER_PROVIDER, transcriber_model=config.TRANSCRIBER_MODEL,
        language=config.LANGUAGE, transfer_number=transfer, call_log_url=urls.get("call_log") or None,
    )

    if args.print:
        print(json.dumps(assistant, indent=2, ensure_ascii=False))
        return

    api_key = config.setting("VAPI_API_KEY")
    if not api_key:
        sys.exit("VAPI_API_KEY is empty. Get a private key at https://dashboard.vapi.ai (Org > API Keys) "
                 "and put it in .env or config.py.")
    headers = {"Authorization": f"Bearer {api_key}"}
    if args.update:
        response = httpx.patch(f"{VAPI_URL}/assistant/{args.update}", json=assistant, headers=headers, timeout=30)
    else:
        response = httpx.post(f"{VAPI_URL}/assistant", json=assistant, headers=headers, timeout=30)
    if response.status_code >= 400:
        sys.exit(f"Vapi returned {response.status_code}: {response.text}")
    assistant_id = response.json().get("id")
    print(f"{'Updated' if args.update else 'Created'} assistant: {assistant_id}")
    print("Next: in the Vapi dashboard open Phone Numbers, create or import a number, and set its "
          "inbound assistant to this one. Then call the number.")


if __name__ == "__main__":
    main()
