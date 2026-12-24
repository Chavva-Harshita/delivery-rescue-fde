
from app.database import SessionLocal
from app.models import NDR


def save_ndr_events(events):
    """
    Save NDR events into SQLite.

    If an NDR already exists, update it.
    Otherwise, insert a new record.
    """

    db = SessionLocal()

    inserted = 0
    updated = 0

    try:
        for event in events:

            ndr_id = event.get("ndr_id")

            if not ndr_id:
                raise ValueError("NDR event is missing ndr_id")

            customer = event.get("customer") or {}
            address = event.get("address") or {}

            # Prepare database fields from the TMS response
            record_data = {
                "awb": event.get("awb"),
                "brand": event.get("brand"),
                "reason_code": event.get("reason_code"),
                "courier_remark": event.get("courier_remark"),
                "attempt_no": event.get("attempt_no"),
                "attempted_at": event.get("attempted_at"),
                "payment_mode": event.get("payment_mode"),
                "cod_amount": event.get("cod_amount"),

                "customer_name": customer.get("name"),
                "customer_phone": customer.get("phone"),
                "preferred_language": customer.get(
                    "preferred_language"
                ),

                "address_line1": address.get("line1"),
                "city": address.get("city"),
                "pincode": address.get("pincode"),

                "items": event.get("items", [])
            }

            # Check whether this NDR already exists
            existing = db.get(NDR, ndr_id)

            if existing:
                # Update existing record
                for field, value in record_data.items():
                    setattr(existing, field, value)

                updated += 1

            else:
                # Insert a new record
                new_ndr = NDR(
                    ndr_id=ndr_id,
                    **record_data
                )

                db.add(new_ndr)
                inserted += 1

        # Save all changes in one transaction
        db.commit()

        return {
            "inserted": inserted,
            "updated": updated,
            "total_processed": len(events)
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
