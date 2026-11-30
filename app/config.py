from dataclasses import dataclass
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_path: Path
    log_level: str
    arxiv_enabled: bool

    @classmethod
    def from_environment(cls) -> "Settings":
        database_path = Path(os.getenv("DATABASE_PATH", "data/researchlens.sqlite3"))
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path

        log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be a standard Python logging level.")

        arxiv_value = os.getenv("ARXIV_ENABLED", "true").strip().lower()
        if arxiv_value not in {"true", "false", "1", "0", "yes", "no"}:
            raise ValueError("ARXIV_ENABLED must be true or false.")

        return cls(
            database_path=database_path,
            log_level=log_level,
            arxiv_enabled=arxiv_value in {"true", "1", "yes"},
        )


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
