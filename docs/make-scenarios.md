# Building the Make.com scenarios

Call Pickle uses **four Make scenarios**. During a call, the voice AI (Vapi) calls them as tools. Make
reads the menu and orders from a Google Sheet, does the order maths, saves orders, notifies the
kitchen, and uses **Make AI** to review every finished call.

| # | Scenario | Called when | Does |
|---|----------|-------------|------|
| 1 | **Call Pickle · Menu** | the caller asks about food | Reads the `Menu` tab and returns it as text |
| 2 | **Call Pickle · Place order** | the AI prices or places an order | Looks up each item, computes the totals, saves the order, texts the customer, alerts the kitchen |
| 3 | **Call Pickle · Order status** | "where is my order?" | Finds the caller's latest order |
| 4 | **Call Pickle · Call review (Make AI)** | the call ends | Make AI classifies the call and flags complaints. Everything is logged to the `Calls` tab |

> The Python dev server (`dev_server.py`) uses exactly the same request and response format. If
> something doesn't work in Make, compare your Make answer with the dev server's using
> `scripts/simulate_call.py`.

---

## 0. Before you start

**Google Sheet.** Create a Google Sheet called `Call Pickle` with three tabs, and import the CSVs from
`templates/` into them (File → Import → Upload → *Replace current sheet*):

| Tab | Import | Notes |
|-----|--------|-------|
| `Menu` | `templates/Menu.csv` (or your own, from `scripts/import_menu.py`) | Columns: item_id, category, name, description, price, available, tags. The kitchen can untick `available` to mark an item sold out |
| `Orders` | `templates/Orders.csv` (headers only) | Staff change the `status` column: Received → Preparing → Out for delivery / Ready for pickup → Delivered |
| `Calls` | `templates/Calls.csv` (headers only) | Filled by scenario 4 |

Tip: make `price` a plain number column (Format → Number → Number), and `available` a checkbox column.

**Connections in Make.** Add these: Google Sheets, an AI app (the built-in **Make AI Toolkit**, or the
**OpenAI** app with your own key), and optionally Twilio (SMS) and Slack or Gmail (kitchen alerts).

### How Vapi talks to Make

Every tool call arrives at a **Custom webhook** like this:

```json
{
  "message": {
    "type": "tool-calls",
    "call": { "id": "…", "customer": { "number": "+15550101234" } },
    "toolCallList": [
      { "id": "call_abc123", "type": "function",
        "function": { "name": "place_order", "arguments": { "confirmed": false, "order_type": "delivery", "items": [ … ] } } }
    ]
  }
}
```

Make must answer with a **Webhook response** containing:

```json
{ "results": [ { "toolCallId": "call_abc123", "result": "text the AI will read" } ] }
```

Four rules that save a lot of debugging:

1. **Always build the response body with JSON → Create JSON**, never by typing JSON into the Webhook
   response. Menu text has quotes and line breaks that break hand-written JSON.
   Create one data structure called `VapiResult` and reuse it in every scenario:
   `results` (Array of Collection: `toolCallId` Text, `result` Text).
2. **Every path must end in a Webhook response**, including "nothing found" paths. Otherwise Vapi
   waits until it times out, and the caller hears silence.
3. Set each scenario's schedule to **Immediately** and switch it **ON**.
4. To teach a webhook the data structure, click **Redetermine data structure** on it, then run
   `python scripts/simulate_call.py --only <step>` (with the URL in `.env`).

Shorthands used below (Make's mapping panel may display `toolCallList[1]` as `toolCallList[]`; both
mean the first tool call):

- `ARGS` = `1.message.toolCallList[1].function.arguments`
- `TOOL_ID` = `1.message.toolCallList[1].id`
- `CALLER` = `1.message.call.customer.number`

---

## 1. Call Pickle · Menu

```
[1 Webhook] → [2 Sheets: Search Rows] → [3 Text aggregator] → [4 Create JSON] → [5 Webhook response]
```

1. **Webhooks → Custom webhook.** Name it `callpickle-menu`. Copy its URL into `MAKE_MENU_WEBHOOK_URL`.
2. **Google Sheets → Search Rows.** Spreadsheet `Call Pickle`, sheet `Menu`, header row yes.
   Filter: `available` *Equal to* `TRUE`. Sort by `category`. Maximum number of returned rows: 200.
3. **Tools → Text aggregator.** Source module: 2. Row separator: *New row*. Text:
   ```
   - [{{2.item_id}}] {{2.category}} | {{2.name}}, ${{2.price}} - {{2.description}} {{2.tags}}
   ```
4. **JSON → Create JSON**, data structure `VapiResult`:
   - `results[1].toolCallId` = `{{TOOL_ID}}`
   - `results[1].result` = `MENU (use the item_id in brackets when ordering):` + newline + `{{3.text}}`
5. **Webhooks → Webhook response.** Status `200`, body `{{4.json}}`. Under *Show advanced settings*,
   add the header `Content-Type: application/json`.

Optional: add a second Search Rows for `available = FALSE` and append "SOLD OUT TODAY: …". The AI then
tells callers about sold-out items instead of saying it doesn't know them.

---

## 2. Call Pickle · Place order

This is the main scenario. Prices are looked up in the sheet and the totals are computed by Make
formulas, **never by the AI**. The same tool is called twice:

- `confirmed = false` → **quote**: check the items and return the price. Nothing is saved.
- `confirmed = true` → **place**: save the order, then notify.

```
[1 Webhook] → [2 Iterator: items] → [3 Sheets: Search Rows (item)] → [4 Set variables (line)]
            → [5 Array aggregator] → [6 Set variables (totals)] → [7 Set variables (fees)] → [8 Set variable (total)]
            → [9 Router] ─┬─ A: unknown/sold-out item ─→ Create JSON → Webhook response
                          ├─ B: below delivery minimum ─→ Create JSON → Webhook response
                          ├─ C: quote (confirmed=false) ─→ Create JSON → Webhook response
                          └─ D: place (confirmed=true) ──→ Sheets: Add a Row → Create JSON → Webhook response
                                                           → Twilio SMS → Slack/Gmail kitchen ticket
```

1. **Custom webhook** `callpickle-order` → `MAKE_ORDER_WEBHOOK_URL`.
2. **Flow Control → Iterator.** Array: `{{ARGS.items}}`.
3. **Google Sheets → Search Rows**, sheet `Menu`. Filter: `item_id` *Equal to* `{{2.item_id}}` **AND**
   `available` *Equal to* `TRUE`. Maximum rows: 1. Unknown or sold-out items return no row, so they
   drop out here, and step 9 notices.
4. **Tools → Set multiple variables** (runs once per item):
   | Variable | Value |
   |----------|-------|
   | `line_name` | `{{3.name}}` |
   | `line_qty` | `{{2.quantity}}` |
   | `line_total` | `{{2.quantity * parseNumber(3.price; ".")}}` |
   | `line_text` | `{{2.quantity}}x {{3.name}} {{2.notes}}` |
5. **Flow Control → Array aggregator.** Source module: **2 (Iterator)**. Aggregated fields: the four
   variables from step 4.
6. **Set multiple variables:**
   | Variable | Value |
   |----------|-------|
   | `requested` | `{{length(ARGS.items)}}` |
   | `found` | `{{length(5.array)}}` |
   | `subtotal` | `{{round(sum(map(5.array; "line_total")) * 100) / 100}}` |
   | `items_text` | `{{join(map(5.array; "line_text"); ", ")}}` |
7. **Set multiple variables** (your prices: change `3.99` delivery fee, `40` free-delivery threshold,
   `0.08` tax rate; keep them equal to `menu/restaurant.json`):
   | Variable | Value |
   |----------|-------|
   | `delivery_fee` | `{{if(ARGS.order_type = "pickup"; 0; if(6.subtotal >= 40; 0; 3.99))}}` |
   | `tax` | `{{round(6.subtotal * 0.08 * 100) / 100}}` |
   | `order_id` | `PK-{{formatDate(now; "MMDD")}}-{{floor(random * 9000) + 1000}}` |
8. **Set variable** `total` = `{{formatNumber(6.subtotal + 7.delivery_fee + 7.tax; 2; "."; ",")}}`.
9. **Router** with four routes. Make runs *every* route whose filter passes, so the filters must not
   overlap:

   **Route A: item problem.** Filter: `6.found` *Not equal to* `6.requested`.
   → Create JSON `result` = `ORDER NOT PLACED. One or more items are not on the menu or are sold out. Found: {{6.items_text}}. Call get_menu and ask the caller to choose again.`
   → Webhook response.

   **Route B: below the delivery minimum** (change `15` to your minimum). Filter: `found = requested`
   AND `ARGS.order_type = delivery` AND `6.subtotal` *Less than* `15`.
   → `result` = `ORDER NOT PLACED. Delivery orders need at least $15.00 of food; this order is ${{6.subtotal}}. Suggest adding items or choosing pickup.`
   → Webhook response.

   **Route C: quote.** Filter, as two OR groups:
   (`found = requested` AND `ARGS.confirmed` *Equal to (boolean)* `false` AND `ARGS.order_type = pickup`)
   **OR** (`found = requested` AND `ARGS.confirmed = false` AND `6.subtotal` *Greater than or equal* `15`).
   → `result` = `QUOTE (not placed yet): {{6.items_text}}. Subtotal ${{6.subtotal}}, delivery ${{7.delivery_fee}}, tax ${{7.tax}}, total ${{8.total}}. Read this back to the caller and ask them to confirm. If they say yes, call place_order again with confirmed=true.`
   → Webhook response.

   **Route D: place the order.** Filter: the same as C, but with `ARGS.confirmed = true`, plus
   `ARGS.customer_name` *Exists*, plus (for delivery) `ARGS.address` *Exists*.
   1. **Google Sheets → Add a Row** to `Orders`: order_id `{{7.order_id}}`, created_at `{{now}}`,
      customer_name `{{ARGS.customer_name}}`, phone `{{ifempty(ARGS.phone; CALLER)}}`, order_type,
      address, items `{{6.items_text}}`, subtotal, delivery_fee, tax, total `{{8.total}}`,
      status `Received`, notes `{{ARGS.notes}}`.
   2. **Create JSON** `result` = `ORDER PLACED. Order number {{7.order_id}}. {{6.items_text}}. Total ${{8.total}}. Estimated time: 35 to 45 minutes for delivery, 15 to 20 minutes for pickup. Tell the caller the order number, the total and the time.`
   3. **Webhook response.** Put it **before** the notifications. Make sends the response as soon as it
      reaches this module, so the caller isn't kept waiting while the SMS and Slack messages go out.
   4. **Twilio → Create a Message** to `{{ifempty(ARGS.phone; CALLER)}}`:
      `Pickle & Pie: order {{7.order_id}} confirmed. {{6.items_text}}. Total ${{8.total}}. Pay on delivery.`
   5. **Slack → Create a Message** (or Gmail / Telegram / a kitchen printer app), the kitchen ticket:
      `🆕 {{7.order_id}} · {{ARGS.order_type}} · {{ARGS.customer_name}} {{ifempty(ARGS.phone; CALLER)}}`,
      then the items, address, notes and total.

   If a confirmed order is missing a name or address, none of A–D matches. Add a fallback route
   (wrench icon → *Set as fallback route*) that answers
   `ORDER NOT PLACED. Ask for the caller's name and, for delivery, the full address.`

---

## 3. Call Pickle · Order status

```
[1 Webhook] → [2 Sheets: Search Rows] → [3 Array aggregator] → [4 Router] ─┬─ found ─→ Create JSON → Webhook response
                                                                            └─ none ──→ Create JSON → Webhook response
```

1. **Custom webhook** `callpickle-status` → `MAKE_STATUS_WEBHOOK_URL`.
2. **Search Rows** in `Orders`. Filter: `order_id` *Equal to* `{{ARGS.order_id}}` **OR** `phone`
   *Equal to* `{{ifempty(ARGS.phone; CALLER)}}`. Sort by `created_at`, descending. Maximum rows: 1.
3. **Array aggregator**, source module 2. It still outputs one bundle (an empty array) when nothing
   is found, so the router below always runs.
4. **Router:**
   - *found*: `length(3.array)` > 0 → `result` = `Order {{3.array[1].order_id}} for {{3.array[1].customer_name}}: status {{3.array[1].status}}. Items: {{3.array[1].items}}. Total ${{3.array[1].total}}.`
   - *none* (fallback route) → `result` = `NO ORDER FOUND for that order number or phone number. Ask the caller for their order number.`
   - Each route ends in Create JSON → Webhook response.

---

## 4. Call Pickle · Call review (Make AI)

Vapi sends an **end-of-call report** (transcript, summary, recording link) to the assistant's server
URL when a call ends. Make AI turns it into something a manager can act on.

```
[1 Webhook] → filter: end-of-call-report → [2 Make AI: analyze transcript] → [3 Parse JSON]
            → [4 Sheets: Add a Row (Calls)] → [5 Router] → needs follow-up → Slack/Gmail alert to the manager
```

1. **Custom webhook** `callpickle-calls` → `MAKE_CALL_LOG_WEBHOOK_URL`. On the link after it, add the
   filter `1.message.type` *Equal to* `end-of-call-report`.
2. **Make AI Toolkit → Ask anything / Generate text** (or **OpenAI → Create a completion** with
   `gpt-4o-mini`). Prompt:
   ```
   You review phone calls of a food-delivery restaurant. Read the transcript and answer with JSON only:
   {"category": "order" | "menu_question" | "order_status" | "complaint" | "other",
    "sentiment": "positive" | "neutral" | "negative",
    "needs_follow_up": true | false,
    "follow_up_reason": "short reason or empty",
    "summary": "one sentence"}
   needs_follow_up is true for complaints, refunds, wrong or missing items, catering requests, the
   caller asking for a human, or when the assistant could not help.

   Transcript:
   {{1.message.transcript}}
   ```
   Depending on your Vapi version, the transcript can also be at `1.message.artifact.transcript`.
   Check the webhook's output after one real call.
3. **JSON → Parse JSON** on the AI's answer (data structure: the five fields above).
4. **Google Sheets → Add a Row** to `Calls`: call_id `{{1.message.call.id}}`, ended_at `{{now}}`,
   phone `{{1.message.call.customer.number}}`, duration_seconds `{{1.message.durationSeconds}}`,
   ended_reason `{{1.message.endedReason}}`, category, sentiment, needs_follow_up, summary (from 3),
   transcript, recording_url `{{1.message.recordingUrl}}`.
5. **Router → filter** `3.needs_follow_up` = `true` → **Slack / Gmail** to the manager:
   `⚠️ Call needs follow-up ({{3.category}}, {{3.sentiment}}): {{3.follow_up_reason}}. Caller {{1.message.call.customer.number}}. Recording: {{1.message.recordingUrl}}`

Vapi doesn't need an answer to this webhook. Make's default "Accepted" reply is fine.

---

## Testing

```bash
python scripts/simulate_call.py                 # all 5 steps against your Make webhooks
python scripts/simulate_call.py --only quote    # a single step
```

Expected answers start with `MENU`, `QUOTE`, `ORDER PLACED`, `Order PK-…` / `NO ORDER FOUND`. Run the
same command with `--dev http://127.0.0.1:8000` against the dev server to see the reference answers.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| The AI says "one moment" and then goes silent | A path has no Webhook response, or the scenario is OFF / not set to *Immediately*. Check the scenario's History |
| Vapi shows "invalid tool response" | The body isn't valid JSON: build it with Create JSON, and check `toolCallId` is mapped |
| Mapping shows no `message` fields | Click *Redetermine data structure* on the webhook and run `simulate_call.py` again |
| Prices are wrong by a factor of 100 | `parseNumber(3.price; ".")` must match your decimal separator (`","` for 12,50) |
| Every item is "not on the menu" | `item_id` values in the sheet must match what `get_menu` returns: no extra spaces, same case |
| Calls are slow | Keep the scenarios short. The menu scenario can cache the menu in a Make *Data store* refreshed every 15 minutes |
