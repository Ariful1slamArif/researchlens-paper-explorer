# ResearchLens — Research Paper Explorer

![Tests](https://github.com/Ariful1slamArif/researchlens-paper-explorer/actions/workflows/tests.yml/badge.svg)

ResearchLens is a small, full-stack paper-discovery app built to practice Python backend engineering and explore how AI/ML tools can support research reading. Search a clearly labeled sample collection or fetch real paper metadata from arXiv, inspect transparent summaries and keyword signals, discover related records, and keep a personal reading list.

> **Honest analysis notice:** ResearchLens does not call an AI model. Its brief summaries are extractive previews of the abstract, its keywords are selected with a small frequency-based heuristic, and related papers are ranked by category and keyword overlap. Every result labels this as **“Demo heuristics · not AI.”** The built-in papers are fictional sample records, not real citations. arXiv mode returns real metadata and abstracts, but the analysis remains demo-only.

## Screenshots

![ResearchLens paper discovery view, captured from the local demo](docs/screenshots/discovery.png)

![ResearchLens responsive mobile discovery view](docs/screenshots/mobile-layout.png)

These are genuine local captures of the fictional sample collection and its clearly labeled heuristic-analysis notice. They are not screenshots of a deployed service.

## Features

- Responsive research-desk interface with search, category/date filters, relevance/newest sorting, pagination, and a detail brief.
- Two explicit metadata sources:
  - **Sample collection:** eight fictional, labeled records; works offline and needs no account or key.
  - **arXiv:** public metadata API; no API key or paid service, but an internet connection is required.
- Transparent extractive summary, frequency-based keywords, and local category/keyword-overlap suggestions. These are educational heuristics, not generated analysis or research claims.
- SQLite persistence for saved paper metadata and browser-specific reading lists.
- Anonymous browser UUID is stored in local storage and sent as `X-Reader-ID`. It is a list partition key, **not authentication**.
- Validated FastAPI REST API with Swagger at `/docs`, ReDoc at `/redoc`, request logs, health check, and explicit upstream errors.
- Environment-based database, logging, and arXiv enablement configuration.
- Small Python dependency set; no model downloads, paid APIs, or external frontend assets.

## Architecture

```text
researchlens/
├── app/
│   ├── analysis.py          # labeled, deterministic demo heuristics
│   ├── arxiv.py             # free arXiv Atom API client
│   ├── config.py            # environment settings and logging
│   ├── database.py          # SQLite schema, seed, search, reading lists
│   ├── main.py              # FastAPI routes and application factory
│   ├── models.py            # validated API request/response models
│   ├── sample_data.json     # fictional sample records; clearly labeled
│   ├── static/              # responsive CSS and browser JavaScript
│   └── templates/index.html
├── tests/test_api.py
├── examples/search.http
├── docs/screenshots/
├── .env.example
├── .gitignore
├── render.yaml
└── requirements.txt
```

The browser UI and API are served by one FastAPI process. SQLite is initialized on startup, and the sample records are inserted idempotently. arXiv results are fetched live and are saved to SQLite only if a reader adds them to a list. No paper corpus is downloaded or mirrored.

## Run locally on Windows

Requires Python 3.10+ and an internet connection only if you choose arXiv mode.

In PowerShell, from the `researchlens` project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload
```

Open:

- App: http://127.0.0.1:8000
- Interactive Swagger: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health: http://127.0.0.1:8000/api/health

Stop with `Ctrl+C`. If PowerShell blocks virtual-environment activation, either use `.\.venv\Scripts\python.exe -m pip ...` and `.\.venv\Scripts\python.exe -m uvicorn ...`, or adjust the execution policy for your user according to your organization's guidance.

The default SQLite file is `data/researchlens.sqlite3` under the project folder. It is ignored by Git. To use another location, change `DATABASE_PATH` in `.env`. Set `ARXIV_ENABLED=false` to turn off external metadata requests. `LOG_LEVEL` accepts `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`.

## Run with Docker

Build the image and start a container:

```powershell
docker build -t researchlens-paper-explorer .
docker run -p 8000:8000 researchlens-paper-explorer
```

Then open http://localhost:8000 and the API docs at http://localhost:8000/docs. The health check is at http://localhost:8000/api/health.

The SQLite database is stored at `/app/data/researchlens.sqlite3` inside the container, so reading lists are lost when the container is removed. To keep them, mount a volume: `docker run -p 8000:8000 -v researchlens-data:/app/data researchlens-paper-explorer`.

## REST API

All responses and error details are JSON except the HTML home page. FastAPI generates the complete interactive schema at `/docs`.

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Readiness and demo-analysis mode |
| `GET` | `/api/papers` | Search `source=demo` or `source=arxiv`; supports `q`, `category`, `year_from`, `year_to`, `sort`, `page`, and `page_size` |
| `POST` | `/api/papers/related` | Suggest related records for a validated paper payload |
| `GET` | `/api/papers/related?paper_id=...` | Suggest related records for a paper already in SQLite |
| `GET` | `/api/library` | List this browser's saved papers |
| `PUT` | `/api/library` | Save paper metadata and add it to this browser's list |
| `DELETE` | `/api/library?paper_id=...` | Remove a paper from the list |

Reading-list routes require `X-Reader-ID: <UUID>`. The web UI creates and persists this anonymous UUID for the current browser. There are no accounts or access controls: this is a learning project, not a private or multi-user production service. Do not put confidential reading notes or private paper data in a public deployment.

Search example:

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/papers?q=transformer&source=arxiv&category=cs.LG&page_size=8"
```

See [`examples/search.http`](examples/search.http) for ready-to-use sample and arXiv requests.

### Data source limits

The arXiv API is an unauthenticated public metadata service, not a bulk-download or guaranteed-availability service. Its response is parsed from Atom XML, and live searches can be slower or temporarily unavailable. Requests fail explicitly with an upstream error; the application does not silently substitute sample results. Review the [arXiv API manual](https://info.arxiv.org/help/api/user-manual.html) and its linked terms before significant use.

### Shared-record protection

Saving a paper only adds it to the reader's list. Existing paper records are never rewritten from client input, unknown sample IDs are rejected with `404`, and a new arXiv paper's abstract and PDF links are rebuilt from its arXiv ID, so one browser cannot change what other readers see or point them to an arbitrary site.

## Tests

From the project folder with the virtual environment active:

```powershell
python -m pytest -v
```

The tests cover homepage and OpenAPI availability, sample-mode labels and filters, validation errors, reading-list isolation and removal, related suggestions, arXiv source selection and error handling, and UUID validation. Tests use temporary SQLite databases and do not call the live arXiv service.

## Additional screenshots to capture

For a fuller portfolio set, capture this additional view from a running app:

1. Paper brief showing its abstract, heuristic summary, keyword signals, and related reading.

The discovery and mobile images above are genuine captures from the local app. Use Windows Snipping Tool or `Win+Shift+S` to capture a paper brief or Swagger API documentation at `/docs`, then save it in `docs/screenshots/`. No screenshot in this README represents a public deployment.

## Deployment preparation: Render free web service

`render.yaml` is a Render Blueprint for a single free Python web service and its `/api/health` check. The app does not need credentials or a paid AI/model service.

### Deploy

1. Sign in to Render yourself and choose **New → Blueprint**.
2. Connect the approved GitHub repository and select the branch containing `render.yaml`.
3. Review the Blueprint: it defines one free `researchlens-demo` web service. Confirm the plan and any current terms or billing prompts before applying it.
4. Wait for the build and `/api/health` check. Open the `*.onrender.com` URL shown in your Render dashboard; `/docs` is available on that service too.

### Free-tier behavior and data persistence

Hosting terms can change; confirm them in Render's dashboard before applying the Blueprint. As currently documented, a Render free web service has 512 MB RAM, spins down after 15 minutes without inbound traffic, and may take about a minute to wake. Its filesystem is ephemeral, so the SQLite reading lists and saved arXiv records can disappear after a spin-down, restart, or redeploy. The Blueprint places the database under `/tmp` to make this limitation explicit. The public demo is suitable for trying the features, **not for durable storage or production use**. Render's free Postgres option is separate and currently expires after 30 days, so it is not configured as a long-term persistence workaround.

References checked for this deployment plan:

- [Render free services and limitations](https://render.com/docs/free)
- [Render pricing and compute plans](https://render.com/pricing)
- [Render Blueprint specification](https://render.com/docs/blueprint-spec)

## Skills demonstrated

Python, FastAPI, Pydantic validation, documented REST API design, SQLite and parameterized SQL, public metadata integration, XML parsing, deterministic text processing, request logging, environment configuration, pytest, accessible HTML, responsive CSS, browser-side JavaScript, and deployment planning with explicit free-tier trade-offs.
