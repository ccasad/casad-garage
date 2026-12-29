"""The garage part of "Your data" (NFR-13): every car the user can see, with what is
recorded for it. A private ("Only me") car only ever appears in its owner's download."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cars, tips
from app.forms import cents_text
from app.models import (
    Document,
    DueItem,
    MileageReading,
    RecommendedItem,
    ServiceRecord,
    User,
    UserPrefs,
)


def iso(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return value.isoformat()


def garage_data(db: Session, user: User) -> dict[str, Any]:
    visible = cars.ordered_cars(db, user)
    prefs = db.get(UserPrefs, user.id)
    exported_cars = []
    for car in visible:
        exported_cars.append(
            {
                "added_by_me": car.added_by_id == user.id,
                "visibility": car.visibility,
                "nickname": car.nickname,
                "year": car.year,
                "make": car.make,
                "model": car.model,
                "trim": car.trim,
                "engine": car.engine,
                "color": car.color,
                "vin": car.vin,
                "plate": car.plate,
                "title_number": car.title_number,
                "notes": car.notes,
                "loan": car.loan,
                "has_photo": bool(car.photo_ref),
                "mileage_readings": [
                    {"date": iso(r.on), "miles": r.miles}
                    for r in db.scalars(
                        select(MileageReading)
                        .where(MileageReading.car_id == car.id)
                        .order_by(MileageReading.on.desc())
                    )
                ],
                "service_records": [
                    {
                        "date": iso(r.on),
                        "miles": r.miles,
                        "shop": r.shop,
                        "repair_order": r.ro_number,
                        "done_by": r.done_by,
                        "total": cents_text(r.total_cents),
                        "notes": r.notes,
                        "items": [
                            {
                                "description": i.description,
                                "type": i.type,
                                "brand": i.part,
                                "part_number": i.part_number,
                                "cost": cents_text(i.cost_cents),
                                "warranty_months": i.warranty_months,
                                "warranty_miles": i.warranty_miles,
                            }
                            for i in r.items
                        ],
                    }
                    for r in db.scalars(
                        select(ServiceRecord)
                        .where(ServiceRecord.car_id == car.id)
                        .order_by(ServiceRecord.on.desc())
                    )
                ],
                "documents": [
                    {"filename": d.filename, "uploaded_at": iso(d.created_at), "kind": d.kind}
                    for d in db.scalars(select(Document).where(Document.car_id == car.id))
                ],
                "recommended_work": [
                    {
                        "description": r.description,
                        "shop_note": r.shop_note,
                        "quoted_price": cents_text(r.price_cents),
                        "recommended_on": iso(r.recommended_on),
                        "recommended_miles": r.recommended_miles,
                        "status": r.status,
                        "closed_at": iso(r.closed_at),
                    }
                    for r in db.scalars(
                        select(RecommendedItem).where(RecommendedItem.car_id == car.id)
                    )
                ],
                "due_items": [
                    {
                        "type": d.type,
                        "due_date": iso(d.due_date),
                        "due_miles": d.due_miles,
                        "notes": d.notes,
                        "done_at": iso(d.done_at),
                    }
                    for d in db.scalars(select(DueItem).where(DueItem.car_id == car.id))
                ],
            }
        )
    unmatched = db.scalars(
        select(Document).where(Document.car_id.is_(None), Document.uploaded_by_id == user.id)
    )
    starred = cars.starred_ids(db, user)
    return {
        "tips": [
            {
                "title": t.title,
                "text": t.body,
                "for": t.car.name if t.car else "All cars",
                "added_by_me": t.added_by_id == user.id,
                "added_at": iso(t.created_at),
            }
            for t in db.scalars(tips.visible_tips_query(user))
        ],
        "cars": exported_cars,
        "unmatched_documents": [
            {"filename": d.filename, "uploaded_at": iso(d.created_at)} for d in unmatched
        ],
        "preferences": {
            "car_sort": prefs.car_sort if prefs else "name",
            "starred_cars": [c.name for c in visible if c.id in starred],
            "selected_car": next(
                (c.name for c in visible if prefs and c.id == prefs.selected_car_id), None
            ),
        },
    }
