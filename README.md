# 🥒 Call Pickle

**Customer service automation for restaurants, built with Make AI.** Call Pickle answers the
restaurant's phone, answers questions about the menu, opening hours and delivery, **takes food orders**,
checks on existing orders, and hands complaints to a person. Plug in **any menu**: a Google Sheet,
a CSV or JSON export, or your POS.

```
Caller: Hi, do you have anything vegetarian?
Pickle: We do! The Margherita, the Veggie Supreme and our house special, the Dill Pickle Pizza, are all vegetarian.
Caller: Two Margheritas and a garlic bread for delivery, please.
Pickle: Sure. What's the delivery address?
Caller: 42 Oak Street, apartment 3.
Pickle: And your name?
Caller: Sam.
Pickle: That's 2 Margherita Pizzas and 1 Garlic Bread for delivery: $35.85 with delivery and tax. Shall I place the order?
Caller: Yes.
Pickle: Done! Your order number is P K, one one two eight, four eight two one. It'll be with you in 35 to 45 minutes.
```

## How it works

```
 📞 Caller
    │  phone call
    ▼
┌───────────────────────────────┐   tool calls (HTTPS webhooks)    ┌──────────────────────────────────┐
│ Vapi voice assistant          │ ───────────────────────────────► │ Make.com scenarios               │
│ speech-to-text → LLM → voice  │ ◄─────────────────────────────── │ 1 Menu         ─► Google Sheet   │
│ system prompt + restaurant    │   text results the AI reads      │ 2 Place order  ─► Orders tab     │
│ facts (assistant/, menu/)     │                                  │                ─► SMS + kitchen  │
└──────────────┬────────────────┘                                  │ 3 Order status ─► Orders tab     │
               │ end-of-call report (transcript, recording)        │ 4 Call review  ─► Make AI        │
               └─────────────────────────────────────────────────► │   classify, log, alert manager   │
                                                                   └──────────────────────────────────┘
```

- **Vapi** handles the phone side: phone number, speech recognition, the conversation LLM and the voice.
- **Make.com** is the automation back end. It reads the menu, **prices orders with plain formulas**
  (the AI never does the maths), saves orders, texts the customer and alerts the kitchen. **Make AI**
  reviews every call and flags complaints for the manager.
- **Google Sheets** is the restaurant's control panel: the menu (with "sold out" ticks), incoming
  orders with a status column for the kitchen, and a call log.

Orders are placed in two steps. The AI first calls `place_order` with `confirmed=false` to check the
items and get the exact price. It reads the order back, and only after the caller says yes does it
call `place_order` with `confirmed=true`.

## Project structure

```
call-pickle/
├── assistant/system_prompt.md   # How the phone agent behaves (edit freely)
├── menu/
│   ├── menu.csv                 # Sample menu in the standard format
│   ├── restaurant.json          # Hours, address, delivery area, fees, tax, policies
│   └── example_other_format.json# A menu in a different shape, to show the importer
├── templates/                   # Menu / Orders / Calls CSVs to import into the Google Sheet
├── docs/
│   ├── make-scenarios.md        # Step-by-step build of the 4 Make scenarios
│   └── menu-integration.md      # Plugging in any menu: Sheet, file import, POS
├── scripts/
│   ├── create_assistant.py      # Creates/updates the Vapi assistant (prompt + tools + webhooks)
│   ├── import_menu.py           # Converts any CSV/JSON menu to the standard format
│   └── simulate_call.py         # Fake call against your Make webhooks, without phoning
├── callpickle/                  # Python: menu parsing, order pricing, Vapi format, dev server
├── dev_server.py                # Local stand-in for the Make scenarios (same contract)
├── config.py                    # Settings. Keys are empty by default
└── tests/                       # Offline tests
```

## Setup

You need: a [Vapi](https://vapi.ai) account, a [Make.com](https://www.make.com) account, a Google
account, and Python 3.9+ for the helper scripts.

```bash
git clone https://github.com/hassan52230/call-pickle.git
cd call-pickle
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

### 1. Add your restaurant and menu

- Edit `menu/restaurant.json`: name, address, hours, delivery area and times, fees, minimum order,
  tax rate, payment and policies.
- Put in your menu: edit `menu/menu.csv`, or convert your own file with
  `python scripts/import_menu.py your_menu.csv`. See
  [docs/menu-integration.md](docs/menu-integration.md).

### 2. Build the Make scenarios

Create the Google Sheet (tabs `Menu`, `Orders`, `Calls` from `templates/`), then build the four
scenarios by following [docs/make-scenarios.md](docs/make-scenarios.md). Paste each webhook URL into
`.env`:

```
MAKE_MENU_WEBHOOK_URL=https://hook.eu2.make.com/...
MAKE_ORDER_WEBHOOK_URL=https://hook.eu2.make.com/...
MAKE_STATUS_WEBHOOK_URL=https://hook.eu2.make.com/...
MAKE_CALL_LOG_WEBHOOK_URL=https://hook.eu2.make.com/...
```

Check them without making a phone call:

```bash
python scripts/simulate_call.py
```

### 3. Create the phone assistant

Add your Vapi **private** API key (Vapi dashboard → API Keys). It's left empty on purpose: put it in
`.env` as `VAPI_API_KEY=...`, or in `config.py`. Don't commit it.

```bash
python scripts/create_assistant.py --print    # preview the assistant JSON
python scripts/create_assistant.py            # create it, prints the assistant id
```

Optional: set `TRANSFER_NUMBER=+1...` to let the AI transfer complaints to a staff phone.

### 4. Connect a phone number

In the Vapi dashboard → **Phone Numbers**, buy a number or import one from Twilio/Vonage, and set
its inbound assistant to **Call Pickle**. Call it. 🎉

After changing the prompt or `restaurant.json`, push the change with
`python scripts/create_assistant.py --update <assistant-id>`.

## Try it without Make (dev server)

`dev_server.py` implements the same four webhooks in Python, using `menu/menu.csv` and CSV files in
`data/`. Use it to try the phone agent before building anything in Make, or as a reference when
debugging a scenario.

```bash
python dev_server.py                                     # http://127.0.0.1:8000
python scripts/simulate_call.py --dev http://127.0.0.1:8000
```

For real phone calls against it, expose it (for example with `ngrok http 8000`) and run
`python scripts/create_assistant.py --dev-url https://<id>.ngrok.app`.

Extra endpoints: `GET /orders`, `POST /orders/{id}/status` with `{"status": "Out for delivery"}`
(to play the kitchen), `GET /calls`, and `GET /summary?date=2026-11-30` for an end-of-day report:
orders, revenue, average order value, delivery vs pickup and the best-selling items (cancelled
orders are counted separately and add no revenue).

## Configuration

| Setting (`config.py` / `.env`) | Default | Meaning |
|---|---|---|
| `VAPI_API_KEY` | `""` | Vapi private key, used only by `create_assistant.py` |
| `MAKE_*_WEBHOOK_URL` | `""` | The four scenario webhooks |
| `TRANSFER_NUMBER` | `""` | Staff number for transfers (optional) |
| `LLM_PROVIDER` / `LLM_MODEL` | `openai` / `gpt-4o-mini` | Conversation model inside Vapi |
| `VOICE_PROVIDER` / `VOICE_ID` | `vapi` / `Elliot` | Voice |
| `TRANSCRIBER_*`, `LANGUAGE` | `deepgram` / `nova-2` / `en` | Speech-to-text |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover menu parsing (column aliases, price formats, nested JSON), order pricing (fees, free
delivery, minimum order, tax, sold-out and unknown items), the Vapi request/response format, the
assistant definition, and the full dev-server call flow. No keys or network needed.

## Notes and limitations

- **Untested in Make and Vapi.** The Python parts are tested. The Make scenarios are a written build
  guide, not an exported blueprint, and haven't been run in Make. Make's module and field names
  may differ slightly from the guide. Run `simulate_call.py` after building each scenario.
- **Payments** are cash or card on delivery. The agent is told never to take card details by phone.
- **Allergens:** the agent only repeats what's in the menu description and the allergen policy.
  It never confirms that a dish is safe.
- **Costs:** Vapi charges per call minute (telephony, speech and LLM), and Make counts operations
  (credits) per scenario run. Check both pricing pages for your expected call volume.
- **Privacy:** call audio, transcripts and customer details pass through Vapi, the LLM provider, Make
  and Google. Tell callers that calls are handled by an AI and may be recorded, where your local law
  requires it.

## Author

**Hassan Ghaffar** · GitHub: [@hassan52230](https://github.com/hassan52230)

Questions, ideas or bug reports are welcome: open an issue on this repository.
