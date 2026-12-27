---
icon: lucide/languages
---

# Translating Mnemosynce

Do you speak a language that Mnemosynce does not? You can add it, without knowing how to program. This page says how to start, what to look out for, and when your language appears in the menu.

There are about 1,400 texts: those of the web UI, and those of the emails and notifications. Most are a word or a short sentence. You do not have to do all of them, and not all at once: a text that has no translation yet shows in English.

## :lucide-play: How to start {#start}

1. **[Propose the language](https://github.com/mark-me/mnemosynce/issues/new?template=language.yml)**, or say that you want to help in its issue when there is one already. You then know that nobody else is doing the same work, and the two files for your language are made for you.
2. **Translate the files.** They are `messages.po` in [`src/web/translations`](https://github.com/mark-me/mnemosynce/tree/main/src/web/translations), for the web UI, and in [`src/backup_server/translations`](https://github.com/mark-me/mnemosynce/tree/main/src/backup_server/translations), for the emails and notifications, each in the folder of your language. [Poedit](https://poedit.net/) is a free program that shows the English text with your translation below it. A text editor works too.
3. **Open a pull request** with what you have. On GitHub you can do that in the browser: open the file, choose the pencil, and paste or change the text. The checks then say whether something in it would break a page.

Not used to pull requests? Attach the files to the issue of your language, and say so.

## :lucide-list-checks: When it is in the menu {#in-the-menu}

- **Nine tenths of the texts are translated**, of both files together.
- **A second person who speaks the language has read them.** A check can see that a translation is there, not that it is right.

Until then your work is in the repository, and nobody can choose the language yet. After that it stays in the menu, also when new texts are not translated yet. Before a release, the issue of the language says how many are missing.

**You are named** in the [acknowledgements](https://github.com/mark-me/mnemosynce/blob/main/ACKNOWLEDGEMENTS.md) if you want that. Say in the pull request which name to use.

## :lucide-message-circle: The tone {#tone}

- **Write as you would explain it to somebody at home.** Whoever reads it looks after a server, but is no expert in backups.
- **Short and plain.** A button says what it does: *Restore*, *Leave it out*. A hint below a field is one line, so keep it about as long as the English.
- **Say what happens**, also when something went wrong, and never blame the reader.
- **Choose how you address the reader**, formal or informal, and keep to it. The Dutch is informal.
- **Translate the meaning, not the words.** When a sentence is better in another order, change the order.

## :lucide-book-a: Words that are always the same {#words}

These words are on many pages, and in the emails. Choose one translation for each before you start, and use it everywhere. Add yours to this table with your pull request, as a column of its own.

| English | What it means here | Dutch |
| ------- | ------------------ | ----- |
| task | One source that is backed up, with its own settings | taak |
| source | The folder that a task backs up, on this server or on another machine | bron |
| snapshot | The folder that a backup makes: all files of the source as they were that day | snapshot |
| backup | Copying the files of a source into a new snapshot, and the result of that | backup |
| store | Where the snapshots are. There are two of them | opslag |
| local store | The store on this server, which gets the snapshots first | lokale opslag |
| remote store | The store with the second copy, usually on another machine | externe opslag |
| sync | Copying the snapshots from the local to the remote store. It goes one way | versturen |
| retention | Which snapshots are kept and for how long, and removing the others | bewaarregels; as a step: opruimen |
| restore | Putting a file or folder from a snapshot back | terugzetten |
| check | Reading a snapshot again, and comparing it with the other store or the source | controle |
| pin, unpin | Keep a snapshot whatever the retention says, and stop doing so | vastzetten, losmaken |
| machine | Another computer that has a source or the remote store | machine |
| SSH key | What this server shows to another machine to be let in | SSH-sleutel |
| host key | What another machine shows, so this server knows that it is the right one | hostsleutel |

A few of these are used for more than one thing. *Backup* and *restore* are both something that you do and the name of a step; the file says which one it is where that matters.

## :lucide-code: What has to stay as it is {#keep}

A check stops a pull request that changes one of the first two.

- **A value**, such as `%(name)s` or `%(num)s`. Mnemosynce puts a name or a number there. Keep it exactly, and put it where your language wants it: `Restore %(name)s` is `%(name)s terugzetten` in Dutch.
- **Markup**, such as `<strong>…</strong>` or `<a href="…">…</a>`. Translate what is between the two.
- **Names**: Mnemosynce, and those of programs and protocols, such as rsync, SSH, Docker and Nextcloud.
- **What somebody types or finds in a file**: the name of a field in the configuration, such as `keep_large_files`, a command, a path.

These need a look:

- **A text for one and for more**, such as *%(num)s snapshot* and *%(num)s snapshots*. The file has a place for each form that your language has, which can be more than two, or one. Fill in all of them.
- **A comment above a text** explains what it is, where the text alone says too little. Poedit shows it as a note for translators. The names of the files below it say on which page or in which email the text is.
- **A text you are not sure of.** Mark it as *needs work* in Poedit, which writes `fuzzy` above it. It then shows in English until you take the mark away.

If a text is unclear, ask in the issue of your language. Then it probably needs an explanation, and the next translator gets that too.

## :lucide-bot: A translation by a machine {#machine}

You can use one to start from. Say so in the pull request, and mark each text as *needs work* until you have read it. A text counts as translated once somebody who speaks the language has read it.

## :lucide-x: What stays in English {#english}

- This documentation, and the help in Mnemosynce, which is a part of it. A link to it says that it is in English.
- The log, and what is stored in the database.

Languages that are written from right to left cannot be added yet: the pages were never tried that way.

## :lucide-eye: See it in Mnemosynce {#see-it}

This takes [the developer setup](setup.md), and you can leave it out. Put your language in `OFFERED` in `src/backup_server/language.py`, such as `"de": "99.0.0"`, start Mnemosynce, and choose the language in the menu. Leave that change out of the pull request. The files are read once, so start it again after a change.

[Languages](web-app.md#languages) in the developer guide says how the texts get from the code into the files.
