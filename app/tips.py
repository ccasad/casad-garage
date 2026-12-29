"""How-to tips about the cars (FR-30 to FR-33): who sees them and how their text is shown.

A tip is for all cars, or for one car, in which case it follows that car's visibility."""

import re
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app import cars
from app.models import Car, Tip, User

# Shown as the author of the tips the app starts with, which no person added.
APP_AUTHOR = "Casad Garage"

TITLE_MAX = 120
BODY_MAX = 5000

BULLET_RE = re.compile(r"^- (.*)$")
NUMBER_RE = re.compile(r"^(\d{1,3})\. (.*)$")


@dataclass
class Block:
    """A paragraph ("p"), bulleted list ("ul") or numbered list ("ol") of plain text."""

    kind: str
    lines: list[str]
    start: int = 1


def blocks(text: str) -> list[Block]:
    """Split a tip's text for display. The template escapes every line."""
    found: list[Block] = []
    current: Block | None = None
    for line in text.split("\n"):
        start = 1
        if not line.strip():
            current = None
            continue
        if match := BULLET_RE.match(line):
            kind, content = "ul", match[1]
        elif match := NUMBER_RE.match(line):
            kind, start, content = "ol", int(match[1]), match[2]
        else:
            kind, content = "p", line
        if current is None or current.kind != kind:
            current = Block(kind, [], start)
            found.append(current)
        current.lines.append(content)
    return found


def preview(text: str) -> str:
    """The first two lines with something on them, for the card."""
    return "\n".join([line for line in text.split("\n") if line.strip()][:2])


def visible_tips_query(user: User) -> Select[tuple[Tip]]:
    return (
        select(Tip)
        .outerjoin(Car, Car.id == Tip.car_id)
        .where(or_(Tip.car_id.is_(None), cars.visible_filter(user)))
        .options(selectinload(Tip.car), selectinload(Tip.added_by))
        .order_by(Tip.created_at.desc(), Tip.id)
    )


def get_tip(db: Session, user: User, tip_id: uuid.UUID) -> Tip:
    """The tip, or 404 when it's for a car the user can't see."""
    tip = db.scalar(visible_tips_query(user).where(Tip.id == tip_id))
    if tip is None:
        raise HTTPException(status_code=404, detail="Tip not found")
    return tip


def matches(tip: Tip, query: str) -> bool:
    """Every word of the search appears in the title or text."""
    haystack = f"{tip.title}\n{tip.body}".casefold()
    return all(word in haystack for word in query.casefold().split())


def author_name(tip: Tip) -> str:
    return tip.added_by.display_name if tip.added_by else APP_AUTHOR


def can_delete(user: User, tip: Tip) -> bool:
    return user.is_admin or tip.added_by_id == user.id
