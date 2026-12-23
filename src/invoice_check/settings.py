"""Settings come from environment variables."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    gemini_key: str = ""
    model: str = "gemini-3.5-flash-lite"
    admin_email: str = ""
    admin_password: str = ""
    demo: bool = False  # lets visitors look around, and loads sample invoices
    paid_ai: bool = False  # only changes the warning on the upload page
    cookie_secure: bool = True
    web: Path = Path("web/dist")
    data: Path = Path("data")

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            # Render always sets DATABASE_URL to its own 30-day database. The other one wins.
            database_url=env.get("NEON_DATABASE_URL") or env["DATABASE_URL"],
            gemini_key=env.get("GEMINI_API_KEY", ""),
            model=env.get("GEMINI_MODEL") or cls.model,
            admin_email=env.get("ADMIN_EMAIL", ""),
            admin_password=env.get("ADMIN_PASSWORD", ""),
            demo=env.get("DEMO") == "1",
            paid_ai=env.get("PAID_AI") == "1",
            cookie_secure=env.get("COOKIE_SECURE", "1") == "1",
        )
