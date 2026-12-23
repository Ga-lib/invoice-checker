"""First-start data: the first admin, and sample invoices for the demo."""

import json

from psycopg.types.json import Jsonb

from . import auth
from .database import SETUP_LOCK, add_event
from .reader import pdf_text, request_for, request_id
from .samples import load_cases
from .settings import Settings
from .worker import KINDS

DEMO_CASES = 30
SAMPLE_NOTE = "Sample invoice"


def prepare(pool, settings: Settings) -> None:
    with pool.connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", [SETUP_LOCK])
        has_admin = db.execute("SELECT 1 FROM users WHERE role = 'admin'").fetchone()
        if not has_admin and settings.admin_email:
            if len(settings.admin_password) < auth.MIN_PASSWORD:
                raise ValueError(f"ADMIN_PASSWORD needs {auth.MIN_PASSWORD} or more characters")
            db.execute(
                """INSERT INTO users (email, name, role, password_hash)
                   VALUES (%s, 'Admin', 'admin', %s)""",
                [settings.admin_email.lower(), auth.hash_password(settings.admin_password)],
            )
        if settings.demo:
            db.execute(
                """INSERT INTO users (email, name, role) VALUES ('demo@example.com', 'Visitor',
                   'viewer') ON CONFLICT DO NOTHING"""
            )
            _add_samples(db, settings)


def _add_samples(db, settings: Settings) -> None:
    """Queue sample cases together with their saved AI answers, so no AI call is made."""
    have = db.execute(
        "SELECT count(*) AS n FROM events WHERE action = 'uploaded' AND note = %s", [SAMPLE_NOTE]
    ).fetchone()["n"]
    folder = settings.data / "holdout"
    saved = json.loads((settings.data / "readings" / f"{settings.model}.json").read_text())
    for case in load_cases(folder)[have:DEMO_CASES]:
        check_id = db.execute("INSERT INTO checks (sample) VALUES (true) RETURNING id").fetchone()[
            "id"
        ]
        for name, kind in KINDS.items():
            path = folder / case.id / f"{name}.pdf"
            key = request_id(request_for(kind, pdf_text(path)))
            db.execute(
                """INSERT INTO documents (check_id, kind, content, request_id, answer)
                   VALUES (%s, %s, %s, %s, %s)""",
                [check_id, name, path.read_bytes(), key, Jsonb(saved[key]["answer"])],
            )
        add_event(db, check_id, "uploaded", note=SAMPLE_NOTE)
