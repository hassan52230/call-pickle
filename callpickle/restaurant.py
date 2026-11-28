"""Restaurant facts the phone agent may share: hours, address, delivery rules, fees."""

import json
from pathlib import Path
from typing import Dict, Union

REQUIRED = ["name", "address", "hours", "currency"]

DEFAULTS = {
    "phone": "",
    "delivery_fee": 0,
    "free_delivery_over": None,
    "minimum_order": 0,
    "tax_rate": 0,
    "delivery_area": "Please ask the restaurant",
    "delivery_time": "about 45 minutes",
    "pickup_time": "about 20 minutes",
    "payment": "Cash or card on delivery",
    "policies": [],
}


def load_restaurant(path: Union[str, Path]) -> Dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if not data.get(k)]
    if missing:
        raise ValueError(f"{path}: missing required field(s): {', '.join(missing)}")
    return {**DEFAULTS, **data}
