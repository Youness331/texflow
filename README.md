# LaTeX Editor API

A Django REST API for saving LaTeX documents, compiling immutable PDF versions,
and downloading generated PDFs.

## Requirements and local setup

- Python 3.10+
- A `pdflatex` executable available on `PATH` (for example, from MiKTeX or TeX
  Live)

From the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

The API is available at `http://127.0.0.1:8000/api/`. Configure the compiler
with `PDFLATEX_COMMAND` if it is not on `PATH`; `PDFLATEX_TIMEOUT` sets the
compilation timeout in seconds (default: 20).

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
It disables TeX shell escape and applies a timeout, but these controls do not
isolate TeX file access. Before accepting untrusted LaTeX in production, run
compilation in an OS/container sandbox with restricted filesystem and network
access, resource limits, and no application secrets. Add authentication,
authorization, and request throttling before exposing document operations.
