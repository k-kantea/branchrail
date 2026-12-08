# Commands

The `branchrail` commands read and write the records (the `branchrail/` folder). Read this page when you need every argument, or when you need to know when a command stops. The format of the record files is in [Record format](records.md).

Contents: 1. List / 2. Arguments that every command takes / 3. What the commands that change the records print, and when they stop / 4. The current session / 5. What `now` prints / 6. What `show` prints / 7. Check / 8. Backup and restore / 9. When the goal changes

## 1. List

| When | Command | What it does |
|---|---|---|
| Make the records | `branchrail init [--lang <ja or en>] [--goal "<the goal in 1 sentence>"] [--records <place>]` | Makes the records folder, the settings, `goal.md`, and the 4 step items (`S1` to `S4`). Keeps the records folder out of git's tracking |
| Start of a session | `branchrail now [<branch ID>] [--ready] [--read-only]` | Prints where the project stands (section 5, "What `now` prints"), and makes the map again. `--ready` prints only the items ready to start, every one of them. `--read-only` writes nothing (section 2, "Arguments that every command takes") |
| Start a session | `branchrail start <session ID> "<title>" ["<what this session will finish>"]` | Makes the session file, and writes the time it started, the worktree, and the name of the git branch |
| Add an item | `branchrail add <parent ID> "<title>" [--id <ID>] [--purpose "<what it is for>"] [--after <ID> ...] [--next "<what to do next>"] [--option] [--ask "<question>" "<recommendation and reason>"]` | Makes the item file. Without `--id`, it adds a number to the parent ID (`A1` under `A`, `A2-1` under `A2`) |
| The status of an item changed | `branchrail set <ID> <status> [--why "<reason>"] [--next "<what to do next>"] [--evidence "<text for the map>" "<source>" "<text>"]` | Rewrites the status and adds a line to the history. The status is `todo`, `doing`, `done`, `hold` or `dropped`, or a status added in the settings |
| Change a field | `branchrail edit <ID> [--title "<title>"] [--purpose "<line 1>"] [--next "<what to do next>"] [--after <ID> ...] [--pick] [--no-pick] [--drop-evidence <number> ...] [--evidence ...]` | Changes the fields other than the status and the history, and adds no line to the history. For a session, it can change the title and the first line of the body |
| Ask the user | `branchrail ask <ID> "<question>" "<recommendation and reason>"` | Sets the status to waiting for a decision (`ask`), and writes the question and the recommendation in the history line |
| The user decided | `branchrail decide <ID> "<what was decided>" [--asked "<question>" "<recommendation and reason>"]` | Puts the status back to what it was before the question, and writes what was decided in the history line |
| The user chose an alternative | `branchrail pick <parent ID> "<what was decided>" [--keep <ID> ...] [--drop <ID> ...] [--asked "<question>" "<recommendation and reason>"]` | Writes on the parent the same line as `decide`, and drops the `--drop` alternatives, with what was decided as the reason. Does not rewrite the `--keep` alternatives, and for the dropped alternatives, prints the same lines as `set` |
| The goal changed | `branchrail goal "<the new goal>" --size <reword or condition or change> --why "<the reason>" [--from <ID>] [--asked "<question>" "<recommendation and reason>"]` | Rewrites the 1-sentence goal of `goal.md`, and writes the goal before and the reason in its history. For a change of a condition or of the goal, it writes the decision in an item under the step of preparation, and the open branches wait to be sorted (section 9, "When the goal changes") |
| Sort the open branches | `branchrail goal --sort [--keep <ID> ...] [--recheck <ID> ...] [--hold <ID> ...] [--drop <ID> ...] --why "<the reason>"` | After the last change of a condition or of the goal, sorts the branches that wait into those that go on, are checked again, are held, and are dropped (section 9, "When the goal changes") |
| Close the session | `branchrail close --next "<what to do next>" [--found "<what was learned>"] [--cut "<reason for the interruption>"] [--carry <ID> ...]` | Writes the handover and the time it closed in the session file. With `--cut`, it closes as interrupted, and with `--carry`, it adds a carry-over line to the history of those items |
| Read an item or a session | `branchrail show <ID> [--read-only]` | Prints what is in the item or the session (section 6, "What `show` prints") |
| Make the map | `branchrail build [--open]` | Makes the map again from the records, as 1 HTML file (`branchrail/_out/map.html`), and prints its path in 1 line. Does not change the records |
| Check | `branchrail check [--read-only]` | Prints errors and warnings (section 7, "Check") |
| Make a backup, bring records back | `branchrail backup`, `branchrail restore [--lines] [--records <place>]` | Makes a backup of the records. Brings records back from the backup (section 8, "Backup and restore") |

- The arguments that take a list of IDs or numbers (`--after`, `--keep`, `--recheck`, `--hold`, `--drop`, `--carry`, `--drop-evidence`) use every value, whether the values follow 1 argument or the argument is written more than once (`--drop A1 A2` is the same as `--drop A1 --drop A2`)
- `init`: Without `--lang`, the language of the records is the one the computer is set to. `--records` keeps the records in another folder, and if that folder has records, it uses them. To use records outside the repository, name their place with `--records` too. In the project folder, it makes `branchrail.toml`, which gives the place of the records, and puts it in the excludes of git (`.git/info/exclude`)
- `add`: `--option` says that the new item is an alternative to compare and choose, and marks its parent `pick: one`. When there are 2 alternatives now and the parent has no data for a comparison page, it says in 1 line how to make it. `--ask` makes the new item a proposal to the user. The item waits for a decision from the moment it is added, and the question and the recommendation go into a history line. When the user accepts it, write that with `decide`. When the user turns it down, write that with `decide`, then drop the item with `set <ID> dropped --why "<reason>"`
- `set`: `dropped` and `hold` need `--why`. `--evidence` adds an evidence line (it can be written any number of times). When the text for the map has numbers and none of them is in the source file, 1 line says so after the line is written (the same for `--evidence` of `edit`. A number next to a letter, and numbers joined by `-` or `:`, are not counted). With `doing` or `done`, the items above that are `todo` become `doing` too. `done` and `dropped` empty "what to do next" when `--next` is not given. When an alternative of an item to choose 1 of is set to `done` and the parent is not finished yet, the text that is emptied goes to the end of "what to do next" on the parent, and 1 line says so with the text that was moved. With `done` or `dropped`, prints 1 line for each unfinished item whose "what to do next" names the ID, and 1 line for a parent whose items below are now all done or dropped (the records are not changed). When the parent is an item to choose 1 of, and a worktree or a branch that is not merged is left from the sessions of the alternatives, that line says to finish the parent after the merge and the removal. To put off an item in progress until other items are done, set it back to `todo` and give it the items to wait for with `edit <ID> --after <ID of the item to wait for>`. Only items not started are ready to start, and an item on `hold` is not, even after the items it waits for are done
- `edit`: `--drop-evidence` takes out evidence lines by their numbers. The numbers are the ones that `show` gives the evidence lines (from 1), and the errors of the check give them too. With 2 or more numbers, they are counted before any line is taken out. With `--evidence` in the same command, the lines are taken out first and then added, so 1 command can replace a line. A number that is not there stops the command, and nothing is written
- `ask`: When the artifacts folder of the item has `comparison.toml`, it checks it, makes the comparison page (`comparison.html`) in the same folder, and prints its path in 1 line ([Comparison page](comparison.md)). For an item to choose 1 of without that data, it says in 1 line how to make the page after the question (write the data and run `build`)
- `decide`: `--asked` writes, with the decision, a question that the user decided in the conversation (the line of the question and the line of the decision, at the same time). An item that waits for a decision and a dropped item cannot take it. On a done item, it writes what was decided in the history, and the item stays done (its evidence too)
- `build`: For each item that waits for a decision with the data of a comparison page, prints 1 line: the path of the page, or that the data has mistakes. With `--open`, it opens the map in the default browser of the computer. A map that stays open in a browser changes to the new map when one is made (section 3, "What the commands that change the records print, and when they stop")

## 2. Arguments that every command takes

| Argument | Meaning |
|---|---|
| `--root <folder>` | The folder to start looking for the records from. Without it, the search starts from the current folder. It does not look above the top of a git repository |
| `--lang ja`, `--lang en` | The language of the output. Without it, the `lang` of the settings is used, and while there are no records yet, it is the language the computer is set to (`ja` for Japanese, `en` for any other language) |
| `--at <time>` | The time to write in the records, in the form `2026-11-06T14:30+09:00`. The commands that change the records, `now` and `build` take it |
| `--by <session ID>` | The session to write in the history line. The commands that change the records take it (section 4, "The current session") |

Without `--at`, the time of the PC clock is used. When a time in the wrong form is given, every command stops.

The commands that change the records are `start`, `add`, `set`, `edit`, `ask`, `decide`, `pick`, `goal` and `close`.

With `--read-only`, `now`, `show` and `check` write nothing in the records folder (the rest of a command that stopped partway, the file of the lock, the map, the comparison pages). They do not wait when another command holds the lock. When the environment variable `BRANCHRAIL_READ_ONLY` has a value other than empty and `0` (for example `1`), `now`, `show` and `check` work as with `--read-only`, and the other commands write nothing and stop with an error. Set this variable from outside for an AI that is only to read the records: in Claude Code, in `env` of the settings of that AI's session; in Codex, in `shell_environment_policy.set`. Set in the settings of the project, it keeps the sessions you work in with the user from writing the records too.

## 3. What the commands that change the records print, and when they stop

- On success, a command prints the result in a single line. If the warnings increased after writing, it prints the added warnings after that
- For a session that started before a change of a condition or of the goal, the commands print in their first line that the goal changed, until the session is closed (section 9, "When the goal changes")
- After writing, they make the map again, and the comparison pages whose data changed. The map is always the one of the records as they are now. If the map could not be made, the records are written all the same, and the reason is printed in 1 line after the result
- `close` prints, after the result, the path of the map in 1 line. If the handover is over the aim of 1,500 characters, it writes the handover as it is and prints the number of characters and the aim in 1 line
- `close` looks at the items that the session updated and that are not finished. When only 1 of them is an alternative of an item to choose 1 of, it also looks at what to do next on that alternative. When that is empty or was written by another session, the text of `--next` is also written there, and 1 line says so. A text that this session wrote, and a text whose writer is not known, is kept, and 1 line shows the `edit` command that rewrites it. When other items are not finished, 1 line names their IDs (if what to do next on one is out of date, change it with `edit`)
- `close` prints, in 1 line, the names (up to 5) of the worktrees that were made during the session and that no session worked in, when they are still there, and the command that removes them. While the session is in progress the check does not show them, and after it is closed the check shows them as worktrees not in the records
- In the folder of the map they also make a file (`map.built.js`) with 1 line: a mark that is different for each map. A map that stays open in a browser reads this file every 2 seconds. When a new map has been made, a tab that is not on the screen changes to the new map at once. A tab that is on the screen stays as it is and shows a button, "A new map is ready", at the bottom right where the time the map was made is shown. A click on the button changes it to the new map. Either way, the branch, the zoom and the place that were on the screen, and what the panel on the right showed, stay as they were
- When it stops, it leaves the records unchanged and prints the reason and the command to run instead. The exit code is 1
- When it stops partway through writing the record files (for example, because the disk is full), it prints the files it wrote and the files it could not write. The exit code is 1. The next `branchrail` command that runs (`now` too) writes the rest first, and prints "Wrote the rest of a command that had stopped partway". A file whose content changed after the stop is not written: the command prints its name and where the text that was to be written is kept (`_out/pending.kept.json`). When the rest cannot be written either (the disk is full, another program holds a file open), the commands that change the records stop and print the files they could not write. `now` and `show` say so in their first line, and go on. The list of the rest stays, and the next command tries again. With `--read-only`, `now` and `show` do not write the rest: they print the records as they are with the rest written, and say so in their first line
- A command that changes the records checks, before it writes, the form that the records would have after writing. If the errors would increase, it writes nothing and stops. Examples: `add` with no parent item, `--evidence` whose text is not in the source file, `--at` with a time earlier than the line before, a handover over 3,000 characters

It also stops in these cases.

| Case | What to do |
|---|---|
| The item that `set` names waits for a decision | Write what was decided with `decide` or `pick` |
| The status given to `set` is `ask` | Write the question and the recommendation with `ask` |
| The item that `ask` names waits for a decision, or is dropped | Add a new item, or put the item back in progress with `set` and then ask |
| The item that `ask` names is done | Ask the question in the conversation, and when the user has decided, write it with the question by `decide --asked`. To work on the item again, put it back in progress with `set` and then ask |
| The data of the comparison page (`comparison.toml`) of the item that `ask` names has mistakes | The mistakes are printed, 1 per line. Correct them, then ask again |
| The item that `decide` or `pick` names does not wait for a decision | First write the question and the recommendation with `ask` |
| The parent given to `pick` is not marked as an item to choose 1 of. An ID given to `--keep` or `--drop` is not a child of that parent | Check the IDs of the parent and the children with `show`. Put the mark with `edit --pick` |
| `dropped` or `hold` has no `--why` | Write the reason |
| `goal` has no `--size` or no `--why`. The new goal is the same as the goal now | Write how much the goal changes, and why. The user chooses the size |
| The `--size` of `goal` is `condition` or `change`, without `--asked`. It is `reword`, with `--asked` | For a change of a condition or of the goal, write the question and the recommendation with `--asked`. A rewording takes none |
| `goal --sort` comes before any change of a condition or of the goal. An item named is a step or the item of the decision, or is done or dropped. The same ID is named 2 times | See the branches that wait in `now`, and name each ID once |
| The current session cannot be determined | Start one with `start`, or add `--by` (section 4, "The current session") |
| A closed session was given to `--by` | Start a new session with `start` |
| The ID is a word that Windows does not allow as a file name (`NUL`, `CON`, `COM1` and so on) | Use another ID |
| A history line that is in the backup is not in the item file | Put it back with `restore --lines` (section 8, "Backup and restore") |
| A record file (an item, a session, `goal.md`, `config.toml`) or `branchrail.toml` cannot be opened (for example, another program holds it open) | Close that program, and run the command again. `backup` and `restore` stop too |
| A record file (an item, a session, `goal.md`) is not UTF-8 (for example, it was saved in Shift_JIS) | Save it again as UTF-8, and run the command again. `backup` and `restore` stop too |

When a record file cannot be opened, and when it is not UTF-8, `check`, `now`, `show` and `build` go on, and report the file as an error. When `branchrail.toml` cannot be opened, these 4 commands stop too.

## 4. The current session

The session that a command that changes the records writes in the history line is determined in this order.

1. If `--by <session ID>` is given, that session
2. If the conversation ID is known and that conversation has a session in progress that it started with `start` in the current worktree, that session
3. If the conversation ID is known but that conversation has not started a session in the current worktree, the command stops. Start one with `start`. If the conversation continues an earlier one, add `--by`. If the same conversation has a session in progress that it started in another worktree, the command shows its ID and worktree
4. If the conversation ID is not known, the session in progress in the same worktree. If that does not give exactly one session, the command lists the sessions that match and stops

The conversation ID is read from the environment variable `CLAUDE_CODE_SESSION_ID`, which Claude Code passes to commands. In other harnesses, and when the user runs a command in a terminal, rule 4 above applies. `branchrail now` also decides the current session by rules 2 and 4 above, and prints it (section 5, "What `now` prints").

A subagent started in a worktree of its own has the same conversation ID as the conversation that started it. Sessions are told apart by the pair of conversation ID and worktree, so the subagent writes in a session of its own once it runs `start` in its worktree.

## 5. What `now` prints

`branchrail now` prints the unfinished branches (branches that are neither done nor dropped), one line each. `branchrail now <branch ID>` prints that branch in detail and puts the other branches together in one line. For the branch ID, write the ID of an item that has items below it. If you write the ID of an item with nothing below it, the branch of its parent is printed.

| What is printed | No branch named | A branch named |
|---|---|---|
| The goal in one sentence. After the goal changed, the day it changed, and the command that reads the goal before and why | Printed | Printed |
| The current step, its purpose, and the text on how to work in it | Printed | Printed |
| The current session (the session that this conversation started. When the conversation ID is not known, the session in progress in the current worktree, when it is the only one there) | Printed | Printed |
| Items waiting for a decision (the question, the recommendation, the path of the artifacts, the path of the comparison page when there is one, and that its data has mistakes when it has) | All branches | All branches |
| Sessions in progress (the day it started, the worktree, the git branch, the days without an update). The current session is in the line above, so it is not listed here, and the heading is then "Other sessions in progress" | All branches | That branch |
| Items in progress and their "what to do next" | Not printed | That branch |
| Handover (for each branch, the session that closed last) | One for each branch, and until an item to choose 1 of is finished, one for each of its alternatives too. Of these, one (usually the one that closed last) is printed whole, the others in one line each | The one of that branch, whole. Those of the alternatives in one line each |
| Carried over and not taken up | All branches | That branch |
| Items ready to start | All branches | That branch |
| Unfinished branches (the count for each status, and the sessions in progress) | One line for each branch | The other branches together in one line |
| The IDs of the branches that wait to be sorted, and the form of the command that sorts them (after a change of a condition or of the goal, while branches wait) | Printed | Printed |
| The count of finished items, and the IDs of dropped items | Not printed | Printed |
| The path of the records and the artifacts. Printed when the command runs outside the main worktree, or in a project that keeps its records in another folder | Printed | Printed |
| The path of the map | Printed | Printed |
| The result of the check (up to 5 of the errors and warnings, and 1 line for each kind of warning from comparing with git), the number of history lines that are gone | Printed | Printed |
| The form of the command that starts a session. When there is a current session, the form of the command that closes it. When the conversation ID is not known and 2 or more sessions are in progress in the current worktree, their IDs, and that you ask the user which one the work continues and add `--by <session ID>` to the commands that change the records | Printed | Printed |

- The list lines of the output are up to 2,500 characters in total. What is over is put together as "and n more". The text on how to work, the handover printed whole (up to 3,000 characters), and the items that wait for a decision are not counted in these 2,500 characters
- Under the line of the result of the check, the errors and warnings are printed 1 per line, as `branchrail check` prints them. The errors come first, and up to 5 are printed. When there are 6 or more, 1 line says how many more there are and gives the command that prints them all (`branchrail check`). These lines are counted in the 2,500 characters, but they are never put together as "and n more"
- The warnings from comparing with git (worktrees not in the records, worktrees left after a drop, sessions in progress whose worktree is gone, worktrees with a folder named like the records, sessions with commits and no update, finished branches not merged, branches of chosen alternatives not merged) are put together in 1 line for each kind, with how many there are and their paths (example: `warning  worktrees not in the records 2: ../try-a, ../try-b  [worktree-unrecorded]`). These lines are printed apart from the 5, so no kind is hidden. What each one says, and what to do about it, is printed by `branchrail check`
- Every item that waits for a decision is printed. The question and the recommendation are not cut. When the lines of these items are over 2,400 characters together, an item that does not fit is printed up to its question, and the line ends with the command that reads the rest (`branchrail show <item ID>`)
- The text on how to work is the step md without its title and its empty lines. A heading is printed without its mark (`##`) and with ":" at its end. When the project has a step md you wrote yourself, the text comes from that md. When the text of an md you wrote yourself is over the limit (2,000 characters when `lang` in the settings is `ja`, 5,000 when it is `en`), the path of the md is printed in one line instead of the part that is over
- When 2 or more steps are in progress, the text on how to work is printed under the line of one of them only. When you name a step in progress, or a branch under it, it is that step. Otherwise it is the last of the steps in progress, in their order. But when the last change was a change of the goal and the step of preparation is in progress, it is the step of preparation. The lines of the other steps have the command that reads how to work (`branchrail now <step ID>`)
- The handover of the session that closed last of all the branches is printed whole, also when its branch is done or dropped. The handover of any other session is no longer printed once its branch is done or dropped. The handover of a session of no branch ("-") is no longer printed once another session has closed after it
- When the last handover of a branch is shorter than 400 characters, the handover of the session that closed before it in the same branch is printed under it, starting with "before it: ". It is whole when the last one is whole, and in one line when the last one is in one line. What is printed whole is not counted in the 2,500 characters. It is not printed for the handovers of the alternatives of an item to choose 1 of
- Of the sessions that tried an alternative of an item to choose 1 of, the handover of one is not printed when every item it updated is in an alternative that was dropped after the session closed (a session of an alternative not chosen). When it is the session that closed last, the session that closed before it takes its place. When the session dropped the alternative itself and then closed, its handover is printed
- While the question of an item to choose 1 of is not decided, the handovers of its alternatives come after the other handovers. The handover of another branch is never pushed into "and n more" by the handovers of the alternatives
- Once an item to choose 1 of is decided, of its sessions (the sessions that tried an alternative, and the session that asked), one that closed before the decision hands over in one line. This is so also when it closed last. The handover printed whole is the one of the session that closed last of the other sessions. When no other session has a handover, the one that closed last is printed whole
- In a handover, an item whose status changed after the session closed has its status now after the first place its ID is written (example: `A1 (now: Needs decision)`). The record is not changed. Nothing is added to an ID in a path, in a file name or in `[[ID]]`, or to an ID of digits alone
- For each file named in a handover that exists, seen from the project folder, its size now is printed after the part that names it (what to do next, what was learned) (example: `(docs/plan.md: 4210 characters)`). A file is sized once. When a size that an earlier `now` printed was copied into the text of the handover, it is taken out first. The record is not changed
- A line of another kind is up to 300 characters, and a longer line is cut. When a handover line or the line of an item is cut, the command that reads the rest (`branchrail show <ID>`) is printed right after the cut. In the line of an item, the path of its artifacts stays at the end of the line, and the text before it is cut
- An item is "ready to start" when it is not started, nothing below it is unfinished, and every item that must be done first is done. The first one is printed with what to do next, and the others by their ID and title. Those that do not fit are put together in 1 line, "and n more (the list: branchrail now <branch ID> --ready)"
- `branchrail now [<branch ID>] --ready` prints only the items ready to start, every one of them, in the form of the first one (with what to do next). It has no limit of characters. It does not make the map again. When the branch ID is not in the records, 1 line says so, and the items of every branch are printed
- When there are no records, and when the branch ID is not in the records, the exit code is still 0. The reason and the command to run next are printed
- When the 1-sentence goal or the purpose of the current step is not written yet, its line gives the path of the file to write it in, or the command that writes it
- `now` writes the file of the map (`branchrail/_out/map.html`) and the file of its mark, and makes again the comparison pages whose data changed. If a command stopped partway, it writes the rest too (section 3). If the map could not be made, it prints the reason in 1 line in place of the path of the map. With `--read-only`, it writes nothing, and the line of the map says that it was not made again and when it was made last
- The paths of the artifacts, the map and `goal.md` are printed as paths from the folder of the project (example: `branchrail/artifacts/B5/`). When the command runs outside the main worktree, and when the records are outside the folder of the project, they are printed as paths that start with the name of a drive or with `/` (example: `/work/proj/branchrail/artifacts/B5/`). `show` and `build` do the same

## 6. What `show` prints

With the ID of an item, it prints the title and the status, the purpose, the parent items, the items that must be done first, what to do next, the child items, the evidence, the names of the artifact files, and the whole history. With the ID of a session, it prints the purpose, the start and the end, the worktree and the git branch, the handover, and the items it updated. If the ID is not in the records, the exit code is 1. For the item that holds the decision of a change of a condition or of the goal, it then prints the goal before and the new goal, the reason, the item that led to it, how the branches were sorted, and the branches that the change held or dropped, with their reasons. When the command runs outside the main worktree, or in a project that keeps its records in another folder, it prints the path of the folder for the artifacts also for an item that has no artifacts yet. The files in a folder whose name starts with `_` (`_shots`, `__pycache__` and the like), anywhere among the artifacts, are not printed by name: each such folder is printed in 1 line with the number of its files (example: `_shots/ (files: 86)`).

## 7. Check

`branchrail check` prints errors and warnings, one in each line. If there is an error, the exit code is 1. If there are no records, the exit code is 2. In the brackets of line 1, after the numbers of items and sessions, it prints the number of evidence lines whose source changed after they were written (section 8). These lines are counted neither as errors nor as warnings. The list of the errors and warnings that the check finds is in section 7 of [Record format](records.md), "What the check finds".

## 8. Backup and restore

- Every time a command that changes the records writes, it makes a backup of the records inside git. It does not touch the current git branch, the stage or the files. The backup is saved as commits in a place that the list of branches does not show. For the records folder `branchrail/` at the top of the repository, the place is `refs/branchrail/records`. A records folder at any other path has a place of its own (`refs/branchrail/records-` and 16 characters made from the path of the folder), and the message of its commits gives the path of the folder from the top of the repository (a line of the form `records: notes/records`). With the default settings, `git push` and `git push --all` do not send it. `git push --mirror`, and `git push` to a remote that has `mirror` set, do send it. Sent to a public repository, the questions, the decisions and the handovers become public too
- `branchrail backup` makes a backup of the records as they are now. Use it after you changed record files by hand
- `branchrail restore` brings back the files that are in the backup and not in the records folder. It does not rewrite the files that are in the records folder, and it prints the names of the files whose content differs from the backup
- It brings them back into the folder that `branchrail.toml` names, and into `branchrail/` when there is no `branchrail.toml`. When there is no `branchrail.toml` and no backup of `branchrail/`, it brings the records back into the folder that the message of a backup gives, and makes a `branchrail.toml` that names that folder too. When 2 or more folders are given that way, it brings nothing back, prints for each folder the command that brings it back and the time of its last backup, and stops
- `branchrail restore --records <place>` brings back the records of that folder from the backup, and, as `init --records` does, makes that folder the place of the records. When `branchrail.toml` names another folder, it stops
- `branchrail restore --lines` puts back, from the backup, the lines that are gone from the history of items. It does not rewrite the other fields. Lines that are only in the current file stay
- Like the records folder, `branchrail.toml` stays after `git clean -fd`. When `init` and `restore` make `branchrail.toml`, they put it in the excludes of git (`.git/info/exclude`). The commands that change the records and `backup` also add 1 line to the excludes when it is not there. `git clean -fdx` deletes it together with the records folder. To commit it, use `git add -f`. Once it is committed, git tracks it whatever the excludes say
- The artifacts folder is not in the backup. In a folder without git, no backup is made
- After `set` and `edit` write `--evidence`, they keep a copy of its source file inside git (`refs/branchrail/sources`; the place for each records folder is decided as for the backup of the records). When the text is not in the source, the check looks in the copies, and a text found in a copy is not an error. In a project with no copies yet, the first command that changes the records keeps the sources of all the evidence lines whose text is in their source. A file larger than 1 MB, and a file in a folder without git, are not kept. `restore` does not bring the copies into the records folder
- The backup protects the records from switching branches and from `git clean`, on the same computer. To be ready for a broken computer, and to move to another computer, copy the records folder (`branchrail/`) with the artifacts (`artifacts/`). git does not track the records folder, so `git clone` does not bring it

## 9. When the goal changes

When the goal changes during the work, write it with `goal`. When the 1-sentence goal of `goal.md` is rewritten by hand, the goal before is lost. When there is a history, the check prints a warning.

| Size | `--size` | The step of preparation | The open branches | The sessions in progress |
|---|---|---|---|---|
| Rewording (the same goal in other words) | `reword` | As it is | Not sorted | Not told |
| Change of a condition (for example, "within 1 second" of what is done when becomes "within 3 seconds") | `condition` | As it is | Wait to be sorted | Told |
| Change of the goal (another goal) | `change` | In progress again | Wait to be sorted | Told |

- The AI proposes the size, and the user chooses it. When in doubt, the larger. When the user is not sure of the new goal, add the goals to choose from under the step of preparation with `add --option`, and run `goal` after the user has chosen
- `goal` rewrites the 1-sentence goal of `goal.md`, and adds 1 line to the history at its end (`## History`). When there is no history yet, it first writes the goal until then as the first line (section 6 of [Record format](records.md))
- For a change of a condition or of the goal, it adds an item of the decision under the step of preparation (for example, `Goal changed (11-13)`), and writes the question, the recommendation and what was decided in its history. Finish the item of the decision when the branches are sorted and the preparation is done again. For a change of a condition, the step of preparation stays done. Until the item of the decision is finished, it is listed among the items ready to start
- It prints the branches that wait to be sorted, the form of the command that sorts them, and the sessions in progress that are told. When earlier changes held or dropped branches, it lists them too (to use when going back to a goal before)
- A branch waits to be sorted when it is an open branch directly under a step, with items below it, that was worked on before the change (it, or an item below it, has a history line from before the change). A branch made after the change does not wait
- `goal --sort` sorts the branches named, and adds a `sort` line to the history of `goal.md`. A branch not named still waits, and can be sorted later. To sort a branch below apart from its parent, name its ID too

| Sorting | Argument | What is written in the item |
|---|---|---|
| Goes on | `--keep` | Nothing |
| Checked again | `--recheck` | What to do next becomes to check it again against the new goal, with the reason |
| Held | `--hold` | The status becomes `hold`, and the reason of the history line starts with `Goal changed [[<item of the decision>]]:` |
| Dropped | `--drop` | The status becomes `dropped`, with the same reason. The items below it that are not finished are dropped too, for the same reason |

- When a session is in progress in a dropped branch, it prints that session. Close it, or move it to another branch
- The lines written by sorting are not counted as updates of a session. The session that changed the goal is in the step of preparation of the map, with the item of the decision
- For a session in progress that started before the change, `now`, `show`, `check`, `build` and the commands that change the records print 1 line at the top, until the session is closed (for example, `The goal changed on 11-13 (S1-3). This branch D is "dropped" now. Ask the user before going on`)
- In the map, the box of the goal shows the day the goal changed, and the goal before, struck through. A branch that waits to be sorted is folded where it is, with its head and its mark. The branches held and dropped are 1 box in their step, which names up to 6 of them with their marks. A click on the box of the goal shows, under `goal.md`, the branches that each change held or dropped, with their reasons
