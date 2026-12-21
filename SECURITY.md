# Security Policy

Mnemosynce is maintained by one person in their spare time. Security reports are welcome and taken seriously; this page says which versions get fixes, how to report a vulnerability privately, and what to expect after you do.

## Supported versions

Security fixes go into the newest release of the newest major version, so please update to it before reporting. Within a major version an update does not break anything, see [what stays stable](https://mark-me.github.io/mnemosynce/user/updating/).

| Version | Supported          |
| ------- | ------------------ |
| 1.x     | :white_check_mark: |
| < 1.0   | :x:                |

The Docker image `ghcr.io/mark-me/mnemosynce` of the newest release is rebuilt every Monday, so `:1` and `:latest` also pick up security fixes for Alpine Linux and its packages between releases; see [which tag to use](https://mark-me.github.io/mnemosynce/user/updating/#which-tag).

## Reporting a vulnerability

**Please do not report a vulnerability in a public issue, discussion or pull request.**

Report it privately through GitHub: on the repository's **Security** tab choose **Report a vulnerability**, or go straight to <https://github.com/mark-me/mnemosynce/security/advisories/new>. Only the maintainer can read the report.

It helps to include:

- the version or image tag you run, and how (Docker or from source)
- what an attacker can do, and what they need first (network access, a login, access to a remote host)
- steps to reproduce, or a proof of concept
- any fix or mitigation you have in mind

## What to expect

- An acknowledgement within a week.
- A first assessment, whether the report is accepted as a vulnerability, within two weeks.
- If it is accepted: a fix in a new release, announced in a GitHub security advisory and in the Security section of the [changelog](https://mark-me.github.io/mnemosynce/project/changelog/). You are credited in the advisory unless you would rather not be.
- If it is declined: an explanation why, in the report.

Please give a reasonable time to release a fix before you disclose the issue publicly; the advisory is published together with the fix.

## Scope

In scope: the web interface, the backup engine, and the Docker image as published.

Mnemosynce is designed for one administrator on a trusted network. Some things follow from that and are not vulnerabilities on their own:

- **What the administrator can already do.** A logged-in administrator controls the backup configuration: which folders are backed up, which remote hosts are used, where the backups go, and the `before_backup` commands that run on a task's source host, or in the Mnemosynce container for a local source. A report needs to show something beyond that, such as reaching it without logging in or from another site.
- **Running without HTTPS on an untrusted network.** The web interface itself serves plain HTTP; put it behind a reverse proxy with HTTPS before exposing it beyond your own network, as described in the [Docker guide](https://mark-me.github.io/mnemosynce/user/docker/#reverse-proxy-nginx).
- **Vulnerabilities in dependencies** (Python packages, Alpine packages, the JavaScript and CSS libraries of the web UI) that Mnemosynce does not expose. Please report those upstream. Dependency updates are tracked by Dependabot and the weekly image scan.
