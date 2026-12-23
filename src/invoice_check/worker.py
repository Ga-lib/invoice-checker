"""Reads and checks waiting invoices, one at a time, in a background thread.

The queue is the checks table, so nothing is lost when the server restarts.
"""

import json
import logging
import re
import threading
import time
from collections.abc import Callable

from psycopg.types.json import Jsonb

from .database import CHECK_LOCK, add_event
from .models import DeliveryNote, Invoice, Issue, IssueCode, PurchaseOrder
from .reader import (
    DailyLimit,
    Document,
    ReadError,
    question,
    request_id,
    to_document,
)
from .rules import check_invoice

log = logging.getLogger("invoice_check")
KINDS = {"order": PurchaseOrder, "delivery": DeliveryNote, "invoice": Invoice}
REJECTED = re.compile(r"\b(?:rejected|damaged|refused)\b", re.IGNORECASE)
PAPERS = {"order": "purchase order", "delivery": "delivery note", "invoice": "bill"}
RETRY_SECONDS = (30, 120)  # after the last one, a person takes over
LOCK_MINUTES = 10
Ask = Callable[[dict], dict]


class Worker(threading.Thread):
    def __init__(self, pool, ask: Ask | None) -> None:
        super().__init__(daemon=True, name="worker")
        self._pool, self._ask = pool, ask
        self._wake, self._stopping = threading.Event(), False

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        self.join(timeout=5)

    def run(self) -> None:
        while not self._stopping:
            self._wake.clear()
            try:
                while not self._stopping and run_next(self._pool, self._ask):
                    pass
                # Sleep until there is work. Asking all the time would keep a free
                # database awake and use up its monthly hours.
                self._wake.wait(seconds_to_next(self._pool))
            except Exception:
                log.exception("worker problem")
                self._wake.wait(30)


def seconds_to_next(pool) -> float | None:
    with pool.connection() as db:
        row = db.execute(
            """SELECT extract(epoch FROM min(
                   CASE status WHEN 'queued' THEN run_after ELSE locked_until END) - now()) AS s
               FROM checks WHERE status IN ('queued', 'reading')"""
        ).fetchone()
    return None if row["s"] is None else max(0.5, float(row["s"]))


def run_next(pool, ask: Ask | None) -> bool:
    """Do one waiting check. Return False when nothing is ready."""
    with pool.connection() as db:
        job = db.execute(
            """UPDATE checks SET status = 'reading', attempts = attempts + 1,
                   locked_until = now() + make_interval(mins => %s)
               WHERE id = (
                   SELECT id FROM checks
                   WHERE (status = 'queued' AND run_after <= now())
                      OR (status = 'reading' AND locked_until < now())
                   ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING id, attempts""",
            [LOCK_MINUTES],
        ).fetchone()
    if not job:
        return False
    started = time.monotonic()
    try:
        outcome = _read_and_check(pool, ask, job)
    except DailyLimit as error:
        # Not the invoice's fault, so this try does not count.
        outcome = _wait(pool, job, "The free AI limit is used up.", error.seconds, free=True)
    except Exception as error:
        if not isinstance(error, ReadError):
            log.exception("check %s failed", job["id"])
        outcome = _retry_or_review(pool, job, str(error) or type(error).__name__)
    ms = round(1000 * (time.monotonic() - started))
    log.info(json.dumps({"event": "check", "id": job["id"], "outcome": outcome, "ms": ms}))
    return True


def _read_and_check(pool, ask: Ask | None, job: dict) -> str:
    with pool.connection() as db:
        rows = db.execute(
            "SELECT kind, content, answer FROM documents WHERE check_id = %s", [job["id"]]
        ).fetchall()
    documents, pictures, rejected = {}, [], False
    for row in rows:
        kind = KINDS[row["kind"]]
        body, text = question(kind, row["content"])
        if text is None:
            pictures.append(row["kind"])
        elif row["kind"] == "delivery":
            rejected = bool(REJECTED.search(text))
        answer = row["answer"]
        if answer is None:
            answer = _read(pool, ask, job["id"], row["kind"], body)
        documents[row["kind"]] = to_document(kind, answer, text)
    return _finish(pool, job, documents, pictures, rejected)


def _read(pool, ask: Ask | None, check_id: int, kind: str, body: dict) -> dict:
    """Ask the model, or use the saved answer for the same text. Save it at once."""
    key = request_id(body)
    with pool.connection() as db:
        known = db.execute(
            "SELECT answer FROM documents WHERE request_id = %s AND answer IS NOT NULL LIMIT 1",
            [key],
        ).fetchone()
    if known:
        reply, ms = {"answer": known["answer"], "input_tokens": 0, "output_tokens": 0}, None
    elif ask is None:
        raise ReadError("AI reading is not set up.")
    else:
        started = time.monotonic()
        reply = ask(body)
        ms = round(1000 * (time.monotonic() - started))
    with pool.connection() as db:
        db.execute(
            """UPDATE documents SET request_id = %s, answer = %s, input_tokens = %s,
                   output_tokens = %s, read_ms = %s WHERE check_id = %s AND kind = %s""",
            [
                key,
                Jsonb(reply["answer"]),
                reply["input_tokens"],
                reply["output_tokens"],
                ms,
                check_id,
                kind,
            ],
        )
    return reply["answer"]


def _finish(pool, job: dict, documents: dict, pictures: list[str], rejected: bool) -> str:
    with pool.connection() as db:
        # One at a time, so two copies of a bill cannot both miss each other.
        db.execute("SELECT pg_advisory_xact_lock(%s)", [CHECK_LOCK])
        earlier = [
            _load(Invoice, row["fields"])
            for row in db.execute(
                """SELECT d.fields FROM documents d JOIN checks c ON c.id = d.check_id
                   WHERE d.kind = 'invoice' AND d.fields IS NOT NULL
                     AND c.id <> %s AND c.status <> 'rejected'
                     AND c.sample = (SELECT sample FROM checks WHERE id = %s) ORDER BY c.id""",
                [job["id"], job["id"]],
            )
        ]
        issues = find_issues(documents, earlier, pictures)
        if rejected:
            # The number that arrived is then not the number to pay for.
            message = "The delivery note speaks of damaged or rejected goods. Compare the numbers"
            issues.append(Issue(code=IssueCode.OVER_DELIVERED, message=message))
        status = "needs_review" if issues else "passed"
        if not _close(db, job, status, issues):
            return "taken over"
        for kind, document in documents.items():
            db.execute(
                "UPDATE documents SET fields = %s, scanned = %s WHERE check_id = %s AND kind = %s",
                [Jsonb(document.model_dump(mode="json")), kind in pictures, job["id"], kind],
            )
    return status


def find_issues(documents: dict, earlier: list[Invoice], pictures: list[str]) -> list[Issue]:
    result = check_invoice(documents["invoice"], documents["order"], documents["delivery"], earlier)
    issues = list(result.issues)
    if pictures:
        # Values from a picture cannot be looked up in the text, so they never pass alone.
        names = ", ".join(PAPERS[kind] for kind in pictures)
        message = f"Read from a picture: {names}. Compare the values with the paper"
        issues.append(Issue(code=IssueCode.FROM_PICTURE, message=message))
    return issues


def correct(db, check_id: int, kind: str, document: Document) -> bool:
    """Save values fixed by a person and check again. The person still has to decide."""
    db.execute("SELECT pg_advisory_xact_lock(%s)", [CHECK_LOCK])
    check = db.execute(
        """SELECT finished_at, sample FROM checks
           WHERE id = %s AND status = 'needs_review' FOR UPDATE""",
        [check_id],
    ).fetchone()
    if not check:
        return False
    db.execute(
        "UPDATE documents SET fields = %s WHERE check_id = %s AND kind = %s",
        [Jsonb(document.model_dump(mode="json")), check_id, kind],
    )
    rows = db.execute(
        "SELECT kind, fields, scanned FROM documents WHERE check_id = %s", [check_id]
    ).fetchall()
    if any(row["fields"] is None for row in rows):
        return True  # The other papers were never read. The old issue stays.
    documents = {row["kind"]: _load(KINDS[row["kind"]], row["fields"]) for row in rows}
    # Later bills count only if they were cleared. A later copy is the copy, not this one.
    earlier = [
        _load(Invoice, row["fields"])
        for row in db.execute(
            """SELECT d.fields FROM documents d JOIN checks c ON c.id = d.check_id
               WHERE d.kind = 'invoice' AND d.fields IS NOT NULL AND c.id <> %s
                 AND (c.status IN ('passed', 'approved')
                      OR (c.status = 'needs_review' AND c.finished_at < %s))
                 AND c.sample = %s ORDER BY c.id""",
            [check_id, check["finished_at"], check["sample"]],
        )
    ]
    pictures = [row["kind"] for row in rows if row["scanned"]]
    issues = [i.model_dump(mode="json") for i in find_issues(documents, earlier, pictures)]
    db.execute("UPDATE checks SET issues = %s WHERE id = %s", [Jsonb(issues), check_id])
    return True


def _load(kind: type[Document], fields: dict) -> Document:
    return kind.model_validate_json(json.dumps(fields))


def _close(db, job: dict, status: str, issues) -> bool:
    """Save the result, unless another worker took over this check."""
    done = db.execute(
        """UPDATE checks SET status = %s, issues = %s, finished_at = now(), locked_until = NULL,
               last_error = NULL
           WHERE id = %s AND status = 'reading' AND attempts = %s RETURNING id""",
        [status, Jsonb([i.model_dump(mode="json") for i in issues]), job["id"], job["attempts"]],
    ).fetchone()
    if done:
        add_event(db, job["id"], status)
    return bool(done)


def _wait(pool, job: dict, reason: str, seconds: int, free: bool = False) -> str:
    with pool.connection() as db:
        db.execute(
            """UPDATE checks SET status = 'queued', locked_until = NULL, last_error = %s,
                   run_after = now() + make_interval(secs => %s), attempts = attempts - %s
               WHERE id = %s AND status = 'reading' AND attempts = %s""",
            [reason, seconds, int(free), job["id"], job["attempts"]],
        )
    return "waiting"


def _retry_or_review(pool, job: dict, reason: str) -> str:
    if job["attempts"] <= len(RETRY_SECONDS):
        return _wait(pool, job, reason[:500], RETRY_SECONDS[job["attempts"] - 1])
    issue = Issue(
        code=IssueCode.UNREADABLE, message=f"The documents could not be read. {reason[:200]}"
    )
    with pool.connection() as db:
        _close(db, job, "needs_review", [issue])
    return "needs_review"
