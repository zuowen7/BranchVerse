from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    cors_origins: tuple[str, ...]
    seed_demo: bool
    session_secret: str
    cookie_secure: bool


def load_settings() -> Settings:
    default_db = Path(__file__).resolve().parents[1] / "data" / "branchverse.db"
    database_path = Path(os.getenv("BRANCHVERSE_DB_PATH", str(default_db))).expanduser().resolve()
    raw_origins = os.getenv(
        "BRANCHVERSE_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())
    seed_demo = os.getenv("BRANCHVERSE_SEED_DEMO", "1").lower() not in {"0", "false", "no"}
    session_secret = os.getenv("BRANCHVERSE_SESSION_SECRET", "branchverse-dev-session-secret-change-me")
    cookie_secure = os.getenv("BRANCHVERSE_COOKIE_SECURE", "0").lower() in {"1", "true", "yes"}
    return Settings(
        database_path=database_path,
        cors_origins=origins,
        seed_demo=seed_demo,
        session_secret=session_secret,
        cookie_secure=cookie_secure,
    )
