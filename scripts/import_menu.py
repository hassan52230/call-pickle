"""Convert any menu file (CSV, TSV or JSON, with your own column names) into the standard
Call Pickle menu CSV, ready to import into the Google Sheet's Menu tab.

    python scripts/import_menu.py my_menu.json                  # writes menu/menu.csv
    python scripts/import_menu.py export.csv --out my_menu.csv
    python scripts/import_menu.py my_menu.csv --check           # only validate and preview

Recognised columns (any case): see ALIASES in callpickle/menu.py, e.g.
"Item Name"/"Dish" -> name, "Cost"/"Unit Price" -> price, "Section"/"Course" -> category.
Missing item ids are generated (P01, P02 ... from the category's first letter).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from callpickle.menu import format_menu_for_voice, load_menu, write_menu_csv  # noqa: E402
from callpickle.restaurant import load_restaurant  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="your menu file (.csv, .tsv or .json)")
    parser.add_argument("--out", default=str(config.MENU_FILE), help="output CSV (default: menu/menu.csv)")
    parser.add_argument("--check", action="store_true", help="validate and preview only, write nothing")
    args = parser.parse_args()

    try:
        items = load_menu(args.source)
    except (ValueError, OSError) as exc:
        sys.exit(f"Could not read the menu: {exc}")
    if not items:
        sys.exit("No menu items found. Does the file have a header row with a name and price column?")

    currency = load_restaurant(config.RESTAURANT_FILE)["currency"]
    print(format_menu_for_voice(items, currency))
    categories = sorted({i.category for i in items})
    print(f"\n{len(items)} items in {len(categories)} categories "
          f"({sum(not i.available for i in items)} marked unavailable).")
    if args.check:
        return
    write_menu_csv(items, args.out)
    print(f"Wrote {args.out}. Import it into the 'Menu' tab of your Google Sheet "
          "(File > Import > Replace current sheet).")


if __name__ == "__main__":
    main()
