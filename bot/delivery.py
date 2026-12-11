"""Operator-managed, point-to-point delivery quotes with no BTS account dependency."""
from pathlib import Path
import json

from .inventory import Inventory, StockError


class Delivery:
    def __init__(self, inventory: Inventory, tariff_path: Path):
        self.inventory = inventory
        self.tariff_path = tariff_path

    def settings(self) -> dict:
        try:
            document = json.loads(self.tariff_path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {"origin": "1027", "points": [], "rates": []}
        except (OSError, ValueError) as exc:
            raise StockError("BTS tarif faylini o‘qib bo‘lmadi") from exc
        if not isinstance(document, dict) or not isinstance(document.get("points"), list) or not isinstance(document.get("rates"), list):
            raise StockError("BTS tarif fayli shakli noto‘g‘ri")
        return document

    def quote(self, destination: str, items: dict[int, int], packaging_g: int, volume_weight_g: int) -> dict:
        settings = self.settings()
        origin = settings.get("origin", "1027")
        points = {p["code"]: p for p in settings["points"]}
        if destination not in points:
            raise StockError("BTS qabul punkti tanlanmagan yoki sozlanmagan")
        weight, subtotal = packaging_g, 0
        for pid, qty in items.items():
            product = self.inventory.catalog.get(pid)
            if not product or product.price is None:
                raise StockError("Mahsulot yoki uning narxi topilmadi")
            grams = self.inventory.product(product)["weight_g"]
            if grams <= 0:
                raise StockError(f"{product.name} uchun jo‘natish vazni kiritilmagan")
            weight += qty * grams
            subtotal += qty * product.price

        billable = max(weight, volume_weight_g)
        options = []
        for rate in settings["rates"]:
            if rate["origin"] == origin and rate["destination"] == destination:
                cutoff, price = rate["up_to_g"], rate["price"]
                if type(cutoff) is not int or type(price) is not int or cutoff <= 0 or price < 0:
                    raise StockError("BTS tarifida vazn yoki narx noto‘g‘ri")
                if cutoff >= billable:
                    options.append((cutoff, price))
        if not options:
            raise StockError("Bu BTS punkti va vazn uchun tarif kiritilmagan")
        minimum_band = min(cutoff for cutoff, _ in options)
        prices = {price for cutoff, price in options if cutoff == minimum_band}
        if len(prices) != 1:
            raise StockError("Bir vazn oralig‘i uchun takroriy BTS tariflari mavjud")
        cost = prices.pop()
        return {"origin": origin, "point": points[destination], "weight_g": weight,
                "billable_weight_g": billable, "products_total": subtotal, "delivery": cost,
                "total": subtotal + cost}
