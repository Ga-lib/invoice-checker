"""The whole app against a real Postgres. Set TEST_DATABASE_URL to run these."""

import csv
import json
import os
import re
from dataclasses import replace
from io import BytesIO, StringIO
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from invoice_check import worker
from invoice_check.app import create_app
from invoice_check.evaluate import FILES
from invoice_check.reader import (
    MONEY_FIELDS,
    DailyLimit,
    ReadError,
    pdf_text,
    request_for,
    request_id,
)
from invoice_check.rules import money
from invoice_check.samples import load_cases
from invoice_check.settings import Settings

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL and not os.environ.get("CI"), reason="needs Postgres")

DATA = Path(__file__).parents[1] / "data"
FOLDER = DATA / "holdout"
SAVED = json.loads((DATA / "readings/gemini-3.5-flash-lite.json").read_text())
CASES = load_cases(FOLDER)[:31]
CLEAN = next(case for case in CASES if not case.expected)
BAD = next(case for case in CASES if "price_mismatch" in case.expected)
PASSWORD = "a long password"
SETTINGS = Settings(URL, admin_email="Boss@example.com", admin_password=PASSWORD, data=DATA)


class Reader:
    """Gives the saved answers of the real model. `problems` are raised first."""

    def __init__(self):
        self.calls, self.problems, self.pictures = 0, [], []

    def __call__(self, body):
        self.calls += 1
        if self.problems:
            raise self.problems.pop(0)
        if "inlineData" in json.dumps(body):
            return self.pictures.pop(0)
        return SAVED[request_id(body)]


@pytest.fixture
def reader():
    return Reader()


@pytest.fixture(autouse=True)
def quiet_worker(monkeypatch):
    """Tests run the queue by hand with work(), so results do not depend on timing."""
    monkeypatch.setattr(worker.Worker, "run", lambda self: None)


@pytest.fixture
def clean_database():
    with psycopg.connect(URL, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE")
        db.execute("CREATE SCHEMA public")


def start(settings, reader):
    return TestClient(create_app(settings, reader), base_url="https://test")


@pytest.fixture
def app(clean_database, reader):
    with start(SETTINGS, reader) as client:
        client.work = lambda: worker.run_next(client.app.state.pool, reader)
        client.db = lambda sql, *values: _run(client, sql, values)
        yield client


def _run(client, sql, values):
    with client.app.state.pool.connection() as db:
        cursor = db.execute(sql, values)
        return cursor.fetchall() if cursor.description else None


def sign_in(app, email="boss@example.com", password=PASSWORD):
    return app.post("/api/login", json={"email": email, "password": password})


def add_user(app, role):
    body = {"email": f"{role}@example.com", "name": role, "role": role, "password": PASSWORD}
    return app.post("/api/users", json=body)


def files(case):
    return {
        name: (f"{name}.pdf", (FOLDER / case.id / f"{name}.pdf").read_bytes()) for name in FILES
    }


def upload(app, case):
    return app.post("/api/checks", files=files(case)).json()["id"]


def get(app, check_id):
    return app.get(f"/api/checks/{check_id}").json()


# Reading and checking


def test_a_clean_invoice_passes(app, reader):
    sign_in(app)
    check_id = upload(app, CLEAN)
    assert get(app, check_id)["status"] == "queued"
    assert app.work() and not app.work()
    check = get(app, check_id)
    assert (check["status"], check["issues"], reader.calls) == ("passed", [], 3)
    assert check["documents"]["invoice"]["total"] == CLEAN.invoice.total
    assert [(e["action"], e["user"]) for e in check["events"]] == [
        ("uploaded", "Admin"),
        ("passed", None),
    ]


def test_every_saved_case_gives_the_expected_result(app):
    sign_in(app)
    ids = [upload(app, case) for case in CASES]
    while app.work():
        pass
    for check_id, case in zip(ids, CASES, strict=True):
        found = {issue["code"] for issue in get(app, check_id)["issues"]}
        assert found == {str(code) for code in case.expected}, case.note


def test_the_same_files_are_not_read_twice_and_are_a_duplicate(app, reader):
    sign_in(app)
    upload(app, CLEAN)
    second = upload(app, CLEAN)
    app.work(), app.work()
    assert reader.calls == 3
    assert {issue["code"] for issue in get(app, second)["issues"]} == {"duplicate"}


def test_a_rejected_bill_does_not_block_the_next_one(app):
    sign_in(app)
    first = upload(app, BAD)
    app.work()
    app.post(f"/api/checks/{first}/decision", json={"decision": "rejected", "note": "wrong price"})
    second = upload(app, BAD)
    app.work()
    assert {issue["code"] for issue in get(app, second)["issues"]} == {
        str(code) for code in BAD.expected
    }


# Queue


def test_a_failed_read_is_tried_again_and_keeps_what_was_read(app, reader):
    sign_in(app)
    check_id = upload(app, CLEAN)
    reader.problems = [ReadError("server error 503")]
    app.work()
    assert (get(app, check_id)["status"], get(app, check_id)["last_error"]) == (
        "queued",
        "server error 503",
    )
    assert not app.work()  # not yet
    assert 0 < worker.seconds_to_next(app.app.state.pool) <= 30
    app.db("UPDATE checks SET run_after = now()")
    app.work()
    assert get(app, check_id)["status"] == "passed"


def test_after_three_failures_a_person_takes_over(app, reader):
    sign_in(app)
    check_id = upload(app, CLEAN)
    reader.problems = [ReadError("down")] * 3
    for _ in range(3):
        app.db("UPDATE checks SET run_after = now()")
        app.work()
    check = get(app, check_id)
    assert check["status"] == "needs_review"
    assert "could not be read" in check["issues"][0]["message"]
    assert worker.seconds_to_next(app.app.state.pool) is None


def test_the_daily_limit_only_waits(app, reader):
    sign_in(app)
    upload(app, CLEAN)
    reader.problems = [DailyLimit("PerDay", 40000)]
    app.work()
    row = app.db("SELECT status, attempts, run_after - now() > '11 hours' AS later FROM checks")
    assert row == [{"status": "queued", "attempts": 0, "later": True}]


def test_work_survives_a_crash(app, reader):
    sign_in(app)
    check_id = upload(app, CLEAN)
    app.db("UPDATE checks SET status = 'reading', attempts = 1, locked_until = now() + '1 min'")
    assert not app.work()  # another worker still has it
    app.db("UPDATE checks SET locked_until = now() - interval '1 s'")
    app.work()
    assert get(app, check_id)["status"] == "passed"


def test_a_slow_worker_cannot_overwrite_a_newer_result(app):
    sign_in(app)
    check_id = upload(app, CLEAN)
    app.work()
    with app.app.state.pool.connection() as db:
        assert not worker._close(db, {"id": check_id, "attempts": 0}, "needs_review", [])


def picture_of(case, name, form="JPEG"):
    """A photo of a sample page, and the saved answer that the model would give for it."""
    import pypdfium2

    page = pypdfium2.PdfDocument(FOLDER / case.id / f"{name}.pdf")[0]
    out = BytesIO()
    page.render(scale=1.5).to_pil().save(out, form)
    text = pdf_text(FOLDER / case.id / f"{name}.pdf")
    return out.getvalue(), SAVED[request_id(request_for(FILES[name], text))]


@pytest.mark.parametrize("form", ["JPEG", "PNG"])
def test_a_clean_photo_is_read_but_never_passes_alone(app, reader, form):
    photo, answer = picture_of(CLEAN, "invoice", form)
    reader.pictures = [answer]
    sign_in(app)
    reply = app.post("/api/checks", files=files(CLEAN) | {"invoice": ("bill.jpg", photo)})
    app.work()
    check = get(app, reply.json()["id"])
    assert check["documents"]["invoice"]["total"] == CLEAN.invoice.total
    assert (check["status"], [i["code"] for i in check["issues"]]) == (
        "needs_review",
        ["from_picture"],
    )
    stored = app.get(f"/api/checks/{check['id']}/invoice.pdf").content
    assert stored.startswith(b"%PDF")


def test_a_broken_or_huge_photo_is_refused(app):
    from PIL import Image

    sign_in(app)
    out = BytesIO()
    Image.new("1", (9000, 9000)).save(out, "PNG")
    for photo in (b"\xff\xd8\xff broken", b"\x89PNG\r\n\x1a\n", out.getvalue()):
        reply = app.post("/api/checks", files=files(CLEAN) | {"invoice": ("a.jpg", photo)})
        assert reply.status_code == 422


# Corrections


def form_of(document):
    """What the screen sends when nothing was changed."""

    def show(name, value):
        if value is None:
            return ""
        if name == "vat_rate":
            return f"{value / 100:g}%"
        return money(value) if name in MONEY_FIELDS else str(value)

    def part(source):
        return {name: show(name, value) for name, value in source.items() if name != "lines"}

    return {"fields": part(document), "lines": [part(line) for line in document["lines"]]}


def test_a_wrong_reading_can_be_fixed_and_is_checked_again(app):
    sign_in(app)
    check_id = upload(app, BAD)
    app.work()
    check = get(app, check_id)
    form = form_of(check["documents"]["invoice"])
    url = f"/api/checks/{check_id}/invoice"
    assert app.put(url, json=form).status_code == 200
    assert get(app, check_id)["issues"] == check["issues"]
    assert len(get(app, check_id)["events"]) == 2  # nothing changed, so nothing is logged

    form["fields"]["total"] = "1.00"
    app.put(url, json=form)
    after = get(app, check_id)
    assert "wrong_total" in {issue["code"] for issue in after["issues"]}
    assert after["status"] == "needs_review"
    last = after["events"][-1]
    assert (last["action"], last["user"]) == ("corrected", "Admin")
    assert last["note"] == f"invoice total: {money(BAD.invoice.total)} to 1.00"


def test_a_fixed_bill_still_needs_a_decision(app):
    sign_in(app)
    check_id = upload(app, BAD)
    app.work()
    order = form_of(get(app, check_id)["documents"]["order"])
    bill = get(app, check_id)["documents"]["invoice"]
    prices = {line["code"]: money(line["unit_price"]) for line in bill["lines"]}
    for line in order["lines"]:
        line["unit_price"] = prices[line["code"]]
        line["quantity"] = "999"
    delivery = form_of(get(app, check_id)["documents"]["delivery"])
    delivery["lines"] = [
        {"code": line["code"], "description": "x", "quantity": "999"} for line in bill["lines"]
    ]
    app.put(f"/api/checks/{check_id}/order", json=order)
    app.put(f"/api/checks/{check_id}/delivery", json=delivery)
    check = get(app, check_id)
    assert (check["issues"], check["status"]) == ([], "needs_review")


@pytest.mark.parametrize(
    ("field", "typed"), [("total", "12,34"), ("vat_rate", "high"), ("subtotal", "-5.00")]
)
def test_unclear_corrections_are_explained(app, field, typed):
    sign_in(app)
    check_id = upload(app, BAD)
    app.work()
    form = form_of(get(app, check_id)["documents"]["invoice"])
    form["fields"][field] = typed
    reply = app.put(f"/api/checks/{check_id}/invoice", json=form)
    assert reply.status_code == 422 and typed in reply.json()["detail"]


def test_an_original_is_not_a_duplicate_of_its_copy(app):
    sign_in(app)
    first, second = upload(app, BAD), upload(app, BAD)
    app.work(), app.work()
    form = form_of(get(app, first)["documents"]["invoice"])
    app.put(f"/api/checks/{first}/invoice", json=form)
    app.put(f"/api/checks/{second}/invoice", json=form)
    codes = [{issue["code"] for issue in get(app, one)["issues"]} for one in (first, second)]
    assert "duplicate" not in codes[0] and "duplicate" in codes[1]


def test_only_open_bills_can_be_corrected(app):
    sign_in(app)
    check_id = upload(app, CLEAN)
    app.work()
    form = form_of(get(app, check_id)["documents"]["invoice"])
    assert app.put(f"/api/checks/{check_id}/invoice", json=form).status_code == 409
    assert app.put("/api/checks/999/invoice", json=form).status_code == 404


# Decisions and history


def test_approve_needs_a_reason_and_works_once(app):
    sign_in(app)
    check_id = upload(app, BAD)
    url = f"/api/checks/{check_id}/decision"
    good = {"decision": "approved", "note": "New price agreed by phone"}
    assert app.post(url, json=good).status_code == 409  # not checked yet
    app.work()
    assert app.post(url, json=good | {"note": ""}).status_code == 422
    assert app.post(url, json=good).status_code == 200
    assert app.post(url, json=good | {"decision": "rejected"}).status_code == 409
    check = get(app, check_id)
    assert check["status"] == "approved"
    last = check["events"][-1]
    assert (last["action"], last["user"], last["note"]) == ("approved", "Admin", good["note"])


@pytest.mark.parametrize("change", ["UPDATE events SET note = 'x'", "DELETE FROM events"])
def test_history_cannot_be_changed(app, change):
    sign_in(app)
    upload(app, CLEAN)
    with pytest.raises(psycopg.errors.RaiseException):
        app.db(change)


# Uploads


@pytest.mark.parametrize(
    ("content", "status"),
    [(b"", 422), (b"hello", 422), (b"%PDF-1.4 broken", 422), (b"x" * 9 * 2**20, 413)],
)
def test_bad_files_are_refused(app, content, status):
    sign_in(app)
    reply = app.post("/api/checks", files=files(CLEAN) | {"invoice": ("a.pdf", content)})
    assert reply.status_code == status
    assert app.db("SELECT count(*) AS n FROM checks") == [{"n": 0}]


def test_a_huge_or_unmeasured_body_is_refused_before_it_is_read(app):
    assert app.post("/api/checks", content=b"x" * 26 * 2**20).status_code == 413
    assert app.post("/api/checks", content=iter([b"x"])).status_code == 413


def test_stored_files_can_be_opened(app):
    sign_in(app)
    check_id = upload(app, CLEAN)
    reply = app.get(f"/api/checks/{check_id}/invoice.pdf")
    assert reply.content == files(CLEAN)["invoice"][1]
    assert reply.headers["content-type"] == "application/pdf"
    assert app.get(f"/api/checks/{check_id}/other.pdf").status_code == 404


# Logins and roles

PRIVATE = [
    ("GET", "/api/checks"),
    ("GET", "/api/checks/1"),
    ("GET", "/api/checks/1/invoice.pdf"),
    ("GET", "/api/stats"),
    ("GET", "/api/overview"),
    ("GET", "/api/users"),
    ("POST", "/api/users"),
    ("PUT", "/api/users/1"),
    ("POST", "/api/checks"),
    ("POST", "/api/checks/1/decision"),
    ("PUT", "/api/checks/1/invoice"),
    ("DELETE", "/api/checks/1"),
    ("GET", "/api/checks.csv"),
    ("POST", "/api/password"),
    ("PUT", "/api/users/1/password"),
]


def test_every_route_is_listed_as_private_or_open(app):
    open_routes = {"health", "me", "login", "demo", "logout", "unknown", "page"}
    found = {
        (method, route.path)
        for route in app.app.routes
        if route.path.startswith("/api/") and route.name not in open_routes
        for method in route.methods
    }
    listed = {
        (method, path.replace("/1", "/{check_id}").replace("invoice", "{kind}"))
        for method, path in PRIVATE
    }
    listed = {(m, p.replace("users/{check_id}", "users/{user_id}")) for m, p in listed}
    assert found == listed


@pytest.mark.parametrize(("method", "path"), PRIVATE)
def test_nothing_is_open_without_signing_in(app, method, path):
    assert app.request(method, path, headers={"content-length": "0"}).status_code == 401


def test_roles(app):
    sign_in(app)
    check_id = upload(app, BAD)
    app.work()
    decision = {"decision": "rejected", "note": "wrong price"}
    for role in ("viewer", "reviewer"):
        assert add_user(app, role).status_code == 201

    sign_in(app, "viewer@example.com")
    assert app.get("/api/checks").status_code == 200
    assert app.post("/api/checks", files=files(CLEAN)).status_code == 403
    assert app.post(f"/api/checks/{check_id}/decision", json=decision).status_code == 403
    assert app.put(f"/api/checks/{check_id}/invoice", json={}).status_code == 403
    assert app.get("/api/users").status_code == 403

    sign_in(app, "reviewer@example.com")
    assert app.delete(f"/api/checks/{check_id}").status_code == 403
    assert app.get("/api/users").status_code == 403
    assert add_user(app, "admin").status_code == 403
    assert app.post(f"/api/checks/{check_id}/decision", json=decision).status_code == 200


def test_session_cookie_and_logout(app):
    cookie = sign_in(app).headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    token = app.cookies["session"]
    assert app.db("SELECT 1 FROM sessions WHERE token_hash = %s", token) == []
    app.post("/api/logout")
    app.cookies.set("session", token)
    assert app.get("/api/checks").status_code == 401


def test_an_old_session_stops_working(app):
    sign_in(app)
    app.db("UPDATE sessions SET expires_at = now() - interval '1 s'")
    assert app.get("/api/checks").status_code == 401


def test_guessing_is_blocked(app):
    for _ in range(5):
        assert sign_in(app, password="wrong").status_code == 401
    assert sign_in(app).status_code == 429
    app.db("UPDATE login_failures SET at = now() - interval '16 min'")
    assert sign_in(app).status_code == 200


def test_unknown_email_looks_like_a_wrong_password(app):
    assert sign_in(app, "nobody@example.com").json() == sign_in(app, password="x").json()


def test_switching_off_a_user_ends_the_session(app):
    sign_in(app)
    user_id = add_user(app, "reviewer").json()["id"]
    assert add_user(app, "reviewer").status_code == 409
    with start(SETTINGS, None) as other:
        sign_in(other, "reviewer@example.com")
        assert other.get("/api/checks").status_code == 200
        change = {"role": "reviewer", "active": False}
        assert app.put(f"/api/users/{user_id}", json=change).status_code == 200
        assert other.get("/api/checks").status_code == 401
        assert sign_in(other, "reviewer@example.com").status_code == 401


def test_admin_cannot_change_their_own_account(app):
    sign_in(app)
    assert app.put("/api/users/1", json={"role": "viewer", "active": True}).status_code == 409


def test_the_neon_address_wins(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "render")
    assert Settings.from_env().database_url == "render"
    monkeypatch.setenv("NEON_DATABASE_URL", "neon")
    assert Settings.from_env().database_url == "neon"


def test_short_admin_password_stops_the_start(clean_database):
    with pytest.raises(ValueError, match="12"):
        with start(replace(SETTINGS, admin_password="short"), None):
            pass


# Demo, numbers and restarts


def test_demo_shows_samples_without_ai(clean_database, reader):
    settings = replace(SETTINGS, demo=True)
    for _ in range(2):  # a restart does not add them again
        with start(settings, reader) as app:
            assert app.post("/api/demo").status_code == 200
            while worker.run_next(app.app.state.pool, None):
                pass
            listing = app.get("/api/checks").json()
            assert len(listing["checks"]) == 30
            assert set(listing["counts"]) == {"passed", "needs_review"}
            assert app.get("/api/me").json()["user"]["role"] == "viewer"
            assert app.post("/api/checks", files=files(CLEAN)).status_code == 403
            assert sign_in(app, "demo@example.com", "").status_code == 401
    assert reader.calls == 0


def test_visitors_never_see_real_bills(clean_database, reader):
    with start(replace(SETTINGS, demo=True), reader) as app:
        sign_in(app)
        # The same bill as a sample. It must not be compared with the samples either.
        real = upload(app, CLEAN)
        while worker.run_next(app.app.state.pool, reader):
            pass
        assert get(app, real)["status"] == "passed"
        everything = {path: app.get(path).json() for path in ("/api/checks", "/api/overview")}
        assert everything["/api/checks"]["checks"][0]["id"] == real
        app.post("/api/logout")

        app.post("/api/demo")
        listing = app.get("/api/checks").json()
        assert len(listing["checks"]) == 30 and all(row["sample"] for row in listing["checks"])
        assert sum(listing["counts"].values()) == 30
        overview = app.get("/api/overview").json()
        assert sum(row["n"] for row in overview["status"].values()) == 30
        money_of = lambda data: sum(row["total"] for row in data["status"].values())  # noqa: E731
        gap = money_of(everything["/api/overview"]) - money_of(overview)
        assert gap == CLEAN.invoice.total
        suppliers = lambda data: sum(r["cleared"] + r["stopped"] for r in data["suppliers"])  # noqa: E731
        assert suppliers(everything["/api/overview"]) - suppliers(overview) == gap
        assert app.get("/api/stats").json()["invoices"] == 0
        assert len(app.get("/api/checks.csv").text.splitlines()) == 31
        assert app.post("/api/password", json={"old": "", "password": "x" * 12}).status_code == 403
        assert app.get(f"/api/checks/{real}").status_code == 404
        assert app.get(f"/api/checks/{real}/invoice.pdf").status_code == 404
        assert app.get("/api/checks/1").status_code == 200


# Passwords and the list as a file


def test_changing_my_password(app):
    sign_in(app)
    new = "another long one"
    with start(SETTINGS, None) as other:
        sign_in(other)
        wrong = app.post("/api/password", json={"old": "nope", "password": new})
        short = app.post("/api/password", json={"old": PASSWORD, "password": "short"})
        assert (wrong.status_code, short.status_code) == (422, 422)
        assert app.post("/api/password", json={"old": PASSWORD, "password": new}).status_code == 200
        assert app.get("/api/checks").status_code == 200  # I stay signed in
        assert other.get("/api/checks").status_code == 401  # other devices do not
    assert sign_in(app).status_code == 401
    assert sign_in(app, password=new).status_code == 200


def test_guessing_the_old_password_is_blocked(app):
    sign_in(app)
    form = {"old": "wrong", "password": "another long one"}
    found = [app.post("/api/password", json=form).status_code for _ in range(6)]
    assert found == [422] * 5 + [429]


def test_admin_resets_a_password(app):
    sign_in(app)
    user_id = add_user(app, "reviewer").json()["id"]
    new = {"password": "another long one"}
    assert app.put(f"/api/users/{user_id}/password", json=new).status_code == 200
    assert app.put("/api/users/1/password", json=new).status_code == 409
    assert sign_in(app, "reviewer@example.com").status_code == 401
    assert sign_in(app, "reviewer@example.com", new["password"]).status_code == 200
    assert app.put("/api/users/1/password", json=new).status_code == 403


def test_the_list_as_a_file(app):
    sign_in(app)
    check_id = upload(app, BAD)
    app.work()
    form = form_of(get(app, check_id)["documents"]["invoice"])
    form["fields"]["supplier"] = "=HYPERLINK(1)"
    app.put(f"/api/checks/{check_id}/invoice", json=form)
    app.post(f"/api/checks/{check_id}/decision", json={"decision": "rejected", "note": "-1, no"})
    reply = app.get("/api/checks.csv")
    assert reply.text.startswith("\ufeffBill id,")
    row = next(csv.DictReader(StringIO(reply.text[1:])))
    assert row["Supplier"] == "'=HYPERLINK(1)"
    assert (row["Status"], row["Decided by"], row["Reason"]) == ("rejected", "Admin", "'-1, no")
    assert row["Total"] == money(BAD.invoice.total).replace(",", "")
    assert len(app.get("/api/checks.csv?status=passed").text.splitlines()) == 1


# Deleting


def test_deleting_removes_everything_from_the_bill(app):
    sign_in(app)
    gone, kept = upload(app, BAD), upload(app, CLEAN)
    app.work(), app.work()
    assert app.delete(f"/api/checks/{gone}").status_code == 200
    assert app.get(f"/api/checks/{gone}").status_code == 404
    assert app.delete(f"/api/checks/{gone}").status_code == 404
    for table in ("documents", "events"):
        assert app.db(f"SELECT DISTINCT check_id FROM {table}") == [{"check_id": kept}]
    assert app.db("SELECT check_id, user_id FROM deletions") == [{"check_id": gone, "user_id": 1}]
    with pytest.raises(psycopg.errors.RaiseException):
        app.db("DELETE FROM events")  # the lock is back
    again = upload(app, BAD)
    app.work()
    assert "duplicate" not in {issue["code"] for issue in get(app, again)["issues"]}


def test_a_bill_can_be_deleted_while_it_is_read(app, reader):
    sign_in(app)
    check_id = upload(app, CLEAN)
    pool = app.app.state.pool

    def ask(body):
        app.delete(f"/api/checks/{check_id}")
        return reader(body)

    assert worker.run_next(pool, ask)
    assert not worker.run_next(pool, ask)
    for table in ("checks", "documents", "events"):
        assert app.db(f"SELECT count(*) AS n FROM {table}") == [{"n": 0}]


def test_samples_stay(clean_database):
    with start(replace(SETTINGS, demo=True), None) as app:
        sign_in(app)
        assert app.delete("/api/checks/1").status_code == 409


def test_samples_from_an_older_version_are_marked(clean_database):
    settings = replace(SETTINGS, demo=True)
    with start(settings, None) as app, app.app.state.pool.connection() as db:
        db.execute("ALTER TABLE checks DROP COLUMN sample")
    with start(settings, None) as app:
        app.post("/api/demo")
        assert len(app.get("/api/checks").json()["checks"]) == 30


def test_demo_is_off_by_default(app):
    assert app.post("/api/demo").status_code == 404


def test_list_filter_and_pages(app, monkeypatch):
    monkeypatch.setattr("invoice_check.app.PAGE_SIZE", 2)
    sign_in(app)
    ids = [upload(app, case) for case in CASES[:3]]
    first = app.get("/api/checks").json()
    assert ([row["id"] for row in first["checks"]], first["more"]) == (ids[:0:-1], True)
    second = app.get("/api/checks", params={"before": ids[1]}).json()
    assert ([row["id"] for row in second["checks"]], second["more"]) == (ids[:1], False)
    assert app.get("/api/checks", params={"status": "passed"}).json()["checks"] == []


def test_find(app):
    sign_in(app)
    check_id = upload(app, CLEAN)
    app.work()

    def found(text):
        return [row["id"] for row in app.get("/api/checks", params={"find": text}).json()["checks"]]

    assert found(CLEAN.invoice.supplier.lower()) == found(CLEAN.invoice.number) == [check_id]
    assert found("%") == found("nobody") == []


def test_overview(app):
    sign_in(app)
    empty = app.get("/api/overview").json()
    assert empty == {"status": {}, "problems": [], "suppliers": []}
    for case in (CLEAN, BAD):
        upload(app, case)
        app.work()
    data = app.get("/api/overview").json()
    assert data["status"] == {
        "passed": {"n": 1, "total": CLEAN.invoice.total},
        "needs_review": {"n": 1, "total": BAD.invoice.total},
    }
    assert {row["code"] for row in data["problems"]} == {str(code) for code in BAD.expected}
    assert sum(row["cleared"] for row in data["suppliers"]) == CLEAN.invoice.total
    assert sum(row["stopped"] for row in data["suppliers"]) == BAD.invoice.total


def test_website_and_app_are_separate_pages(clean_database, tmp_path):
    (tmp_path / "assets").mkdir()
    for name in ("index.html", "app.html", "sw.js"):
        (tmp_path / name).write_text(name)
    with start(replace(SETTINGS, web=tmp_path), None) as app:
        assert app.get("/").text == "index.html"
        assert app.get("/app").text == app.get("/app/invoices/3").text == "app.html"
        assert app.get("/sw.js").text == "sw.js"
        assert app.get("/nothing").status_code == app.get("/..%2Fsecret").status_code == 404
        assert (
            app.get("/invoices/3", follow_redirects=False).headers["location"] == "/app/invoices/3"
        )


def test_stats(app):
    sign_in(app)
    assert app.get("/api/stats").json()["cost_per_invoice"] is None
    upload(app, CLEAN)
    app.work()
    entries = [
        SAVED[request_id(request_for(kind, pdf_text(FOLDER / CLEAN.id / f"{name}.pdf")))]
        for name, kind in FILES.items()
    ]
    stats = app.get("/api/stats").json()
    assert stats["invoices"] == 1
    assert stats["input_tokens"] == sum(entry["input_tokens"] for entry in entries)
    cost = (stats["input_tokens"] * 0.30 + stats["output_tokens"] * 2.50) / 1e6
    assert stats["cost_per_invoice"] == pytest.approx(cost)


def test_health_is_open_and_pages_are_protected(app):
    reply = app.get("/api/health")
    assert reply.json() == {"ok": True}
    assert "default-src 'self'" in reply.headers["content-security-policy"]
    assert app.get("/api/nothing").status_code == 404


def test_the_real_worker_thread_does_the_work(clean_database, reader, monkeypatch):
    import time

    monkeypatch.undo()
    with start(SETTINGS, reader) as app:
        sign_in(app)
        check_id = upload(app, CLEAN)
        deadline = time.monotonic() + 15
        while get(app, check_id)["status"] != "passed" and time.monotonic() < deadline:
            time.sleep(0.1)
        assert get(app, check_id)["status"] == "passed"


@pytest.mark.parametrize(
    ("words", "found"),
    [("3 Crushed/Damaged - Rejected at Dock", True), ("Good / Intact", False), ("refused", True)],
)
def test_words_for_goods_that_were_not_accepted(words, found):
    assert bool(worker.REJECTED.search(words)) == found


def test_damaged_goods_go_to_a_person(app, monkeypatch):
    monkeypatch.setattr(worker, "REJECTED", re.compile("DELIVERY NOTE"))
    sign_in(app)
    check_id = upload(app, CLEAN)
    assert app.work()
    check = get(app, check_id)
    assert check["status"] == "needs_review"
    assert "damaged or rejected" in check["issues"][0]["message"]
