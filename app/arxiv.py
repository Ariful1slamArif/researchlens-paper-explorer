import logging
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from app.analysis import enrich_paper
from app.models import Paper

logger = logging.getLogger(__name__)
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
OPEN_SEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
API_URL = "https://export.arxiv.org/api/query"


class ArxivUnavailable(Exception):
    """The public arXiv metadata service could not complete the request."""


def search_arxiv(
    query: str,
    category: str | None,
    year_from: int | None,
    year_to: int | None,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[Paper], int]:
    terms: list[str] = []
    if query:
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        terms.append(f'all:"{escaped}"')
    if category:
        terms.append(f"cat:{category}")
    if year_from is not None or year_to is not None or not query and not category:
        default_start_year = max(date.today().year - 5, 1991)
        start = f"{year_from or default_start_year}01010000"
        end = f"{year_to or date.today().year}12312359"
        terms.append(f"submittedDate:[{start} TO {end}]")
    search_query = " AND ".join(terms)
    try:
        response = httpx.get(
            API_URL,
            params={
                "search_query": search_query,
                "start": (page - 1) * page_size,
                "max_results": page_size,
                "sortBy": "submittedDate" if sort == "newest" else "relevance",
                "sortOrder": "descending",
            },
            headers={"User-Agent": "ResearchLens/1.0 (academic metadata browser)"},
            timeout=10,
        )
        response.raise_for_status()
        document = ET.fromstring(response.content)
    except (httpx.HTTPError, ET.ParseError) as exc:
        logger.warning("arXiv metadata request failed: %s", exc)
        raise ArxivUnavailable("arXiv is temporarily unavailable. Please try again later.") from exc

    total_node = document.find(f"{OPEN_SEARCH}totalResults")
    total = int(total_node.text or "0") if total_node is not None else 0
    papers: list[Paper] = []
    for entry in document.findall(f"{ATOM}entry"):
        identifier = entry.findtext(f"{ATOM}id", "")
        paper_id = identifier.rsplit("/abs/", 1)[-1]
        published_raw = entry.findtext(f"{ATOM}published", "")
        try:
            published = date.fromisoformat(published_raw[:10])
        except ValueError:
            logger.warning("Skipping arXiv result with invalid publication date: %s", paper_id)
            continue

        categories = [node.attrib["term"] for node in entry.findall(f"{ATOM}category") if "term" in node.attrib]
        primary = entry.find(f"{ARXIV}primary_category")
        category_name = primary.attrib.get("term", categories[0] if categories else "Research") if primary is not None else (categories[0] if categories else "Research")
        pdf_link = next(
            (
                link.attrib["href"]
                for link in entry.findall(f"{ATOM}link")
                if link.attrib.get("title") == "pdf"
            ),
            None,
        )
        abstract = " ".join(entry.findtext(f"{ATOM}summary", "").split())
        paper = Paper(
            id=paper_id,
            title=" ".join(entry.findtext(f"{ATOM}title", "Untitled paper").split()),
            authors=[
                author.findtext(f"{ATOM}name", "Unknown author")
                for author in entry.findall(f"{ATOM}author")
            ],
            abstract=abstract,
            published=published,
            category=category_name,
            source="arxiv",
            source_url=identifier,
            pdf_url=pdf_link,
            summary="",
            keywords=[],
            analysis_label="",
            is_sample_data=False,
        )
        papers.append(enrich_paper(paper))
    return papers, total
