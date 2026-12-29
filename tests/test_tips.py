import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app import tips
from app.models import AuditEvent, Tip, utcnow
from tests.conftest import make_car, make_user, sign_in


def add(db, title="Wiper sizes", body="24 and 18 inch", *, by=None, car=None, age=0):
    tip = Tip(
        title=title,
        body=body,
        added_by_id=by.id if by else None,
        car_id=car.id if car else None,
        created_at=utcnow() - timedelta(days=age),
    )
    db.add(tip)
    db.commit()
    return tip


def count(db):
    return db.scalar(select(func.count()).select_from(Tip))


def test_more_links_to_tips_and_the_empty_state_offers_to_add(client, db, member):
    sign_in(client, db, member)

    assert 'href="/tips"' in client.get("/more").text
    page = client.get("/tips")

    assert page.headers["cache-control"] == "no-store"
    assert "No tips yet" in page.text and 'href="/tips/new"' in page.text


def test_signed_out_people_are_sent_to_sign_in(client):
    response = client.get("/tips", follow_redirects=False)

    assert response.headers["location"] == "/login"


def test_the_list_is_newest_first_with_two_lines_and_the_car(client, db, member):
    car = make_car(db, member, nickname="Blue")
    add(db, "Older tip", "line one\n\nline two\nline three", age=2)
    add(db, "Newer tip", "short", car=car)
    sign_in(client, db, member)

    page = client.get("/tips").text

    assert page.index("Newer tip") < page.index("Older tip")
    assert "line one\nline two" in page and "line three" not in page
    assert "All cars" in page and "Blue" in page


def test_adding_a_tip(client, db, member):
    car = make_car(db, member)
    sign_in(client, db, member)
    form = client.get("/tips/new").text
    assert '<option value="" selected>All cars</option>' in form and str(car.id) in form

    response = client.post(
        "/tips",
        data={"title": " Fuse box ", "text": "Under the dash\r\nLeft side\r\n", "car_id": ""},
        follow_redirects=False,
    )

    tip = db.scalar(select(Tip))
    assert response.headers["location"] == f"/tips/{tip.id}"
    assert (tip.title, tip.body) == ("Fuse box", "Under the dash\nLeft side")
    assert (tip.added_by_id, tip.car_id) == (member.id, None)
    page = client.get(f"/tips/{tip.id}").text
    assert "Added by Member on" in page


def test_validation(client, db, member):
    sign_in(client, db, member)

    response = client.post("/tips", data={"title": " ", "text": "\r\n "})
    assert response.status_code == 422
    assert "Enter a title." in response.text and "Enter the tip." in response.text

    response = client.post("/tips", data={"title": "t" * 121, "text": "x" * 5001})
    assert response.status_code == 422
    assert "120 characters" in response.text and "5,000 characters" in response.text
    assert count(db) == 0

    # Windows line endings don't count twice against the limit.
    client.post("/tips", data={"title": "t" * 120, "text": "a\r\n" * 2500})
    assert count(db) == 1


def test_search_needs_every_word_in_the_title_or_text(client, db, member):
    add(db, "Battery order", "Negative first")
    add(db, "Wipers", "Driver side is 24 inch")
    sign_in(client, db, member)

    page = client.get("/tips", params={"q": "BATTERY negative"}).text
    assert "Battery order" in page and "Wipers" not in page
    page = client.get("/tips", params={"q": "inch"}).text
    assert "Wipers" in page and "Battery order" not in page
    assert "No tips match" in client.get("/tips", params={"q": "tyres"}).text


def test_lists_are_rendered_and_html_is_escaped(client, db, member):
    body = "Steps <b>now</b>:\n1. One\n2. <script>x()</script>\n\n- Bullet <i>\n**not bold**"
    tip = add(db, "<em>Title</em>", body)
    sign_in(client, db, member)

    page = client.get(f"/tips/{tip.id}").text

    assert 'start="1"><li>One</li><li>&lt;script&gt;x()&lt;/script&gt;</li></ol>' in page
    assert "<li>Bullet &lt;i&gt;</li></ul>" in page
    assert "Steps &lt;b&gt;now&lt;/b&gt;:" in page and "**not bold**" in page
    assert "<script>x()" not in page and "<em>Title" not in page
    assert "<em>Title" not in client.get("/tips").text


def test_text_is_split_into_paragraphs_and_lists():
    found = tips.blocks("a\nb\n\n3. c\n4. d\n- e\n-not a bullet\n1.5 litres")

    assert [(b.kind, b.lines, b.start) for b in found] == [
        ("p", ["a", "b"], 1),
        ("ol", ["c", "d"], 3),
        ("ul", ["e"], 1),
        ("p", ["-not a bullet", "1.5 litres"], 1),
    ]


def test_anyone_edits_a_shared_tip(client, db, member):
    author = make_user(db, email="a@example.com", name="Author")
    tip = add(db, by=author)
    car = make_car(db, member)
    sign_in(client, db, member)
    assert "24 and 18 inch" in client.get(f"/tips/{tip.id}/edit").text

    client.post(
        f"/tips/{tip.id}/edit",
        data={"title": "Blades", "text": "22 inch", "car_id": str(car.id)},
    )

    db.refresh(tip)
    assert (tip.title, tip.body, tip.car_id) == ("Blades", "22 inch", car.id)
    assert tip.added_by_id == author.id
    assert client.post(f"/tips/{tip.id}/edit", data={"title": ""}).status_code == 422


def test_only_the_author_or_the_admin_deletes(client, db, member, admin):
    author = make_user(db, email="a@example.com", name="Author")
    first, second = add(db, "First", by=author), add(db, "Second", by=author)
    seeded = add(db, "Seeded")

    sign_in(client, db, member)
    assert "Delete tip" not in client.get(f"/tips/{first.id}").text
    assert client.post(f"/tips/{first.id}/delete").status_code == 403
    assert client.post(f"/tips/{seeded.id}/delete").status_code == 403
    assert count(db) == 3

    sign_in(client, db, author)
    page = client.get(f"/tips/{first.id}").text
    assert "Delete tip" in page and "confirm(" in page
    client.post(f"/tips/{first.id}/delete")

    sign_in(client, db, admin)
    client.post(f"/tips/{second.id}/delete")
    client.post(f"/tips/{seeded.id}/delete")

    assert count(db) == 0
    events = db.scalars(select(AuditEvent.event).where(AuditEvent.event == "tip_deleted")).all()
    assert len(events) == 3


def test_changes_reject_other_sites(client, db, member):
    tip = add(db, by=member)
    sign_in(client, db, member)
    evil = {"Origin": "https://evil.example"}

    for path in ("/tips", f"/tips/{tip.id}/edit", f"/tips/{tip.id}/delete"):
        assert client.post(path, data={}, headers=evil).status_code == 403
    assert count(db) == 1


def test_tips_for_a_private_car_are_hidden_from_others(client, db, member, admin):
    owner = make_user(db, email="o@example.com")
    car = make_car(db, owner, visibility="private")
    tip = add(db, "Secret tip", by=owner, car=car)

    for other in (member, admin):
        sign_in(client, db, other)
        assert "Secret tip" not in client.get("/tips").text
        assert "Secret tip" not in client.get("/tips", params={"q": "secret"}).text
        assert client.get("/tips", params={"car": str(car.id)}).status_code == 404
        assert client.get(f"/tips/{tip.id}").status_code == 404
        assert client.get(f"/tips/{tip.id}/edit").status_code == 404
        data = {"title": "x", "text": "y"}
        assert client.post(f"/tips/{tip.id}/edit", data=data).status_code == 404
        assert client.post(f"/tips/{tip.id}/delete").status_code == 404
        assert client.post("/tips", data={**data, "car_id": str(car.id)}).status_code == 404
        assert "Secret tip" not in client.get("/account/export").text
    assert client.get(f"/tips/{uuid.uuid4()}").status_code == 404
    assert count(db) == 1

    sign_in(client, db, owner)
    assert "Secret tip" in client.get("/tips").text
    assert client.get(f"/tips/{tip.id}").status_code == 200


def test_a_tip_cannot_be_moved_to_a_car_you_cannot_see(client, db, member):
    owner = make_user(db, email="o@example.com")
    hidden = make_car(db, owner, visibility="private")
    tip = add(db, by=member)
    sign_in(client, db, member)

    for car_id in (str(hidden.id), "nope"):
        data = {"title": "x", "text": "y", "car_id": car_id}
        assert client.post(f"/tips/{tip.id}/edit", data=data).status_code == 404
    db.refresh(tip)
    assert tip.car_id is None


def test_export_has_the_tips_you_can_see(client, db, member):
    car = make_car(db, member, nickname="Blue")
    add(db, "For all", age=1)
    add(db, "For Blue", by=member, car=car)
    sign_in(client, db, member)

    exported = client.get("/account/export").json()["tips"]

    assert [(t["title"], t["for"], t["added_by_me"]) for t in exported] == [
        ("For Blue", "Blue", True),
        ("For all", "All cars", False),
    ]


def test_deleting_an_account_deletes_the_tips_that_person_added(client, db, member):
    add(db, "Mine", by=member)
    add(db, "Seeded")
    sign_in(client, db, member)

    client.post("/account/delete", data={"confirm": "DELETE"})

    db.expire_all()
    assert db.scalars(select(Tip.title)).all() == ["Seeded"]


def test_the_overview_links_to_the_cars_tips(client, db, member):
    car, other = make_car(db, member), make_car(db, member)
    add(db, "General")
    sign_in(client, db, member)
    client.post(f"/cars/{car.id}/select")
    assert "Tips for this car" not in client.get("/").text

    client.post("/tips", data={"title": "Wiper sizes", "text": "24 inch", "car_id": str(car.id)})
    add(db, "Elsewhere", car=other)

    page = client.get("/").text
    assert "Tips for this car (1)" in page and f'href="/tips?car={car.id}"' in page
    listed = client.get("/tips", params={"car": str(car.id)}).text
    assert "Wiper sizes" in listed and "General" not in listed and "Elsewhere" not in listed
    # Searching keeps the car filter.
    assert f'name="car" value="{car.id}"' in listed
    searched = client.get("/tips", params={"car": str(car.id), "q": "general"}).text
    assert "No tips match" in searched


def test_deleting_a_car_deletes_its_tips(client, db, member):
    car = make_car(db, member, visibility="private")
    add(db, "For this car", by=member, car=car)
    add(db, "For all", by=member)
    sign_in(client, db, member)

    client.post(f"/cars/{car.id}/delete")

    db.expire_all()
    assert db.scalars(select(Tip.title)).all() == ["For all"]
