---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands.

### 🎉 v1.0.0 · Stable {#v100}

From 1.0 on, an update does not break what you have: the configuration file, the layout of the data folder and of the snapshots, and the environment variables stay as they are, and change only in a new major version ([design](features/stability-promise.md), [#59](https://github.com/mark-me/mnemosynce/issues/59)).

- ✅ A test that upgrades the data of the previous release (configuration, schedule, setup state, run history) and checks that every task still runs
- ✅ The guides checked against the app: everything they describe works as described
- ✅ A page for self-hosters on what stays stable, and what a major version may change
- ✅ An image tag per major version, `1`, to follow the releases of 1.x without breaking anything; `latest` becomes the newest release instead of the main branch, whose build is `main`
- ✅ Going back to an older version: what is not promised, and how with an export
- ✅ Screenshots of the web UI in the user guide, in the reader's light or dark theme, made from the app by a script so they show the screens of that version · [Design](features/ui-screenshots.md) · [#147](https://github.com/mark-me/mnemosynce/issues/147)

## 💡 Ideas

Ideas that are not planned in a release yet, such as push notifications or a second remote store, are on the [ideas](ideas.md) page.
