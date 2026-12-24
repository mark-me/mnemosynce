---
icon: lucide/hard-drive
---

# Mnemosynce { .home-title }

![Mnemosynce: ancient memory meets modern sync](images/banner.png){ .home-banner width="1200" height="300" }

Mnemosynce is a **backup orchestrator for Linux home servers**. It runs a set of rsync tasks defined in a YAML config file, applies a tiered retention policy, syncs everything to a remote machine, and emails you a status report after every run — all from a self-hosted web interface.

<div class="grid cards" markdown>

-   :material-book-open-variant: **User guide**

    ---

    Install, configure, and operate Mnemosynce from the web UI. No prior Python knowledge needed.

    [:octicons-arrow-right-24: Get started](user/index.md)

-   :material-code-braces: **Developer guide**

    ---

    Understand the architecture, extend the code, and contribute. Covers every module, the test suite, and deployment.

    [:octicons-arrow-right-24: Architecture overview](developer/index.md)

</div>

## How a backup run works

Each run executes three steps per configured task, in order, and then counts the space its snapshots take:

```mermaid
flowchart LR
    A([Source]) -->|rsync| B[Backup\nsnapshot]
    B -->|retention\npolicy| C[Prune old\nsnapshots]
    C -->|rsync over SSH| D([Remote\nstore])
    D --> S[Count\nspace]
    S --> E{All tasks\ndone?}
    E -->|yes| F[Email\nreport]
    E -->|no| A
```

| Step | What happens |
|------|-------------|
| **Backup** | `rsync` from source to a dated snapshot directory, using hard links so unchanged files cost no extra space |
| **Retention** | Removes the snapshots no [retention rule](user/configuration.md#retention-policy) keeps: the last 7 days, and the first of each of the last 5 weeks, 13 months and 6 years |
| **Sync** | `rsync` the local backup directory to a remote machine over SSH |
| **Space** | Counts what the task's snapshots really take on the disk, each file once, and what each snapshot added and would free; see [Where the space goes](user/monitoring.md#where-the-space-goes) |

After all tasks finish, an HTML email report summarises what succeeded and what failed, with log files attached for any failed steps. A push notification through ntfy, Gotify or a webhook can tell you too, or instead.

## Serving the docs locally

Install the `docs` extra from the project root, then start the live-reload server:

```bash
uv sync --extra docs
cd docs-site
python -m zensical serve
```

The site is served at [http://127.0.0.1:8000](http://127.0.0.1:8000) and reloads automatically whenever you save a Markdown file. To produce a static build instead:

```bash
python -m zensical build --clean
```

Output goes to `docs-site/site/`.
