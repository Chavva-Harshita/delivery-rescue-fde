
import os
import asyncio
import random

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

    async def request(self, method, endpoint, params=None, json=None):

        async with httpx.AsyncClient(timeout=20.0) as client:

            for attempt in range(4):

                try:
                    response = await client.request(
                        method=method,
                        url=f"{self.base_url}{endpoint}",
                        headers=self.headers,
                        params=params,
                        json=json
                    )

                    # Handle rate limiting
                    if response.status_code == 429:

                        retry_after = response.headers.get(
                            "Retry-After", "3"
                        )

                        if attempt == 3:
                            response.raise_for_status()

                        await asyncio.sleep(float(retry_after))
                        continue

                    # Retry temporary server errors
                    if response.status_code >= 500:

                        if attempt == 3:
                            response.raise_for_status()

                        delay = (2 ** attempt) + random.uniform(0, 0.5)

                        await asyncio.sleep(delay)
                        continue

                    # Raise errors for unsuccessful requests
                    response.raise_for_status()

                    return response.json()

                except httpx.RequestError:

                    if attempt == 3:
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
    # 4. Fetch an individual shipment
    # --------------------------------------------------

    async def get_shipment(self, awb):

        return await self.request(
            "GET",
            f"/v1/shipments/{awb}"
        )

async def get_ndr_by_awb(self, awb: str):
    response = await self.request(
        "GET",
        "/v1/ndr",
        params={
            "status": "open",
            "awb": awb
        }
    )

    events = response.get("data", [])

    if not isinstance(events, list):
        raise ValueError("Unexpected NDR response format")

    for event in events:
        if event.get("awb") == awb:
            return event

    return None