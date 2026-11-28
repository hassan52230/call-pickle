"""CSV storage for the dev server. The columns match the Orders and Calls tabs of the
Google Sheet that the Make.com scenarios write to."""

import csv
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Union

ORDER_COLUMNS = ["order_id", "created_at", "customer_name", "phone", "order_type", "address", "items",
                 "subtotal", "delivery_fee", "tax", "total", "status", "notes", "items_json"]
CALL_COLUMNS = ["call_id", "ended_at", "phone", "duration_seconds", "ended_reason", "category",
                "sentiment", "needs_follow_up", "summary", "transcript", "recording_url"]
STATUSES = ["Received", "Preparing", "Ready for pickup", "Out for delivery", "Delivered", "Cancelled"]


def phone_key(number: str) -> str:
    """Compare phone numbers by their last 10 digits ('+1 (555) 010-1234' == '5550101234')."""
    return re.sub(r"\D", "", str(number or ""))[-10:]


class CsvStore:
    def __init__(self, data_dir: Union[str, Path]):
        self.data_dir = Path(data_dir)
        self.orders_path = self.data_dir / "orders.csv"
        self.calls_path = self.data_dir / "calls.csv"
        self._lock = threading.Lock()

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _read(path: Path) -> List[Dict]:
        if not path.exists():
            return []
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def _write(self, path: Path, columns: List[str], rows: List[Dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def _append(self, path: Path, columns: List[str], row: Dict) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        new_file = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            if new_file:
                writer.writeheader()
            writer.writerow(row)

    # -- orders -----------------------------------------------------------
    def list_orders(self) -> List[Dict]:
        return self._read(self.orders_path)

    def order_ids(self) -> set:
        return {o["order_id"] for o in self.list_orders()}

    def add_order(self, row: Dict) -> None:
        with self._lock:
            self._append(self.orders_path, ORDER_COLUMNS, row)

    def find_order(self, order_id: str = "", phone: str = "") -> Optional[Dict]:
        """Latest order matching the order id, or else the phone number."""
        orders = self.list_orders()
        order_id = str(order_id or "").strip().upper().replace(" ", "")
        if order_id:
            digits = re.sub(r"\D", "", order_id)
            for o in reversed(orders):
                if o["order_id"].upper() == order_id or (len(digits) >= 4 and re.sub(r"\D", "", o["order_id"]).endswith(digits)):
                    return o
        key = phone_key(phone)
        if key:
            for o in reversed(orders):
                if phone_key(o.get("phone", "")) == key:
                    return o
        return None

    def update_status(self, order_id: str, status: str) -> bool:
        with self._lock:
            orders = self.list_orders()
            found = False
            for o in orders:
                if o["order_id"] == order_id:
                    o["status"] = status
                    found = True
            if found:
                self._write(self.orders_path, ORDER_COLUMNS, orders)
            return found

    # -- calls ------------------------------------------------------------
    def log_call(self, row: Dict) -> None:
        with self._lock:
            self._append(self.calls_path, CALL_COLUMNS, row)

    def list_calls(self) -> List[Dict]:
        return self._read(self.calls_path)
