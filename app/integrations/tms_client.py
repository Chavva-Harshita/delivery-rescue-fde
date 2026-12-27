
import os
import asyncio
import random
import re
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
from dotenv import load_dotenv

load_dotenv()


class TMSClient:

    def __init__(self, api_key=None):
        self.base_url = os.getenv("TMS_BASE_URL")
        self.api_key = api_key or os.getenv("TMS_API_KEY")

        if not self.base_url or not self.api_key:
            raise ValueError("TMS credentials missing in .env")

        self.base_url = self.base_url.rstrip("/")

        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

    # --------------------------------------------------
    # 1. Generic HTTP request with retry handling
    # --------------------------------------------------

    async def request(
        self,
        method,
        endpoint,
        params=None,
        json=None,
        idempotency_key=None,
    ):

        async with httpx.AsyncClient(timeout=20.0) as client:
            headers = dict(self.headers)
            if idempotency_key:
                headers["Idempotency-Key"] = idempotency_key
            safe_to_retry = method.upper() == "GET" or bool(idempotency_key)

            for attempt in range(4):

                try:
                    response = await client.request(
                        method=method,
                        url=f"{self.base_url}{endpoint}",
                        headers=headers,
                        params=params,
                        json=json
                    )

                    # Handle rate limiting
                    if response.status_code == 429:

                        retry_after = response.headers.get(
                            "Retry-After", "3"
                        )

                        if attempt == 3 or not safe_to_retry:
                            response.raise_for_status()

                        try:
                            delay = float(retry_after)
                        except (TypeError, ValueError):
                            delay = 3.0
                        await asyncio.sleep(delay)
                        continue

                    # Retry temporary server errors
                    if response.status_code >= 500:

                        if attempt == 3 or not safe_to_retry:
                            response.raise_for_status()

                        delay = (2 ** attempt) + random.uniform(0, 0.5)

                        await asyncio.sleep(delay)
                        continue

                    # Raise errors for unsuccessful requests
                    response.raise_for_status()

                    return response.json()

                except httpx.RequestError:

                    if attempt == 3 or not safe_to_retry:
                        raise

                    delay = (2 ** attempt) + random.uniform(0, 0.5)

                    await asyncio.sleep(delay)

            raise RuntimeError("TMS request failed after retries")

    # --------------------------------------------------
    # 2. Fetch NDR events from one page
    # --------------------------------------------------

    async def get_ndr_events(self, page=1, per_page=50):

        return await self.request(
            "GET",
            "/v1/ndr",
            params={
                "status": "open",
                "page": page,
                "per_page": per_page
            }
        )

    # --------------------------------------------------
    # 3. Fetch ALL NDR events using pagination
    # --------------------------------------------------

    async def get_all_ndr_events(self, per_page=50):

        all_events = []
        page = 1

        while page is not None:

            response = await self.get_ndr_events(
                page=page,
                per_page=per_page
            )

            # Extract actual NDR records
            events = response.get("data", [])

            if not isinstance(events, list):
                raise ValueError(
                    "Invalid TMS response: data must be a list"
                )

            # Add current page records
            all_events.extend(events)

            # Find the next page
            next_page = response.get("next_page")

            if next_page is None:
                break

            if (
                not isinstance(next_page, int)
                or isinstance(next_page, bool)
                or next_page <= page
            ):
                raise ValueError(
                    "Invalid pagination: unexpected next_page"
                )

            page = next_page

            # Respect TMS rate limits
            await asyncio.sleep(2.1)

        return all_events
    # --------------------------------------------------
    # 5. Fetch an open NDR using AWB
    # --------------------------------------------------

    async def get_ndr_by_awb(self, awb: str):
        awb = self.validate_awb(awb)

        response = await self.request(
            "GET",
            "/v1/ndr",
            params={
                "status": "open",
                "awb": awb
            }
        )

        events = response.get("data") if isinstance(response, dict) else None

        if not isinstance(events, list):
            raise ValueError("Unexpected NDR response format")

        for event in events:
            if event.get("awb") == awb:
                return event

        return None

    @staticmethod
    def validate_awb(awb):
        if not isinstance(awb, str) or not awb.strip():
            raise ValueError("AWB is required")
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,100}", awb.strip()):
            raise ValueError("Invalid AWB")
        return awb.strip()

    @staticmethod
    def validate_reattempt_date(delivery_date):
        if not isinstance(delivery_date, str):
            raise ValueError("Delivery date is required")
        try:
            selected = date.fromisoformat(delivery_date)
        except ValueError as exc:
            raise ValueError("Delivery date must use YYYY-MM-DD format") from exc

        today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
        latest = today + timedelta(days=3)
        if selected < today or selected > latest:
            raise ValueError("Delivery date must be today through three days ahead")
        if selected.weekday() == 6:
            raise ValueError("Delivery is not available on Sundays")
        return selected.isoformat()

    @staticmethod
    def validate_slot(slot):
        if not isinstance(slot, str) or slot.lower().strip() not in {
            "morning",
            "afternoon",
            "evening",
        }:
            raise ValueError("Slot must be morning, afternoon, or evening")
        return slot.lower().strip()

    @staticmethod
    def validate_address(line1, pincode, landmark=None, city=None):
        if not isinstance(line1, str) or not line1.strip():
            raise ValueError("Address line is required")
        if not isinstance(pincode, str) or not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            raise ValueError("Pincode must be a 6-digit Indian PIN code")
        if landmark is not None and not isinstance(landmark, str):
            raise ValueError("Landmark must be text")
        if city is not None and not isinstance(city, str):
            raise ValueError("City must be text")
        return {
            "line1": line1.strip(),
            "landmark": (landmark or "").strip(),
            "city": (city or "").strip(),
            "pincode": pincode.strip(),
        }

    async def check_pincode(self, pincode):
        if not isinstance(pincode, str) or not re.fullmatch(r"[1-9][0-9]{5}", pincode):
            raise ValueError("Pincode must be a 6-digit Indian PIN code")
        return await self.request("GET", f"/v1/pincodes/{pincode}")

    async def reschedule_delivery(self, awb, delivery_date, slot, note=None, idempotency_key=None):
        awb = self.validate_awb(awb)
        delivery_date = self.validate_reattempt_date(delivery_date)
        slot = self.validate_slot(slot)
        payload = {"date": delivery_date, "slot": slot}
        if note:
            payload["note"] = str(note)[:500]
        return await self.request(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            json=payload,
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    async def update_address(self, awb, line1, pincode, landmark=None, city=None, idempotency_key=None):
        awb = self.validate_awb(awb)
        payload = self.validate_address(line1, pincode, landmark, city)
        return await self.request(
            "POST",
            f"/v1/shipments/{awb}/address",
            json=payload,
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    async def convert_to_prepaid(self, awb, idempotency_key=None):
        awb = self.validate_awb(awb)
        return await self.request(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            json={"mode": "prepaid"},
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    async def create_rto(self, awb, reason, idempotency_key=None):
        awb = self.validate_awb(awb)
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("RTO reason is required")
        return await self.request(
            "POST",
            f"/v1/shipments/{awb}/rto",
            json={"reason": reason.strip()},
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )

    async def opt_out(self, awb, idempotency_key=None):
        awb = self.validate_awb(awb)
        return await self.request(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            json={},
            idempotency_key=idempotency_key or str(uuid.uuid4()),
        )
    # --------------------------------------------------
    # 4. Fetch an individual shipment
    # --------------------------------------------------

    async def get_shipment(self, awb):
        awb = self.validate_awb(awb)

        return await self.request(
            "GET",
            f"/v1/shipments/{awb}"
        )

