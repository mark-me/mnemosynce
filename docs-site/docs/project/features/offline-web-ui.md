---
icon: lucide/wifi-off
---

# A web UI without internet

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.7.0](../roadmap.md#v070-hearing-about-problems) | Planned | [#57](https://github.com/mark-me/mnemosynce/issues/57) | [Known issues: web UI](../known-issues.md#web-ui) |

## Why

The web UI loads Bootstrap, its icons and the configuration editor (CodeMirror) from public CDNs. On a network without internet, or when a CDN is down or blocked, the UI loses its layout, and when only the editor fails to load the configuration cannot be edited at all. A backup server is exactly the machine that should work when the rest of the network does not.

## What you see

Nothing different: the pages look and work as now, also without internet.

## Rules

- **Mnemosynce serves the files itself**, from its own static folder, at the same versions as now.
- **The versions are pinned** in one place, and the security scan that checks the CDN libraries now checks these files.
- **The editor falls back to a plain text box** when its script cannot run, so the configuration can always be edited.
- **No build step**: the files are copied in as they are published, not bundled.

## Not included

- Updating Bootstrap or CodeMirror to a new major version; that is a change of its own.

## Open questions

- How the files get into the repository: committed, or fetched with a fixed checksum when the image is built.

## Done when

- [ ] The UI works with the network cable out, including the configuration editor
- [ ] No page loads anything from outside Mnemosynce
- [ ] The security scan checks the served libraries for known vulnerabilities
- [ ] The known issue is gone from the [known issues](../known-issues.md) page
