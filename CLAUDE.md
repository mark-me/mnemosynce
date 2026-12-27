# Working in this repository

Mnemosynce orchestrates rsync backups for one home server, with a web UI. Mark owns it and decides; you work in it as an assistant.

Follows the playbook, version 2.7: https://github.com/mark-me/.github/blob/main/PLAYBOOK.md. Read it before you change anything: it holds the docs, the roadmap and functional design, the known issues and decisions, the issues and project board, and how to work here (branches, commits, pull requests, language).

What is particular to this repository:

- Main branch: `main`. Project board: https://github.com/users/mark-me/projects/2.
- Branches that stay: `main`, and `test` when there is one (its push builds the `test` image). Others go once merged, as the playbook says.
- Decisions: [docs-site/docs/project/decisions.md](docs-site/docs/project/decisions.md).
- Tests: `uv run --extra dev pytest -v -m "not functional"`, and `uv run --extra dev ruff check src tests`. The functional tests (`uv run --extra dev pytest -v -m functional`) need Docker: they run whole tasks over SSH against a server in a container; see [docs-site/docs/developer/testing.md](docs-site/docs/developer/testing.md).
- Before a release: when all its features are on `main`, and before the branch `release/vX.Y.Z`, review the code that changed since the last release tag (`git diff <last tag>...origin/main -- src`), next to the code it resembles.
  - Don't repeat yourself (DRY): look for a rule that is in more than one place. Code that only looks alike, and changes for other reasons, stays apart.
  - Separation of concerns (SoC): look for code that does the work of another part. The engine (`src/backup_server`) knows nothing of the web app (`src/web`), and the web app asks the engine instead of having its rules. A route reads the request and gives the answer, and a template only shows: what is decided or worked out is in a module that can be tested without them. A module or function that does several things that change for different reasons is split.
  - What is small and safe goes in a pull request of its own that changes no behaviour. What is larger becomes an issue, and Mark chooses its release. Only a real fault holds up the release.
  - Be careful with the retention, the sync and restoring, where a mistake can cost backups: after a change there, run the functional tests too.
- Docs: `docs-site/docs`, built with Zensical. Check a change with `uv run --extra docs python -m zensical build --strict` from `docs-site`, in a copy without `docs-site/.cache`. The image serves the user guide alone as its help: `uv run --extra docs python build_help.py --strict` from `docs-site` builds it the same way.
- Its own issue forms are in [.github/ISSUE_TEMPLATE](.github/ISSUE_TEMPLATE): the shared ones of `mark-me/.github` with links to this project and its parts. The pull request template comes from `mark-me/.github`.
