"""Passwords, sessions and roles."""

import hashlib
import hmac
import secrets

ROLES = ("viewer", "reviewer", "admin")
SESSION_HOURS = 12
MAX_FAILURES, FAILURE_MINUTES = 5, 15
MIN_PASSWORD = 12
_COST = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


class TooManyFailures(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_COST).hex()}"


def check_password(password: str, stored: str | None) -> bool:
    # An unknown user takes the same time as a wrong password.
    salt, digest = (stored or _UNKNOWN).split("$")
    found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_COST).hex()
    return hmac.compare_digest(found, digest) and stored is not None


_UNKNOWN = hash_password(secrets.token_hex())


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def log_in(pool, email: str, password: str) -> str | None:
    """Return a session token, or None when the email or password is wrong."""
    email = email.strip().lower()
    with pool.connection() as db:
        db.execute(
            "DELETE FROM login_failures WHERE at < now() - make_interval(mins => %s)",
            [FAILURE_MINUTES],
        )
        failures = db.execute(
            "SELECT count(*) AS n FROM login_failures WHERE email = %s", [email]
        ).fetchone()["n"]
        if failures >= MAX_FAILURES:
            raise TooManyFailures
        user = db.execute(
            "SELECT id, password_hash FROM users WHERE email = %s AND active", [email]
        ).fetchone()
        if not check_password(password, user and user["password_hash"]):
            db.execute("INSERT INTO login_failures (email) VALUES (%s)", [email])
            return None
        db.execute("DELETE FROM login_failures WHERE email = %s", [email])
        return start_session(db, user["id"])


def start_session(db, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires_at < now()")
    db.execute(
        "INSERT INTO sessions VALUES (%s, %s, now() + make_interval(hours => %s))",
        [_hash_token(token), user_id, SESSION_HOURS],
    )
    return token


def user_for(pool, token: str | None) -> dict | None:
    if not token:
        return None
    with pool.connection() as db:
        return db.execute(
            """SELECT u.id, u.email, u.name, u.role,
                   u.password_hash IS NULL AS visitor
               FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = %s AND s.expires_at > now() AND u.active""",
            [_hash_token(token)],
        ).fetchone()


def log_out(pool, token: str) -> None:
    with pool.connection() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = %s", [_hash_token(token)])


def change_password(pool, user: dict, old: str, new: str) -> str | None:
    """Return a new session token, or None when the old password is wrong.

    The old password is checked like a sign-in, so guessing is limited here too.
    """
    if not log_in(pool, user["email"], old):
        return None
    with pool.connection() as db:
        set_password(db, user["id"], new)
        return start_session(db, user["id"])


def set_password(db, user_id: int, password: str) -> bool:
    """Every open session of the user ends."""
    done = db.execute(
        """UPDATE users SET password_hash = %s
           WHERE id = %s AND password_hash IS NOT NULL RETURNING id""",
        [hash_password(password), user_id],
    ).fetchone()
    db.execute("DELETE FROM sessions WHERE user_id = %s", [user_id])
    return bool(done)
