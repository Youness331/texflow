# LaTeX Editor API

A Django REST API for saving LaTeX documents, compiling immutable PDF versions,
and downloading generated PDFs.

## Run with Docker (recommended)

Docker Compose builds the Django backend with `pdflatex` and common TeX Live
collections, including the extra LaTeX packages and TikZ used by CV templates.
It also runs PostgreSQL in a separate container on the private Compose network;
the database port is not exposed on the host. You do not need to install Python,
PostgreSQL, or a TeX distribution on your machine.

```powershell
docker compose up --build
```

Open `http://127.0.0.1:8000/` for the editor or
`http://127.0.0.1:8000/api/documents/` for the API. The backend waits for
PostgreSQL to become healthy and runs database migrations on startup. Docker
named volumes keep PostgreSQL data and compiled PDFs between restarts;
`docker compose down` stops the services without deleting that data.
Existing SQLite data is not imported automatically; export/import any data you
need to keep before switching to this setup.

The Compose setup uses the development database credentials `texflow` /
`texflow-dev-password`. Set `POSTGRES_DB`, `POSTGRES_USER`, and
`POSTGRES_PASSWORD` in the environment before starting Compose to override
them; use a strong password outside local development.

If port 8000 is already in use, choose another host port in PowerShell:

```powershell
$env:TEXFLOW_PORT = "8001"
docker compose up --build
```

The editor and API will then be available on port 8001.

## Requirements and local setup

- Python 3.10+ and a PostgreSQL server
- A `pdflatex` executable available on `PATH` (only when running Django
  directly on the host; the Docker image includes it)

From the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:POSTGRES_DB = "texflow"
$env:POSTGRES_USER = "texflow"
$env:POSTGRES_PASSWORD = "texflow-dev-password"
$env:POSTGRES_HOST = "localhost"
$env:POSTGRES_PORT = "5432"
python manage.py migrate
python manage.py runserver
```

These environment variables must match a PostgreSQL database reachable from
your host. The API is available at `http://127.0.0.1:8000/api/`. Configure the
compiler with `PDFLATEX_COMMAND` if it is not on `PATH`; `PDFLATEX_TIMEOUT`
sets the compilation timeout in seconds (default: 20).

## Browser editor

Open `http://127.0.0.1:8000/` after starting Django to use the Bootstrap editor.
It lists saved documents, creates new ones, autosaves edits, and compiles the
saved source into an in-page PDF preview. Use **Download PDF** for the compiled
version. `Ctrl+S` / `Cmd+S` saves, `Ctrl+Enter` / `Cmd+Enter` compiles, and Tab
in the source editor inserts two spaces. Bootstrap CSS is loaded from jsDelivr,
so the browser needs network access to style the page.

## API

All request and response bodies use JSON except PDF downloads.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/documents/` | List documents |
| `POST` | `/api/documents/` | Create a document |
| `GET` | `/api/documents/{id}/` | Retrieve a document |
| `PATCH` | `/api/documents/{id}/` | Update its title or LaTeX source |
| `DELETE` | `/api/documents/{id}/` | Delete a document and its versions |
| `POST` | `/api/documents/{id}/compile/` | Compile the saved source and create the next immutable version |
| `GET` | `/api/documents/{id}/versions/` | List compiled versions, newest first |
| `GET` | `/api/versions/{version_id}/download/` | Download a version as a PDF |

Create a document with:

```json
{
  "title": "My resume",
  "source": "\\documentclass{article}\n\\begin{document}\nHello\\end{document}"
}
```

`title` is optional (defaults to `"Untitled document"`); `source` is optional
and defaults to an empty string. Titles are limited to 200 characters and
sources to 200,000 characters. `PATCH` can update either field. The `compile`
endpoint compiles the document's currently saved source; save edits first.

A successful compile returns `201 Created` with a version record:

```json
{
  "id": "version-uuid",
  "number": 1,
  "source": "\\documentclass{article}...",
  "created_at": "2026-01-01T12:00:00Z",
  "download_url": "/api/versions/version-uuid/download/"
}
```

Compilation errors return `422`, a missing compiler returns `503`, and a
compilation timeout returns `504`. Each error includes an `error.code` and
`error.message`.

## Security and deployment

This is an unauthenticated development API; do not expose it publicly as-is.
The Docker image runs as a non-root user, disables TeX shell escape, and applies
a compilation timeout, but these controls do not provide complete isolation
from TeX file access or resource exhaustion. Before accepting untrusted LaTeX
in production, run compilation in a separate worker with restricted filesystem
and network access, resource limits, and no application secrets. Add
authentication, authorization, and request throttling before exposing document
operations.
