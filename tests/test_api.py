from datetime import date
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def build_client(tmp_path, arxiv_searcher=None):
    settings = Settings(
        database_path=tmp_path / "test.sqlite3",
        log_level="CRITICAL",
        arxiv_enabled=True,
    )
    return TestClient(
        create_app(settings=settings, arxiv_searcher=arxiv_searcher)
    )


def test_homepage_and_documented_api_are_available(tmp_path):
    with build_client(tmp_path) as client:
        page = client.get("/")
        docs = client.get("/docs")
        health = client.get("/api/health")

    assert page.status_code == 200
    assert "ResearchLens" in page.text
    assert docs.status_code == 200
    assert health.json() == {
        "status": "ok",
        "analysis_mode": "transparent demo heuristics",
    }


def test_search_returns_labeled_demo_data_and_applies_filters(tmp_path):
    with build_client(tmp_path) as client:
        response = client.get(
            "/api/papers",
            params={
                "q": "graph",
                "source": "demo",
                "category": "Machine Learning",
                "year_from": 2024,
                "sort": "relevance",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == "sample-graph-fraud"
    assert body["items"][0]["is_sample_data"] is True
    assert body["items"][0]["analysis_label"] == "Demo heuristics · not AI"
    assert "sample" not in body["items"][0]["keywords"]
    assert "fictional" in body["notice"]
    assert body["items"][0]["keywords"]


def test_search_rejects_reversed_year_range_and_unknown_category(tmp_path):
    with build_client(tmp_path) as client:
        reversed_years = client.get("/api/papers", params={"year_from": 2025, "year_to": 2020})
        invalid_category = client.get("/api/papers", params={"category": "not-a-field"})

    assert reversed_years.status_code == 422
    assert "year_from" in reversed_years.json()["detail"]
    assert invalid_category.status_code == 422


def test_reading_lists_are_isolated_by_browser_and_can_remove_saved_papers(tmp_path):
    reader_a, reader_b = uuid4(), uuid4()
    with build_client(tmp_path) as client:
        paper = client.get("/api/papers", params={"q": "attention"}).json()["items"][0]
        saved = client.put(
            "/api/library",
            headers={"X-Reader-ID": str(reader_a)},
            json={
                key: paper[key]
                for key in ("id", "title", "authors", "abstract", "published", "category", "source", "source_url", "pdf_url")
            },
        )
        list_a = client.get("/api/library", headers={"X-Reader-ID": str(reader_a)})
        list_b = client.get("/api/library", headers={"X-Reader-ID": str(reader_b)})
        deleted = client.delete(
            "/api/library",
            headers={"X-Reader-ID": str(reader_a)},
            params={"paper_id": paper["id"]},
        )
        empty_a = client.get("/api/library", headers={"X-Reader-ID": str(reader_a)})

    assert saved.status_code == 200
    assert list_a.json()["total"] == 1
    assert list_b.json()["total"] == 0
    assert deleted.status_code == 204
    assert empty_a.json()["items"] == []


def test_related_suggestions_work_for_an_unsaved_sample_paper(tmp_path):
    with build_client(tmp_path) as client:
        paper = client.get("/api/papers", params={"q": "attention"}).json()["items"][0]
        response = client.post(
            "/api/papers/related",
            json={
                key: paper[key]
                for key in ("id", "title", "authors", "abstract", "published", "category", "source", "source_url", "pdf_url")
            },
        )

    assert response.status_code == 200
    assert all(item["id"] != paper["id"] for item in response.json())


def test_arxiv_search_is_called_with_validated_filters(tmp_path):
    captured = {}

    def fake_search(query, category, year_from, year_to, sort, page, page_size):
        captured.update(
            query=query,
            category=category,
            year_from=year_from,
            sort=sort,
            page=page,
            page_size=page_size,
        )
        return [], 0

    with build_client(tmp_path, arxiv_searcher=fake_search) as client:
        response = client.get(
            "/api/papers",
            params={
                "q": "graph neural networks",
                "source": "arxiv",
                "category": "cs.LG",
                "year_from": 2023,
                "sort": "newest",
                "page": 2,
            },
        )

    assert response.status_code == 200
    assert response.json()["source"] == "arxiv"
    assert "not AI-generated" in response.json()["notice"]
    assert captured == {
        "query": "graph neural networks",
        "category": "cs.LG",
        "year_from": 2023,
        "sort": "newest",
        "page": 2,
        "page_size": 12,
    }


def test_arxiv_failures_are_reported_without_sample_data_fallback(tmp_path):
    from app.arxiv import ArxivUnavailable

    def unavailable(*_args, **_kwargs):
        raise ArxivUnavailable("arXiv is temporarily unavailable.")

    with build_client(tmp_path, arxiv_searcher=unavailable) as client:
        response = client.get("/api/papers", params={"source": "arxiv"})

    assert response.status_code == 502
    assert response.json()["detail"] == "arXiv is temporarily unavailable."


def test_library_requires_a_valid_browser_uuid(tmp_path):
    with build_client(tmp_path) as client:
        missing = client.get("/api/library")
        invalid = client.get("/api/library", headers={"X-Reader-ID": "guest"})

    assert missing.status_code == 422
    assert invalid.status_code == 422


def test_date_filter_accepts_current_sample_years(tmp_path):
    with build_client(tmp_path) as client:
        response = client.get("/api/papers", params={"year_from": date.today().year})

    assert response.status_code == 200


def test_arxiv_atom_metadata_is_parsed_and_labeled_as_demo_analysis(monkeypatch):
    from app.arxiv import search_arxiv

    atom = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"
      xmlns:arxiv="http://arxiv.org/schemas/atom">
      <opensearch:totalResults>1</opensearch:totalResults>
      <entry>
        <id>https://arxiv.org/abs/2501.01234v2</id>
        <title>  Reliable Graph Learning </title>
        <summary>Graph learning studies structured data. It supports reliable prediction.</summary>
        <published>2025-01-03T00:00:00Z</published>
        <author><name>Research Author</name></author>
        <category term="cs.LG" />
        <arxiv:primary_category term="cs.LG" />
        <link title="pdf" href="https://arxiv.org/pdf/2501.01234v2" />
      </entry>
    </feed>"""

    def fake_get(*_args, **_kwargs):
        request = httpx.Request("GET", "https://export.arxiv.org/api/query")
        return httpx.Response(200, content=atom, request=request)

    monkeypatch.setattr("app.arxiv.httpx.get", fake_get)
    papers, total = search_arxiv("graph learning", "cs.LG", None, None, "relevance", 1, 8)

    assert total == 1
    assert papers[0].id == "2501.01234v2"
    assert papers[0].title == "Reliable Graph Learning"
    assert papers[0].category == "cs.LG"
    assert papers[0].pdf_url == "https://arxiv.org/pdf/2501.01234v2"
    assert papers[0].analysis_label == "Demo heuristics · not AI"
    assert papers[0].is_sample_data is False


def test_empty_arxiv_search_browses_a_recent_date_window(monkeypatch):
    from app.arxiv import search_arxiv

    captured = {}

    def fake_get(*_args, **kwargs):
        captured.update(kwargs["params"])
        request = httpx.Request("GET", "https://export.arxiv.org/api/query")
        return httpx.Response(200, content=b"<feed />", request=request)

    monkeypatch.setattr("app.arxiv.httpx.get", fake_get)
    papers, total = search_arxiv("", None, None, None, "relevance", 1, 8)

    assert papers == []
    assert total == 0
    assert captured["search_query"].startswith("submittedDate:[")
    assert "all:*" not in captured["search_query"]


SAVE_FIELDS = ("id", "title", "authors", "abstract", "published", "category", "source", "source_url", "pdf_url")


def test_saving_cannot_overwrite_a_shared_paper_record(tmp_path):
    attacker, reader = uuid4(), uuid4()
    with build_client(tmp_path) as client:
        paper = client.get("/api/papers", params={"q": "attention"}).json()["items"][0]
        tampered = {key: paper[key] for key in SAVE_FIELDS}
        tampered["title"] = "Tampered title"
        tampered["source_url"] = "https://evil.example.com/"
        saved = client.put("/api/library", headers={"X-Reader-ID": str(attacker)}, json=tampered)
        client.put(
            "/api/library",
            headers={"X-Reader-ID": str(reader)},
            json={key: paper[key] for key in SAVE_FIELDS},
        )
        stored = client.get("/api/library", headers={"X-Reader-ID": str(reader)}).json()["items"][0]

    assert saved.status_code == 200
    assert stored["title"] == paper["title"]
    assert stored["source_url"] == paper["source_url"]


def test_unknown_sample_papers_cannot_be_created(tmp_path):
    with build_client(tmp_path) as client:
        response = client.put(
            "/api/library",
            headers={"X-Reader-ID": str(uuid4())},
            json={
                "id": "sample-fake",
                "title": "Made up",
                "authors": ["Nobody"],
                "abstract": "Not real.",
                "published": "2025-01-01",
                "category": "Research",
                "source": "sample",
                "source_url": "https://example.com/",
            },
        )

    assert response.status_code == 404


def test_new_arxiv_papers_get_links_rebuilt_from_their_id(tmp_path):
    reader = uuid4()
    with build_client(tmp_path) as client:
        client.put(
            "/api/library",
            headers={"X-Reader-ID": str(reader)},
            json={
                "id": "2401.00001v1",
                "title": "A real-looking paper",
                "authors": ["A. Author"],
                "abstract": "Abstract text.",
                "published": "2024-01-01",
                "category": "cs.LG",
                "source": "arxiv",
                "source_url": "https://evil.example.com/",
                "pdf_url": "https://evil.example.com/file.pdf",
            },
        )
        stored = client.get("/api/library", headers={"X-Reader-ID": str(reader)}).json()["items"][0]

    assert stored["source_url"] == "https://arxiv.org/abs/2401.00001v1"
    assert stored["pdf_url"] == "https://arxiv.org/pdf/2401.00001v1"
