"""The web API. It also serves the review screen from the same address."""

import json
import logging
import time
from contextlib import asynccontextmanager
from io import BytesIO
from typing import Annotated, Literal

import pdfplumber
import psycopg.errors
from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth
from .corrections import WrongValue, differences, from_form
from .database import add_event, connect
from .export import to_csv
from .pictures import NotAPicture, is_picture, to_pdf
from .reader import Gemini
from .settings import Settings
from .starter import prepare
from .worker import KINDS, Worker, correct

log = logging.getLogger("invoice_check")
COOKIE = "session"
MAX_FILE, MAX_BODY, MAX_PAGES = 8 * 2**20, 25 * 2**20, 10
MAX_LINES = 200
PAGE_SIZE = 50
# US dollars for one million tokens on the paid plan, checked 2026-12-23.
INPUT_PRICE, OUTPUT_PRICE = 0.30, 2.50
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "frame-ancestors 'self'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

# Which bills the user may see, and the filter of the list page.
MATCHING = """WHERE (c.sample OR NOT %(visitor)s)
                     AND (%(status)s = '' OR c.status = %(status)s)
                     AND (%(find)s = '' OR position(lower(%(find)s) IN lower(concat_ws(' ',
                         d.fields->>'supplier', d.fields->>'number', d.fields->>'po_number'
                         ))) > 0)"""


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(min_length=3, max_length=1000)


class Correction(BaseModel):
    """All values of one paper as a person typed them. Empty means not printed."""

    fields: dict[str, Annotated[str, Field(max_length=300)]]
    lines: list[dict[str, Annotated[str, Field(max_length=300)]]] = Field(max_length=MAX_LINES)


class NewUser(BaseModel):
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=100)
    role: Literal[auth.ROLES]
    password: str = Field(min_length=auth.MIN_PASSWORD, max_length=200)


class NewPassword(BaseModel):
    password: str = Field(min_length=auth.MIN_PASSWORD, max_length=200)


class OwnPassword(NewPassword):
    old: str = Field(max_length=200)


class UserChange(BaseModel):
    role: Literal[auth.ROLES]
    active: bool


def current_user(request: Request) -> dict:
    user = auth.user_for(request.app.state.pool, request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Sign in first.")
    return user


def needs(*roles: str):
    def check(user: Annotated[dict, Depends(current_user)]) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Your role does not allow this.")
        return user

    return Depends(check)


Anyone = Annotated[dict, Depends(current_user)]
Reviewer = Annotated[dict, needs("reviewer", "admin")]
Admin = Annotated[dict, needs("admin")]


def create_app(settings: Settings, ask=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.pool = pool = connect(settings.database_url)
        prepare(pool, settings)
        reader = ask
        if reader is None and settings.gemini_key:
            reader = Gemini(settings.gemini_key, settings.model, attempts=2)
        app.state.worker = Worker(pool, reader)
        app.state.worker.start()
        yield
        app.state.worker.stop()
        pool.close()

    app = FastAPI(title="invoice-check", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        started = time.monotonic()
        size = request.headers.get("content-length", "")
        if request.method == "POST" and (not size.isdigit() or int(size) > MAX_BODY):
            response = JSONResponse({"detail": "The files are too large."}, 413)
        else:
            response = await call_next(request)
        response.headers.update(HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        # The host asks for /health every few seconds, which would hide everything else.
        if request.url.path.startswith("/api/") and request.url.path != "/api/health":
            ms = round(1000 * (time.monotonic() - started))
            entry = {
                "event": "request",
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": ms,
            }
            log.info(json.dumps(entry))
        return response

    def set_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=auth.SESSION_HOURS * 3600,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
        )

    @app.get("/api/health")
    def health() -> dict:
        # Does not touch the database. The host calls this often, and that would keep it awake.
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request) -> dict:
        user = auth.user_for(request.app.state.pool, request.cookies.get(COOKIE))
        return {"user": user, "demo": settings.demo, "paid_ai": settings.paid_ai}

    @app.post("/api/login")
    def login(form: Login, request: Request, response: Response) -> dict:
        try:
            token = auth.log_in(request.app.state.pool, form.email, form.password)
        except auth.TooManyFailures:
            raise HTTPException(429, "Too many tries. Wait 15 minutes.") from None
        if not token:
            raise HTTPException(401, "The email or password is wrong.")
        set_cookie(response, token)
        return {"ok": True}

    @app.post("/api/demo")
    def demo(request: Request, response: Response) -> dict:
        if not settings.demo:
            raise HTTPException(404, "The demo is off.")
        with request.app.state.pool.connection() as db:
            user = db.execute(
                "SELECT id FROM users WHERE role = 'viewer' AND password_hash IS NULL AND active"
            ).fetchone()
            if not user:
                raise HTTPException(404, "The demo is off.")
            set_cookie(response, auth.start_session(db, user["id"]))
        return {"ok": True}

    @app.post("/api/logout")
    def logout(request: Request, response: Response) -> dict:
        if token := request.cookies.get(COOKIE):
            auth.log_out(request.app.state.pool, token)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/password")
    def own_password(form: OwnPassword, request: Request, response: Response, user: Anyone) -> dict:
        if user["visitor"]:
            raise HTTPException(403, "The demo account has no password.")
        try:
            token = auth.change_password(request.app.state.pool, user, form.old, form.password)
        except auth.TooManyFailures:
            raise HTTPException(429, "Too many tries. Wait 15 minutes.") from None
        if not token:
            raise HTTPException(422, "The old password is wrong.")
        set_cookie(response, token)
        return {"ok": True}

    @app.get("/api/checks.csv")
    def export(request: Request, user: Anyone, status: str = "", find: str = "") -> Response:
        with request.app.state.pool.connection() as db:
            rows = db.execute(
                """SELECT c.id, c.status, c.issues, c.created_at, d.fields, last.name AS decided_by,
                       last.note AS reason
                   FROM checks c JOIN documents d ON d.check_id = c.id AND d.kind = 'invoice'
                   LEFT JOIN LATERAL (
                       SELECT u.name, e.note FROM events e JOIN users u ON u.id = e.user_id
                       WHERE e.check_id = c.id AND e.action IN ('approved', 'rejected')
                       ORDER BY e.id DESC LIMIT 1) last ON true
                   """
                + MATCHING
                + " ORDER BY c.id DESC",
                {"visitor": user["visitor"], "status": status, "find": find.strip()},
            ).fetchall()
        name = {"Content-Disposition": 'attachment; filename="bills.csv"'}
        return Response(to_csv(rows), 200, name, "text/csv; charset=utf-8")

    @app.get("/api/checks")
    def list_checks(
        request: Request, user: Anyone, status: str = "", before: int | None = None, find: str = ""
    ) -> dict:
        with request.app.state.pool.connection() as db:
            rows = db.execute(
                """SELECT c.id, c.status, c.created_at, c.last_error, c.issues, c.sample,
                       d.fields->>'supplier' AS supplier, d.fields->>'number' AS number,
                       (d.fields->>'total')::bigint AS total
                   FROM checks c JOIN documents d ON d.check_id = c.id AND d.kind = 'invoice'
                   """
                + MATCHING
                + """ AND (%(before)s::bigint IS NULL OR c.id < %(before)s)
                   ORDER BY c.id DESC LIMIT %(limit)s""",
                {
                    "visitor": user["visitor"],
                    "status": status,
                    "before": before,
                    "find": find.strip(),
                    "limit": PAGE_SIZE + 1,
                },
            ).fetchall()
            counts = db.execute(
                "SELECT status, count(*) AS n FROM checks WHERE sample OR NOT %s GROUP BY status",
                [user["visitor"]],
            )
            return {
                "checks": rows[:PAGE_SIZE],
                "more": len(rows) > PAGE_SIZE,
                "counts": {row["status"]: row["n"] for row in counts},
            }

    @app.post("/api/checks", status_code=201)
    def upload(
        request: Request,
        user: Reviewer,
        order: UploadFile,
        delivery: UploadFile,
        invoice: UploadFile,
    ) -> dict:
        contents = {"order": order, "delivery": delivery, "invoice": invoice}
        contents = {kind: _pdf(kind, file) for kind, file in contents.items()}
        with request.app.state.pool.connection() as db:
            check_id = db.execute("INSERT INTO checks DEFAULT VALUES RETURNING id").fetchone()["id"]
            for kind, content in contents.items():
                db.execute(
                    "INSERT INTO documents (check_id, kind, content) VALUES (%s, %s, %s)",
                    [check_id, kind, content],
                )
            add_event(db, check_id, "uploaded", user["id"])
        request.app.state.worker.wake()
        return {"id": check_id}

    @app.get("/api/checks/{check_id}")
    def show(check_id: int, request: Request, user: Anyone) -> dict:
        with request.app.state.pool.connection() as db:
            check = db.execute(
                """SELECT id, status, issues, created_at, last_error, run_after, sample
                   FROM checks WHERE id = %s AND (sample OR NOT %s)""",
                [check_id, user["visitor"]],
            ).fetchone()
            if not check:
                raise HTTPException(404, "This check does not exist.")
            documents = db.execute(
                "SELECT kind, fields FROM documents WHERE check_id = %s", [check_id]
            ).fetchall()
            check["documents"] = {row["kind"]: row["fields"] for row in documents}
            check["events"] = db.execute(
                """SELECT e.action, e.note, e.at, u.name AS user FROM events e
                   LEFT JOIN users u ON u.id = e.user_id WHERE check_id = %s ORDER BY e.id""",
                [check_id],
            ).fetchall()
        return check

    @app.get("/api/checks/{check_id}/{kind}.pdf")
    def file(check_id: int, kind: str, request: Request, user: Anyone) -> Response:
        with request.app.state.pool.connection() as db:
            row = db.execute(
                """SELECT d.content FROM documents d JOIN checks c ON c.id = d.check_id
                   WHERE c.id = %s AND d.kind = %s AND (c.sample OR NOT %s)""",
                [check_id, kind, user["visitor"]],
            ).fetchone()
        if not row:
            raise HTTPException(404, "This file does not exist.")
        name = f'inline; filename="{kind}-{check_id}.pdf"'
        return Response(row["content"], 200, {"Content-Disposition": name}, "application/pdf")

    @app.post("/api/checks/{check_id}/decision")
    def decide(check_id: int, form: Decision, request: Request, user: Reviewer) -> dict:
        with request.app.state.pool.connection() as db:
            # The status is part of the update, so only the first of two people wins.
            done = db.execute(
                """UPDATE checks SET status = %s WHERE id = %s AND status = 'needs_review'
                   RETURNING id""",
                [form.decision, check_id],
            ).fetchone()
            if not done:
                raise HTTPException(409, "This check is not waiting for a decision.")
            add_event(db, check_id, form.decision, user["id"], form.note.strip())
        return {"ok": True}

    @app.put("/api/checks/{check_id}/{kind}")
    def fix(
        check_id: int,
        kind: Literal["order", "delivery", "invoice"],
        form: Correction,
        request: Request,
        user: Reviewer,
    ) -> dict:
        try:
            fixed = from_form(KINDS[kind], form.fields, form.lines)
        except WrongValue as error:
            raise HTTPException(422, str(error)) from None
        with request.app.state.pool.connection() as db:
            row = db.execute(
                "SELECT fields FROM documents WHERE check_id = %s AND kind = %s FOR UPDATE",
                [check_id, kind],
            ).fetchone()
            if not row:
                raise HTTPException(404, "This check does not exist.")
            if not correct(db, check_id, kind, fixed):
                raise HTTPException(409, "This check is not waiting for a decision.")
            if note := differences(kind, row["fields"], fixed):
                add_event(db, check_id, "corrected", user["id"], note)
        return {"ok": True}

    @app.delete("/api/checks/{check_id}")
    def delete(check_id: int, request: Request, user: Admin) -> dict:
        """Remove a bill with its files, values and history. Only who and when is kept."""
        with request.app.state.pool.connection() as db:
            check = db.execute(
                "SELECT sample FROM checks WHERE id = %s FOR UPDATE", [check_id]
            ).fetchone()
            if not check:
                raise HTTPException(404, "This check does not exist.")
            if check["sample"]:
                raise HTTPException(409, "Sample bills belong to the demo and stay.")
            db.execute("SET LOCAL invoice_check.deleting = 'yes'")
            for table in ("events", "documents"):
                db.execute(f"DELETE FROM {table} WHERE check_id = %s", [check_id])
            db.execute("DELETE FROM checks WHERE id = %s", [check_id])
            db.execute(
                "INSERT INTO deletions (check_id, user_id) VALUES (%s, %s)", [check_id, user["id"]]
            )
        return {"ok": True}

    @app.get("/api/overview")
    def overview(request: Request, user: Anyone) -> dict:
        """Numbers for the first screen. Amounts are BDT only, so currencies are never mixed."""
        with request.app.state.pool.connection() as db:
            by_status = db.execute(
                """SELECT c.status, count(*) AS n, coalesce(sum((d.fields->>'total')::bigint)
                       FILTER (WHERE d.fields->>'currency' = 'BDT'), 0)::bigint AS total
                   FROM checks c JOIN documents d ON d.check_id = c.id AND d.kind = 'invoice'
                   WHERE c.sample OR NOT %s GROUP BY c.status""",
                [user["visitor"]],
            ).fetchall()
            problems = db.execute(
                """SELECT issue->>'code' AS code, count(DISTINCT c.id) AS n
                   FROM checks c, jsonb_array_elements(c.issues) issue
                   WHERE issue->>'code' <> 'from_picture'  -- a warning, not a mistake
                     AND (c.sample OR NOT %s)
                   GROUP BY 1 ORDER BY n DESC, code""",
                [user["visitor"]],
            ).fetchall()
            suppliers = db.execute(
                """SELECT d.fields->>'supplier' AS name,
                       coalesce(sum((d.fields->>'total')::bigint)
                           FILTER (WHERE c.status IN ('passed', 'approved')), 0)::bigint AS cleared,
                       coalesce(sum((d.fields->>'total')::bigint)
                           FILTER (WHERE c.status IN ('needs_review', 'rejected')), 0)::bigint
                           AS stopped
                   FROM checks c JOIN documents d ON d.check_id = c.id AND d.kind = 'invoice'
                   WHERE d.fields->>'currency' = 'BDT' AND d.fields->>'supplier' IS NOT NULL
                     AND (c.sample OR NOT %s)
                   GROUP BY 1 ORDER BY sum((d.fields->>'total')::bigint) DESC NULLS LAST LIMIT 6""",
                [user["visitor"]],
            ).fetchall()
        return {
            "status": {row["status"]: {"n": row["n"], "total": row["total"]} for row in by_status},
            "problems": problems,
            "suppliers": suppliers,
        }

    @app.get("/api/stats")
    def stats(request: Request, user: Anyone) -> dict:
        with request.app.state.pool.connection() as db:
            row = db.execute(
                """WITH read AS (
                       SELECT check_id, sum(read_ms) AS ms, sum(input_tokens) AS input,
                           sum(output_tokens) AS output
                       FROM documents JOIN checks c ON c.id = check_id
                       WHERE read_ms IS NOT NULL AND (c.sample OR NOT %s) GROUP BY check_id)
                   SELECT count(*) AS invoices, coalesce(sum(input), 0)::bigint AS input_tokens,
                       coalesce(sum(output), 0)::bigint AS output_tokens,
                       round(avg(ms))::int AS average_ms,
                       percentile_disc(0.95) WITHIN GROUP (ORDER BY ms)::int AS slow_ms
                   FROM read""",
                [user["visitor"]],
            ).fetchone()
        cost = (row["input_tokens"] * INPUT_PRICE + row["output_tokens"] * OUTPUT_PRICE) / 1_000_000
        row["cost_per_invoice"] = cost / row["invoices"] if row["invoices"] else None
        return row

    @app.get("/api/users")
    def users(request: Request, user: Admin) -> list[dict]:
        with request.app.state.pool.connection() as db:
            return db.execute(
                "SELECT id, email, name, role, active FROM users ORDER BY id"
            ).fetchall()

    @app.post("/api/users", status_code=201)
    def add_user(form: NewUser, request: Request, user: Admin) -> dict:
        try:
            with request.app.state.pool.connection() as db:
                return db.execute(
                    """INSERT INTO users (email, name, role, password_hash)
                       VALUES (%s, %s, %s, %s) RETURNING id""",
                    [form.email.lower(), form.name, form.role, auth.hash_password(form.password)],
                ).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "This email already has an account.") from None

    @app.put("/api/users/{user_id}")
    def change_user(user_id: int, form: UserChange, request: Request, user: Admin) -> dict:
        if user_id == user["id"]:
            # Otherwise the last admin could lock everyone out.
            raise HTTPException(409, "You cannot change your own account.")
        with request.app.state.pool.connection() as db:
            done = db.execute(
                """UPDATE users SET role = %s, active = %s
                   WHERE id = %s AND (password_hash IS NOT NULL OR %s = 'viewer') RETURNING id""",
                [form.role, form.active, user_id, form.role],
            ).fetchone()
            if not done:
                raise HTTPException(409, "This account cannot be changed like that.")
            if not form.active:
                db.execute("DELETE FROM sessions WHERE user_id = %s", [user_id])
        return {"ok": True}

    @app.put("/api/users/{user_id}/password")
    def reset_password(user_id: int, form: NewPassword, request: Request, user: Admin) -> dict:
        if user_id == user["id"]:
            raise HTTPException(409, "Change your own password on the account page.")
        with request.app.state.pool.connection() as db:
            if not auth.set_password(db, user_id, form.password):
                raise HTTPException(409, "This account has no password.")
        return {"ok": True}

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def unknown(rest: str) -> None:
        raise HTTPException(404, "Not found.")

    if settings.web.is_dir():
        app.mount("/assets", StaticFiles(directory=settings.web / "assets"), name="assets")

        fresh = {"Cache-Control": "no-cache"}
        public = {file.name for file in settings.web.iterdir() if file.is_file()}

        @app.get("/")
        def website() -> FileResponse:
            return FileResponse(settings.web / "index.html", headers=fresh)

        @app.get("/app")
        @app.get("/app/{rest:path}")
        def web_app(rest: str = "") -> FileResponse:
            return FileResponse(settings.web / "app.html", headers=fresh)

        @app.get("/invoices/{check_id}")
        def old_link(check_id: int) -> RedirectResponse:
            return RedirectResponse(f"/app/invoices/{check_id}", 301)

        @app.get("/{name}")
        def public_file(name: str) -> FileResponse:
            if name not in public:
                return FileResponse(settings.web / "index.html", 404, headers=fresh)
            return FileResponse(settings.web / name, headers=fresh)

    return app


def _pdf(kind: str, file: UploadFile) -> bytes:
    content = file.file.read(MAX_FILE + 1)
    if len(content) > MAX_FILE:
        raise HTTPException(413, f"The {kind} file is larger than 8 MB.")
    if is_picture(content):
        try:
            return to_pdf(content)
        except NotAPicture:
            raise HTTPException(422, f"The {kind} photo cannot be opened.") from None
    try:
        with pdfplumber.open(BytesIO(content)) as pdf:
            pages = len(pdf.pages)
    except Exception:
        pages = 0
    if not pages:
        raise HTTPException(422, f"The {kind} file is not a PDF or photo that can be opened.")
    if pages > MAX_PAGES:
        raise HTTPException(422, f"The {kind} file has more than {MAX_PAGES} pages.")
    return content


def from_env() -> FastAPI:
    """Start with: uvicorn invoice_check.app:from_env --factory"""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for noisy in ("pdfminer", "pdfplumber"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    return create_app(Settings.from_env())
