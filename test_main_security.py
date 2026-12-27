import pytest

import app.main as main
from app.main import _safe_ndr_summary
from app.services.eval_services import (
    _is_affirmative,
    _pincode_is_serviceable,
    _resolve_followup_intent,
    _shipment_status_summary,
)


def test_diagnostic_ndr_summary_excludes_customer_and_address_data():
    event = {
        "ndr_id": "ndr-1",
        "reason_code": "ADDRESS_ISSUE",
        "attempt_no": 2,
        "payment_mode": "COD",
        "awb": "shipment-reference",
        "customer": {"name": "Customer", "phone": "9876543210"},
        "address": {"line1": "Private address", "pincode": "400013"},
        "courier_remark": "Private delivery notes",
    }

    assert _safe_ndr_summary(event) == {
        "ndr_id": "ndr-1",
        "reason_code": "ADDRESS_ISSUE",
        "attempt_no": 2,
        "payment_mode": "COD",
    }


def test_pending_confirmations_require_a_clear_yes():
    assert _is_affirmative("cancel my order") is False
    assert _resolve_followup_intent(
        {"pending_rto": True}, "Yes, please", "UNKNOWN"
    ) == "REFUSAL"
    context = {"pending_prepaid": True}
    assert _resolve_followup_intent(context, "No", "UNKNOWN") == "UNKNOWN"
    assert "pending_prepaid" not in context


def test_pending_delivery_details_are_recognized_as_followups():
    assert _resolve_followup_intent(
        {"pending_reschedule": True}, "tomorrow morning", "UNKNOWN"
    ) == "RESCHEDULE_DELIVERY"
    assert _resolve_followup_intent(
        {"pending_address": True}, "400013", "UNKNOWN"
    ) == "UPDATE_ADDRESS"


def test_pincode_serviceability_fails_closed_without_explicit_true():
    assert _pincode_is_serviceable({"pincode": "400013"}) is False
    assert _pincode_is_serviceable({"serviceable": False}) is False
    assert _pincode_is_serviceable({"serviceable": True}) is True


def test_shipment_status_summary_excludes_unstructured_private_detail():
    summary = _shipment_status_summary({
        "status": "out_for_delivery",
        "timeline": [
            {"event": "attempt_failed", "at": "2026-12-27", "detail": "Private address"}
        ],
    })
    assert summary == "Latest shipment status: out for delivery. Latest update: attempt failed (2026-12-27)."
    assert "Private address" not in summary


def test_tms_diagnostic_endpoint_redacts_pii(monkeypatch, authenticated_client):
    class FakeTMS:
        def __init__(self):
            pass

        async def get_ndr_events(self, page, per_page):
            return {
                "data": [{
                    "ndr_id": "ndr-1",
                    "reason_code": "ADDRESS_ISSUE",
                    "attempt_no": 1,
                    "payment_mode": "COD",
                    "customer": {"name": "Private customer", "phone": "9876543210"},
                    "address": {"line1": "Private address"},
                }],
                "next_page": None,
            }

    monkeypatch.setattr(main, "TMSClient", FakeTMS)
    response = authenticated_client.get("/test-tms")

    assert response.status_code == 200
    result = response.json()["data"]["data"][0]
    assert result == {
        "ndr_id": "ndr-1",
        "reason_code": "ADDRESS_ISSUE",
        "attempt_no": 1,
        "payment_mode": "COD",
    }


def test_tms_diagnostic_endpoint_hides_internal_errors(monkeypatch, authenticated_client):
    class FakeTMS:
        def __init__(self):
            raise RuntimeError("secret-like internal transport detail")

    monkeypatch.setattr(main, "TMSClient", FakeTMS)
    response = authenticated_client.get("/test-tms")

    assert response.status_code == 502
    assert "secret-like" not in response.json()["detail"]


def test_ingestion_preview_redacts_sample_record(monkeypatch, authenticated_client):
    class FakeTMS:
        def __init__(self):
            pass

        async def get_all_ndr_events(self, per_page):
            return [{
                "ndr_id": "ndr-2",
                "reason_code": "CUSTOMER_REFUSED",
                "attempt_no": 1,
                "payment_mode": "COD",
                "customer": {"name": "Private customer", "phone": "9876543210"},
                "address": {"line1": "Private address"},
            }]

    monkeypatch.setattr(main, "TMSClient", FakeTMS)
    response = authenticated_client.get("/test-ingestion")

    assert response.status_code == 200
    assert response.json()["sample_ndr"] == {
        "ndr_id": "ndr-2",
        "reason_code": "CUSTOMER_REFUSED",
        "attempt_no": 1,
        "payment_mode": "COD",
    }


def test_ingest_endpoint_remains_operational_without_mutating_test_database(monkeypatch, authenticated_client):
    class FakeTMS:
        def __init__(self):
            pass

        async def get_all_ndr_events(self, per_page):
            return [{"ndr_id": "ndr-test", "awb": "AWB123"}]

    monkeypatch.setattr(main, "TMSClient", FakeTMS)
    monkeypatch.setattr(
        main,
        "save_ndr_events",
        lambda events: {"inserted": 1, "updated": 0, "total_processed": len(events)},
    )
    response = authenticated_client.post("/ingest-ndr")

    assert response.status_code == 200
    assert response.json()["total_processed"] == 1
