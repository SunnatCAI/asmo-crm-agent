"""Twenty CRM REST API mijozi."""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

import aiohttp


class TwentyError(RuntimeError):
    pass


def _q(value: str) -> str:
    """Filtr qiymatini qo'shtirnoq ichiga oladi."""
    return '"' + value.replace('"', '\\"') + '"'


class Twenty:
    def __init__(self, base_url: str, api_key: str):
        self.base = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._session: aiohttp.ClientSession | None = None

    async def _s(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(headers=self.headers, timeout=aiohttp.ClientTimeout(total=30))
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def request(self, method: str, path: str, body: Any = None) -> dict:
        s = await self._s()
        async with s.request(method, f"{self.base}{path}", data=json.dumps(body) if body is not None else None) as r:
            text = await r.text()
            if r.status >= 400:
                raise TwentyError(f"{method} {path} -> {r.status}: {text[:500]}")
            return json.loads(text) if text else {}

    async def list_all(self, plural: str, filter_expr: str | None = None, limit: int = 60) -> list[dict]:
        """Barcha sahifalarni yig'ib qaytaradi."""
        out: list[dict] = []
        cursor = None
        while True:
            path = f"/rest/{plural}?limit={limit}"
            if filter_expr:
                path += "&filter=" + quote(filter_expr, safe="")
            if cursor:
                path += "&starting_after=" + quote(cursor, safe="")
            data = await self.request("GET", path)
            out.extend(data.get("data", {}).get(plural, []))
            page = data.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return out
            cursor = page.get("endCursor")

    # ---- Mijozlar ----
    async def find_person_by_telegram(self, username: str) -> dict | None:
        rows = await self.list_all("people", f"telegram[eq]:{_q(username)}", limit=1)
        return rows[0] if rows else None

    async def create_person(self, fields: dict) -> dict:
        data = await self.request("POST", "/rest/people", fields)
        return data["data"]["createPerson"]

    async def update_person(self, person_id: str, fields: dict) -> dict:
        data = await self.request("PATCH", f"/rest/people/{person_id}", fields)
        return data["data"]["updatePerson"]

    async def get_person(self, person_id: str) -> dict | None:
        try:
            data = await self.request("GET", f"/rest/people/{person_id}")
        except TwentyError:
            return None
        return data.get("data", {}).get("person")

    # ---- Tashkilotlar ----
    async def find_or_create_company(self, name: str, tashkilot_turi: str | None = None) -> dict:
        # Aniq nom bo'yicha (katta-kichik harfsiz). "%1-son%" kabi qisman qidiruv "21-son" ni ham topib,
        # mijozni boshqa bog'chaga bog'lab qo'yardi.
        name = " ".join(name.replace("%", "").split())[:150]
        rows = await self.list_all("companies", f"name[ilike]:{_q(name)}", limit=5)
        if rows:
            return rows[0]
        body: dict = {"name": name}
        if tashkilot_turi:
            body["tashkilotTuri"] = tashkilot_turi
        data = await self.request("POST", "/rest/companies", body)
        return data["data"]["createCompany"]

    # ---- Buyurtmalar ----
    async def create_opportunity(self, fields: dict) -> dict:
        data = await self.request("POST", "/rest/opportunities", fields)
        return data["data"]["createOpportunity"]

    async def opportunities_of_person(self, person_id: str) -> list[dict]:
        return await self.list_all("opportunities", f"pointOfContactId[eq]:{_q(person_id)}")
