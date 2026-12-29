"""The Tips page (under More): how-to tips about the cars (FR-30 to FR-33)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import audit, cars, tips
from app.models import Tip, User
from app.sessions import DbSession, SignedInUser, same_origin
from app.web import render

router = APIRouter()

# Generous limits so that going slightly over shows a message by the field, not a 422 page.
TitleField = Annotated[str, Form(max_length=1000)]
TextField = Annotated[str, Form(max_length=20000)]
CarField = Annotated[str, Form(max_length=40)]


def chosen_car_id(db: DbSession, user: User, raw: str) -> uuid.UUID | None:
    """ "" means all cars; anything else must be a car the user can see."""
    if not raw:
        return None
    try:
        car_id = uuid.UUID(raw)
    except ValueError:
        raise HTTPException(status_code=404, detail="Car not found") from None
    return cars.get_car(db, user, car_id).id


def clean(title: str, text: str) -> tuple[dict[str, str], dict[str, str]]:
    body = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").rstrip()
    values = {"title": title.strip(), "body": body}
    errors: dict[str, str] = {}
    if not values["title"]:
        errors["title"] = "Enter a title."
    elif len(values["title"]) > tips.TITLE_MAX:
        errors["title"] = "Keep the title to 120 characters."
    if not body.strip():
        errors["text"] = "Enter the tip."
    elif len(body) > tips.BODY_MAX:
        errors["text"] = "Keep the text to 5,000 characters."
    return values, errors


def form_page(
    request: Request,
    db: DbSession,
    user: User,
    *,
    tip: Tip | None = None,
    values: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
) -> HTMLResponse:
    options = [("", "All cars")] + [(str(c.id), c.name) for c in cars.ordered_cars(db, user)]
    return render(
        request,
        "pages/tip_form.html",
        title="Edit tip" if tip else "Add a tip",
        user=user,
        active="more",
        db=db,
        tip=tip,
        values=values or {},
        errors=errors or {},
        car_options=options,
        status_code=422 if errors else 200,
    )


@router.get("/tips", response_class=HTMLResponse)
def tip_list(
    request: Request,
    db: DbSession,
    user: SignedInUser,
    q: Annotated[str, Query(max_length=100)] = "",
    car: uuid.UUID | None = None,
) -> HTMLResponse:
    query = tips.visible_tips_query(user)
    for_car = None
    if car:
        for_car = cars.get_car(db, user, car)
        query = query.where(Tip.car_id == for_car.id)
    found = list(db.scalars(query))
    q = q.strip()
    return render(
        request,
        "pages/tips.html",
        title="Tips",
        user=user,
        active="more",
        db=db,
        tips=[t for t in found if tips.matches(t, q)],
        total=len(found),
        q=q,
        for_car=for_car,
        preview=tips.preview,
    )


@router.get("/tips/new", response_class=HTMLResponse)
def new_form(request: Request, db: DbSession, user: SignedInUser) -> HTMLResponse:
    return form_page(request, db, user)


@router.post("/tips", dependencies=[Depends(same_origin)])
def create(
    request: Request,
    db: DbSession,
    user: SignedInUser,
    title: TitleField = "",
    text: TextField = "",
    car_id: CarField = "",
) -> Response:
    target = chosen_car_id(db, user, car_id)
    values, errors = clean(title, text)
    if errors:
        shown = {"title": title, "text": text, "car_id": car_id}
        return form_page(request, db, user, values=shown, errors=errors)
    tip = Tip(added_by_id=user.id, car_id=target, **values)
    db.add(tip)
    db.commit()
    return RedirectResponse(f"/tips/{tip.id}", status_code=303)


@router.get("/tips/{tip_id}", response_class=HTMLResponse)
def show(request: Request, db: DbSession, user: SignedInUser, tip_id: uuid.UUID) -> HTMLResponse:
    tip = tips.get_tip(db, user, tip_id)
    return render(
        request,
        "pages/tip.html",
        title="Tip",
        user=user,
        active="more",
        db=db,
        tip=tip,
        blocks=tips.blocks(tip.body),
        author=tips.author_name(tip),
        can_delete=tips.can_delete(user, tip),
    )


@router.get("/tips/{tip_id}/edit", response_class=HTMLResponse)
def edit_form(
    request: Request, db: DbSession, user: SignedInUser, tip_id: uuid.UUID
) -> HTMLResponse:
    tip = tips.get_tip(db, user, tip_id)
    values = {"title": tip.title, "text": tip.body, "car_id": str(tip.car_id or "")}
    return form_page(request, db, user, tip=tip, values=values)


@router.post("/tips/{tip_id}/edit", dependencies=[Depends(same_origin)])
def update(
    request: Request,
    db: DbSession,
    user: SignedInUser,
    tip_id: uuid.UUID,
    title: TitleField = "",
    text: TextField = "",
    car_id: CarField = "",
) -> Response:
    tip = tips.get_tip(db, user, tip_id)
    target = chosen_car_id(db, user, car_id)
    values, errors = clean(title, text)
    if errors:
        shown = {"title": title, "text": text, "car_id": car_id}
        return form_page(request, db, user, tip=tip, values=shown, errors=errors)
    tip.car_id = target
    tip.title, tip.body = values["title"], values["body"]
    db.commit()
    return RedirectResponse(f"/tips/{tip.id}", status_code=303)


@router.post("/tips/{tip_id}/delete", dependencies=[Depends(same_origin)])
def delete(db: DbSession, user: SignedInUser, tip_id: uuid.UUID) -> RedirectResponse:
    tip = tips.get_tip(db, user, tip_id)
    if not tips.can_delete(user, tip):
        raise HTTPException(status_code=403, detail="Only the person who added a tip can delete it")
    audit.record(db, "tip_deleted", user_id=user.id, tip_id=str(tip.id))
    db.delete(tip)
    db.commit()
    return RedirectResponse("/tips", status_code=303)
