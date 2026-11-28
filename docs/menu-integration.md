# Integrating any menu

Call Pickle doesn't hard-code a menu. The AI reads the menu during every call (`get_menu`), so
changes apply to the next call.

## The standard menu format

| Column | Required | Example | Notes |
|--------|----------|---------|-------|
| `item_id` | yes (generated if missing) | `P01` | Short and unique. The AI uses it when ordering |
| `category` | recommended | `Pizza` | Groups items. The AI offers categories first |
| `name` | yes | `Margherita Pizza` | |
| `description` | recommended | `Tomato, mozzarella, basil` | Used to answer "what's in it?" questions |
| `price` | yes | `12.50` | Plain number in your currency (`currency` in `restaurant.json`) |
| `available` | no (default TRUE) | `TRUE` / `FALSE` | FALSE = "sold out today" |
| `tags` | no | `vegetarian, spicy` | Dietary labels the AI can mention |

## Option 1: edit the Google Sheet

The simplest option. Open the `Menu` tab and add, change or remove rows. Untick `available` when
something runs out. The next caller hears the change.

## Option 2: import an existing menu file

Already have the menu as a spreadsheet export, a POS export or JSON? Convert it:

```bash
python scripts/import_menu.py path/to/your_menu.csv --check   # preview, write nothing
python scripts/import_menu.py path/to/your_menu.csv           # writes menu/menu.csv
```

Then import `menu/menu.csv` into the Sheet's `Menu` tab (*Replace current sheet*).

What the importer understands:

- **CSV / TSV / semicolon CSV**, with or without a BOM.
- **Your column names**, matched case-insensitively. For example `Item Name`, `Dish` or `Product` →
  name; `Cost` or `Unit Price` → price; `Section` or `Course` → category; `In Stock` → available.
  The full list is `ALIASES` in `callpickle/menu.py`. Add your own there.
- **Prices** like `12.50`, `$12.50`, `12,50 €`, `1,234.50`, `Rs 450`.
- **JSON** in several shapes: a list of items, `{"items": [...]}`, `{"menu": ...}`,
  `{"categories": [{"name": "Curries", "items": [...]}]}` or `{"Pizza": [...], "Drinks": [...]}`.
  See `menu/example_other_format.json`.
- **Missing ids** are generated from the category (`P01`, `P02`, … for Pizza).

## Option 3: connect a POS or online store directly

If your menu lives in Square, Shopify, WooCommerce, Airtable or another system that has Make modules,
you have two choices:

- **Sync into the Sheet**: a scheduled Make scenario (for example every 15 minutes) lists the catalog
  items from your system and adds or updates rows in the `Menu` tab (Google Sheets → *Search Rows*
  by item_id, then *Update a Row* or *Add a Row*). Nothing else changes.
- **Read it live**: in scenario 1 (Menu), replace the Google Sheets *Search Rows* module with your
  system's "list items" module, and map its fields in the Text aggregator. Do the same in scenario 2
  (price lookup).

Whatever the source, keep sending the AI the same text shape:
`- [item_id] Category | Name, $price - description tags`.

## Several restaurants

Each restaurant gets its own Google Sheet, its own copy of the four scenarios (Make: *Clone*), its own
`restaurant.json` and its own Vapi assistant and phone number:

```bash
python scripts/create_assistant.py   # after switching restaurant.json and the webhook URLs
```

## Restaurant facts

Hours, address, delivery area, fees, payment rules and policies (allergens, refunds, cancellations)
live in `menu/restaurant.json`. They go into the assistant's instructions when you run
`scripts/create_assistant.py`, so **re-run it with `--update <assistant-id>` after changing them**.
If you change the delivery fee, threshold, minimum order or tax rate, also update the numbers in
scenario 2 (steps 7 and 9).
