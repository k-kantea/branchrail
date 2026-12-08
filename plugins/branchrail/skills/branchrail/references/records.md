# Record format

Branchrail records are Markdown files. Normally the commands write them. Read this page when you read or write the files directly, and when you fix an error that the check (`check`) reported.

Contents: 1. Layout / 2. Language / 3. Items / 4. Steps / 5. Sessions / 6. Goal and settings / 7. What the check finds

## 1. Layout

```
<project>/
  branchrail/
    config.toml      settings
    goal.md          the goal
    items/           items, 1 file each (example: B5.md)
    sessions/        sessions, 1 file each (example: search02.md)
    artifacts/       artifacts, in a folder named after the item ID (example: artifacts/B5/)
    steps/           step mds you wrote yourself (only when you change the steps)
    _out/            output that can be rebuilt
    .gitignore       1 line, *. It keeps the records folder out of git's tracking
```

- There are only 2 kinds of records: items and sessions. Carry-overs, questions and decisions are written in the history of an item
- Sessions that work in other worktrees (git worktrees) also write to `branchrail/` in the main worktree
- A command looks for `branchrail.toml` or a records folder from the folder it runs in upwards, and uses the first one it finds. After the top folder of a git repository (the folder that has `.git`), it looks no further up. In another worktree, it looks from the same folder of the main worktree
- By default, git does not track the records folder. It stays as it is after `git stash`, `git clean -fd`, `git checkout` and `git reset --hard`
- Every time a command that changes the records writes, it makes a backup of the records inside git. When `git clean -fdx` has deleted the records, `restore` brings them back from the backup. Only `config.toml`, `goal.md`, `items/`, `sessions/`, `steps/` and `.gitignore` in the figure above go into the backup. The artifacts folder, and any other file or folder put in the records folder, are not in the backup
- To keep the records in another folder, write its path in `branchrail.toml` at the top of the project (section 6, "Goal and settings")

## 2. Language

Field names, status values, headings and history words are written with the same English words in a project of any language. On the map and in the output of `now`, they are shown under the names that match `lang` in the settings. Titles and descriptions are written in the user's language.

| Status value | Shown in English as | Meaning |
|---|---|---|
| `todo` | To do | Not started yet |
| `doing` | In progress | Being worked on |
| `done` | Done | Finished |
| `dropped` | Dropped | Decided not to continue. Leave the reason |
| `ask` | Needs decision | Waiting for the user to decide |
| `hold` | On hold | Put off until later. Leave the reason |

## 3. Items

```markdown
---
id: A4-1
title: Measure the rebuild time
parent: "[[A4]]"
status: done
after: []
next:
---
Confirm that the index can be rebuilt every night.

## Evidence
- 12 min | docs/bench.md | rebuilt in 12 min 03 s

## History
- 2026-11-06T09:40+09:00 ingest02 doing
- 2026-11-07T10:50+09:00 ingest02 done
```

Write the fields in the part enclosed by `---` lines at the top of the file. Write 1 field per line, in the form `name: value`. Nesting and values that span 2 or more lines cannot be used.

| Field | When to write | What to write |
|---|---|---|
| `id` | Always | Letters (of any language), digits and hyphens only, with at least 1 letter or digit. Same as the file name |
| `title` | Always | The name |
| `parent` | Always, except for step items | The parent item, in the form `"[[ID]]"`. Write only 1 |
| `status` | Always | A status value in the table of section 2, "Language" |
| `step` | Step items only | Section 4, "Steps" |
| `after` | When needed | Items that must be done first, in the form `["[[B1]]", "[[B2]]"]` |
| `next` | When needed | What to do next (1 line) |
| `next_by` | When a command wrote `next` | The ID of the session that wrote `next`. The commands write it, and take it out when they empty `next` |
| `pick` | When the children are alternatives to compare and choose from | `one` |

- Never change an ID or reuse it. Do not use the same ID for an item and a session
- `close` replaces the `next` of an alternative, written by another session, with the text of the handover
- On line 1 of the body, write what the item is for
- An item that has children is a branch. There is no limit to the depth of the tree. There is no field for the kind
- Items under the same parent are ordered by ID (`A2` comes before `A10`)
- The children of an item with `pick: one` are alternatives to compare and choose from. On the map, the item is shown as a frame for comparing alternatives. The result of the choice stays in the statuses of the children. An alternative that was not taken is dropped, with the reason written. Taking 2 of them, adding an alternative that mixes them, and taking none are written in the same way

### History (`## History`)

Each time the status changes, a command adds 1 line at the end. Lines that were added are never deleted or rewritten.

```
- <time> <session ID> <word> | <memo>
```

| Word | What to write in the memo |
|---|---|
| `todo`, `doing`, `done` | Optional. On the line after `ask`, write what the user decided, and a `doing` line that `set` writes because an item below began holds the ID of that item |
| `dropped`, `hold` | The reason. For a branch sorted with `goal --sort` after the goal changed, the reason starts with `Goal changed [[<item of the decision>]]:` (`Condition changed [[<item of the decision>]]:` for a change of a condition) |
| `ask` | The question, and the recommendation and reasons, in the form `question \| recommendation and reasons` |
| `carry` | Optional. It means the item did not finish within the session and was carried over, and the status does not change |

```
- 2026-11-06T17:40+09:00 search02 carry
- 2026-11-07T10:15+09:00 ingest02 dropped | Only 6 of 200 questions looked inside tables
- 2026-11-12T10:20+09:00 ingest03 ask | Should old versions of documents appear in search? | Recommended: no. Old versions were in the top 5 for 23 of 200 questions
- 2026-11-13T09:05+09:00 ingest04 todo | Old versions do not appear
```

- Write times in the form `2026-11-06T14:30+09:00`: the local time to the minute, followed by the offset from UTC (`+09:00` in Japan)
- When you change an item outside a session, write `-` in place of the session ID
- Keep the `status` field the same as the last status in the history
- Which items a session worked on is decided from these lines. It is not written in the session file
- A question is attached to the item being worked on (`ask`). When the user has decided, the next line puts the item back to the status it had before `ask` (`todo` if it had none). Write what was decided in the memo of that line. Completion is shown by adding a separate `done` line
- What is decided later on a done item is shown by an `ask` line and a `done` line with what was decided in its memo. The item stays done

### Evidence (`## Evidence`)

Write the numbers that back up completion, 1 per line.

```
- <text shown on the map> | <source file> | <text that is in the source exactly as written>
```

- A source is a file in the project. Write its path from a folder listed in `sources` in the settings (by default, the top of the project). To add a heading, use the form `docs/bench.md#index`. Item files and session files cannot be sources
- The check confirms only that the source file contains the text exactly as written. Spaces (tabs and runs of spaces too) count as 1 space on both sides. It does not confirm that the number itself is right. The commands that write it say so in 1 line when none of the numbers of the text for the map is in the source file, and do not stop. So that the user can check it, choose as the source the output of a check that gives the same value when it is run again, or a file put in the artifacts folder (a picture of a screen, a table of measured results). A document that is rewritten later (a list of numbers) can be a source too. Inside a git repository, a copy of the source as it was when the evidence was written is kept, and after the source is rewritten, a text found in a copy is not an error ([Commands](commands.md), section 8). Take out a line that is an error with `edit <ID> --drop-evidence <number>`
- A done item with no such line is marked "done (no evidence)" on the map
- A file in the artifacts folder can also be a source. A file made in another worktree is not in the main worktree until it is merged, so put the files that will be sources in the artifacts folder

### Artifacts

Put the artifacts of an item (screen images, prototype HTML, tables of measured results and so on) in `branchrail/artifacts/<item ID>/`.

- The files put there are the artifacts of that item. Nothing is written in the item file
- Opening the box of an item on the map shows links to its artifacts. Opening an item with `pick: one` shows the artifacts of the alternatives side by side. The button in the details of an alternative opens them too
- Give the files to compare the same name in every alternative (example: `artifacts/B5-1/page_1.png` and `artifacts/B5-2/page_1.png`). Pictures of the same name are put in the same row, and can be seen over each other, switching between the alternatives
- Put tables of measured values and the like in md files (example: `artifacts/B5-1/results.md` and `artifacts/B5-2/results.md`). md files of up to 4,000 characters with the same name are put in the same row, and their tables, headings and lists are shown as such. An md file of more than 4,000 characters, an md file that is a link to a file outside the project, and a file that is neither a picture nor md, are shown in the last row as a link with its name only
- Artifacts made in another worktree also go into `branchrail/artifacts/` in the main worktree. `branchrail show <item ID>`, run in that worktree, prints the path of the folder. They remain after the worktree is removed
- In a project that keeps its records in another folder, they go into `artifacts/<item ID>/` of that records folder. `branchrail show <item ID>` prints the path of the folder

## 4. Steps

A step is an item directly under the goal. Leave `parent` empty and write the `step` field.

```markdown
---
id: S2
title: Design
parent:
status: done
step: design
after: ["[[S1]]"]
---
Decide the range of documents to search and the target numbers.
```

- The value of `step` is one of `prepare`, `design`, `build` and `refine`. This value links the item to its step md
- On line 1 of the body, write in 1 sentence what the step achieves in this project. In new records it is empty. Write it for every step before you finish the first step
- Write the order of the steps with `after`
- A project that changes the steps puts its own step mds in `branchrail/steps/` and writes in `step` the file name without `.md`. Aim to keep each md within 1,000 characters when `lang` in the settings is `ja`, and within 2,500 characters when it is `en`. Over 2,000 characters for `ja` and 5,000 for `en`, the check reports a warning

## 5. Sessions

```markdown
---
id: search02
title: Search by matching words
started: 2026-11-05T09:10+09:00
ended: 2026-11-06T17:40+09:00
closed: done
worktree: ../docsearch-word
branch: search-word
---
Put words into the index so that search by matching words works.

## Handover
- next: Absorb spelling variants
- found: With word matching alone, the correct answer was in the top 5 for 71% of the questions
```

| Field | When to write | What to write |
|---|---|---|
| `id`, `title` | Always | Same as for items |
| `started` | Always | The time it started |
| `ended` | When closed | The time it was closed. If empty, the session is in progress |
| `closed` | When closed | `done` (closed as finished) or `cut` (closed as interrupted) |
| `worktree` | Written by a command | The worktree the session started in. The main worktree is written as the name of its folder (example: `docsearch`), and another worktree as its path from the main worktree (examples: `../docsearch-word`, `.claude/worktrees/agent-1`) |
| `branch` | Written by a command | The names of the git branches the session worked on. `start` writes the branch at the start |

- In a folder without git whose records are outside it (such as a folder that shares the records through `branchrail.toml`), `worktree` holds its path from the folder above the records folder (example: `../x/app`, when the records are `shared/branchrail` and the folder is `x/app`). A worktree on another drive is written as the whole path of its folder
- After the start, when a command of the session that changes the records runs on a git branch that is not in `branch` yet, that git branch is added at the end, after a space (example: `main search-word`). Not with `--by`. In a folder without git, and in a worktree that is not on a git branch, `branch` is left empty
- 1 conversation is 1 session: from its start until the handover is written and it is closed
- On line 1 of the body, write what this session will finish
- Times are written in the same form as in the history of an item
- Write the handover (`## Handover`) when you close. Write what to do next in `- next:`, what was learned in `- found:`, and the reason for the interruption in `- cut:`. Aim to keep the texts you wrote within 1,500 characters in total (words such as `next:` are not counted). Over 3,000 characters, the check reports an error
- What is carried over is added as an item. A `carry` line goes into the history of that item
- Which branch a session belongs to is decided from the history of the items. Go down from the goal, and whenever a branch holds more than half of the items the session updated, go down into that branch. A `doing` line written because an item below began, and a line written by sorting the branches after the goal changed, do not count as updates

## 6. Goal and settings

Line 1 under the first heading of `branchrail/goal.md` is the 1-sentence goal. Below it, write the done conditions and what you will not do.

When the goal changes, `branchrail goal` rewrites the 1-sentence goal and adds 1 line to `## History` at the end (section 9 of [Commands](commands.md)). The lines have the form of the history of an item, and a line once added is never removed or rewritten.

```markdown
## History
- 2026-11-06T09:00+09:00 - start | Make the search of company documents find a document within 1 second, also for a question in other words.
- 2026-11-13T09:04+09:00 goal01 change | Answer questions from company documents, with the places the answers come from. | All 3 people who used the trial asked for the answer itself | [[D5]] | [[S1-3]]
- 2026-11-13T09:20+09:00 goal01 sort | keep [[A]] [[E]] | recheck [[B]] | hold [[C]] | drop [[D]]
```

| Word | What the note holds |
|---|---|
| `start` | The first goal |
| `reword` | The goal in other words, the reason, and the item that led to it (`-` when there is none) |
| `condition`, `change` | The new goal, the reason, the item that led to it (`-` when there is none), and the item that holds the decision |
| `sort` | The branches sorted. After `keep` (go on), `recheck` (check again), `hold` (held) or `drop` (dropped), the branches as `[[ID]]` |

- The goal before a line is the goal of the line before it
- A `goal.md` without a history is read as records whose goal has not changed. The first `goal` first writes the goal until then as a `start` line. Its time is the earliest time of the histories of the records, and its session is `-`
- When the 1-sentence goal is not the last goal of the history, the check prints a warning

Write the settings in `config.toml` in the records folder. Any line that is missing takes its default value. Paths are written from the folder 1 level above the records folder.

```toml
lang = "en"            # language shown. en or ja
stall_days = 3         # days until a session in progress is shown as "no update"
sources = ["."]        # folders where sources are looked for
docs = ["AGENTS.md"]   # documents opened from the goal box on the map
comparison_page = true   # the commands point to the comparison page for a question that compares alternatives

[status]               # rename a status, or add one
hold = "Later"
review = "In review"
```

An added status is treated as a status that is not finished.

A project that keeps the records folder in another place writes only the following 1 line in `branchrail.toml` at the top of the project. When 2 or more folders use the same records, write it in each of the folders.

```toml
records = "../shared/branchrail"
```

In a folder that has `branchrail.toml`, the records are the folder that its line names. When that folder is not there, there are no records, and the records of a folder further up are not used. `init` in that folder makes the records in the path that the line names.

A repository made in the folder of another project does not read the records of that project. To use them, run `branchrail init --records <records folder>` at the top of the repository. When there are no records, the commands print a line with this command and the path of the records folder.

`init --records` puts `branchrail.toml` in the excludes of git (`.git/info/exclude`). Like the records folder, it stays after `git clean -fd`. When `git clean -fdx` has deleted `branchrail.toml` and the records folder, `restore` brings both back, to the path of the folder that the backup gives ([Commands](commands.md), section 8).

## 7. What the check finds

`check` prints errors and warnings. If there is even 1 error, the exit code is 1.

| Error | Details |
|---|---|
| Record files | An item, session or `goal.md` file cannot be opened. It is not UTF-8 |
| Settings | `config.toml` or `branchrail.toml` cannot be read, or a value cannot be used (for example, `lang` is neither `ja` nor `en`). `branchrail.toml` has a line other than `records` |
| Top fields | Not enclosed in `---` lines, or a line is not `name: value`. The same field appears 2 times, or a required field is missing |
| ID | Differs from the file name, or the same ID appears 2 times. It has characters that cannot be used |
| Parent | The item written in `parent` does not exist, or it names 2 or more items. Following the parents leads back to the item itself |
| `after` | An item written there does not exist. Following it leads back to the item itself |
| Status | Neither a value from section 2, "Language", nor a value added in the settings |
| `pick` | The value is not `one` |
| Step | `parent` is empty but there is no `step`, or `parent` is written but there is a `step`. A step is done or dropped, but line 1 of the body of a step is empty |
| Step md | No step md matches `step`, or a step md cannot be opened |
| History | In the history of an item or of `goal.md`, the time or the word cannot be read, or the session written there does not exist. A line has an earlier time than the line before it. A line of `goal.md` that gives a goal has none, or a `sort` line has a way of sorting that is not `keep`, `recheck`, `hold` or `drop` |
| Evidence | The line does not have 3 parts, or the text is neither in the source nor in a copy of the source |
| Evidence source | The source file does not exist, or it cannot be opened. The source is a file outside the project, or an item or session file |
| Session | A time is in the wrong form, or the end is earlier than the start. Only one of `ended` and `closed` is written, or `closed` is neither `done` nor `cut` |
| Handover | Over 3,000 characters |
| Goal | `goal.md` does not exist. A step is done or dropped, but the 1-sentence goal is empty |

| Warning | Details |
|---|---|
| No evidence | Done, but there is no evidence line |
| No reason | A `dropped` or `hold` line has no reason, an `ask` line has no question, or the line after `ask` does not say what was decided. A session closed as interrupted has no `- cut:` line |
| Decision and done | On an item that was not done before `ask`, the line after `ask` is `done` (write what was decided on one line, and the completion on another) |
| Status mismatch | The `status` field differs from the last status in the history. `status` is not `todo`, but the history has no status line |
| Under a finished item | A done or dropped item has a child directly under it that is neither done nor dropped (on hold counts too). A session is in progress under a done or dropped item (except the session that itself made that item done or dropped). The item of the decision that a change of a condition added, and the session that wrote it, are not counted |
| Waiting for an item above | Following what an item not started waits for with `after` leads to an item above it. What is followed is the `after` of the item and of the items above it, and the `after` of each item waited for that is not started (with that of the items above it). The item above is not done before this item is, so neither can start (example: an item of the design waits for a stage of the build, and the build step waits for the design step) |
| Time outside the session | A history line has a time before the start or after the end of the session written on it |
| Artifacts folder | A folder under `branchrail/artifacts/` has no item with that ID |
| Headings | There is a `##` heading that the format does not have (the lines under it are not read) |
| In progress at the same time | 2 sessions are in progress in the same branch. When the 2 are in separate worktrees, it appears only when they updated the same item, and in the branch of an item to choose 1 of (`pick: one`), only when they updated the same alternative |
| Long step md | A step md you wrote yourself is over the limit (2,000 characters when `lang` is `ja`, 5,000 when it is `en`) |
| Goal written over | The 1-sentence goal is not the last goal of the history of `goal.md` (it was rewritten by hand) |
| Comparison page | The data of the comparison page (`comparison.toml`) of an item that waits for a decision has mistakes (section 5 of [Comparison page](comparison.md), "Errors, and after the decision") |

Inside a git repository, `check` also compares the records with their backup, and with the real worktrees and branches.

| Error | Details |
|---|---|
| Lost history line | A history line that is in the backup is not in the item file. A line whose text was changed gives the same error, because the original line is gone |

While this error is there, the commands that change the records stop. `restore --lines` puts the lost lines back from the backup (it changes no other field).

| Warning | Details |
|---|---|
| Worktree not in the records | No session ran in a worktree other than the main one. It is not shown while a session that was in progress when the worktree was made is still in progress (as when the AI gives work to a subagent in a worktree of its own) |
| Worktree left after a drop | Every session that ran in a worktree other than the main one is closed, and every item they updated is dropped (an item under a dropped item counts too) |
| Session in progress whose worktree is gone | The worktree of a session in progress is no longer there. The sessions of worktrees other than the main one, and of folders without git whose records are outside them, are looked at |
| Worktree with a folder named like the records | A worktree other than the main one has a folder with the name of the records folder (when the records are in `branchrail/`, the `branchrail/` of that worktree). It appears when artifacts were put into the worktree they were made in |
| Session with commits and no update | A session in progress has updated no item, but its branch has a commit made more than 1 minute after the session started |
| Finished branch not merged | Every item that a closed session updated is done or dropped, but its branch is not merged into the branch of the main worktree |
| Branch of a chosen alternative not merged | The last question on an item with `pick: one` has its decision, and only 1 of the alternatives is neither done nor dropped (all the others are dropped). On the branch of a session that updated it, every session is closed, and the branch is not merged into the branch of the main worktree |

- Worktree not in the records: the time the worktree was made is the time of the file that git writes when it makes the worktree (`.git/worktrees/<name>/commondir`)
- Session in progress whose worktree is gone: a session of a folder without git appears when the `branchrail.toml` of that folder is gone
- Worktree with a folder named like the records: in a project where git tracks the records folder, git makes a copy of the records in every worktree, so it appears only when that copy has files that git does not track. To clear it, move the files that git does not track to `branchrail/artifacts/<item ID>/` of the main worktree. In a project where git does not track the records folder, then remove this folder

When a session updated both an item with `pick: one` and an item below it, the warnings about worktrees and branches do not count the item with `pick: one`. The work of that session is in the item below (the alternative). The worktree of an alternative that was not taken is reported as "Worktree left after a drop", even when its session wrote the question on the parent item.

Worktrees and branches are compared only for a project whose records folder is at the top of the main worktree. Only "Worktree with a folder named like the records" is looked for in every project whose records folder is inside the main worktree.
