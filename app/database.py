import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from uuid import UUID

from app.analysis import enrich_paper, extract_keywords
from app.models import Paper, PaperSave


@contextmanager
def connect(database_path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS papers (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                authors_json TEXT NOT NULL,
                abstract TEXT NOT NULL,
                published TEXT NOT NULL,
                category TEXT NOT NULL,
                source TEXT NOT NULL CHECK (source IN ('sample', 'arxiv')),
                source_url TEXT NOT NULL,
                pdf_url TEXT,
                is_sample_data INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS reading_list (
                reader_id TEXT NOT NULL,
                paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (reader_id, paper_id)
            );
            CREATE INDEX IF NOT EXISTS idx_papers_published ON papers(published DESC);
            CREATE INDEX IF NOT EXISTS idx_reading_list_reader ON reading_list(reader_id);
            """
        )

        sample_path = Path(__file__).with_name("sample_data.json")
        samples = json.loads(sample_path.read_text(encoding="utf-8"))["papers"]
        connection.executemany(
            """
            INSERT OR IGNORE INTO papers
                (id, title, authors_json, abstract, published, category, source,
                 source_url, pdf_url, is_sample_data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            [
                (
                    paper["id"],
                    paper["title"],
                    json.dumps(paper["authors"]),
                    paper["abstract"],
                    paper["published"],
                    paper["category"],
                    paper["source"],
                    paper["source_url"],
                    paper["pdf_url"],
                )
                for paper in samples
            ],
        )


def _paper_from_row(row: sqlite3.Row) -> Paper:
    paper = Paper(
        id=row["id"],
        title=row["title"],
        authors=json.loads(row["authors_json"]),
        abstract=row["abstract"],
        published=row["published"],
        category=row["category"],
        source=row["source"],
        source_url=row["source_url"],
        pdf_url=row["pdf_url"],
        summary="",
        keywords=[],
        analysis_label="",
        is_sample_data=bool(row["is_sample_data"]),
    )
    return enrich_paper(paper)


def _like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_samples(
    database_path: Path,
    query: str,
    category: str | None,
    year_from: int | None,
    year_to: int | None,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[Paper], int]:
    clauses = ["source = 'sample'"]
    values: list[object] = []
    search_pattern = _like_pattern(query)
    if query:
        clauses.append("(title LIKE ? ESCAPE '\\' OR abstract LIKE ? ESCAPE '\\' OR authors_json LIKE ? ESCAPE '\\')")
        values.extend([search_pattern] * 3)
    if category:
        clauses.append("category = ?")
        values.append(category)
    if year_from is not None:
        clauses.append("CAST(substr(published, 1, 4) AS INTEGER) >= ?")
        values.append(year_from)
    if year_to is not None:
        clauses.append("CAST(substr(published, 1, 4) AS INTEGER) <= ?")
        values.append(year_to)

    where_clause = " AND ".join(clauses)
    if sort == "relevance" and query:
        order_clause = "CASE WHEN title LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END, published DESC"
        order_values: list[object] = [search_pattern]
    else:
        order_clause = "published DESC, title COLLATE NOCASE"
        order_values = []

    with connect(database_path) as connection:
        total = connection.execute(
            f"SELECT COUNT(*) FROM papers WHERE {where_clause}", values
        ).fetchone()[0]
        rows = connection.execute(
            f"SELECT * FROM papers WHERE {where_clause} ORDER BY {order_clause} LIMIT ? OFFSET ?",
            [*values, *order_values, page_size, (page - 1) * page_size],
        ).fetchall()
    return [_paper_from_row(row) for row in rows], total


def get_library(database_path: Path, reader_id: UUID) -> list[Paper]:
    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT papers.* FROM papers
            JOIN reading_list ON reading_list.paper_id = papers.id
            WHERE reading_list.reader_id = ?
            ORDER BY reading_list.added_at DESC, papers.title COLLATE NOCASE
            """,
            (str(reader_id),),
        ).fetchall()
    return [_paper_from_row(row) for row in rows]


def get_paper(database_path: Path, paper_id: str) -> Paper | None:
    with connect(database_path) as connection:
        row = connection.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    return _paper_from_row(row) if row is not None else None


class UnknownSamplePaper(Exception):
    """A client tried to save a sample record that does not exist locally."""


def save_paper(database_path: Path, reader_id: UUID, payload: PaperSave) -> None:
    """Add a paper to a reader's list without letting clients rewrite shared records.

    Existing papers are never updated from client input. A new arXiv paper is
    stored once, with its links rebuilt from the arXiv ID so a client cannot
    point other readers to an arbitrary URL. Sample papers must already exist.
    """
    paper = payload.model_dump(mode="json")
    with connect(database_path) as connection:
        exists = connection.execute(
            "SELECT 1 FROM papers WHERE id = ?", (paper["id"],)
        ).fetchone()
        if exists is None:
            if paper["source"] != "arxiv":
                raise UnknownSamplePaper(paper["id"])
            connection.execute(
                """
                INSERT INTO papers
                    (id, title, authors_json, abstract, published, category, source,
                     source_url, pdf_url, is_sample_data)
                VALUES (?, ?, ?, ?, ?, ?, 'arxiv', ?, ?, 0)
                """,
                (
                    paper["id"],
                    paper["title"],
                    json.dumps(paper["authors"]),
                    paper["abstract"],
                    paper["published"],
                    paper["category"],
                    f"https://arxiv.org/abs/{paper['id']}",
                    f"https://arxiv.org/pdf/{paper['id']}",
                ),
            )
        connection.execute(
            "INSERT OR IGNORE INTO reading_list (reader_id, paper_id) VALUES (?, ?)",
            (str(reader_id), paper["id"]),
        )


def remove_from_library(database_path: Path, reader_id: UUID, paper_id: str) -> bool:
    with connect(database_path) as connection:
        result = connection.execute(
            "DELETE FROM reading_list WHERE reader_id = ? AND paper_id = ?",
            (str(reader_id), paper_id),
        )
    return result.rowcount > 0


def find_related(database_path: Path, paper: Paper, limit: int = 5) -> list[Paper]:
    target_words = set(extract_keywords(paper.title, paper.abstract, limit=12))
    with connect(database_path) as connection:
        rows = connection.execute(
            "SELECT * FROM papers WHERE id != ?", (paper.id,)
        ).fetchall()

    ranked: list[tuple[int, str, Paper]] = []
    for row in rows:
        candidate = _paper_from_row(row)
        candidate_words = set(extract_keywords(candidate.title, candidate.abstract, limit=12))
        shared = len(target_words & candidate_words)
        score = shared * 2 + int(candidate.category == paper.category)
        if score:
            ranked.append((score, candidate.published.isoformat(), candidate))
    ranked.sort(key=lambda result: (result[0], result[1]), reverse=True)
    return [candidate for _, _, candidate in ranked[:limit]]
