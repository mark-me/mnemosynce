---
icon: lucide/map
---

# Roadmap

Where Mnemosynce is heading. What has been built is in the [changelog](changelog.md); this page is about what comes next. Problems that are known but not fixed yet are on the [known issues](known-issues.md) page, and ideas that are not planned yet on the [ideas](ideas.md) page.

## 🚫 What NOT to add (to keep the soul of the project) {#what-not-to-add}

Mnemosynce orchestrates rsync for one home server, and stays that small: snapshots stay plain folders, nothing of its own runs on the machines that are backed up, there is one administrator without accounts, and no cloud service sits in between. These choices, with what each rules out, are on the [decisions](decisions.md) page: a plan that clashes with one reconsiders the decision first.

## 🗓️ Planned releases

Each release has a theme. The order can change, and a feature may move to another release when that makes sense. ✅ marks what is on `main` already and comes with the release. **Design** links to the [functional design](features/index.md) of a feature: what it does, its rules, and when it is done. The number after it links to the feature's issue on GitHub, and the [Mnemosynce project](https://github.com/users/mark-me/projects/2) shows where each one stands. A known issue without a release is under [Not planned yet](#not-planned).

### 🧘 v1.5.0 · Calmer inside and out {#v150}

First the code, so no page is rebuilt twice; then the pages. What Mnemosynce does stays the same.

- ✅ One place for each thing in the code, with tests on how it works now first · [Design](features/one-place-in-the-code.md) · [#276](https://github.com/mark-me/mnemosynce/issues/276)
- ✅ A Schedule page with every task once; when reports are emailed goes to the General page · [Design](features/calmer-schedule.md) · [#277](https://github.com/mark-me/mnemosynce/issues/277)
- ✅ A dashboard that says how things are now, with the last result of each task · [Design](features/dashboard-now.md) · [#278](https://github.com/mark-me/mnemosynce/issues/278)
- ✅ Failures from long ago can be left out of the success rate: count the runs from a moment you choose · [Design](features/dashboard-now.md#counting-from-a-moment) · [#307](https://github.com/mark-me/mnemosynce/issues/307)
- ✅ A Snapshots page with one menu per snapshot, and the list higher up · [Design](features/calmer-snapshots.md) · [#279](https://github.com/mark-me/mnemosynce/issues/279)
- ✅ One main button per page, and colours that mean something · [Design](features/buttons-and-colours.md) · [#280](https://github.com/mark-me/mnemosynce/issues/280)
- ✅ A local folder with an `@` and a `:` in its name is no longer taken for another machine · [#281](https://github.com/mark-me/mnemosynce/issues/281)
- ✅ The Connections page checks the user and host before it uses them · [#282](https://github.com/mark-me/mnemosynce/issues/282)
- ✅ The dashboard shows a step that was skipped as skipped, not as failed · [#283](https://github.com/mark-me/mnemosynce/issues/283)
- ✅ Installing a key works when `authorized_keys` on the other machine has no line end · [#293](https://github.com/mark-me/mnemosynce/issues/293)
- ✅ A folder on another machine can start with `~`, for the home folder there · [#294](https://github.com/mark-me/mnemosynce/issues/294)
- ✅ A login with a dash in front in the configuration is refused · [#298](https://github.com/mark-me/mnemosynce/issues/298)
- ✅ The setup wizard's editor keeps you in the wizard when it refuses what you save · [#304](https://github.com/mark-me/mnemosynce/issues/304)
- ✅ The setup wizard shows the schedule you saved, instead of saying there is none · [#311](https://github.com/mark-me/mnemosynce/issues/311)
- ✅ The setup wizard marks the step you are on, not the first one that is not finished · [#318](https://github.com/mark-me/mnemosynce/issues/318)

### 📌 Not planned yet {#not-planned}

The [known issues](known-issues.md) without a release:

- A Pillow version that does not crash on a crafted image, for the script that makes the screenshots; waits for a Pillow release with the fix · [#180](https://github.com/mark-me/mnemosynce/issues/180)

## 🔭 Where we are heading: v2.0.0 {#v200}

**Everything comes back, also when the server is gone.** Version 1 is about making backups you can rely on. Version 2 is about coming back from them: you install Mnemosynce on a new machine, point it to the remote store, and are led from there.

- **A new server finds its way back**: Mnemosynce recognises the remote store of another installation, and takes over its tasks, settings and snapshots, without an export made in time.
- **Apps come back too**: a database or an app is put back step by step, not only its files.
- **A trial restore**: now and then Mnemosynce puts something back as a test, and shows that it works.

This is a point on the horizon, not a plan with a date. Releases with other things come in between, and what helps on the way comes earlier when it is ready. The directions on the way, in an order that can change:

| Release | Direction |
| ------- | --------- |
| v1.6.0 | [Recognise a database or app](ideas.md#backups) in a source, and propose how to back it up |
| v1.7.0 | Choose what is kept: [a retention policy you can set, and a snapshot you can pin](ideas.md#backups) |
| v1.8.0 | [Browse and restore from the remote store](ideas.md#restoring) in the web UI |
| **v2.0.0** | [Recover the whole server](ideas.md#restoring), with a trial restore |

A direction gets its design and its issues when its release comes near. The snapshots stay [plain folders](decisions.md#d1), and a configuration and snapshots of version 1 keep working in version 2. Should something that [stays stable](../user/updating.md#what-stays-stable) have to change after all, version 2 is the place for it.

## 💡 Ideas

Ideas that are not planned in a release yet, such as metrics or an encrypted remote store, are on the [ideas](ideas.md) page.
