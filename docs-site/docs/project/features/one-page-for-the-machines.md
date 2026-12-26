---
icon: lucide/monitor-smartphone
---

# One page for the machines

| Release | Status | Issue | Related |
| ------- | ------ | ----- | ------- |
| [v1.7.0](../changelog.md#v170) | Released in v1.7.0: [#366](https://github.com/mark-me/mnemosynce/pull/366), [#368](https://github.com/mark-me/mnemosynce/pull/368), [#369](https://github.com/mark-me/mnemosynce/pull/369) | [#347](https://github.com/mark-me/mnemosynce/issues/347) | [The remote store's key in the web UI](remote-store-key.md), [Setup without YAML](setup-without-yaml.md), [Shorter forms](shorter-forms.md) |

## Why

To let this server reach another machine, you go back and forth between two pages. The key is made and copied on *SSH Keys*; the host key is trusted and the connection tested on *Connections*. The remote store has buttons for the same things on both. When a machine cannot be reached, neither page says which of the steps is missing.

## What you see

- **Machines** in the *Settings* menu, in place of *SSH Keys* and *Connections*.
- **A card for each machine in the configuration**, with what it is used for: the tasks that copy from it, the remote store, or both. It shows three things in the order you do them: **its key**, **its host key**, and **its test**. Each says how it stands, with the button for what is still to do.
- **A machine that is ready is one line**, which opens for the details. One that is not is open already.
- **Add a machine** makes a key and trusts a host that is not in the configuration yet, so it can be ready before its task is.
- **Other keys**, at the bottom: the keys that no machine in the configuration uses, where you can tie them to a host or delete them.
- **The test email and the test notification** are on the *General* page, next to what they test.
- **The setup wizard has one step for the machines**, instead of one for the keys and one for the connections. That leaves four steps, or three when nothing is on another machine.

## Rules

- **A machine is a host.** Two tasks that copy from the same host share its card, its key and its host key. Each user and folder is tested by itself, as now.
- **The card shows the key SSH would offer**: the one tied to the host, else one that is offered to every host. A mounted key of the remote store is named, and not replaced.
- **Opening the page contacts no machine.** Whether a host key is trusted is read from the file on this server, and the test shows its last result.
- **A host key is trusted only when you say so**, as now.
- **A source or store on this server** needs no key, and has no card.
- **Everything the two pages can do stays possible**: making, copying, installing, tying and deleting a key, trusting a host key, testing, and making the folder of the store.
- **The old addresses lead to the new page**, for a bookmark.
- **Nothing changes in the files**: the keys, the hosts they are tied to and the trusted host keys stay where they are.

## Not included

- Machines as something of their own in the configuration: they follow from the tasks and the remote store.
- Changing the address of a machine here; that is done in its task or on the *General* page.
- Key types other than Ed25519.

## In parts

1. The tests of the email and the notifications move to the *General* page.
2. The *Machines* page takes the place of *SSH Keys* and *Connections*.
3. The setup wizard gets one step for the machines.

## Done when

- [x] A machine that is new gets its key, its host key and its test from one card, without leaving the page
- [x] The page tells per machine which step is missing, and contacts none until asked
- [x] Everything the pages *SSH Keys* and *Connections* could do has a place, with the tests they had
- [x] The old addresses lead to the new page
- [x] The setup wizard has one step for the machines, and an installation halfway through it goes on where it was
- [x] It works with the keyboard, a screen reader and on a phone
- [x] The guide describes it, with new screenshots, and the web UI has it in Dutch
