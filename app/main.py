import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.arxiv import ArxivUnavailable, search_arxiv
from app.config import Settings, configure_logging
from app.database import (
    find_related,
    get_library,
    get_paper,
    initialize_database,
    remove_from_library,
    UnknownSamplePaper,
    save_paper,
    search_samples,
)
from app.models import (
    LibraryResponse,
    LibrarySaveResponse,
    Paper,
    PaperSave,
    PaperSearchResponse,
)

logger = logging.getLogger(__name__)
SEARCH_CATEGORIES = {
    "Computer Vision",
    "Machine Learning",
    "Natural Language Processing",
    "Robotics",
    "Statistics",
    "Research",
    "cs.CV",
    "cs.LG",
    "cs.CL",
    "cs.AI",
    "cs.RO",
    "stat.ML",
}
ArxivSearcher = Callable[..., tuple[list[Paper], int]]


def create_app(
    settings: Settings | None = None,
    database_path: Path | None = None,
    arxiv_searcher: ArxivSearcher | None = None,
) -> FastAPI:
    configured = settings or Settings.from_environment()
    if database_path is not None:
        configured = Settings(
            database_path=database_path,
            log_level=configured.log_level,
            arxiv_enabled=configured.arxiv_enabled,
        )
    configure_logging(configured.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        initialize_database(configured.database_path)
        logger.info("ResearchLens ready; database=%s", configured.database_path)
        yield

    application = FastAPI(
        title="ResearchLens API",
        description=(
            "Search research-paper metadata from clearly labeled local sample data "
            "or the public arXiv API, inspect transparent demo summaries, and save "
            "papers to an anonymous personal reading list."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.settings = configured
    application.state.arxiv_searcher = arxiv_searcher or search_arxiv

    static_dir = Path(__file__).parent / "static"
    application.mount("/static", StaticFiles(directory=static_dir), name="static")

    @application.middleware("http")
    async def request_logging(request: Request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error: %s %s", request.method, request.url.path)
            raise
        duration_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "%s %s %s %.1fms",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    @application.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(Path(__file__).parent / "templates" / "index.html")

    @application.get("/api/health", tags=["System"])
    def health() -> dict[str, str]:
        """Report service readiness and the active local analysis mode."""
        return {"status": "ok", "analysis_mode": "transparent demo heuristics"}

    @application.get("/api/papers", response_model=PaperSearchResponse, tags=["Papers"])
    def list_papers(
        request: Request,
        q: str = Query(default="", max_length=160, description="Words to search in titles, authors, or abstracts."),
        category: str | None = Query(default=None, max_length=40),
        year_from: int | None = Query(default=None, ge=1900, le=2100),
        year_to: int | None = Query(default=None, ge=1900, le=2100),
        sort: Literal["relevance", "newest"] = "relevance",
        page: int = Query(default=1, ge=1, le=10000),
        page_size: int = Query(default=12, ge=1, le=30),
        source: Literal["demo", "arxiv"] = "demo",
    ) -> PaperSearchResponse:
        """Search demo records or public arXiv metadata with optional filters."""
        if category and category not in SEARCH_CATEGORIES:
            raise HTTPException(status_code=422, detail="Choose a supported research category.")
        if year_from is not None and year_to is not None and year_from > year_to:
            raise HTTPException(status_code=422, detail="year_from must be earlier than or equal to year_to.")

        if source == "demo":
            items, total = search_samples(
                configured.database_path,
                q.strip(),
                category,
                year_from,
                year_to,
                sort,
                page,
                page_size,
            )
            notice = (
                "SAMPLE DATA: these illustrative records are fictional, not citations. "
                "Summaries and keywords use transparent demo heuristics, not AI."
            )
        else:
            if not configured.arxiv_enabled:
                raise HTTPException(status_code=503, detail="arXiv search is disabled by configuration.")
            searcher: ArxivSearcher = request.app.state.arxiv_searcher
            try:
                items, total = searcher(
                    q.strip(), category, year_from, year_to, sort, page, page_size
                )
            except ArxivUnavailable as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            notice = (
                "Metadata from the arXiv public API. Summaries and keywords are "
                "transparent demo heuristics, not AI-generated."
            )

        return PaperSearchResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            source=source,
            notice=notice,
        )

    @application.get("/api/papers/related", response_model=list[Paper], tags=["Papers"])
    def related_papers(
        paper_id: str = Query(min_length=1, max_length=120),
    ) -> list[Paper]:
        """Suggest related locally available papers by category and keyword overlap."""
        paper = get_paper(configured.database_path, paper_id)
        if paper is None:
            raise HTTPException(status_code=404, detail="Save or search for this paper first.")
        return find_related(configured.database_path, paper)

    @application.post("/api/papers/related", response_model=list[Paper], tags=["Papers"])
    def related_to_paper(paper: PaperSave) -> list[Paper]:
        """Find related records for a search result without saving it first."""
        target = Paper(
            **paper.model_dump(mode="json"),
            summary="",
            keywords=[],
            analysis_label="",
            is_sample_data=paper.source == "sample",
        )
        return find_related(configured.database_path, target)

    @application.get("/api/library", response_model=LibraryResponse, tags=["Reading list"])
    def read_library(
        reader_id: UUID = Header(alias="X-Reader-ID", description="Anonymous browser UUID; not an authentication credential."),
    ) -> LibraryResponse:
        """List papers saved by this browser's anonymous reader UUID."""
        items = get_library(configured.database_path, reader_id)
        return LibraryResponse(items=items, total=len(items))

    @application.put("/api/library", response_model=LibrarySaveResponse, tags=["Reading list"])
    def add_to_library(
        paper: PaperSave,
        reader_id: UUID = Header(alias="X-Reader-ID", description="Anonymous browser UUID; not an authentication credential."),
    ) -> LibrarySaveResponse:
        """Save paper metadata and add the paper to this browser's reading list."""
        try:
            save_paper(configured.database_path, reader_id, paper)
        except UnknownSamplePaper as exc:
            raise HTTPException(status_code=404, detail="That sample paper does not exist.") from exc
        return LibrarySaveResponse(
            saved=True,
            paper_id=paper.id,
            message="Paper saved to this browser's reading list.",
        )

    @application.delete("/api/library", status_code=204, tags=["Reading list"])
    def delete_from_library(
        paper_id: str = Query(min_length=1, max_length=120),
        reader_id: UUID = Header(alias="X-Reader-ID", description="Anonymous browser UUID; not an authentication credential."),
    ) -> Response:
        """Remove a paper from this browser's reading list."""
        remove_from_library(configured.database_path, reader_id, paper_id)
        return Response(status_code=204)

    return application


app = create_app()
