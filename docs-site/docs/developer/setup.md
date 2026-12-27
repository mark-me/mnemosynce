---
icon: lucide/terminal
---

# Developer setup

## Prerequisites

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/) — fast Python package manager
- `rsync` and `openssh-client` on your PATH, for the tests of the shell scripts
- Docker, for the [functional tests](testing.md#functional-tests)

## Clone and install

```bash
git clone https://github.com/mark-me/mnemosynce.git
cd mnemosynce
uv sync --extra dev
```

This installs the application dependencies plus the dev extras: `pytest`, `pytest-cov`, `mypy`, and `ruff`.

To work on the documentation, install the `docs` extra instead (or alongside `dev`):

```bash
uv sync --extra docs
```

## Environment

```bash
cp .env.example .env
# Edit .env — the defaults work for development
```

```ini title=".env"
APP_ENV=development        # disables login checks
SECRET_KEY=change-me-locally
ADMIN_USER=admin
ADMIN_PASSWORD=dev-password
GMAIL_ADDRESS=your.account@gmail.com
GMAIL_PASSWORD=your-app-password
DATA_ROOT=dev-data         # created automatically
```

In `development` mode:

- All routes are accessible without logging in
- `DATA_ROOT` defaults to `dev-data/` in the project root
- Debug mode is on (auto-reload on code changes)

## Run the dev server

```bash
uv run flask --app src/web/app:create_app run --host 0.0.0.0 --port 5000
```

Or use the VS Code launch configuration in `.vscode/launch.json`.

## Code style

```bash
uv run ruff check src/ tests/      # lint
uv run ruff format src/ tests/     # format
uv run mypy src/                   # type check
```

Ruff is configured in `pyproject.toml` with `line-length = 100` and the `E`, `F`, `I`, `UP` rule sets. CI runs `ruff check` on every push to a feature branch and every pull request, and a finding stops the Docker image from being built, so run it before you push.

## The documentation

The README shows the drawing of the home page as a picture, as GitHub cannot show it otherwise. After a change of the drawing, run `uv run python docs-site/readme_drawing.py`; `tests/test_docs.py` fails until it fits.

With the `docs` extra installed, start the server that shows the site and reloads it at every change:

```bash
cd docs-site
uv run --extra docs python -m zensical serve
```

The site is at [http://127.0.0.1:8000](http://127.0.0.1:8000). To build it once, into `docs-site/site/`, and stop at a broken link, as the check of a pull request does:

```bash
uv run --extra docs python -m zensical build --clean --strict
```

After a change in a file of `docs/stylesheets` or `docs/javascripts`, its address in `zensical.toml` needs a new `?v=`, so that a browser does not show the new page with the old file it kept. `tests/test_docs.py` fails until it has, and says what it has to be.

## Project dependencies

Core runtime dependencies (from `pyproject.toml`):

| Package | Purpose |
|---------|---------|
| `flask` | Web framework |
| `gunicorn` | Production WSGI server |
| `APScheduler` | Cron-style background job scheduler |
| `PyYAML` | Parsing `backup_config.yml` |
| `jinja2` | Email and HTML templating |
| `python-dotenv` | Loading `.env` in development |
| `python-json-logger` | Structured JSON logging |
