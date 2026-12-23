from importlib.resources import files

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SETUP_LOCK, CHECK_LOCK = 1, 2


def connect(url: str) -> ConnectionPool:
    """Open a pool and create missing tables.

    Free databases sleep when idle, so each connection is tested before use.
    """
    pool = ConnectionPool(
        url,
        min_size=0,
        max_size=8,
        timeout=30,
        kwargs={"row_factory": dict_row},
        check=ConnectionPool.check_connection,
        open=True,
    )
    with pool.connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", [SETUP_LOCK])
        db.execute(files(__package__).joinpath("schema.sql").read_text())
    return pool


def add_event(db, check_id: int, action: str, user_id: int | None = None, note: str = "") -> None:
    db.execute(
        "INSERT INTO events (check_id, user_id, action, note) VALUES (%s, %s, %s, %s)",
        [check_id, user_id, action, note],
    )
