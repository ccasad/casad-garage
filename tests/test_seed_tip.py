"""The first tip, added by a data migration (FR-32)."""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import tips
from app.db import get_db
from app.main import app
from app.models import Tip
from tests.conftest import make_user, sign_in

TITLE = "Disconnecting and connecting a car battery"


def test_the_battery_tip_is_added_once_and_shows_its_steps(client, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'migrated.db'}")
    config = Config("alembic.ini")
    for _ in range(2):
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def migrated_db():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = migrated_db
    with Session(engine, expire_on_commit=False) as db:
        [tip] = db.scalars(select(Tip)).all()
        assert (tip.title, tip.car_id, tip.added_by_id) == (TITLE, None, None)
        assert [b.kind for b in tips.blocks(tip.body)] == ["p", "p", "ol", "p", "ol", "p", "ul"]
        sign_in(client, db, make_user(db))

        assert TITLE in client.get("/tips", params={"q": "battery"}).text
        page = client.get(f"/tips/{tip.id}").text
        assert page.count("<ol ") == 2 and "Added by Casad Garage on" in page
        assert "Disconnect the negative (−, usually black) cable first." in page
    engine.dispose()
