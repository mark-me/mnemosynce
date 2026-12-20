---
icon: lucide/wifi-off
---

# A web UI without internet

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v0.7.0](../changelog.md#v070) | Released in v0.7.0: [#100](https://github.com/mark-me/mnemosynce/pull/100) | [#57](https://github.com/mark-me/mnemosynce/issues/57) | [Known issues: web UI](../known-issues.md#web-ui) |

## Why

The web UI loads Bootstrap, its icons and the configuration editor (CodeMirror) from public CDNs. On a network without internet, or when a CDN is down or blocked, the UI loses its layout, and when only the editor fails to load the configuration cannot be edited at all. A backup server is exactly the machine that should work when the rest of the network does not.

## What you see

Nothing different: the pages look and work as now, also without internet.

## Rules

- **Mnemosynce serves the files itself**, from `src/web/static/vendor`, at the same versions as now. The published files are committed as they are, so the development server and the image serve the same, and the build needs no network.
- **The versions and checksums are in one file** in that folder, `libraries.json`, and the security scan checks the files against it and the versions for known vulnerabilities.
- **The editor falls back to a plain text box** when its script cannot run, so the configuration can always be edited.
- **No build step**: the files are copied in as they are published, not bundled.

## Not included

- Updating Bootstrap or CodeMirror to a new major version; that is a change of its own.

## Decisions

- **The files are committed**, with their versions and checksums, instead of fetched when the image is built.

## Done when

- [x] The UI works with the network cable out, including the configuration editor
- [x] No page loads anything from outside Mnemosynce
- [x] The security scan checks the served libraries for known vulnerabilities
- [x] The known issue is gone from the [known issues](../known-issues.md) page
