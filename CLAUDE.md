# Working in this repository

Mnemosynce orchestrates rsync backups for one home server, with a web UI. Mark owns it and decides; you work in it as an assistant.

Follows the playbook, version 2.10: https://github.com/mark-me/.github/blob/main/PLAYBOOK.md. Read it before you change anything: it holds the docs, the roadmap and functional design, the known issues and decisions, the issues and project board, and how to work here (branches, commits, pull requests, language).

What is particular to this repository:

- Main branch: `main`. Project board: https://github.com/users/mark-me/projects/2.
- Branches that stay: `main`, and `test` when there is one (its push builds the `test` image). Others go once merged, as the playbook says.
- Decisions: [docs-site/docs/project/decisions.md](docs-site/docs/project/decisions.md).
- Tests: `uv run --extra dev pytest -v -m "not functional"`, and `uv run --extra dev ruff check src tests`. The functional tests (`uv run --extra dev pytest -v -m functional`) need Docker: they run whole tasks over SSH against a server in a container; see [docs-site/docs/developer/testing.md](docs-site/docs/developer/testing.md).
- The review before a release looks at `src`. The engine (`src/backup_server`) knows nothing of the web app (`src/web`), and the web app asks the engine instead of having its rules. A mistake costs the most in the retention, the sync and restoring, where it can cost backups: after a change there, run the functional tests too.
- The groups of modules are in `tests/code_groups.py`, with what each may use; a test keeps to them. After a change there: `uv run python -m tests.code_diagram`. See [docs-site/docs/developer/architecture.md](docs-site/docs/developer/architecture.md#groups).
- The look at the whole architecture: every three or four releases, counted from v1.12.0, and before v2.0.0. Start from that page: the groups and what does not fit in them, circles, and modules that grew or that many others use. It gives issues and changes no code itself; Mark chooses what is done, and when.
- Split a module when its parts change for different reasons, a part can be named and tested without the rest, and the others then need to know less of it. Its length is a reason to look, never a reason to split. First move, then change: a split changes no behaviour and is a pull request of its own.
- Docs: `docs-site/docs`, built with Zensical. Check a change with `uv run --extra docs python -m zensical build --strict` from `docs-site`, in a copy without `docs-site/.cache`. The image serves the user guide alone as its help: `uv run --extra docs python build_help.py --strict` from `docs-site` builds it the same way.
- Its own issue forms are in [.github/ISSUE_TEMPLATE](.github/ISSUE_TEMPLATE): the shared ones of `mark-me/.github` with links to this project and its parts. The pull request template comes from `mark-me/.github`.
