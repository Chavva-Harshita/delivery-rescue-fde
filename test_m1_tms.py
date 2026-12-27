from datetime import datetime, timedelta
from datetime import timezone

import pytest

from app.integrations.tms_client import TMSClient


def make_client():
    return TMSClient(api_key="test-key")


def test_reattempt_date_accepts_ist_window_and_rejects_sunday():
    client = make_client()
    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()

    for offset in range(4):
        candidate = today + timedelta(days=offset)
        if candidate.weekday() != 6:
            assert client.validate_reattempt_date(candidate.isoformat()) == candidate.isoformat()

    sunday = today
    while sunday.weekday() != 6:
        sunday += timedelta(days=1)
    with pytest.raises(ValueError, match="Sundays"):
        client.validate_reattempt_date(sunday.isoformat())


def test_address_validation_requires_indian_pincode():
    client = make_client()
    payload = client.validate_address("12 Main Road", "560001", "Near School", "Bengaluru")
    assert payload["pincode"] == "560001"

    with pytest.raises(ValueError, match="Pincode"):
        client.validate_address("12 Main Road", "12345")


@pytest.mark.asyncio
async def test_write_operations_use_idempotency_key(monkeypatch):
    client = make_client()
    calls = []

    async def fake_request(method, endpoint, params=None, json=None, idempotency_key=None):
        calls.append((method, endpoint, json, idempotency_key))
        return {"success": True}

    monkeypatch.setattr(client, "request", fake_request)

    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
    while today.weekday() == 6:
        today += timedelta(days=1)

    await client.reschedule_delivery("AWB123", today.isoformat(), "morning", idempotency_key="retry-key")
    await client.update_address(
        "AWB123",
        "12 Main Road",
        "560001",
        landmark="Near School",
        idempotency_key="address-key",
    )
    await client.convert_to_prepaid("AWB123", idempotency_key="payment-key")

    assert [call[3] for call in calls] == ["retry-key", "address-key", "payment-key"]
    assert calls[0][2] == {"date": today.isoformat(), "slot": "morning"}
